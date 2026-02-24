# App Service Deployment — SharePoint Agent Teams Bot

> Deploys the SharePoint Agent as an **Azure App Service** web app
> that bridges **Microsoft Teams** → **Azure Bot Service** →
> **AI Foundry Agent** (with SharePoint Grounding).

```mermaid
flowchart LR
    Teams["Teams User"] --> Bot["Azure Bot Service"]
    Bot --> App["App Service<br/>(bot.py + app.py)"]
    App --> Agent["AI Foundry Agent<br/>(gpt-4.1)"]
    Agent --> SP["SharePoint<br/>(Grounding Tool)"]
```

---

## What This Deploys

| Component | Details |
|-----------|---------|
| **App Service Plan** | Linux, F1 Free tier |
| **Web App** | Python 3.12, `python -m sharepoint_agent.app` |
| **Managed Identity** | System-assigned, granted `Cognitive Services User` |
| **HTTPS** | Enforced (`--https-only true`) |
| **Bot Endpoint** | `https://<app-name>.azurewebsites.net/api/messages` |

The deploy script (`scripts/deploy-appservice.ps1`) handles **all 9 steps**
in a single command — no manual Azure Portal clicks needed.

---

## Prerequisites

Before running the deploy script, make sure you have:

- [ ] **Azure CLI** installed and logged in (`az login`)
- [ ] **An Entra ID App Registration** with a client secret
      (see [TUTORIAL.md](TUTORIAL.md) Steps 1–2)
- [ ] **An AI Foundry agent** already created (you need the endpoint +
      agent ID — see [TUTORIAL.md](TUTORIAL.md) Steps 8–11)
- [ ] **An Azure Bot** resource created in your resource group
      (see [TUTORIAL.md](TUTORIAL.md) Step 5)
- [ ] **A `.env` file** at the repo root with all values filled in

---

## Step 1 — Fill in `.env`

```powershell
Copy-Item .env.example .env
notepad .env                    # or: code .env
```

Fill in **every** placeholder. The deploy script reads these values
and pushes them as App Service configuration settings:

| Variable | Where to Find It |
|----------|-----------------|
| `AGENT_ENDPOINT` | AI Foundry portal → Project → Overview → Endpoint |
| `AGENT_ID` | AI Foundry → Agents → your agent → ID (starts with `asst_`) |
| `AZURE_SUBSCRIPTION_ID` | `az account show --query id -o tsv` |
| `AZURE_RESOURCE_GROUP` | Your resource group name (e.g. `<your-resource-group>`) |
| `AI_SERVICES_ACCOUNT` | The Cognitive Services account name hosting your project |
| `AI_FOUNDRY_PROJECT` | Usually `proj-default` |
| `SHAREPOINT_CONNECTION_NAME` | The SharePoint OBO connection name (default: `SharePointOBO`) |
| `MICROSOFT_APP_ID` | Entra ID → App Registrations → your app → Application (client) ID |
| `MICROSOFT_APP_PASSWORD` | The client secret value (from Step 2 of the tutorial) |
| `MICROSOFT_APP_TENANT_ID` | Entra ID → Overview → Tenant ID |

---

## Step 2 — Run the Deploy Script

```powershell
.\scripts\deploy-appservice.ps1
```

That's it. The script runs 9 steps automatically:

```
[1/9] Creating App Service Plan (F1 Free, Linux)
[2/9] Creating Web App (Python 3.12)
[3/9] Enforcing HTTPS-only & enabling Oryx remote-build
[4/9] Setting app configuration (from .env)
[5/9] Building flat deployment zip
[6/9] Deploying via Kudu zipdeploy (triggers pip install)
[7/9] Enabling system-assigned Managed Identity + RBAC
[8/9] Waiting for app to start (Oryx build: ~2-4 min on F1)
[9/9] Updating Bot messaging endpoint
```

### Optional Parameters

```powershell
.\scripts\deploy-appservice.ps1 `
    -AppName "my-sharepoint-bot" `            # Must be globally unique
    -ResourceGroup "<your-resource-group>" `  # Defaults to .env value
    -Location "swedencentral" `               # Must match AI Foundry region
    -BotName "sharepoint-copilot-bot"         # Your Azure Bot resource name
```

---

## Step 3 — Verify

```powershell
# Health check (should return 200)
Invoke-WebRequest https://<app-name>.azurewebsites.net

# Stream live logs
az webapp log tail -n <app-name> -g <resource-group>
```

---

## Step 4 — Package & Deploy to Teams

```powershell
# Build the Teams app zip
.\scripts\package-teams.ps1

# Output: teams/SharePointAgent.zip
```

Then choose one:

| Method | How |
|--------|------|
| **Sideload (dev testing)** | Teams → Apps → Manage your apps → Upload a custom app → select `teams/SharePointAgent.zip` |
| **Org-wide (production)** | Teams Admin Center → Teams apps → Manage apps → Upload new app → assign via Setup Policy |

---

## How It Works

```mermaid
sequenceDiagram
    participant User as Teams User
    participant Bot as Azure Bot Service
    participant App as App Service (bot.py)
    participant Agent as AI Foundry Agent
    participant SP as SharePoint

    User->>Bot: "What does the AI policy say?"
    Bot->>App: POST /api/messages (JWT-authenticated)
    App->>App: BotFrameworkAdapter validates JWT
    App->>Agent: DefaultAzureCredential (Managed Identity)<br/>Create thread → send message → run agent
    Agent->>SP: SharePoint Grounding tool (SharePointOBO)
    SP-->>Agent: Security-trimmed search results
    Agent-->>App: Assistant response with citations
    App-->>Bot: Reply activity
    Bot-->>User: Answer displayed in Teams
```

### Key Code Files

| File | Purpose |
|------|---------|
| `src/sharepoint_agent/app.py` | aiohttp web server — handles `POST /api/messages` and `GET /` |
| `src/sharepoint_agent/bot.py` | `SharePointBot` — receives Teams messages, calls AI Foundry agent, returns answer |
| `src/sharepoint_agent/config.py` | Loads `.env`, exposes all Azure resource IDs as constants |
| `requirements.txt` | Explicit pip dependencies (read by Oryx during deploy) |
| `startup.sh` | App Service startup script (installs package, starts server) |
| `scripts/deploy-appservice.ps1` | 9-step automated deployment script |
| `scripts/package-teams.ps1` | Stamps manifest + builds Teams app zip |

### Security Model

| Layer | Protection |
|-------|-----------|
| `POST /api/messages` | **JWT validation** by `BotFrameworkAdapter` — only Azure Bot Service with the matching App ID, password, and tenant can call it |
| SingleTenant lock | `channel_auth_tenant` rejects tokens from other tenants |
| HTTPS | Enforced at App Service level (`--https-only true`) |
| AI Foundry auth | `DefaultAzureCredential` → system-assigned Managed Identity (no API keys in code) |
| SharePoint security trimming | **SharePointOBO** connection performs per-user security trimming — verified by `test_permissions.py` |
| Secrets | Stored as App Service app settings, never in source |
| Health endpoint | Returns `"OK"` only — no service name or version disclosed |

> ### SharePoint Security Trimming
>
> The v1 bot authenticates to AI Foundry using the App Service's
> system-assigned managed identity (`DefaultAzureCredential`). This
> means the SharePointOBO connection receives a **service identity**,
> not a specific user's identity.
>
> **Limitation**: Per-user security trimming of SharePoint results
> may not work with v1 — all users may see the same results.
> For per-user permission enforcement, use the
> [OpenWebUI + pipeline path](openwebui/README.md), which passes the
> user's actual `access_token` through to AI Foundry.

---

## Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ModuleNotFoundError: No module named 'sharepoint_agent'` | Zip has `src/sharepoint_agent/` instead of `sharepoint_agent/` at root | The script handles this — if deploying manually, ensure flat layout |
| `ModuleNotFoundError: No module named 'azure'` | Oryx build didn't run | Ensure `SCM_DO_BUILD_DURING_DEPLOYMENT=true` (Step 3 of the script) |
| **503** after deploy | Oryx build still running | Wait 2–4 min on F1 free tier, then retry |
| Kudu returns **401** | Basic auth disabled on tenant | The script uses bearer token auth (not basic auth) |
| Bot receives messages but **never replies** | `MICROSOFT_APP_TENANT_ID` not set — adapter silently rejects all tokens | Set it in `.env` before deploying |
| `DefaultAzureCredential` fails | Missing managed identity or role | Script Step 7 handles this — verify with `az webapp identity show` |
| Bot replies but **no SharePoint results** | Agent not configured with SharePoint Grounding tool | Run `.\scripts\configure.ps1` first |

### Viewing Logs

```powershell
# Stream live logs from the running app
az webapp log tail -n <app-name> -g <resource-group>

# View Oryx build logs (useful if deploy seems stuck)
# Go to: https://<app-name>.scm.azurewebsites.net → Debug console → Bash
```

---

## Known Limitation — Per-User Identity

The v1 bot authenticates to AI Foundry using the **App Service's
managed identity** (`DefaultAzureCredential`), not the Teams user's
token. This means the SharePoint Grounding tool's OBO connection
receives a service identity rather than a user identity.

**Impact**: SharePoint results may not be security-trimmed per user.
All users may see the same search results regardless of their individual
SharePoint permissions.

For **per-user permission enforcement**, use the
[OpenWebUI + pipeline path](openwebui/README.md), which passes the
user's actual `access_token` (with `aud=ai.azure.com`) through to
AI Foundry so the OBO exchange runs as *that user*.

---

## Quick Reference

```powershell
# Full deploy (one command)
.\scripts\deploy-appservice.ps1

# Redeploy after code changes (just re-run the same script)
.\scripts\deploy-appservice.ps1

# Local dev (no Azure needed — uses Bot Framework Emulator)
sp-serve

# Health check
Invoke-WebRequest https://<app-name>.azurewebsites.net

# Logs
az webapp log tail -n <app-name> -g <resource-group>

# Teams package
.\scripts\package-teams.ps1
```
