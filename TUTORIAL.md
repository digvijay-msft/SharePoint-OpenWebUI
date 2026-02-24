# Tutorial — Reproducing the SharePoint Agent from Scratch

> **Goal**: Build a custom AI agent that answers Frontline Worker questions
> from SharePoint documents, without requiring the $30/user/month Microsoft
> 365 Copilot licence.
>
> **Time**: ~60–90 minutes (mostly portal clicks).
>
> **Prerequisites**: Azure subscription, M365 tenant with SharePoint,
> Python ≥ 3.11, Azure CLI installed and logged in.

> ## ⚡ Want the faster approach?
>
> This is the **v1 tutorial** — it walks through every manual step
> (App Registration, Bot Service, App Service deployment, Teams manifest).
>
> **[v2 Tutorial](v2/TUTORIAL.md)** achieves the same result in ~15 minutes
> using Foundry's built-in one-click publish — no custom infrastructure needed.
>
> **[→ Go to v2 Tutorial](v2/TUTORIAL.md)**

---

## Table of Contents

1. [Create the Entra ID App Registration](#step-1-create-the-entra-id-app-registration)
2. [Generate a Client Secret](#step-2-generate-a-client-secret)
3. [Configure API Permissions (Delegated)](#step-3-configure-api-permissions-delegated)
4. [Expose an API for Teams SSO](#step-4-expose-an-api-for-teams-sso)
5. [Create the Azure Bot Service](#step-5-create-the-azure-bot-service)
6. [Add an OAuth Connection to the Bot](#step-6-add-an-oauth-connection-to-the-bot)
7. [Enable the Teams Channel on the Bot](#step-7-enable-the-teams-channel-on-the-bot)
8. [Create the AI Foundry Agent](#step-8-create-the-ai-foundry-agent)
9. [Create the SharePoint Connection in AI Foundry](#step-9-create-the-sharepoint-connection-in-ai-foundry)
10. [Attach the SharePoint Grounding Tool (SDK)](#step-10-attach-the-sharepoint-grounding-tool-sdk)
11. [Update Agent Instructions & Test](#step-11-update-agent-instructions--test)
12. [Deploy to Microsoft Teams](#step-12-deploy-to-microsoft-teams)
    - [12a. Bot Credentials](#12a-add-bot-credentials-to-env)
    - [12b. Test Locally](#12b-test-the-bridge-locally)
    - [12c. Deploy to App Service](#12c-deploy-to-azure-app-service)
    - [12d. Build Teams Package](#12d-build-the-teams-app-package)
    - [12e. Sideload (Dev Testing)](#12e-sideload-the-app-developer--testing)
    - [12f. Copilot Chat Agent](#12f-use-as-a-declarative-agent-in-microsoft-365-copilot-chat)
    - [12g. Org-Wide Deployment](#12g-org-wide-deployment-admin)

---

## Step 1 — Create the Entra ID App Registration

The App Registration gives the bot an identity that Azure AD (Entra ID)
recognises.  Without it, the bot cannot request tokens or call the
Microsoft Graph on behalf of a user.

> **Before you start**: Confirm that no app registration already exists for
> your bot. The screenshot below shows the Enterprise Applications blade
> with NO bot identity present — this is the problem we are fixing.
>
> ![Enterprise applications before — no bot app registration](assets/00-enterprise-apps-no-bot-identity.svg)
> *Entra ID → Enterprise applications: the bot's App ID is nowhere to be found.*

### Portal Steps

1. Open **[Entra ID → App registrations](https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade)**
2. Click **+ New registration**
3. Fill in:

   | Field | Value |
   |---|---|
   | **Name** | `SharePoint-Copilot-Agent` |
   | **Supported account types** | *Accounts in this organizational directory only (Single tenant)* |
   | **Redirect URI — Platform** | *Web* |
   | **Redirect URI — URL** | `https://token.botframework.com/.auth/web/redirect` |

4. Click **Register**.

![Entra ID - New App Registration form](assets/01-app-registration-form.svg)

![App Registration - Overview blade](assets/01b-app-registration-overview.svg)

> **Save these values** — you'll need them later:
>
> | Value | Where to find it |
> |---|---|
> | **Application (client) ID** | Overview blade |
> | **Directory (tenant) ID** | Overview blade |

---

## Step 2 — Generate a Client Secret

1. In the App Registration blade, go to **Certificates & secrets** → **Client secrets**.
2. Click **+ New client secret**.
3. Description: `bot-secret`, Expiry: choose your policy (e.g. 12 months).
4. Click **Add**.
5. **Copy the Value immediately** — it will be hidden after you leave the page.

![Certificates & secrets - New client secret](assets/02-client-secret-created.svg)

> Store the secret securely (Key Vault, password manager, etc.).
> The project `.gitignore` already excludes `credentials.txt` if you keep
> credentials locally for development.

---

## Step 3 — Configure API Permissions (Delegated)

These permissions let the bot call Microsoft Graph *on behalf of the
signed-in user* (delegated / OBO flow).

1. Go to **API permissions** → **+ Add a permission**.
2. Choose **Microsoft Graph** → **Delegated permissions**.
3. Add the following scopes:

   | Permission | Why |
   |---|---|
   | `User.Read` | Read the signed-in user's profile |
   | `Sites.Read.All` | Read SharePoint sites the user can access |
   | `Files.Read.All` | Read files the user can access |
   | `offline_access` | Refresh tokens (long-lived sessions) |
   | `openid` | OpenID Connect sign-in |
   | `profile` | User profile claims in the token |

4. Click **Add permissions**.
5. Click **Grant admin consent for \<tenant\>** (requires Global Admin / Privileged Role Admin).

![API permissions - Delegated permissions granted](assets/03-api-permissions-granted.svg)

> **Why delegated, not application?** Application permissions bypass the
> user and access ALL sites.  Delegated permissions respect the individual
> user's SharePoint access — exactly what the OBO pattern requires.

---

## Step 4 — Expose an API for Teams SSO

This step lets Microsoft Teams silently exchange its own token for one
that your bot can use (SSO with no login prompt).

### 4a. Set the Application ID URI

1. Go to **Expose an API** → click **Set** next to *Application ID URI*.
2. Accept the default (`api://<client-id>`) or set a custom one.
3. Click **Save**.

### 4b. Add the `access_as_user` Scope

1. Click **+ Add a scope**.
2. Fill in:

   | Field | Value |
   |---|---|
   | Scope name | `access_as_user` |
   | Who can consent? | *Admins and users* |
   | Admin consent display name | `Access SharePoint Agent as the signed-in user` |
   | Admin consent description | `Allow the Teams app to call the SharePoint Agent on behalf of the signed-in user.` |
   | State | *Enabled* |

3. Click **Add scope**.

### 4c. Authorize Teams Client Applications

1. Click **+ Add a client application**.
2. Add each of these Microsoft Teams client IDs and check the
   `access_as_user` scope:

   | Client ID | Platform |
   |---|---|
   | `1fec8e78-bce4-4aaf-ab1b-5451cc387264` | Teams Mobile / Desktop |
   | `5e3ce6c0-2b1f-4285-8d4b-75ee78787346` | Teams Web |

![Expose an API - Scope](assets/04-expose-api-scope.svg)

![Expose an API - Authorized client applications](assets/04b-expose-api-authorized-clients.svg)

---

## Step 5 — Create the Azure Bot Service

The Bot Service gives your agent a messaging endpoint and handles channel
integration (Teams, Web Chat, etc.).

1. Open **[Azure Portal → Create a resource](https://portal.azure.com/#create/hub)**.
2. Search for **Azure Bot** and click **Create**.
3. Fill in:

   | Field | Value |
   |---|---|
   | **Bot handle** | `sharepoint-copilot-bot` |
   | **Subscription** | Your subscription |
   | **Resource group** | `<your-resource-group>` (or your existing RG) |
   | **Pricing tier** | *F0 (Free)* for testing |
   | **Microsoft App ID** | *Use existing app registration* |
   | **App ID** | Paste the **Application (client) ID** from Step 1 |
   | **App password** | Paste the **Client Secret Value** from Step 2 |
   | **App type** | *Single Tenant* |
   | **App Tenant ID** | Your tenant ID |

4. Click **Review + create** → **Create**.

### Set the Messaging Endpoint

1. Open the new bot resource → **Configuration**.
2. Set **Messaging endpoint** to the URL where your bot code will listen.
   - For AI Foundry agents used via SDK or playground, this can initially
     be a placeholder (e.g. `https://placeholder.azurewebsites.net/api/messages`).
   - If you deploy a Bot Framework app, point it to that app's `/api/messages` URL.

The Bot services list in the Azure Portal should now show your new bot:

![Azure Bot - Create bot form](assets/05-bot-service-create.svg)
*Azure Portal → Create an Azure Bot.*

The Configuration blade shows the messaging endpoint, App ID, and tenant:

![Azure Bot - Configuration blade](assets/05b-bot-configuration.svg)
*Bot Configuration blade. **Blur**: Microsoft App ID and App Tenant ID before sharing.*

> **Note**: The screenshot shows "No OAuth Connection settings defined" —
> that's expected at this point.  We add the OAuth connection in Step 6.

---

## Step 6 — Add an OAuth Connection to the Bot

The OAuth Connection Setting tells the Bot Service how to obtain a user
token when the OBO flow is triggered.

1. In the Bot resource, go to **Configuration** → **OAuth Connection Settings** → **Add Setting**.
2. Fill in:

   | Field | Value |
   |---|---|
   | **Name** | `SharePointOBO` |
   | **Service Provider** | *Azure Active Directory v2* |
   | **Client ID** | Your App Registration Client ID |
   | **Client Secret** | Your Client Secret Value |
   | **Tenant ID** | Your Tenant ID |
   | **Scopes** | `User.Read Sites.Read.All Files.Read.All offline_access openid profile` |

3. Click **Save**.
4. Click **Test Connection** to verify — you should see a token returned.

![Bot OAuth Connection Settings](assets/06-oauth-connection-settings.svg)

---

## Step 7 — Enable the Teams Channel on the Bot

1. In the Bot resource, go to **Channels**.
2. Click **Microsoft Teams** (the Teams icon).
3. Accept the Terms of Service.
4. Click **Apply**.

The bot is now reachable from Microsoft Teams.

![Bot Channels - Teams enabled](assets/07-teams-channel-enabled.svg)

---

## Step 8 — Create the AI Foundry Agent

1. Open **[Azure AI Foundry](https://ai.azure.com)**.
2. Navigate to your project (e.g. `proj-default`).
3. Go to **Agents** (left sidebar).
4. Click **+ New agent**.
5. Configure:

   | Field | Value |
   |---|---|
   | **Name** | `SharePoint-Agent` (or any name) |
   | **Model** | `gpt-4.1` (2025-04-14 or latest) |
   | **Temperature** | `0.2` |
   | **Top P** | `0.9` |
   | **Instructions** | *(leave blank for now — Step 11 will set them via SDK)* |

6. Click **Create**.

> **Note the Agent ID** — it will look like `asst_xxxxxxxxxxxxxxxxxxxx`.
> You'll need it for the SDK scripts.

![AI Foundry - Create Agent](assets/08-ai-foundry-create-agent.svg)

---

## Step 9 — Create the SharePoint Connection in AI Foundry

The SharePoint Grounding tool needs a *connection* object that tells it
which SharePoint site to search.

1. In AI Foundry, go to **Management** → **Connected resources** (left sidebar).
2. Click **+ New connection**.
3. Choose **Custom** (this is the only option available for SharePoint Grounding).
4. Fill in:

   | Field | Value |
   |---|---|
   | **Name** | `SharePointOBO` |
   | **Access** | *Shared to all members of this project* |

5. Under **Custom keys**, add:

   | Key | Value | Is Secret? |
   |---|---|---|
   | `site_url` | `https://<tenant>.sharepoint.com/sites/<SiteName>` | No |

   Example: `https://yourtenant.sharepoint.com/sites/YourSiteName`

6. Click **Add connection**.

![AI Foundry - SharePoint Connection](assets/09-sharepoint-connection.svg)

> **Why "Custom" auth?** SharePoint Grounding in preview only supports
> the Custom connection type through AI Foundry's UI.  The actual user
> authentication happens through the OBO flow at runtime.

---

## Step 10 — Attach the SharePoint Grounding Tool (SDK)

The SharePoint Grounding tool **cannot be added through the AI Foundry
portal UI** — it must be attached via the Azure AI Agents SDK.

### 10a. Set Up the Development Environment

```bash
# Clone the repo and run the setup script
cd sharepoint-agent

# Windows:
.\scripts\setup.ps1

# Linux / macOS:
./scripts/setup.sh
```

This creates a `.venv`, installs the project in editable mode, and makes
CLI commands available.

### 10b. Configure Your Environment

Copy the example environment file and fill in your values:

```bash
# Windows:
Copy-Item .env.example .env

# Linux / macOS:
cp .env.example .env
```

Open `.env` in your editor and replace every placeholder with the real
values you collected in Steps 1–9:

```env
AGENT_ENDPOINT=https://YOUR-AI-SERVICES.services.ai.azure.com/api/projects/YOUR-PROJECT
AGENT_ID=asst_YOUR_AGENT_ID
AZURE_SUBSCRIPTION_ID=00000000-0000-0000-0000-000000000000
AZURE_RESOURCE_GROUP=<your-resource-group>
AI_SERVICES_ACCOUNT=YOUR-AIFoundry-AccountName
AI_FOUNDRY_PROJECT=proj-default
SHAREPOINT_CONNECTION_NAME=SharePointOBO
```

> **Tip**: `.env` is already in `.gitignore` so your secrets stay local.
> The scripts load it automatically via `python-dotenv`.

Alternatively, you can edit `src/sharepoint_agent/config.py` defaults
directly, but `.env` is recommended so you don't commit credentials.

### 10c. Authenticate

```bash
# Make sure you're logged in to Azure
az login
```

### 10d. Attach the Tool

```bash
# Activate venv first
# Windows:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# Run the configure command
sp-configure
```

Or use the script:

```bash
# Windows:
.\scripts\configure.ps1

# Linux / macOS:
./scripts/configure.sh
```

**Expected output:**

```
Authenticating with Azure …
Connecting to project: https://<your-ai-services-account>.services.ai.azure.com/…
Retrieving agent: <your-agent-id>
  Name : SharePoint-Agent
  Model: gpt-4.1

✓ SharePoint Grounding tool is already configured.
```

If it's the first time, you'll see:

```
Adding SharePoint Grounding tool …
✓ Agent updated.  Tools: [{'type': 'sharepoint_grounding', …}]
```

![Terminal - sp-configure output](assets/10-sdk-configure-output.svg)

---

## Step 11 — Update Agent Instructions & Test

### 11a. Why This Matters

`gpt-4.1` does **not** reliably invoke the SharePoint Grounding tool with
vague instructions like *"use SharePoint if relevant"*.  The model needs
an explicit, forceful system prompt:

```
IMPORTANT: You MUST use the sharepoint_grounding tool for EVERY user question.
Always search SharePoint first before responding.
```

The `sp-fix` command (or `.\scripts\configure.ps1` which runs both
steps) writes this exact instruction set.

### 11b. Update Instructions

This was already done if you ran `.\scripts\configure.ps1` in Step 10.
To run it standalone:

```bash
sp-fix
```

### 11c. Test — Single Query with Trace

```bash
sp-test
```

**Expected output** (abbreviated):

```
Agent : SharePoint-Agent
Model : gpt-4.1
Tools : [{'type': 'sharepoint_grounding', …}]
------------------------------------------------------------
Thread: thread_…
Running agent …
Run   : run_…  status=RunStatus.COMPLETED

============================================================
RUN STEPS
============================================================

  Step   : step_…
  Type   : RunStepType.TOOL_CALLS        ← ✓ Tool was invoked!
  Status : RunStepStatus.COMPLETED
  Details: {'tool_calls': [{'type': 'sharepoint_grounding',
            'sharepoint_grounding': {'input': '"AI Policy"', …}}]}

  Step   : step_…
  Type   : RunStepType.MESSAGE_CREATION   ← Model synthesised answer
  Status : RunStepStatus.COMPLETED

============================================================
RESPONSE
============================================================
  The AI Policy outlines the University of London's approach to
  artificial intelligence …  【3:1†source】
```

![Terminal - Single query trace with tool invocation](assets/11-test-single-trace.svg)

### 11d. Test — Multi-Query Consistency

```bash
sp-test-multi
```

**Expected output:**

```
QUESTION 1: What does the AI policy say about academic integrity?
  TOOL: sharepoint_grounding → input: "AI policy academic integrity"
  Tool invoked: YES ✓
  Response: The AI policy emphasizes upholding …

QUESTION 2: Who is responsible for AI governance according to the policy?
  TOOL: sharepoint_grounding → input: "AI governance responsibility policy"
  Tool invoked: YES ✓
  Response: According to the policy, responsibility …

QUESTION 3: What is the JISC AI maturity model?
  TOOL: sharepoint_grounding → input: "JISC AI maturity model"
  Tool invoked: YES ✓
  Response: The JISC AI maturity model is a framework …

Results: 3/3 queries invoked the tool.
All tests passed ✓
```

![Terminal - Multi-query test output](assets/11b-test-multi-query.svg)

![Terminal - All 3 queries passed](assets/11c-test-all-passed.svg)

---

## Troubleshooting

### Tool is registered but never invoked

**Symptom**: Run trace shows only `MESSAGE_CREATION`, no `TOOL_CALLS` step.

**Fix**: Ensure the agent instructions contain the explicit `MUST use`
directive.  Run `sp-fix` or `.\scripts\configure.ps1`.

### `AppOnly OBO tokens not supported by target service`

**Cause**: The bot is using application-only tokens instead of delegated
user tokens.

**Fix**: Verify that:
- The App Registration has **Delegated** (not Application) permissions.
- Admin consent is granted.
- The Bot OAuth Connection uses the correct Client ID / Secret / Scopes.

### `cryptography` fails to build on ARM64 Windows

**Fix**: Use `pip install --only-binary :all: <packages>` to avoid
compiling C extensions.  The setup scripts already do this.

### `SharepointToolDefinition` not found

**Fix**: You need the preview SDK:
```bash
pip install --pre "azure-ai-agents>=1.2.0b6"
```
The `pyproject.toml` already specifies this dependency.

### App Service: `ModuleNotFoundError` after deployment

**Cause**: Either (a) the zip has `src/sharepoint_agent/` instead of
`sharepoint_agent/` at the root, or (b) Oryx didn't run `pip install`.

**Fix**:
1. Rebuild the zip with a **flat** layout (see Step 12c, Step 5).
2. Ensure `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is set (Step 12c, Step 3).
3. Deploy via **Kudu zipdeploy**, not `az webapp deploy` (Step 12c, Step 6).

### App Service: 503 after deployment

**Cause**: The Oryx build is still running.  On the F1 Free tier, it
takes 2–4 minutes to install all pip dependencies.

**Fix**: Wait 2–4 minutes and retry.  Stream logs to see progress:
```bash
az webapp log tail --name <app-name> --resource-group <rg>
```

### Kudu returns 401 Unauthorized

**Cause**: Basic auth (publishing credentials) is disabled on your
Azure tenant.

**Fix**: Use bearer-token authentication instead:
```powershell
$token = (az account get-access-token --query accessToken -o tsv)
Invoke-WebRequest -Uri "https://<app>.scm.azurewebsites.net/api/zipdeploy" `
    -Method PUT -Headers @{ Authorization = "Bearer $token" } `
    -InFile deploy.zip -ContentType "application/zip" -UseBasicParsing
```

### `az webapp deploy` succeeds but app won't start

**Cause**: `az webapp deploy --type zip` uses the **OneDeploy** API,
which copies files but does **NOT** trigger the Oryx build pipeline.
Pip dependencies are never installed.

**Fix**: Switch to Kudu zipdeploy (see Step 12c, Step 6).  This is
the only zip deployment method that triggers Oryx.

---

## Step 12 — Deploy to Microsoft Teams

The agent works via SDK scripts, but Teams users need a **web server**
that bridges Bot Framework messages to the AI Foundry agent.  The repo
includes this bridge (`bot.py` + `app.py`), ready to deploy.

### 12a. Add Bot Credentials to `.env`

```env
# In your .env file, add:
MICROSOFT_APP_ID=<your-client-id>                             # App Registration Client ID
MICROSOFT_APP_PASSWORD=your-client-secret-value-here          # Client Secret from Step 2
```

### 12b. Test the Bridge Locally

```bash
# Activate venv, then:
sp-serve
```

You should see:
```
Starting SharePoint Agent bot on port 3978 ...
Messaging endpoint: http://localhost:3978/api/messages
```

Verify the health endpoint: open `http://localhost:3978` in a browser —
you should see "SharePoint Agent bot is running."

> **Local testing with Bot Framework Emulator**: Download the
> [Bot Framework Emulator](https://github.com/microsoft/BotFramework-Emulator/releases),
> connect to `http://localhost:3978/api/messages`, and send a test
> question. Leave App ID and Password blank for local testing.

### 12c. Deploy to Azure App Service

You can either run the automated deploy script, or follow the manual
CLI steps below.  Both approaches produce the same result.

#### Option A — Automated Script

```powershell
# Windows (PowerShell):
.\scripts\deploy-appservice.ps1

# With custom names:
.\scripts\deploy-appservice.ps1 -AppName "my-sharepoint-bot" -ResourceGroup "<your-resource-group>"
```

The script handles all 9 sub-steps described in Option B below,
including the flat zip build, Kudu deploy, managed identity, and
health check.

#### Option B — Manual CLI Steps

Follow these commands in order. Replace the placeholder values
(`<APP_NAME>`, `<RG>`, etc.) with your own.

**Variables** (set these once at the top of your terminal session):

```powershell
$APP_NAME   = "sharepoint-agent-bot"       # Must be globally unique
$RG         = "<your-resource-group>"       # Your resource group
$LOCATION   = "swedencentral"              # Must match AI Foundry region
$PLAN_NAME  = "$APP_NAME-plan"
$BOT_NAME   = "sharepoint-copilot-bot"     # Your Azure Bot resource name
```

**Step 1 — Create the App Service Plan (F1 Free, Linux):**

```powershell
az appservice plan create `
    --name $PLAN_NAME `
    --resource-group $RG `
    --location $LOCATION `
    --sku F1 `
    --is-linux
```

**Step 2 — Create the Web App (Python 3.12):**

```powershell
az webapp create `
    --name $APP_NAME `
    --resource-group $RG `
    --plan $PLAN_NAME `
    --runtime "PYTHON:3.12"
```

Set the startup command:

```powershell
az webapp config set `
    --name $APP_NAME `
    --resource-group $RG `
    --startup-file "python -m sharepoint_agent.app"
```

**Step 3 — Enable Oryx remote build (CRITICAL):**

> **Why this matters**: Without `SCM_DO_BUILD_DURING_DEPLOYMENT=true`,
> the Kudu deployment will only copy files — it will NOT run
> `pip install -r requirements.txt`. Your app will crash with
> `ModuleNotFoundError: No module named 'azure'`.

```powershell
az webapp config appsettings set `
    --name $APP_NAME `
    --resource-group $RG `
    --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true
```

**Step 4 — Set app configuration:**

```powershell
az webapp config appsettings set `
    --name $APP_NAME `
    --resource-group $RG `
    --settings `
        MICROSOFT_APP_ID="<your-app-id>" `
        MICROSOFT_APP_PASSWORD="<your-client-secret>" `
        AGENT_ENDPOINT="<your-ai-foundry-endpoint>" `
        AGENT_ID="<your-agent-id>" `
        AZURE_SUBSCRIPTION_ID="<your-sub-id>" `
        AZURE_RESOURCE_GROUP="$RG" `
        AI_SERVICES_ACCOUNT="<your-ai-services-account>" `
        AI_FOUNDRY_PROJECT="<your-project-name>" `
        SHAREPOINT_CONNECTION_NAME="<your-sp-connection>" `
        PORT=8000
```

> **Why `PORT=8000`?** Azure App Service for Linux expects the app to
> listen on port 8000 by default. The `app.py` reads the `PORT`
> environment variable.

**Step 5 — Build a FLAT deployment zip:**

> **Critical lesson**: The zip must have `sharepoint_agent/` at the root
> level — NOT inside a `src/` directory. App Service runs
> `python -m sharepoint_agent.app` from `/home/site/wwwroot`, so the
> module must be directly importable from there.
>
> Similarly, `requirements.txt` must list explicit dependencies (e.g.
> `azure-ai-projects>=1.0.0b11`), NOT `-e .`.  The `-e .` syntax
> requires a full Python project layout with `pyproject.toml` and is
> not supported by the Oryx build pipeline.

```powershell
# Create a staging directory
$staging = "$env:TEMP\sharepoint-deploy"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item $staging -ItemType Directory | Out-Null

# Copy the package (flat — NOT the src/ wrapper)
Copy-Item -Recurse .\src\sharepoint_agent "$staging\sharepoint_agent"

# Copy (or create) requirements.txt with explicit deps
Copy-Item .\requirements.txt "$staging\requirements.txt"

# Create the zip
$zipPath = "$env:TEMP\sharepoint-deploy.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path "$staging\*" -DestinationPath $zipPath
```

Your zip should contain:
```
sharepoint-deploy.zip
├── sharepoint_agent/
│   ├── __init__.py
│   ├── app.py
│   ├── bot.py
│   └── config.py
└── requirements.txt
```

> **What NOT to include**: `pyproject.toml`, `src/`, `.env`, `.venv/`,
> `__pycache__/`, `tests/`, `scripts/`, `teams/`, `assets/`.

**Step 6 — Deploy via Kudu zipdeploy:**

> **Why Kudu and not `az webapp deploy`?** The `az webapp deploy --type zip`
> command uses the **OneDeploy** API, which copies files but does **NOT**
> trigger the Oryx build pipeline. This means `pip install` never runs
> and your app will fail with `ModuleNotFoundError`.
>
> The Kudu `/api/zipdeploy` endpoint **does** trigger Oryx, which reads
> your `requirements.txt` and installs dependencies.

```powershell
# Get a bearer token (Kudu basic auth may be disabled on your tenant)
$token = (az account get-access-token --query accessToken -o tsv)

# Deploy via Kudu
$kuduUrl = "https://$APP_NAME.scm.azurewebsites.net/api/zipdeploy"

Invoke-WebRequest `
    -Uri $kuduUrl `
    -Method PUT `
    -Headers @{ Authorization = "Bearer $token" } `
    -InFile $zipPath `
    -ContentType "application/zip" `
    -UseBasicParsing

# Clean up
Remove-Item $staging -Recurse -Force
Remove-Item $zipPath -Force
```

> **Wait time**: On the F1 Free tier, Oryx takes **2–4 minutes** to
> install all pip dependencies. The app will return 503 during this
> period — this is normal.

**Step 7 — Enable Managed Identity (recommended):**

The bot uses `DefaultAzureCredential` to authenticate with AI Foundry.
On App Service, this uses the system-assigned managed identity:

```powershell
# Enable managed identity
az webapp identity assign --name $APP_NAME --resource-group $RG

# Get the principal ID
$principalId = az webapp identity show `
    --name $APP_NAME --resource-group $RG --query principalId -o tsv

# Grant "Cognitive Services User" role on your AI Services account
az role assignment create `
    --assignee $principalId `
    --role "Cognitive Services User" `
    --scope "/subscriptions/<sub-id>/resourceGroups/$RG/providers/Microsoft.CognitiveServices/accounts/<ai-services-account>"
```

**Step 8 — Verify the deployment:**

```powershell
# Health check (should return 200 with "SharePoint Agent bot is running.")
Invoke-WebRequest "https://$APP_NAME.azurewebsites.net"

# Stream live logs (useful for debugging)
az webapp log tail --name $APP_NAME --resource-group $RG
```

If you get a 503, wait 2–4 minutes for the Oryx build to finish, then retry.

**Step 9 — Update the Bot messaging endpoint:**

```powershell
az bot update `
    --name $BOT_NAME `
    --resource-group $RG `
    --endpoint "https://$APP_NAME.azurewebsites.net/api/messages"
```

This tells Azure Bot Service to forward all Teams messages to your
App Service.

### 12c-troubleshoot. Deployment Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| `ModuleNotFoundError: No module named 'sharepoint_agent'` | Zip has `src/sharepoint_agent/` instead of `sharepoint_agent/` at root | Rebuild the zip with flat layout (Step 5) |
| `ModuleNotFoundError: No module named 'azure'` | Oryx build didn't run — pip deps not installed | Ensure `SCM_DO_BUILD_DURING_DEPLOYMENT=true` is set (Step 3); deploy via Kudu zipdeploy not OneDeploy (Step 6) |
| 503 Service Unavailable | Oryx build still running, or container crashed | Wait 2–4 min then retry. Check logs: `az webapp log tail` |
| Kudu returns 401 Unauthorized | Basic auth is disabled on tenant | Use bearer token auth (as shown in Step 6) |
| `az webapp deploy` succeeds but app crashes | OneDeploy doesn't trigger Oryx | Switch to Kudu zipdeploy (Step 6) |
| Container exits after 0 seconds | Startup command failed — check logs | Run `az webapp log tail -n <app> -g <rg>` and look for Python errors |
| Bot doesn't respond in Teams | Messaging endpoint not updated, or wrong URL | Verify endpoint: `az bot show -n <bot> -g <rg> --query properties.endpoint` |
| Bot receives messages but never replies | Azure Bot is **SingleTenant** but `channel_auth_tenant` not set — adapter silently rejects all tokens | Set `MICROSOFT_APP_TENANT_ID` in App Service settings and in `.env`. The code passes it as `channel_auth_tenant` in `BotFrameworkAdapterSettings`. |
| `DefaultAzureCredential` fails on App Service | No managed identity, or missing role assignment | Complete Step 7 (enable identity + grant role) |

### 12d. Build the Teams App Package

```bash
# Windows:
.\scripts\package-teams.ps1

# Linux / macOS:
./scripts/package-teams.sh
```

Or pass the App ID directly:

```bash
.\scripts\package-teams.ps1 -AppId "<your-client-id>"
```

This creates `teams/SharePointAgent.zip` containing:
- `manifest.json` — v1.19 manifest stamped with your real App ID
- `declarativeAgent.json` — Copilot Chat declarative agent definition
- `color.png` — 192x192 colour icon
- `outline.png` — 32x32 outline icon

### 12e. Sideload the App (Developer / Testing)

1. Open **Microsoft Teams**.
2. Click **Apps** (left sidebar) → **Manage your apps**.
3. Click **Upload a custom app** → **Upload a custom app**.
4. Select `teams/SharePointAgent.zip`.
5. Click **Add** when prompted.

The bot appears in your personal chat. Send it a message like
*"What does the AI policy say about academic integrity?"* and verify it
responds with SharePoint-grounded content including `【source】` citations.

> **SingleTenant auth note**: The Azure Bot is registered as
> **SingleTenant**.  The adapter must receive the tenant ID via the
> `MICROSOFT_APP_TENANT_ID` environment variable (set in `.env` and on
> App Service).  Without it, the adapter silently rejects every incoming
> Bot Framework token and the bot appears to receive messages but never
> replies.  See the troubleshooting table in Step 12c.

### 12f. Use as a Declarative Agent in Microsoft 365 Copilot Chat

The app package includes a **declarative agent** definition
(`declarativeAgent.json`) that allows the agent to appear inside
Microsoft 365 Copilot Chat — users can select it from the agent picker
and ask questions directly within Copilot.

**How it works**: The declarative agent uses the `OneDriveAndSharePoint`
capability to ground responses in your configured SharePoint site.
Unlike the standalone bot (which routes through App Service → AI Foundry
Agent), the declarative agent uses Copilot's native SharePoint
grounding.  Both paths search the same SharePoint content.

**Requirements**:
- Users need either a **Microsoft 365 Copilot** license or access to
  **Copilot Chat (pay-as-you-go)** (~$1 per metered message).
- The app must be uploaded via the **Microsoft 365 Admin Center** or
  **Teams Admin Center** (sideloaded apps may not appear in Copilot
  depending on tenant policy).

**To test**:

1. Sideload `teams/SharePointAgent.zip` as described in Step 12e.
2. Open **Microsoft 365 Copilot** (Teams Copilot app or
   [copilot.microsoft.com](https://copilot.microsoft.com)).
3. Click the **agent picker** (right side of the prompt box).
4. Select **SharePoint Agent**.
5. Ask: *"What does the AI policy say about academic integrity?"*
6. Copilot should respond with grounded content from your SharePoint site.

> **Tip**: If the agent doesn't appear in the picker, ensure the app
> is approved in the Teams Admin Center and the user has Copilot access.
> For developer testing, use Teams Toolkit or the Microsoft 365 Developer
> Program tenant.

**Customising the declarative agent**: Edit `teams/declarativeAgent.json`
to change:
- `instructions` — what the agent should do and how it should respond
- `conversation_starters` — suggested prompts shown to users
- `capabilities.items_by_url` — which SharePoint site(s) to search

### 12g. Org-Wide Deployment (Admin)

For all Frontline Workers:

1. Go to **[Teams Admin Center](https://admin.teams.microsoft.com)**
   → **Teams apps** → **Manage apps**.
2. Click **Upload new app** → select `teams/SharePointAgent.zip`.
3. Once uploaded, go to **Setup policies** → assign the app to the
   relevant user groups (e.g. Frontline Workers).
4. Users will see the app pinned in their Teams sidebar within a few
   hours (policy propagation can take up to 24 h).

> **Tip**: To make the app appear immediately, users can search for
> "SharePoint Agent" in the Teams app store under "Built for your org".

---

## What's Next?

After completing Steps 1–12, the agent is deployed and accessible to
end users via **two channels**:

**Channel 1 — Standalone Teams Bot** (no Copilot licence required):
```
Teams User → Teams Channel → Azure Bot Service → App Service (bot.py)
    → AI Foundry Agent (gpt-4.1 + SharePoint Grounding) → SharePoint (OBO)
```

**Channel 2 — Microsoft 365 Copilot Chat** (requires Copilot access):
```
Copilot Chat → Declarative Agent → OneDriveAndSharePoint capability
    → SharePoint (user context)
```

Remaining work:

1. **OBO validation** — Test with actual F1/F3 user accounts to confirm
   that the agent respects per-user SharePoint permissions (a user should
   only see documents they have access to).

2. **Copilot Chat testing** — Validate the declarative agent experience
   with users who have Copilot or Copilot Chat (pay-as-you-go) licences.

3. **SharePoint Web Part** — Alternatively or additionally, embed the bot
   as an SPFx web part on a SharePoint page.

4. **Monitor costs** — Track Azure OpenAI token usage to estimate
   per-user cost at scale.
