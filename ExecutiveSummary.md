# SharePoint Agent — Executive Summary

> Explaining the whole thing as if to a new solution engineer with a few
> months of experience.

---

## The Business Problem

Microsoft 365 Copilot costs **$30 per user per month**. For an organisation
with 2,000 Frontline Workers on F1/F3 licences who just need to *ask
questions about a handful of SharePoint sites* — things like "What is
our AI policy?" or "Where do I find the safety checklist?" — that's
**$60,000/month** for what amounts to a SharePoint search chatbot.

This project proves you can build the same experience for a fraction
of the cost using **Azure AI Foundry** (pay-as-you-go, ~$0.01/query).

---

## The Security Requirement

The whole point of SharePoint permissions is that **not everyone sees
everything**. If a manager has access to a confidential document
but a Frontline Worker does not, the chatbot **must respect
that** — otherwise you've built a data leak.

This means the agent can't just use one admin token to search
SharePoint. Every query must run **as the signed-in user**, so
SharePoint returns only documents *that user* is allowed to see.

This is the single hardest part of the project, and the reason most of
the code exists.

---

## The Core Architecture

```mermaid
flowchart TB
    subgraph "Azure AI Foundry"
        Agent["Agent (gpt-4.1)<br/><your-agent-id>"]
        SPG["SharePoint Grounding Tool"]
        OBO["SharePointOBO Connection"]
    end

    subgraph "Channels"
        V1["v1 — Teams Bot<br/>(src/)"]
        V2["v2 — SDK Test Scripts<br/>(v2/)"]
        OW["OpenWebUI — Web Chat<br/>(openwebui/)"]
    end

    subgraph "Microsoft Graph"
        SP["SharePoint Online<br/>(security-trimmed results)"]
    end

    V1 -->|"managed identity"| Agent
    V2 -->|"SDK only (Publish blocked) ⚠️"| Agent
    OW -->|"user's token"| Agent
    Agent --> SPG --> OBO -->|"OBO → Graph<br/>(as the user)"| SP
```

There is **one agent** in AI Foundry. It has a **SharePoint Grounding**
tool attached, backed by a **SharePointOBO** connection. That connection
does OBO (On-Behalf-Of) to Microsoft Graph, which means it takes
whatever user token it receives and exchanges it for a Graph token
scoped to that user — and SharePoint returns only their documents.

v1 and OpenWebUI talk to the agent via the **SDK** — where SharePoint
Grounding works. v2's one-click **Publish to Teams** is currently
blocked by a platform limitation (see below).

---

## The Three Frontends

### v1 — Teams Bot (`src/`)

The original approach. A full Azure Bot Service + App Service stack:

```
Teams App → Bot Service → App Service (bot.py) → AI Foundry Agent
```

The user signs into Teams (already signed in), and the bot authenticates
to AI Foundry using the **App Service's managed identity**
(`DefaultAzureCredential`). The SharePointOBO connection in AI Foundry
handles the Graph-side OBO exchange. This works, but requires:

- An **App Registration** (manual, 4 steps in Azure Portal)
- An **Azure Bot Service** resource
- An **App Service** to host `bot.py` (the bridge between Bot Framework
  and the AI Foundry SDK)
- A **Teams manifest** (hand-built, sideloaded)
- **10+ environment variables**

Setup takes ~60–90 minutes. It's the "full control" option.

### v2 — SDK Test Scripts (`v2/`)

The simplified approach. Intended to use AI Foundry's built-in **Publish
to Teams** (one-click), which auto-provisions the bot, app registration,
and manifest. The `v2/` folder contains only:

- `agent.py` — thin wrapper around the AI Foundry SDK
- `test_agent.py` / `test_agent_multi.py` — smoke tests
- `test_permissions.py` — verifies per-user isolation

No bot code, no App Service, no manifest.

**However**, Foundry's Publish feature has documented limitations that
block this path:

> | Limitation | Description |
> |---|---|
> | **SharePoint and Microsoft Fabric tools** | Published agents don't support the SharePoint tool or the Microsoft Fabric tool. |
> | **OAuth authentication for tools** | Published agents don't support OAuth authentication for tools. |
>
> — [Publish agents to M365 Copilot and Teams — Limitations](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/publish-copilot?view=foundry#limitations)
> *(noted as "temporary with fixes in progress")*

The agent works via the **SDK** (playground, CLI tests), but Published
agents to Teams cannot use SharePoint Grounding. v2 was not deployed
for this reason. When Microsoft lifts these limitations, v2 becomes the
simplest Teams path.

### OpenWebUI — Web Chat (`openwebui/`)

The organisation already had **2,000 users on OpenWebUI** with Entra ID
OIDC login. Rather than force them into Teams, we built an integration
that reuses their existing OpenWebUI deployment:

```
Browser → OpenWebUI (Entra OIDC) → Pipeline Server (FastAPI) → AI Foundry
```

This is where the **passthrough architecture** lives — and it's the
most interesting part.

---

## The Token Flow (OpenWebUI — Passthrough)

This is the key innovation. Earlier versions used MSAL OBO in the
pipeline to exchange the user's token. The current version is much
simpler:

```mermaid
sequenceDiagram
    participant User as User (Browser)
    participant AAD as Azure AD
    participant OW as OpenWebUI
    participant PL as Pipeline Server
    participant AF as AI Foundry
    participant SP as SharePoint

    User->>OW: Click "Sign in with Microsoft"
    OW->>AAD: OIDC redirect (scope includes<br/>https://ai.azure.com/user_impersonation)
    AAD-->>OW: access_token (aud=ai.azure.com) + refresh_token
    Note over OW: Stores tokens encrypted in DB<br/>(oauth_session table)

    User->>OW: "What is the AI policy?"
    OW->>PL: POST /chat/completions<br/>Authorization: Bearer <user's access_token><br/>body.user = {name, email, role}
    Note over OW,PL: auth_type = system_oauth

    PL->>AF: Same token, wrapped in PassthroughCredential
    Note over PL: No OBO, no MSAL, no exchange

    AF->>SP: SharePointOBO (single-hop OBO → Graph)
    Note over SP: Returns only docs<br/>this user can access

    SP-->>AF: Search results
    AF-->>PL: Agent response + citations
    PL-->>OW: OpenAI-format response
    OW-->>User: Answer with source links
```

### Why This Works

The trick is in the **OIDC scope**:

```
openid email profile offline_access https://ai.azure.com/user_impersonation
```

That `https://ai.azure.com/user_impersonation` tells Azure AD: "When
the user logs in, issue an `access_token` with audience
`ai.azure.com`." So at login time, the user already has a token that AI
Foundry will accept.

The pipeline server just wraps that token in a `PassthroughCredential`
(a simple class that returns the token as-is when the SDK asks for
credentials) and passes it to the AI Foundry SDK. No MSAL library, no
client secret in the pipeline, no OBO exchange in our code.

AI Foundry's **SharePointOBO** connection handles the final hop — it
takes the `ai.azure.com`-scoped token, does a single OBO exchange to
get a **Graph token scoped to the user**, and runs the SharePoint search.

### Why Not OBO in the Pipeline?

Earlier versions used MSAL OBO in the pipeline. We replaced it because:

1. **Simpler** — no MSAL dependency, no client secret needed
2. **Fewer hops** — Azure AD issues the right token at login time
3. **Same security** — AI Foundry still does per-user OBO to Graph
4. **Fewer failure modes** — OBO consent issues (`AADSTS65001`)
   eliminated entirely

---

## What Each Script Does

### Root (`scripts/`)

| Script | Purpose |
|--------|---------|
| `setup.ps1` / `setup.sh` | Creates `.venv`, installs the package (`pip install -e .`), loads `.env` |
| `configure.ps1` / `configure.sh` | Attaches the SharePoint Grounding tool to the AI Foundry agent (idempotent) |
| `test.ps1` / `test.sh` | Runs a single query against the agent with full step trace |
| `package-teams.ps1` / `.sh` | Builds the Teams app `.zip` for sideloading (v1 only) |
| `deploy-appservice.ps1` | Deploys `bot.py` to Azure App Service via Kudu zipdeploy (v1 only) |

### OpenWebUI (`openwebui/`)

| Script | Purpose |
|--------|---------|
| `setup-entra-app.ps1` | **Automated** Entra app registration — creates the app, sets permissions, writes `.env.docker`. Parameterized with interactive prompts. |
| `configure-openwebui.ps1` | Sets `auth_type: system_oauth` on the OpenWebUI connection via Admin API. Must be run once after first boot. |
| `docker-compose.yml` | Defines the two-container stack: OpenWebUI (port 3000) + Pipeline (port 9099) |

---

## Folder Structure

```
sharepoint-agent/
│
├── src/sharepoint_agent/          # v1 — Teams Bot (full infrastructure)
│   ├── bot.py                     #   Bot Framework ↔ AI Foundry bridge
│   ├── app.py                     #   aiohttp web server
│   ├── config.py                  #   Azure resource IDs from env
│   ├── configure_agent.py         #   Attach SharePoint Grounding tool
│   ├── fix_agent.py               #   Update agent system instructions
│   ├── test_agent.py              #   Single-query smoke test
│   └── test_agent_multi.py        #   Multi-query smoke test
│
├── v2/src/sharepoint_agent/       # v2 — Simplified (Foundry Publish)
│   ├── agent.py                   #   Thin SDK wrapper
│   ├── config.py                  #   Minimal config (4 vars)
│   ├── test_agent.py              #   Single-query test
│   ├── test_agent_multi.py        #   Multi-query test
│   └── test_permissions.py        #   Permission isolation test
│
├── openwebui/                     # OpenWebUI Integration (Passthrough)
│   ├── src/sharepoint_openwebui/
│   │   ├── config.py              #   Env var loading (no defaults)
│   │   ├── auth.py                #   PassthroughCredential
│   │   └── pipeline_server.py     #   FastAPI server (OpenAI-compatible)
│   ├── setup-entra-app.ps1        #   Automated Entra app setup
│   ├── configure-openwebui.ps1    #   Set system_oauth
│   ├── docker-compose.yml         #   Two-container stack
│   ├── Dockerfile                 #   Pipeline container image
│   └── .env.docker.example        #   Config template
│
├── scripts/                       # Automation (setup, deploy, test)
├── teams/                         # Teams manifest + icons (v1)
├── startup.sh                     # App Service startup script (v1)
├── TUTORIAL.md                    # Step-by-step reproduction (v1)
├── v2/TUTORIAL.md                 # Step-by-step reproduction (v2)
└── README.md                      # Project overview (v1 focus)
```

---

## How Permission Isolation Actually Works (End to End)

```mermaid
flowchart LR
    subgraph "Step 1: Login"
        Login["User signs in via Entra ID"]
        Token["Azure AD issues access_token<br/>aud=ai.azure.com<br/>oid=user's object ID"]
    end

    subgraph "Step 2: Chat"
        Chat["User asks a question"]
        Pipeline["Pipeline wraps token<br/>in PassthroughCredential"]
    end

    subgraph "Step 3: AI Foundry"
        Agent["Agent processes query<br/>(gpt-4.1)"]
        SPTool["SharePoint Grounding invoked"]
        OBOConn["SharePointOBO connection<br/>exchanges token → Graph"]
    end

    subgraph "Step 4: SharePoint"
        Graph["Graph API searches<br/>as the user"]
        Results["Returns only accessible docs"]
    end

    Login --> Token --> Chat --> Pipeline --> Agent --> SPTool --> OBOConn --> Graph --> Results
```

**The core principle**: the user's identity must flow **end-to-end**
from the browser to SharePoint. At no point does the system substitute
an admin token or a service principal. Every hop either passes the
user's token through or uses OBO to exchange it for a token that still
represents *that user*.

This means:
- If User A can see "AI Policy" but not a restricted document, they only
  get results from "AI Policy."
- If User B can see both, they get results from both.
- If you add a new SharePoint site to the grounding configuration,
  existing permissions are automatically respected — no code changes
  needed.

---

## Required Access (RBAC, Permissions & Licensing)

Three layers must be in place for end-to-end operation:

### Azure RBAC

| Role | Scope | Who |
|------|-------|---------|
| **Azure AI User** | AI Foundry project (dev) or Agent Application (prod) | All end users, including Frontline Workers |
| **Azure AI User** | Foundry resource | Project's **managed identity** ([source](https://learn.microsoft.com/azure/ai-foundry/concepts/rbac-foundry?view=foundry)) |
| **Azure AI Developer** | AI Foundry project | Admins / devs who create & edit agents |

> See [v2/README.md — RBAC & User Role Management](v2/README.md) for
> the full role matrix, CLI scripts, and bulk security group assignment.

### SharePoint Tool — Licensing Prerequisite

The SharePoint Grounding tool is powered by the
[Microsoft 365 Copilot Retrieval API](https://learn.microsoft.com/microsoft-365-copilot/extensibility/api-reference/retrieval-api-overview).
Per the official documentation:

> "Developers and end users have **Microsoft 365 Copilot license**, as
> required by Microsoft 365 Copilot API."
>
> — [Use the Microsoft SharePoint tool — Prerequisites](https://learn.microsoft.com/azure/ai-foundry/agents/how-to/tools/sharepoint?view=foundry-classic#prerequisites)

This does **not** mean every user needs a $30/month per-seat Copilot
licence. The requirement can be satisfied by enabling **PAYG Copilot
Chat** (pay-as-you-go, ~$1/metered message) at the tenant level. See
[v2/TUTORIAL.md Step 1](v2/TUTORIAL.md) for enablement.

### Entra App Delegated Permissions

The Entra app registration needs admin-consented delegated permissions:
`User.Read`, `Sites.Read.All`, `Files.Read.All`, `offline_access`,
`openid`, `profile`, `email` (Graph) + `user_impersonation`
(Cognitive Services & AI Foundry).

### SharePoint

Each user needs at least **Read** access to the SharePoint site(s)
configured in the grounding tool. Standard SharePoint permission
management applies.

---

## Cost Comparison

| Component | M365 Copilot | SharePoint Agent |
|-----------|:------------:|:----------------:|
| Per-seat Copilot licence | $30/user/month | **$0** |
| PAYG Copilot Chat (tenant) | Included | **Required** (~$1/metered msg, enables SharePoint tool) |
| LLM inference | Included | ~$0.01/query (Azure OpenAI PAYG) |
| Bot / hosting | Included | Free tier (App Service F1) or existing OpenWebUI |
| SharePoint access | Included | Included (Graph API, part of M365) |
| **2,000 users** | **$60,000/month** | **~$200/month** (estimated) |

---

## Quick Reference — Getting Started

### For the OpenWebUI path (recommended)

```powershell
cd openwebui
.\setup-entra-app.ps1                              # Create Entra app (interactive)
docker compose --env-file .env.docker up --build    # Start the stack
.\configure-openwebui.ps1                           # Set system_oauth (once)
# Open http://localhost:3000, sign in with Microsoft, chat!
```

### For the Teams bot path (v1)

```powershell
Copy-Item .env.example .env; notepad .env           # Fill in 10+ values
.\scripts\setup.ps1                                 # Create .venv
.\scripts\configure.ps1                             # Attach SharePoint tool
.\scripts\test.ps1                                  # Verify it works
.\scripts\deploy-appservice.ps1                     # Deploy to Azure
.\scripts\package-teams.ps1                         # Build Teams zip
# Sideload the zip in Teams Admin Center
```

### For the v2 / CLI path

```powershell
cd v2
Copy-Item .env.example .env; notepad .env           # Fill in 4 values
pip install -e .
sp-test                                             # Run a test query
```

---

## One Sentence

> **SharePoint Agent lets Frontline Workers chat with SharePoint data
> through a custom AI agent that costs ~$0.01/query instead of
> $30/user/month, while respecting every user's SharePoint permissions
> end-to-end.**
