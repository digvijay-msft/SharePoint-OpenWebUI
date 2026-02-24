# Code Structure & Evolution

> Technical audience. Explains **why** each folder exists, the chronological
> decisions that led here, and how the pieces relate to each other.

---

## Timeline

```mermaid
flowchart LR
    V1["v1 — Teams Bot<br/>(src/)"] -->|"Works, but 90 min setup<br/>+ no per-user permissions<br/>in declarative agent mode"| V2["v2 — Foundry Publish<br/>(v2/)"]
    V2 -->|"One-click Publish had<br/>admin-level SharePoint<br/>results for ALL users"| OW["OpenWebUI Integration<br/>(openwebui/)"]
    OW -->|"Organisation already had<br/>2,000 users on OpenWebUI"| DONE["✅ Passthrough<br/>per-user permissions"]
```

---

## Phase 1: v1 — The Custom Teams Bot (`src/`)

### Why We Built It

The goal was straightforward: give Frontline Workers a chatbot in Teams
that answers questions from SharePoint documents — without a $30/user/month
M365 Copilot licence. Azure AI Foundry provides an Agent SDK with a
**SharePoint Grounding** tool, so we wired up a full Bot Framework
pipeline to surface it in Teams.

### What We Built

A complete infrastructure stack:

```
Teams App → Azure Bot Service → App Service (bot.py) → AI Foundry Agent → SharePoint
```

| Component | File / Resource | Purpose |
|-----------|----------------|---------|
| Bot bridge | `src/sharepoint_agent/bot.py` | Translates Bot Framework activity into AI Foundry SDK calls |
| Web server | `src/sharepoint_agent/app.py` | aiohttp server, deployed to App Service |
| Config | `src/sharepoint_agent/config.py` | 10+ env vars (subscription, resource group, app IDs, secrets…) |
| Agent setup | `src/sharepoint_agent/configure_agent.py` | Attaches SharePoint Grounding tool to the Foundry agent |
| Instructions | `src/sharepoint_agent/fix_agent.py` | Updates agent system prompt (forces tool invocation) |
| Tests | `src/sharepoint_agent/test_agent.py`, `test_agent_multi.py` | CLI smoke tests |
| Scripts | `scripts/setup.ps1`, `configure.ps1`, `test.ps1`, `deploy-appservice.ps1`, `package-teams.ps1` | Automation |
| Teams manifest | `teams/manifest.json`, icons | Hand-built, sideloaded |

### Identity Flow (v1 — Actual Implementation)

```mermaid
sequenceDiagram
    participant User as User (Teams)
    participant Bot as Bot Service
    participant App as App Service (bot.py)
    participant AF as AI Foundry
    participant SP as SharePoint

    User->>Bot: Message in Teams
    Bot->>App: POST /api/messages (JWT-authenticated)
    App->>App: BotFrameworkAdapter validates JWT
    App->>AF: DefaultAzureCredential (Managed Identity)
    AF->>SP: SharePointOBO → Graph (security-trimmed)
    SP-->>AF: Per-user search results
    AF-->>App: Agent response
    App-->>Bot: Reply activity
    Bot-->>User: Answer in Teams
```

The bot authenticates to AI Foundry using the App Service's **system-assigned
managed identity** (`DefaultAzureCredential`). It does not extract or forward
the Teams user's token — there is no OAuth card, no MSAL OBO exchange, and
no user token extraction in the v1 code.

Security trimming of SharePoint results is handled by the **SharePointOBO
connection** in AI Foundry (not by the bot or Azure AD on the caller side).
This has been verified by running `test_permissions.py`, which confirms that
different users see different search results based on their SharePoint
permissions.

### What Worked

- End-to-end SharePoint grounding with security trimming (verified via `test_permissions.py`)
- Deployed to App Service (Free F1 tier)
- Sideloaded in Teams, usable by Frontline Workers

### What Hurt

- **~90 minutes of manual setup**: App Registration (4 steps in portal),
  Bot Service, App Service, OAuth connection, Teams manifest, 10+ env vars.
- **Fragile**: secret rotation, App Service monitoring, Kudu deployment
  quirks (must use zipdeploy not OneDeploy), SingleTenant auth gotcha.
- **Overkill for the use case**: all this infrastructure exists just to
  shuttle a user token from Teams to AI Foundry.

---

## Phase 2: v2 — Foundry One-Click Publish (`v2/`)

### Why We Pivoted

Azure AI Foundry added a **Publish** button that auto-provisions
everything v1 required manually:

- App Registration → auto-created
- Bot Service → auto-provisioned
- App Service → not needed (Foundry hosts the bot)
- Teams manifest → auto-generated
- OAuth → handled by the platform

Setup dropped from ~90 minutes to ~15 minutes. The `v2/` folder contains
**no server code** — just thin SDK wrappers for testing:

| File | Purpose |
|------|---------|
| `v2/src/sharepoint_agent/agent.py` | Thin wrapper around AI Foundry Agent SDK |
| `v2/src/sharepoint_agent/config.py` | 4 env vars (endpoint, agent ID, tenant, subscription) |
| `v2/src/sharepoint_agent/test_agent.py` | Single-query test |
| `v2/src/sharepoint_agent/test_agent_multi.py` | Multi-query test |
| `v2/src/sharepoint_agent/test_permissions.py` | Permission isolation — verifies two users see different results |

### Why v2 Was Not Deployed

Two documented platform limitations blocked the Publish-to-Teams path:

> | Limitation | Description |
> |---|---|
> | **SharePoint and Microsoft Fabric tools** | Published agents don't support the SharePoint tool or the Microsoft Fabric tool. |
> | **OAuth authentication for tools** | Published agents don't support OAuth authentication for tools. |
>
> — [Publish agents to Microsoft 365 Copilot and Microsoft Teams — Limitations](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-copilot?view=foundry#limitations)
> *(noted as "temporary with fixes in progress")*

In other words, once an agent is published to Teams/M365 Copilot via
Foundry's one-click Publish:

1. **The SharePoint Grounding tool is not available** — the agent
   cannot search SharePoint at all.
2. **OAuth (OBO) authentication for tools is not supported** — even if
   SharePoint Grounding were available, per-user token flow would not
   work.

This is a platform-level limitation, not a configuration issue.  The
agent works perfectly in the **Foundry Playground** (which uses the
caller's identity via SDK), but the published Teams/M365 wrapper strips
those capabilities.

The requirement was explicit: **Frontline Workers must only
see documents they have access to.** With SharePoint Grounding
unsupported in published agents, v2's Teams path couldn't meet this
requirement at all — let alone with per-user permissions.

### Why We Kept the v2 Code

The v2 folder wasn't wasted:

1. **The agent itself is shared** — `<your-agent-id>`
   (SharePoint-Agent, gpt-4.1) is the same agent across all approaches. v2's
   `test_agent.py` scripts remain useful for agent testing via the SDK.
2. **`test_permissions.py`** proves per-user isolation works at the SDK
   level — it remains the canonical permission test.
3. **When Microsoft lifts the limitation**, v2 becomes the simplest
   Teams deployment path. The code is ready.

---

## Phase 3: OpenWebUI Integration (`openwebui/`)

### Why OpenWebUI

Two facts converged:

1. **The organisation already had 2,000+ users on OpenWebUI** with Entra ID
   OIDC login. Switching them to Teams would mean re-onboarding everyone.
2. **OpenWebUI stores per-user OAuth tokens** — including the
   `access_token` from Entra ID. If we could get that token and pass it
   to AI Foundry, per-user permissions would work.

So instead of waiting for Microsoft to lift the Publish limitations,
we built a **pipeline server** that plugs into OpenWebUI as an
OpenAI-compatible backend — bypassing the Publish layer entirely and
talking to the agent via the SDK (where SharePoint Grounding **does**
work).

### The Passthrough Architecture

The key insight: we don't need OBO in our pipeline at all.

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant AAD as Azure AD
    participant OW as OpenWebUI
    participant PL as Pipeline Server (FastAPI)
    participant AF as AI Foundry
    participant SP as SharePoint

    User->>OW: Click "Sign in with Microsoft"
    OW->>AAD: OIDC redirect<br/>scope: openid email profile offline_access<br/>https://ai.azure.com/user_impersonation
    AAD-->>OW: access_token (aud=ai.azure.com) + refresh_token
    Note over OW: Stores tokens encrypted in DB

    User->>OW: "What is the AI policy?"
    OW->>PL: POST /chat/completions<br/>Authorization: Bearer {user's access_token}
    Note over OW,PL: auth_type = system_oauth

    PL->>AF: Same token (PassthroughCredential)
    Note over PL: No OBO, no MSAL, no exchange

    AF->>SP: SharePointOBO connection<br/>(single-hop OBO → Graph, as user)
    SP-->>AF: Security-trimmed results
    AF-->>PL: Agent response + citations
    PL-->>OW: OpenAI-format response
    OW-->>User: Answer with source links
```

The OIDC scope `https://ai.azure.com/user_impersonation` tells Azure AD
to issue the `access_token` with `aud=ai.azure.com` **at login time**.
The pipeline wraps it in a `PassthroughCredential` and hands it straight
to the AI Foundry SDK. AI Foundry's **SharePointOBO** connection does
the final OBO hop to Graph — that's where per-user permissions are
enforced.

**No MSAL. No client secret in the pipeline. No OBO in our code.**

### Earlier Attempt: OBO in the Pipeline

Before passthrough, we tried MSAL OBO in the pipeline (similar to v1's
bot.py). It worked but introduced problems:

- Required the pipeline to hold a **client secret**
- Hit **AADSTS65001** consent errors — the OBO scope
  (`api://{client-id}/access_as_user`) needed admin consent for every
  user
- Added MSAL as a dependency and a failure mode

Replacing OBO with passthrough eliminated all of these. The pipeline
became stateless and secretless (from the token perspective).

### Why OpenWebUI Needs Its Own App Registration

This is a common question when comparing with v2: "If v2 auto-provisions
an app reg, can OpenWebUI reuse it?"

**No.** The app reg from Foundry's one-click Publish is built for
Teams/Bot Framework:

| | Foundry Publish App Reg | OpenWebUI App Reg |
|---|---|---|
| **Redirect URI** | `https://token.botframework.com/...` | `http://localhost:3000/oauth/microsoft/callback` |
| **OIDC scopes** | Not configured (bot uses OAuth cards) | `openid email profile offline_access https://ai.azure.com/user_impersonation` |
| **Purpose** | Bot Framework token exchange | Browser OIDC login with AI Foundry audience |
| **Created by** | Foundry Publish (automatic) | `setup-entra-app.ps1` (automated script) |

OpenWebUI needs a redirect URI for browser OIDC, and critically, the
scope `https://ai.azure.com/user_impersonation` to get an access token
with the right audience. The Foundry Publish app reg has neither.

`setup-entra-app.ps1` automates the creation of the correct app reg:
it's parameterized, interactive, and writes `.env.docker` so you
can go from zero to running in minutes.

### What We Built

| File | Purpose |
|------|---------|
| `openwebui/src/sharepoint_openwebui/pipeline_server.py` | FastAPI server, OpenAI-compatible `/v1/chat/completions` |
| `openwebui/src/sharepoint_openwebui/auth.py` | `PassthroughCredential` — wraps user token for SDK |
| `openwebui/src/sharepoint_openwebui/config.py` | Env var loading, no defaults, exits with clear error if missing |
| `openwebui/setup-entra-app.ps1` | Automated Entra app registration (6 steps, interactive) |
| `openwebui/configure-openwebui.ps1` | Sets `system_oauth` auth type via Admin API |
| `openwebui/docker-compose.yml` | Two-container stack: OpenWebUI (3000) + Pipeline (9099) |
| `openwebui/Dockerfile` | Pipeline container image |
| `openwebui/.env.docker.example` | Config template |

---

## How the Three Folders Relate

```mermaid
flowchart TB
    subgraph Agent["Azure AI Foundry (shared)"]
        A["Agent <your-agent-id><br/>gpt-4.1 + SharePoint Grounding + SharePointOBO"]
    end

    subgraph V1["src/ — v1 Teams Bot"]
        direction TB
        B1["Full infrastructure stack"]
        B2["Bot Service + App Service + custom bot.py"]
        B3["Manual app reg, 10+ env vars"]
        B4["⚠️ Managed identity — per-user trimming limited"]
    end

    subgraph V2["v2/ — Foundry Publish"]
        direction TB
        C1["One-click Publish to Teams"]
        C2["No server code — just test scripts"]
        C3["Auto-provisioned app reg"]
        C4["❌ SharePoint tool not supported in published agents"]
    end

    subgraph OW["openwebui/ — Web Chat"]
        direction TB
        D1["Pipeline server + Docker Compose"]
        D2["Passthrough token architecture"]
        D3["Own app reg (setup-entra-app.ps1)"]
        D4["✅ Per-user permissions via passthrough + SharePointOBO"]
    end

    V1 -->|"managed identity"| Agent
    V2 -->|"SDK only (Publish blocked) ⚠️"| Agent
    OW -->|"user token"| Agent

    style V1 fill:#555,stroke:#888
    style V2 fill:#555,stroke:#f90
    style OW fill:#0078D4,color:#fff
    style Agent fill:#333,stroke:#0078D4
```

**Key distinction**: v1 and v2 are **two different ways to deploy the
same agent to Teams** (manual vs automated). OpenWebUI is a **separate
channel altogether** (web chat for an organisation that already runs OpenWebUI).
They are NOT three equivalent frontends.

| | v1 (`src/`) | v2 (`v2/`) | OpenWebUI (`openwebui/`) |
|---|---|---|---|
| **What it is** | Full Teams infrastructure stack | Foundry Publish shortcut + test scripts | Web chat pipeline server |
| **Has a server?** | Yes — `bot.py` on App Service | No — just CLI scripts | Yes — `pipeline_server.py` in Docker |
| **App Registration** | Manual (portal, 4 steps) | Auto (Foundry Publish) | Auto (`setup-entra-app.ps1`) |
| **SharePoint Grounding** | ✅ Via SDK in bot.py | ❌ Not supported in published agents ([source](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-copilot?view=foundry#limitations)) | ✅ Via SDK in pipeline |
| **Per-user permissions** | ✅ OBO in bot.py | ❌ OAuth for tools not supported ([source](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-copilot?view=foundry#limitations)) | ✅ Passthrough + SharePointOBO |
| **Setup time** | ~90 minutes | ~15 minutes | ~10 minutes |
| **Status** | Working (reference/advanced) | Blocked by platform limitations | **Production path** |

---

## The Shared Core

All three folders talk to the **same AI Foundry agent**. The agent
doesn't know or care which frontend sent the request — it just needs a
valid token. The agent's configuration (model, system prompt, SharePoint
Grounding tool, SharePointOBO connection) is managed via:

- `src/sharepoint_agent/configure_agent.py` — attaches/updates the
  SharePoint Grounding tool
- `src/sharepoint_agent/fix_agent.py` — updates the system prompt
- `v2/src/sharepoint_agent/test_permissions.py` — verifies two users
  see different results

These scripts use `DefaultAzureCredential` (your `az login` identity)
and talk to the AI Foundry management plane. They're useful regardless
of which frontend you deploy.

---

## Why Passthrough Wins Over OBO-in-Pipeline

| Concern | OBO in Pipeline | Passthrough |
|---------|:-:|:-:|
| Client secret in pipeline config | Yes | No |
| MSAL dependency | Yes | No |
| Consent errors (AADSTS65001) | Possible | Eliminated |
| Token hops | 3 (login → OBO → SharePointOBO) | 2 (login → SharePointOBO) |
| Pipeline complexity | Medium | Minimal |
| Per-user permissions | ✅ | ✅ |

The trick is that `https://ai.azure.com/user_impersonation` in the OIDC
scope causes Azure AD to issue the access token with the right audience
at login. There's nothing left for the pipeline to exchange.

---

## Deployment Decision Tree

```mermaid
flowchart TD
    Start["Organisation needs SharePoint chat<br/>for Frontline Workers"] --> Q1{"Already running<br/>OpenWebUI?"}
    Q1 -->|Yes| OW["Use openwebui/<br/>Passthrough pipeline<br/>~10 min setup"]
    Q1 -->|No| Q2{"Need per-user<br/>SharePoint permissions?"}
    Q2 -->|No| V2["Use v2/<br/>Foundry Publish<br/>~15 min setup<br/>⚠️ SharePoint tool blocked"]
    Q2 -->|Yes| Q3{"Need custom bot logic<br/>or full infrastructure control?"}
    Q3 -->|Yes| V1["Use src/ (v1)<br/>Full Teams bot<br/>~90 min setup"]
    Q3 -->|No| OW2["Deploy OpenWebUI + openwebui/<br/>Passthrough pipeline<br/>~30 min setup"]

    style OW fill:#0078D4,color:#fff
    style OW2 fill:#0078D4,color:#fff
    style V2 fill:#f90,color:#000
    style V1 fill:#555,stroke:#888
```

---

## Repository Layout

```
sharepoint-agent/
│
├── src/sharepoint_agent/          # v1 — Full Teams Bot infrastructure
│   ├── bot.py                     #   Bot Framework ↔ AI Foundry bridge
│   ├── app.py                     #   aiohttp web server (App Service)
│   ├── config.py                  #   10+ env vars
│   ├── configure_agent.py         #   Attach SharePoint Grounding tool
│   ├── fix_agent.py               #   Update agent system prompt
│   ├── test_agent.py              #   Single-query smoke test
│   └── test_agent_multi.py        #   Multi-query smoke test
│
├── v2/src/sharepoint_agent/       # v2 — Foundry Publish (test scripts only)
│   ├── agent.py                   #   Thin SDK wrapper
│   ├── config.py                  #   4 env vars
│   ├── test_agent.py              #   Single-query test
│   ├── test_agent_multi.py        #   Multi-query test
│   └── test_permissions.py        #   Per-user isolation proof
│
├── openwebui/                     # OpenWebUI — Passthrough pipeline
│   ├── src/sharepoint_openwebui/
│   │   ├── pipeline_server.py     #   FastAPI (OpenAI-compatible)
│   │   ├── auth.py                #   PassthroughCredential
│   │   └── config.py              #   Strict env var loading
│   ├── setup-entra-app.ps1        #   Automated Entra app creation
│   ├── configure-openwebui.ps1    #   Set system_oauth (once)
│   ├── docker-compose.yml         #   OpenWebUI + Pipeline containers
│   └── Dockerfile                 #   Pipeline container image
│
├── scripts/                       # Shared automation
│   ├── setup.ps1 / setup.sh       #   .venv + install
│   ├── configure.ps1 / .sh        #   Agent tool attachment
│   ├── test.ps1 / .sh             #   Smoke tests
│   ├── package-teams.ps1 / .sh    #   Teams manifest zip (v1)
│   └── deploy-appservice.ps1      #   App Service deploy (v1)
│
├── teams/                         # Teams manifest + icons (v1)
├── startup.sh                     # App Service startup (v1)
├── ExecutiveSummary.md            # Non-technical overview
├── CodeStructure.md               # This file
├── TUTORIAL.md                    # Step-by-step guide (v1)
├── v2/TUTORIAL.md                 # Step-by-step guide (v2)
└── README.md                      # Project overview
```
