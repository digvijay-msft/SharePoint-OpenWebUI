# SharePoint Agent v2 — OpenWebUI + OBO

> "Chat with your SharePoint data" for Frontline Workers
> — **without** a $30/user/month Microsoft 365 Copilot licence.
>
> Uses your existing **OpenWebUI** deployment with **Entra ID OIDC**
> authentication, so onboarded users can start using the agent
> immediately — and every query respects the user's own SharePoint
> permissions via the **On-Behalf-Of (OBO)** flow.

---

## Architecture

```
User ──OIDC──▶ OpenWebUI (Entra ID login)
                    │
                    │  user context + access_token
                    ▼
          Agent Pipeline Server (FastAPI)
                    │
                    │  OBO token exchange (MSAL)
                    ▼
          Azure AI Foundry Agent (gpt-4.1)
            + SharePoint Grounding tool
                    │
                    │  searches as the user
                    ▼
            SharePoint Online
          (only user's documents)
```

### How OBO Works

1. User logs into OpenWebUI via **Entra ID OIDC**.
2. OpenWebUI forwards the user's `access_token` to the pipeline.
3. The pipeline performs an **OBO exchange** (via MSAL) — trading
   the user's token for one scoped to Azure Cognitive Services.
4. AI Foundry runs the agent **as that user** — SharePoint Grounding
   only returns documents the user has access to.
5. If User A cannot access a confidential doc, they won't see it.
   User B (who has access) will.

### Why Not Publish to Teams?

The original v2 plan was to use AI Foundry's one-click **Publish to
Teams**, but the published agent has documented platform limitations:

> | Limitation | Description |
> |---|---|
> | **SharePoint and Microsoft Fabric tools** | Published agents don't support the SharePoint tool or the Microsoft Fabric tool. |
> | **OAuth authentication for tools** | Published agents don't support OAuth authentication for tools. |
>
> — [Publish agents to M365 Copilot and Teams — Limitations](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-copilot?view=foundry#limitations)
> *(noted as "temporary with fixes in progress")*

In short: published agents cannot use SharePoint Grounding at all, and
even if they could, per-user OBO for tools is not supported. The agent
works fine via the **SDK** (playground, CLI tests), but the Published
Teams wrapper strips those capabilities.

Since the organisation already has **users on OpenWebUI with Entra
auth**, integrating via OpenWebUI preserves per-user permissions *and*
reuses the existing deployment — while talking to the agent via the SDK
where SharePoint Grounding **does** work.

---

## Cost

| Component                  | Cost                              |
|----------------------------|-----------------------------------|
| M365 Copilot licence       | **$0** (not required)             |
| User licence (F1/F3/E3)    | Existing                          |
| LLM inference (gpt-4.1)    | Azure OpenAI PAYG (~$0.01/query)  |
| OpenWebUI hosting           | Existing (already running)        |
| Pipeline server             | Runs alongside OpenWebUI (free)   |
| SharePoint Grounding        | Free (Graph API / OBO)            |

---

## Prerequisites

| Requirement                | Details                                                     |
|----------------------------|-------------------------------------------------------------|
| Azure subscription         | With Azure AI Foundry resource                              |
| M365 tenant                | With SharePoint Online                                      |
| OpenWebUI                  | Deployed, with Entra ID OIDC (`OAUTH_PROVIDER_NAME=microsoft`) |
| Entra App Registration     | Shared between OpenWebUI and this pipeline (see below)      |
| Python                     | >= 3.11                                                     |
| Azure CLI                  | Logged in (`az login`) — for initial testing                |

---

## Quick Start

### 1. Entra App Registration

You need **one** Entra app registration shared between OpenWebUI
(for OIDC login) and the pipeline server (for OBO exchange).

If OpenWebUI already has an Entra OIDC app registration:

1. Open the app in **Entra ID → App registrations**
2. **API permissions** → add **Delegated**:
   - `Microsoft Graph`: `User.Read`, `Sites.Read.All`, `Files.Read.All`, `offline_access`
   - `Azure AI Services (Cognitive Services)`: `user_impersonation`
   - Grant admin consent
3. **Expose an API** → Add a scope:
   - Application ID URI: `api://<client-id>`
   - Scope name: `access_as_user`
   - Who can consent: Admins and users
4. **Certificates & secrets** → note the client secret (or create one)

### 2. Configure OpenWebUI

Add/update these environment variables in your OpenWebUI deployment:

```env
# Entra ID OIDC (you may already have these)
OAUTH_PROVIDER_NAME=microsoft
OPENID_PROVIDER_URL=https://login.microsoftonline.com/<tenant-id>/v2.0/.well-known/openid-configuration
OAUTH_CLIENT_ID=<your-shared-client-id>
OAUTH_CLIENT_SECRET=<your-client-secret>

# Request the custom scope + offline_access so the pipeline can do OBO
OAUTH_SCOPES=openid email profile offline_access api://<your-client-id>/access_as_user

# Forward the user's OAuth token to pipelines (CRITICAL for OBO)
ENABLE_OAUTH_SIGNUP=true
```

### 3. Install & Configure the Pipeline

```bash
cd v2
python -m venv .venv
.\.venv\Scripts\Activate.ps1    # Windows
# source .venv/bin/activate     # Linux/macOS
pip install -e .

# Copy and fill in env vars
Copy-Item .env.example .env
# Edit .env with your values
```

### 4. Run the Pipeline Server

```bash
# Start the pipeline server (default port 9099)
python -m sharepoint_agent.pipeline_server

# Or via CLI entry-point:
sp-pipeline
```

### 5. Connect OpenWebUI to the Pipeline

In OpenWebUI **Admin → Settings → Connections**:

1. Click **Add Connection** (OpenAI-compatible)
2. **URL**: `http://localhost:9099/v1` (or your server's address)
3. **API Key**: your `PIPELINE_API_KEY` value
4. Save — you should see **"SharePoint Agent"** appear as a model

Users can now select **SharePoint Agent** in the model picker and ask
questions about their SharePoint documents.

---

## Environment Variables

| Variable                      | Required | Description                                          |
|-------------------------------|:--------:|------------------------------------------------------|
| `AGENT_ENDPOINT`              | Yes      | AI Foundry project endpoint URL                      |
| `AGENT_ID`                    | Yes      | Agent assistant ID (`asst_...`)                      |
| `MICROSOFT_APP_TENANT_ID`     | Yes      | Entra ID tenant ID                                   |
| `OPENWEBUI_CLIENT_ID`         | Yes      | Entra app registration client ID (shared with OWUI)  |
| `OPENWEBUI_CLIENT_SECRET`     | Yes      | Entra app registration client secret                 |
| `SHAREPOINT_CONNECTION_NAME`  | No       | Name of SharePoint OBO connection (default: `SharePointOBO`) |
| `PIPELINE_PORT`               | No       | Pipeline server port (default: `9099`)               |
| `PIPELINE_API_KEY`            | No       | Bearer token guard (set to restrict access)          |

---

## SDK Testing

Test the agent directly (without OpenWebUI) to verify the OBO flow:

```bash
# Single query (uses DefaultAzureCredential — your admin identity)
python -m sharepoint_agent.test_agent

# Multi-query smoke test
python -m sharepoint_agent.test_agent_multi

# Permission-isolation test (prove OBO works per-user)
python -m sharepoint_agent.test_permissions
python -m sharepoint_agent.test_permissions --user user@yourtenant.onmicrosoft.com
```

---

## Project Structure

```
v2/
├── README.md                          # This file
├── TUTORIAL.md                        # Step-by-step setup guide
├── pyproject.toml                     # Package metadata
├── requirements.txt                   # Explicit deps
├── .env.example                       # Template
│
└── src/
    └── sharepoint_agent/
        ├── __init__.py                # Package version
        ├── config.py                  # Environment config
        ├── auth.py                    # OBO token exchange + user credential store
        ├── agent.py                   # Agent factory (create / get)
        ├── openwebui_pipeline.py      # OpenWebUI Pipeline class
        ├── pipeline_server.py         # Standalone FastAPI server (OpenAI-compatible)
        ├── test_agent.py              # Single-query trace test
        ├── test_agent_multi.py        # Multi-query smoke test
        └── test_permissions.py        # Permission-isolation verification
```

---

## RBAC & User Role Management

Per [Microsoft Learn — RBAC for Microsoft Foundry](https://learn.microsoft.com/azure/ai-foundry/concepts/rbac-foundry?view=foundry),
**every identity that interacts with a Foundry agent must hold the
Azure AI User role** — regardless of whether they use the SDK, Teams, or
Copilot Chat. The scope of that role depends on how the agent is
deployed.

### Deployment Models & Role Scope

| Deployment Model                                   | Azure AI User Scope                | Notes |
|----------------------------------------------------|------------------------------------|--------------------------------------------------------------------|
| **Unpublished** (project-level, dev/test)          | AI Foundry **project**             | All project agents share state; suitable for dev only              |
| **Published Agent Application** (production)       | **Agent Application** resource     | User data isolation, stable endpoint, audit trail                  |
| **Published → shared via Foundry portal**          | Auto-granted on share              | Sharing the app auto-assigns Azure AI User on the Agent App        |

> **Reference** — [Publish and share agents](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-agent?view=foundry):
> *"End users calling the agent must have Azure RBAC permissions on the
> application resource."* and *"sharing the application automatically
> grants them the Azure AI User role on the Agent Application resource."*

### Required Roles at a Glance

| Role                                | Scope                       | Who Needs It                              |
|-------------------------------------|-----------------------------|-------------------------------------------|
| **Azure AI User**                   | Agent Application (prod)    | **All end users** — including FLWs        |
| **Azure AI User**                   | AI Foundry project (dev)    | Devs / testers using SDK or Foundry UI    |
| **Azure AI Developer**              | AI Foundry project          | Admins / devs who create & edit agents    |
| **Azure AI Project Manager**        | AI Foundry project          | Lead devs who create projects & assign AI User |
| **Cognitive Services OpenAI User**  | AI Services account         | Admins / devs (model inference)           |

### Assigning Roles via CLI

```powershell
# ── Variables (fill in once) ──────────────────────────────────────
$SUB      = "<subscription-id>"
$RG       = "<resource-group>"
$ACCOUNT  = "<ai-foundry-account>"
$PROJECT  = "<project-name>"
$APP      = "<agent-app-name>"           # after publishing

# Scope for development (project-level)
$PROJECT_SCOPE = "/subscriptions/$SUB/resourceGroups/$RG/providers/" +
    "Microsoft.CognitiveServices/accounts/$ACCOUNT/projects/$PROJECT"

# Scope for production (Agent Application)
$APP_SCOPE = "/subscriptions/$SUB/resourceGroups/$RG/providers/" +
    "Microsoft.CognitiveServices/accounts/$ACCOUNT/projects/$PROJECT/" +
    "applications/$APP"

# ── Grant Azure AI User to a single end user ─────────────────────
az role assignment create `
  --assignee "user@yourtenant.onmicrosoft.com" `
  --role "Azure AI User" `
  --scope $APP_SCOPE

# ── Grant Azure AI User to a security group (bulk FLWs) ──────────
az role assignment create `
  --assignee "<security-group-object-id>" `
  --role "Azure AI User" `
  --scope $APP_SCOPE

# ── Grant Azure AI Developer to an admin / dev ───────────────────
az role assignment create `
  --assignee "admin@yourtenant.onmicrosoft.com" `
  --role "Azure AI Developer" `
  --scope $PROJECT_SCOPE

# ── Verify current assignments ────────────────────────────────────
az role assignment list --scope $APP_SCOPE `
  --query "[].{principal:principalName, role:roleDefinitionName}" `
  -o table
```

### Recommended: Entra Security Group for Bulk Assignment

For hundreds or thousands of Frontline Workers, create an **Entra
security group** and assign the role once to the group:

1. **Create group** — `az ad group create --display-name "SharePoint Agent Users" --mail-nickname "sharepoint-agent-users"`
2. **Add members** — `az ad group member add --group "SharePoint Agent Users" --member-id <user-object-id>`
   (or sync from HR / Azure AD dynamic membership rules)
3. **Assign role** — `az role assignment create --assignee "<group-object-id>" --role "Azure AI User" --scope $APP_SCOPE`

This single group assignment automatically covers every current and
future group member.

### Managing Frontline (F1/F3) vs E3/E5 Users

F1 and F3 users are the primary audience for this agent. Here is what
they need — and what they do **not** need:

| Requirement                                 | F1/F3 User | E3/E5 User | Admin / Dev |
|---------------------------------------------|:----------:|:----------:|:-----------:|
| **M365 Copilot licence ($30/mo per-seat)**  |     ✗      |     ✗      |      ✗      |
| **PAYG Copilot Chat (tenant-level)**        |     ✓      |     ✓      |      ✓      |
| **SharePoint read access**                  |     ✓      |     ✓      |      ✓      |
| **Azure AI User (on Agent Application)**    |     ✓      |     ✓      |      ✓      |
| **Azure AI Developer (on project)**         |     ✗      |     ✗      |      ✓      |

> **Key point**: No user needs a $30/month per-seat M365 Copilot licence.
> However, **PAYG Copilot Chat must be enabled at the tenant level**
> because the SharePoint Grounding tool is powered by the
> [Microsoft 365 Copilot Retrieval API](https://learn.microsoft.com/microsoft-365-copilot/extensibility/api-reference/retrieval-api-overview),
> which requires a Copilot licence ([source](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/tools/sharepoint?view=foundry-classic#prerequisites)).
> PAYG satisfies this at ~$1/metered message without per-seat cost.
> See [v2/TUTORIAL.md Step 1](TUTORIAL.md#step-1--enable-pay-as-you-go-payg-for-copilot-chat)
> for enablement instructions.

### Project Managed Identity — Self-Role

Per [MS Learn — RBAC for Microsoft Foundry](https://learn.microsoft.com/azure/ai-foundry/concepts/rbac-foundry?view=foundry):

> "Assign the **Azure AI User** role on your Foundry resource to your
> **project's managed identity**."

Without this, agent runs may fail with authorization errors — even if
the end user's own token is valid. Assign it once:

```powershell
az role assignment create `
  --assignee "<project-managed-identity-object-id>" `
  --role "Azure AI User" `
  --scope "/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.CognitiveServices/accounts/$ACCOUNT"
```

### Deploying to Frontline Workers

1. **Enable PAYG Copilot Chat** at the tenant level (required by
   SharePoint Grounding's Copilot Retrieval API dependency).
2. **Publish** the agent as an Agent Application in Foundry.
3. **Assign Azure AI User** on the Agent Application to an Entra
   security group containing all FLWs.
4. **Assign Azure AI User** on the Foundry resource to the
   **project's managed identity** (see above).
5. **Ensure** users are onboarded to OpenWebUI with Entra OIDC.
6. **Add** the pipeline server as an OpenAI-compatible connection
   in OpenWebUI admin.
7. Users select **SharePoint Agent** as their model in OpenWebUI
   and start asking questions.

### SharePoint Permissions (OBO)

The agent uses an **On-Behalf-Of** SharePoint connection. This means:

- The agent searches SharePoint **as the signed-in user**.
- Each user sees **only** the documents they have access to.
- No admin SharePoint permission is needed for end users —
  their existing site/library memberships apply.
- To restrict a document, remove the user from the SharePoint site
  or library — the agent will stop returning that content automatically.

---

## Licence

MIT
