"""
auth — User-identity token management for SharePoint Agent + OpenWebUI.

Provides OBO (On-Behalf-Of) token exchange so the AI Foundry Agent
operates with the calling user's SharePoint permissions when accessed
via OpenWebUI.

Token flow::

    User  ──OIDC──▶  OpenWebUI  ──access_token──▶  Pipeline (this module)
                                                        │
                                              OBO exchange (MSAL)
                                                        │
                                                        ▼
                                                  AI Foundry Agent
                                                        │
                                                 SharePoint Grounding
                                                 (user's permissions)

The :class:`OboCredential` implements the Azure SDK ``TokenCredential``
protocol, so it plugs directly into ``AIProjectClient(credential=...)``.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

import msal
from azure.core.credentials import AccessToken, TokenCredential
from azure.identity import DefaultAzureCredential

logger = logging.getLogger(__name__)

# Scope required by the Azure AI Foundry / Cognitive Services APIs.
COGNITIVE_SERVICES_SCOPE = "https://cognitiveservices.azure.com/.default"


# ── Credentials ─────────────────────────────────────────────────────

class OboCredential(TokenCredential):
    """Azure SDK TokenCredential backed by the OBO (On-Behalf-Of) grant.

    Given a *user_assertion* (the access token issued to the user during
    their OpenWebUI OIDC login), this credential exchanges it for a
    Cognitive Services token via MSAL's ``acquire_token_on_behalf_of``.

    The exchanged token carries the user's identity, so AI Foundry's
    SharePoint Grounding tool fetches only documents the user can access.
    """

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        user_assertion: str,
    ) -> None:
        self._msal_app = msal.ConfidentialClientApplication(
            client_id=client_id,
            client_credential=client_secret,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
        )
        self._user_assertion = user_assertion
        self._cached: Optional[AccessToken] = None

    # -- TokenCredential protocol ------------------------------------
    def get_token(
        self,
        *scopes: str,
        claims: Optional[str] = None,
        tenant_id: Optional[str] = None,
        enable_cae: bool = False,
        **kwargs,
    ) -> AccessToken:
        # Return cached token if it's still fresh (5-min buffer).
        if self._cached and self._cached.expires_on > time.time() + 300:
            return self._cached

        target_scopes = list(scopes) if scopes else [COGNITIVE_SERVICES_SCOPE]
        result = self._msal_app.acquire_token_on_behalf_of(
            user_assertion=self._user_assertion,
            scopes=target_scopes,
        )

        if "access_token" in result:
            expires_on = int(time.time()) + int(result.get("expires_in", 3600))
            self._cached = AccessToken(result["access_token"], expires_on)
            logger.debug("OBO token acquired for scopes=%s", target_scopes)
            return self._cached

        error = result.get("error_description") or result.get("error", "unknown")
        raise PermissionError(f"OBO token exchange failed: {error}")

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class StaticTokenCredential(TokenCredential):
    """Wraps a pre-acquired ``AccessToken`` as a ``TokenCredential``."""

    def __init__(self, token: AccessToken) -> None:
        self._token = token

    def get_token(self, *scopes, **kwargs) -> AccessToken:
        return self._token

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


# ── Per-user credential store ───────────────────────────────────────

class UserCredentialStore:
    """Map OpenWebUI user IDs to Azure SDK ``TokenCredential`` objects.

    Strategies (tried in order):

    1. **OBO** — the user's ``access_token`` was forwarded by OpenWebUI.
       Exchange it for a Cognitive Services token.
    2. **MSAL cache** — a previous OBO exchange cached a refresh token
       in the MSAL ``ConfidentialClientApplication`` token cache.
    3. **Fallback** — ``DefaultAzureCredential`` (uses the service
       identity; SharePoint Grounding will *not* respect per-user
       permissions — suitable only for admin / development).
    """

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str,
    ) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._fallback = DefaultAzureCredential()

        # Shared MSAL app — its in-memory token cache accumulates
        # refresh tokens from OBO exchanges, enabling silent renewal.
        self._msal_app = msal.ConfidentialClientApplication(
            client_id=client_id,
            client_credential=client_secret,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
        )

        # Keep OBO credentials alive so their cached tokens survive.
        self._obo_creds: dict[str, OboCredential] = {}

    # ----------------------------------------------------------------
    def get_credential(
        self,
        user_id: str,
        user_email: str = "",
        access_token: Optional[str] = None,
    ) -> TokenCredential:
        """Return the best available credential for *user_id*.

        Parameters
        ----------
        user_id:
            OpenWebUI user identifier (UUID).
        user_email:
            User's UPN / email — used for MSAL account lookup.
        access_token:
            The user's Entra ``access_token`` forwarded by OpenWebUI
            (available when ``ENABLE_OAUTH_TOKEN_FORWARDING`` is on).
        """

        # ── Strategy 1: OBO with a fresh access token ──────────────
        if access_token:
            logger.info("OBO credential for %s (%s)", user_email, user_id[:8])
            cred = OboCredential(
                tenant_id=self._tenant_id,
                client_id=self._client_id,
                client_secret=self._client_secret,
                user_assertion=access_token,
            )
            self._obo_creds[user_id] = cred
            return cred

        # ── Strategy 2: Reuse a previous OBO credential ────────────
        if user_id in self._obo_creds:
            logger.info("Cached OBO credential for %s (%s)", user_email, user_id[:8])
            return self._obo_creds[user_id]

        # ── Strategy 3: MSAL silent acquisition (refresh token) ────
        if user_email:
            accounts = self._msal_app.get_accounts(username=user_email)
            if accounts:
                result = self._msal_app.acquire_token_silent(
                    scopes=[COGNITIVE_SERVICES_SCOPE],
                    account=accounts[0],
                )
                if result and "access_token" in result:
                    logger.info("MSAL silent token for %s", user_email)
                    expires_on = int(time.time()) + int(result.get("expires_in", 3600))
                    return StaticTokenCredential(
                        AccessToken(result["access_token"], expires_on),
                    )

        # ── Strategy 4: Fallback ───────────────────────────────────
        logger.warning(
            "No user token for %s (%s) — falling back to DefaultAzureCredential. "
            "SharePoint Grounding will use the service identity, NOT the user's.",
            user_email,
            user_id[:8],
        )
        return self._fallback
