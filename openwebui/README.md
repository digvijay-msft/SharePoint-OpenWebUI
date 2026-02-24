# SharePoint Agent — OpenWebUI Integration

> Bridges **OpenWebUI** (with Entra ID OIDC) to a deployed
> **AI Foundry Agent**, preserving **per-user SharePoint
> permissions** via direct token pass-through.

---

## How It Works

```mermaid
sequenceDiagram
    participant User
    participant OpenWebUI
    participant Pipeline as Pipeline Server<br/>(FastAPI, port 9099)
    participant AIFoundry as Azure AI Foundry<br/>gpt-4.1 + SharePoint Grounding
    participant SharePoint as SharePoint Online

    User->>OpenWebUI: Sign in via Entra ID OIDC
    Note over OpenWebUI: Stores access_token (aud=ai.azure.com)<br/>+ refresh_token (encrypted)

    User->>OpenWebUI: "What is the AI policy?"
    OpenWebUI->>Pipeline: Authorization: Bearer <user's access_token><br/>+ body.user = { name, id, email, role }
    Note over OpenWebUI,Pipeline: system_oauth auth type

    Pipeline->>AIFoundry: Pass-through (same token)
    AIFoundry->>SharePoint: SharePointOBO (single-hop OBO)
    Note over SharePoint: Returns only documents<br/>this user can access

    SharePoint-->>AIFoundry: User's documents
    AIFoundry-->>Pipeline: Agent response + citations
    Pipeline-->>OpenWebUI: OpenAI-format response
    OpenWebUI-->>User: Answer with source links
```

1. User signs into **OpenWebUI** via **Entra ID OIDC**.
   The OIDC scope `https://ai.azure.com/user_impersonation` causes
   Azure AD to issue an `access_token` with `aud=ai.azure.com`.
2. OpenWebUI stores the user's OAuth tokens (access, id, refresh)
   encrypted in its database (`oauth_session` table).
3. On each chat request, OpenWebUI's `system_oauth` auth type retrieves
   the user's `access_token` and sends it as
   `Authorization: Bearer <token>` to the pipeline server.
4. The pipeline **passes the token through** to AI Foundry — no OBO
   exchange happens in the pipeline.
5. AI Foundry's **SharePointOBO connection** performs a single-hop OBO
   to Microsoft Graph, running the search **as that user** — SharePoint
   returns only documents the user has access to.

> **Key**: If User A cannot access a confidential doc, they won't see
> it.  User B (who has access) will.

---

## Prerequisites

| Requirement               | Details                                                    |
|---------------------------|------------------------------------------------------------|
| Deployed AI Foundry Agent | Working `asst_…` with SharePoint Grounding + SharePointOBO connection |
| Docker Desktop            | For running OpenWebUI + pipeline locally                   |
| Azure CLI                 | Logged in (`az login`) — for Entra app creation            |
| Python ≥ 3.11             | Optional (only if running pipeline outside Docker)         |

---

## Quick Start — Docker (recommended)

### Step 0 — Create the Entra App Registration (automated)

```powershell
cd openwebui
.\setup-entra-app.ps1
```

The script will prompt for your **Tenant ID**, **AI Foundry Endpoint**,
and **Agent ID** (or reads them from environment variables / parameters).

It creates a **new** Entra app registration with all the right
permissions and writes `.env.docker` automatically.

<details>
<summary>What the script does (click to expand)</summary>

1. Creates an app registration (`SharePoint-OpenWebUI`, single-tenant)
2. Adds redirect URIs for local Docker (`http://localhost:3000/oauth/microsoft/callback`)
3. Creates a client secret (1-year expiry)
4. Adds delegated permissions:
   - **Microsoft Graph**: `User.Read`, `Sites.Read.All`, `Files.Read.All`, `offline_access`, `openid`, `profile`, `email`
   - **Cognitive Services**: `user_impersonation`
   - **AI Foundry** (Azure Machine Learning): `user_impersonation`
5. Creates service principal & grants admin consent
6. Writes all values to `.env.docker`

</details>

> **If you prefer manual setup**, copy `.env.docker.example` → `.env.docker`
> and follow the [Manual Setup](#manual-setup-without-docker) section below.

### Step 1 — Start the stack

```powershell
cd openwebui
docker compose --env-file .env.docker up --build
```

This starts two containers:

| Container  | Port  | Role                                              |
|------------|-------|---------------------------------------------------|
| `openwebui`| 3000  | OpenWebUI with Entra OIDC login                   |
| `pipeline` | 9099  | Agent pipeline server (OpenAI-compatible API)      |

OpenWebUI is pre-configured to connect to the pipeline server —
**no manual connection setup needed**.

### Step 2 — Configure `system_oauth` auth type

After the stack is running, set the connection auth type so OpenWebUI
forwards the user's OAuth token to the pipeline:

```powershell
.\configure-openwebui.ps1
```

The script will guide you through extracting the admin JWT from your
browser and sets `auth_type: system_oauth` via the OpenWebUI Admin API.

> This only needs to be done **once** — the setting is persisted in the
> OpenWebUI database.

<details>
<summary>What does system_oauth do? (click to expand)</summary>

OpenWebUI v0.8.3 supports multiple `auth_type` settings for
OpenAI-compatible connections.  `system_oauth` retrieves the per-user
OAuth `access_token` from the database and sends it as
`Authorization: Bearer <token>` to the pipeline on every chat request.

This is **not exposed in the Admin UI** — it must be set via the API.

</details>

### Step 3 — Sign in and test

1. Open **http://localhost:3000**
2. Click **"Sign in with Microsoft"**
3. Authenticate with your Entra account
4. In the model picker, select **"SharePoint Agent"**
5. Ask: *"What is the AI policy?"*
6. The agent searches SharePoint **as your identity** and returns
   documents you have access to

### Step 4 — Test permission isolation

1. Sign out, then sign in as a **different user** (e.g. a Frontline Worker)
2. Ask the same question — they should only see documents they have
   access to in SharePoint
3. Ask about a document the second user doesn't have access to — the
   agent should say it couldn't find it

---

## Manual Setup (without Docker)

### Step 1 — Entra App Registration

Create a new app registration (or run `setup-entra-app.ps1`):

1. **Azure portal → Entra ID → App registrations → New registration**
   - Name: `SharePoint-OpenWebUI`
   - Supported accounts: Single tenant
   - Redirect URI: `http://localhost:3000/oauth/microsoft/callback`
2. **API permissions → Add a permission → Delegated**:
   - **Microsoft Graph**: `User.Read`, `Sites.Read.All`, `Files.Read.All`, `offline_access`
   - **Cognitive Services**: `user_impersonation`
   - **Azure Machine Learning** (AI Foundry): `user_impersonation`
3. **Grant admin consent** for all permissions
4. Note the **Client ID** and create a **Client Secret**

### Step 2 — OpenWebUI env vars

Configure your OpenWebUI instance with:

```env
OAUTH_PROVIDER_NAME=microsoft
OPENID_PROVIDER_URL=https://login.microsoftonline.com/<tenant-id>/v2.0/.well-known/openid-configuration
OAUTH_CLIENT_ID=<your-client-id>
OAUTH_CLIENT_SECRET=<your-client-secret>
OAUTH_SCOPES=openid email profile offline_access https://ai.azure.com/user_impersonation
ENABLE_OAUTH_SIGNUP=true
```

> **Critical**: `OAUTH_SCOPES` must include
> `https://ai.azure.com/user_impersonation` — this causes Azure AD to
> issue an `access_token` with `aud=ai.azure.com` that the pipeline
> passes through to AI Foundry.

### Step 3 — Install the pipeline server

```powershell
cd openwebui
python -m venv .venv
.\.venv\Scripts\Activate.ps1    # Windows
# source .venv/bin/activate     # Linux/macOS

pip install -e .

# Copy .env and fill in values
Copy-Item .env.example .env
# Edit .env — add your AGENT_ENDPOINT, AGENT_ID, etc.
```

### Step 4 — Run the pipeline server

```bash
sp-pipeline
```

### Step 5 — Connect OpenWebUI

1. Open **OpenWebUI Admin → Settings → Connections**
2. Add a new **OpenAI-compatible** connection:
   - **URL**: `http://localhost:9099/v1` (or your server's host/port)
   - **API Key**: your `PIPELINE_API_KEY` value
3. Save — **SharePoint Agent** should appear in the model list
4. Set `auth_type: system_oauth` via the Admin API (see Step 2 of Quick Start)

---

## Environment Variables

| Variable                  | Required | Default          | Description                              |
|---------------------------|:--------:|------------------|------------------------------------------|
| `AGENT_ENDPOINT`          | **Yes**  | —                | AI Foundry project endpoint              |
| `AGENT_ID`                | **Yes**  | —                | Agent ID (`asst_…`)                      |
| `MICROSOFT_APP_TENANT_ID` | **Yes**  | —                | Entra tenant ID                          |
| `OPENWEBUI_CLIENT_ID`     | **Yes**  | —                | Entra app reg client ID (shared w/ OWUI) |
| `OPENWEBUI_CLIENT_SECRET` | **Yes**  | —                | Entra app reg client secret              |
| `PIPELINE_PORT`           | No       | `9099`           | Server listen port                       |
| `PIPELINE_API_KEY`        | No       | —                | Bearer token guard (set to restrict access) |

---

## Project Structure

```
openwebui/
├── README.md                              # This file
├── docker-compose.yml                     # Full local stack (OpenWebUI + pipeline)
├── Dockerfile                             # Pipeline server container image
├── setup-entra-app.ps1                    # Automated Entra app creation
├── configure-openwebui.ps1                # Sets system_oauth via Admin API
├── pyproject.toml                         # Package (pip install -e .)
├── requirements.txt                       # Explicit deps
├── .env.example                           # Config template (native Python)
├── .env.docker.example                    # Config template (Docker stack)
│
└── src/
    └── sharepoint_openwebui/
        ├── __init__.py                    # Package
        ├── config.py                      # Env var loading
        ├── auth.py                        # PassthroughCredential (wraps user token)
        └── pipeline_server.py             # FastAPI server (OpenAI-compatible)
```

---

## Required RBAC Roles & Permissions

For the OpenWebUI + passthrough pipeline to work end-to-end, three
layers of access must be in place:

### 1. Azure RBAC (AI Foundry)

Every user who interacts with the agent needs the **Azure AI User** role.
The scope depends on how you deploy:

| Deployment Stage | Azure AI User Scope | Who |
|------------------|--------------------|---------|
| Dev / test (unpublished agent) | AI Foundry **project** | Devs, testers |
| Production (published Agent Application) | **Agent Application** resource | All end users (incl. FLWs) |

Additionally, the **project's managed identity** must have **Azure AI User**
on the Foundry resource itself:

> "Assign the Azure AI User role on your Foundry resource to your
> project's managed identity."
>
> — [Role-based access control for Microsoft Foundry — Getting started](https://learn.microsoft.com/azure/ai-foundry/concepts/rbac-foundry?view=foundry)

Without this, agent runs may fail with authorization errors even if the
end user's token is valid.

**Assign via CLI:**

```powershell
# End users (via security group)
az role assignment create `
  --assignee "<security-group-object-id>" `
  --role "Azure AI User" `
  --scope "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.CognitiveServices/accounts/<account>/projects/<project>"

# Project managed identity (on the Foundry resource)
az role assignment create `
  --assignee "<project-managed-identity-object-id>" `
  --role "Azure AI User" `
  --scope "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.CognitiveServices/accounts/<account>"
```

> See [v2/README.md — RBAC & User Role Management](../v2/README.md#rbac--user-role-management)
> for a full role matrix, bulk assignment via security groups, and CLI examples.

### 2. Entra App Delegated Permissions (OIDC)

The Entra app registration (created by `setup-entra-app.ps1`) needs
these **delegated** permissions — admin-consented:

| API | Permission | Purpose |
|-----|------------|---------|
| Microsoft Graph | `User.Read` | Basic profile |
| Microsoft Graph | `Sites.Read.All` | SharePoint site access |
| Microsoft Graph | `Files.Read.All` | SharePoint file access |
| Microsoft Graph | `offline_access` | Refresh tokens |
| Microsoft Graph | `openid`, `profile`, `email` | OIDC claims |
| Cognitive Services | `user_impersonation` | AI Foundry access |
| Azure Machine Learning (AI Foundry) | `user_impersonation` | AI Foundry agent access |

### 3. SharePoint Site Permissions

Each end user must have at least **Read** access to the SharePoint
site(s) configured in the agent's SharePoint Grounding tool. This is
standard SharePoint permission management — no special configuration
needed.

### 4. SharePoint Tool Prerequisite — Licensing

The SharePoint Grounding tool is powered by the
[Microsoft 365 Copilot Retrieval API](https://learn.microsoft.com/microsoft-365-copilot/extensibility/api-reference/retrieval-api-overview).
Per the official documentation:

> "Developers and end users have **Microsoft 365 Copilot license**, as
> required by Microsoft 365 Copilot API."
>
> — [Use the Microsoft SharePoint tool — Prerequisites](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/tools/sharepoint?view=foundry-classic#prerequisites)

**Important**: This may be satisfied by enabling **PAYG Copilot Chat**
(pay-as-you-go, ~$1/metered message) at the tenant level — which does
not require a $30/user/month per-seat Copilot licence. See
[v2/TUTORIAL.md Step 1](../v2/TUTORIAL.md#step-1--enable-pay-as-you-go-payg-for-copilot-chat)
for how to enable PAYG.

---

## How Per-User Permissions Work

```mermaid
flowchart LR
    subgraph "Azure AD Token"
        T["access_token<br/>aud=ai.azure.com<br/>oid=user's object ID"]
    end

    subgraph Pipeline
        PC["PassthroughCredential<br/>(wraps token as-is)"]
    end

    subgraph "AI Foundry"
        Agent["Agent + SharePoint Grounding"]
        OBO["SharePointOBO Connection<br/>(single-hop OBO → Graph)"]
    end

    subgraph "SharePoint"
        SP["Security-trimmed results<br/>(only user's documents)"]
    end

    T --> PC --> Agent --> OBO --> SP
```

The pipeline **never exchanges or modifies** the user's token.
AI Foundry's SharePointOBO connection performs the single OBO hop to
Graph, which enforces the user's SharePoint permissions.

**Example**: Admin sees both "AI Policy" and "MSMD White Paper".
A Frontline Worker who lacks access to MSMD sees only "AI Policy".

---

## Deployment Options

### Option A: Docker Compose (local / dev)

```powershell
.\setup-entra-app.ps1                              # one-time
docker compose --env-file .env.docker up --build    # start stack
.\configure-openwebui.ps1                           # one-time: set system_oauth
```

OpenWebUI at `http://localhost:3000`, pipeline at `http://localhost:9099`.

### Option B: Same host as existing OpenWebUI

Run `sp-pipeline` as a systemd service or background process.
Add it as an OpenAI-compatible connection in OpenWebUI admin:
`http://localhost:9099/v1`.

### Option C: Azure Container Apps / App Service

Deploy the pipeline container to Azure.  Point your production OpenWebUI
at the Azure endpoint.  All env vars via App Settings.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| "I couldn't authenticate on your behalf" | Token not reaching AI Foundry | Check `AGENT_ENDPOINT` and `AGENT_ID`, ensure `system_oauth` is configured |
| `user=anonymous, has_token=False` in pipeline logs | `auth_type` not set to `system_oauth` | Run `.\configure-openwebui.ps1` to set it |
| "Falling back to DefaultAzureCredential" | No `access_token` in request | Ensure `auth_type` is `system_oauth` AND user logged in via Entra (not local account) |
| "The agent could not complete your request" | AI Foundry run failed | Check `AGENT_ENDPOINT` and `AGENT_ID` |
| Model not appearing in OpenWebUI | Connection not configured | Docker: check `docker compose logs openwebui` for connection errors. Manual: check Admin → Connections |
| "Sign in with Microsoft" not shown | OIDC not configured | Verify `OAUTH_CLIENT_ID` is set and redirect URI matches |
| OIDC redirect error (AADSTS50011) | Redirect URI mismatch | Add `http://localhost:3000/oauth/microsoft/callback` to app registration → Authentication → Redirect URIs |
| `docker compose up` fails on pipeline | Missing `.env.docker` | Run `setup-entra-app.ps1` or copy `.env.docker.example` → `.env.docker` |
| Token refresh fails after 1 hour | Missing `offline_access` scope | Ensure `OAUTH_SCOPES` includes `offline_access` |
| `AGENT_ENDPOINT and AGENT_ID must be set` | Missing env vars | Set both in `.env` or `.env.docker` — they have no defaults |

---

## Architecture Deep Dive

> Reference notes for developers extending or troubleshooting this
> integration.

### Token Flow (passthrough — no OBO in pipeline)

```mermaid
flowchart TD
    A["User signs in (OIDC)"] -->|"scope: openid email profile<br/>offline_access<br/>https://ai.azure.com/user_impersonation"| B["Azure AD"]
    B -->|"access_token<br/>aud=ai.azure.com"| C["OpenWebUI"]
    C -->|"Encrypted in DB<br/>(oauth_session table)"| D["Token Store"]
    C -->|"system_oauth:<br/>Authorization: Bearer token"| E["Pipeline Server"]
    E -->|"PassthroughCredential<br/>(no exchange)"| F["AI Foundry SDK"]
    F -->|"SharePointOBO<br/>(single-hop OBO)"| G["Microsoft Graph"]
    G -->|"Security-trimmed<br/>search results"| F
```

The key insight: `https://ai.azure.com/user_impersonation` in the OIDC
scope causes Azure AD to issue the `access_token` with
`aud=https://ai.azure.com` **at login time**.  The pipeline just wraps
this token in a `PassthroughCredential` and hands it to the AI Foundry
SDK.  No MSAL, no client secret, no OBO in the pipeline.

### OpenWebUI `system_oauth` Internals

OpenWebUI v0.8.3 supports multiple `auth_type` values for connections:

| Value                  | What it sends as `Authorization: Bearer <…>` |
|------------------------|----------------------------------------------|
| `bearer` (default)     | The static API key configured for the connection |
| `none`                | No Authorization header                      |
| `session`             | The user's OpenWebUI session JWT              |
| `system_oauth`        | **The user's Entra OAuth access_token** from the `oauth_session` table |
| `azure_ad` / `microsoft_entra_id` | App-level Entra token (client credentials) |

`system_oauth` is the only option that preserves per-user identity.
As of v0.8.3, it is **not exposed in the Admin UI** — set it via API
using `configure-openwebui.ps1`.

### Docker Compose Architecture

```mermaid
flowchart LR
    subgraph Docker["Docker Compose Stack"]
        OW["openwebui<br/>:3000 → :8080<br/>(ghcr.io/open-webui)"]
        PL["pipeline<br/>:9099<br/>(Agent Dockerfile)"]
        DB[("openwebui-data<br/>volume")]
    end

    Browser["Browser"] -->|":3000"| OW
    OW -->|"http://pipeline:9099/v1"| PL
    OW --- DB
    PL -->|"ai.azure.com"| AF["AI Foundry"]
```

### Why Not OBO in the Pipeline?

Earlier versions used MSAL OBO in the pipeline to exchange the user's
token for an AI Foundry token.  This was replaced with direct
pass-through because:

1. **Simpler** — no MSAL dependency, no client secret in pipeline config
2. **Fewer hops** — Azure AD issues the right token at login
3. **Same security** — AI Foundry's SharePointOBO connection still does
   per-user OBO to Graph, preserving SharePoint permissions
4. **Fewer failure modes** — OBO consent issues (`AADSTS65001`) eliminated

### Key Source Files in OpenWebUI v0.8.3

| File | What it does |
|------|-------------|
| `models/oauth_sessions.py` | OAuthSession DB model, Fernet encrypt/decrypt, CRUD |
| `utils/oauth.py` | OAuth callback, `get_oauth_token`, token refresh |
| `routers/openai.py` | `get_headers_and_cookies()` — auth_type switch, pipeline user injection |
| `config.py` | `OPENAI_API_CONFIGS` PersistentConfig (DB-stored, API-settable) |

---

## Licence

MIT
