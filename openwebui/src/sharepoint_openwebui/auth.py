"""
auth -- Credential helpers for OpenWebUI -> AI Foundry.

Token flow (with OpenWebUI ``system_oauth`` auth type)::

    User  --OIDC-->  OpenWebUI  --Authorization: Bearer <token>-->  Pipeline
                         |                                             |
                   (ID token for auth)              (access_token: aud=ai.azure.com)
                                                                       |
                                                                 Pass-through
                                                                       |
                                                                       v
                                                                 AI Foundry Agent
                                                                       |
                                                              SharePointOBO (single hop)
                                                                       |
                                                                       v
                                                                Microsoft Graph
                                                              (user's permissions)

The OIDC scope ``https://ai.azure.com/user_impersonation`` causes
Azure AD to issue an access_token with ``aud=https://ai.azure.com``
directly for the user.  OpenWebUI's ``system_oauth`` forwards this
token as ``Authorization: Bearer <token>`` to the pipeline.

The :class:`PassthroughCredential` wraps this pre-obtained token as
an Azure SDK ``TokenCredential``, so it plugs directly into
``AIProjectClient(credential=...)``.  **No OBO exchange happens in
the pipeline** -- the token already targets AI Foundry.

AI Foundry's SharePointOBO connection then performs a single-hop OBO
to Microsoft Graph, preserving the user's SharePoint permissions.
The SharePointOBO connection handles security trimming on both paths
(v1 managed identity and OpenWebUI passthrough).
"""

from __future__ import annotations

import base64
import json
import logging
import time
from typing import Optional

from azure.core.credentials import AccessToken, TokenCredential

logger = logging.getLogger(__name__)


class PassthroughCredential(TokenCredential):
    """Azure SDK ``TokenCredential`` that wraps a pre-obtained access_token.

    The token is issued by Azure AD with ``aud=https://ai.azure.com``
    during the user's OIDC login.  No exchange or refresh is needed;
    the SDK just uses it as-is.
    """

    def __init__(self, access_token: str) -> None:
        self._raw = access_token
        self._token: Optional[AccessToken] = None

    def get_token(
        self,
        *scopes: str,
        claims: Optional[str] = None,
        tenant_id: Optional[str] = None,
        enable_cae: bool = False,
        **kwargs,
    ) -> AccessToken:
        if self._token and self._token.expires_on > time.time() + 60:
            return self._token

        # Decode expiry from the JWT payload
        expires_on = int(time.time()) + 3600  # fallback: 1 h
        try:
            parts = self._raw.split(".")
            if len(parts) >= 2:
                payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
                body = json.loads(base64.urlsafe_b64decode(payload))
                expires_on = int(body.get("exp", expires_on))
                logger.debug(
                    "Token claims: aud=%s scp=%s oid=%s upn=%s",
                    body.get("aud"),
                    body.get("scp"),
                    body.get("oid"),
                    body.get("upn"),
                )
        except Exception as exc:
            logger.debug("Could not decode JWT: %s", exc)

        self._token = AccessToken(self._raw, expires_on)
        return self._token

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
