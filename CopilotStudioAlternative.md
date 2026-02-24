# Copilot Studio Alternative — Honest Comparison

> Could this entire project have been built with Copilot Studio instead?
> **Yes.** Here's the full comparison and our honest recommendation.

---

## What This Project Does (Core Requirements)

| Requirement | Description |
|-------------|-------------|
| **AI chatbot** | Answers Frontline Worker questions using natural language |
| **SharePoint grounding** | Searches SharePoint documents as the knowledge base |
| **Per-user security trimming** | Each user only sees results from documents they have access to |
| **Teams delivery** | Available as a Teams app for Frontline Workers |
| **No per-user Copilot licence** | Must not require the $30/user/month M365 Copilot add-on |
| **Pay-as-you-go billing** | Consumption-based — cost scales with usage, not headcount |

---

## Feature Comparison

| Feature | Pro-Code (This Project) | Copilot Studio |
|---------|------------------------|----------------|
| AI agent with custom prompt | ✅ AI Foundry Agent (full SDK control) | ✅ Low-code agent builder |
| SharePoint grounding | ✅ SharePoint Grounding tool (SDK-only) | ✅ Native "Knowledge" source — point and click |
| Per-user security trimming | ✅ SharePointOBO connection (verified) | ✅ Built-in, uses signed-in user's identity |
| Teams delivery | ✅ Azure Bot + App Service + manifest | ✅ One-click publish |
| Web chat delivery | ✅ OpenWebUI + Pipeline server | ✅ Embed widget or standalone page |
| Adaptive Cards / rich UI | ⚠️ Manual (Bot Framework SDK) | ✅ Built-in card designer |
| Custom tool / function calling | ✅ Full SDK — any Python code | ⚠️ Power Automate flows as "Actions" |
| Multi-channel (email, SMS, etc.) | ❌ Not built | ✅ Built-in channel support |
| Setup time | ~60–90 min (v1) or ~20 min (OpenWebUI) | ~15–30 min |
| Maintenance burden | Medium (secret rotation, App Service, Kudu) | Low (platform-managed) |
| Developer skills required | Python, Azure SDK, Bot Framework, Docker | Low-code / no-code |

### OpenWebUI Integration — A Capability Copilot Studio Cannot Match

This project includes an **[OpenWebUI integration](openwebui/README.md)**
that Copilot Studio has no equivalent for. This was the deciding factor
for the organisation.

| Capability | Pro-Code (OpenWebUI Path) | Copilot Studio |
|------------|--------------------------|----------------|
| Plug into existing OpenWebUI deployment | ✅ Pipeline server acts as OpenAI-compatible backend | ❌ Not possible |
| Reuse existing user base (2,000+ users) | ✅ Same Entra OIDC login, no re-onboarding | ❌ Would require migrating users to Teams or Copilot Studio webchat |
| Per-user token passthrough | ✅ User's `access_token` (`aud=ai.azure.com`) forwarded directly | N/A — Copilot Studio manages its own auth |
| Custom web UI | ✅ Full OpenWebUI experience (conversation history, model switching, admin panel) | ⚠️ Limited to Copilot Studio webchat widget |
| Self-hosted / on-prem option | ✅ Docker Compose, runs anywhere | ❌ Cloud-only SaaS |
| Multi-model support | ✅ OpenWebUI can route to multiple backends (OpenAI, Ollama, custom pipelines) | ❌ Single Copilot Studio agent per bot |

#### How It Works

```
Browser → OpenWebUI (Entra OIDC login)
       → Pipeline Server (FastAPI, OpenAI-compatible)
       → AI Foundry Agent (user's token via PassthroughCredential)
       → SharePoint Grounding (security-trimmed via SharePointOBO)
```

The pipeline server (`openwebui/src/sharepoint_openwebui/pipeline_server.py`)
exposes an **OpenAI-compatible API** (`/v1/chat/completions`). OpenWebUI
sends the user's Entra OAuth `access_token` in the `Authorization` header
(via `system_oauth` auth type). The pipeline wraps it in a
`PassthroughCredential` and passes it straight to AI Foundry — no OBO
exchange needed in our code, no MSAL dependency, no client secret in the
pipeline.

This is the **recommended deployment path** for organisations that:
- Already use OpenWebUI
- Want a web-based (non-Teams) experience
- Need per-user SharePoint security trimming (verified)
- Want to keep infrastructure under their own control

#### Why Copilot Studio Can't Do This

Copilot Studio is a **closed platform**. It provides its own webchat
widget and Teams integration, but:

- It **cannot act as a backend for OpenWebUI** or any other custom chat UI
- It **cannot expose an OpenAI-compatible API** for third-party frontends
- It **cannot be self-hosted** — it's a Microsoft-managed SaaS
- There is **no pipeline/plugin architecture** to inject it into an
  existing chat platform

If the organisation already has users on OpenWebUI (or any custom chat
frontend), Copilot Studio would require **re-onboarding everyone** to a
different interface. The pro-code path avoids that entirely.

---

## Licensing — The Critical Difference (Grounded in MS Learn)

> All claims in this section are sourced from official Microsoft Learn
> documentation. Citation links are provided for every fact. Always check
> the linked pages for the latest information — Microsoft frequently
> updates licensing terms.

### Pro-Code Path (This Project)

| Component | Billing | Approximate Cost |
|-----------|---------|-----------------|
| AI Foundry Agent (GPT-4o tokens) | Pay-as-you-go | ~$5/1M input tokens, ~$15/1M output tokens |
| SharePoint Grounding tool | Included | No separate meter |
| Azure Bot Service | Free (F0) | $0 for standard channels |
| App Service hosting | Pay-as-you-go | ~$13–$55/month (B1–S1) |
| Entra ID App Registration | Free | Included with M365 tenant |
| **Copilot licence** | **Not required** | **$0** |
| **Copilot Studio licence** | **Not required** | **$0** |
| **End-user licence** | **Existing M365 F1/F3** | **$0 additional** |

**You pay for:** Raw Azure resources only. No platform licensing layer.
Frontline Workers only need their existing Microsoft 365 F1 or F3 licence
(which they already have for Teams access). No additional licence is needed
to interact with the bot.

### Copilot Studio Path — Licensing Requirements

Copilot Studio licensing has **three layers**: maker/author licensing,
tenant-level capacity, and end-user licensing.

#### 1. Agent Authors (Makers) Need Licences

To **create and manage** agents in Copilot Studio, the maker needs
([source](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing)):

| Requirement | Details |
|-------------|---------|
| **Tenant licence** | A "Copilot Studio" licence purchased at the organisation level (prepaid Copilot Credit pack). Cannot be assigned to individual users. |
| **Per-user licence** | A "Copilot Studio User License" ($0/user/month) assigned to each maker. Requires the tenant licence to exist first. |
| **OR: M365 Copilot licence** | A Microsoft 365 Copilot licence can be used instead to author agents. |

> *"You need a Copilot Studio tenant prepaid Copilot Credit pack
> subscription before you can get this user license."*
> — [Copilot Studio licensing](https://learn.microsoft.com/microsoft-copilot-studio/billing-licensing)

#### 2. End Users (Frontline Workers) — No Copilot Studio Licence Required

> *"Users of your agents don't need a special license. After you publish
> your agent, anyone who can access the published agent can interact
> with it."*
> — [Assign licenses and manage access to Copilot Studio](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing)

This means Frontline Workers with M365 F1/F3 licences can **use**
published Copilot Studio agents without any additional per-user licence.
**However**, every interaction consumes **Copilot Credits** that the
organisation must pay for (see billing below).

#### 3. Tenant-Level Billing (Copilot Credits)

Starting September 1, 2025, the billing unit changed from "messages" to
"**Copilot Credits**"
([source](https://learn.microsoft.com/microsoft-copilot-studio/billing-licensing)).
There are three billing models:

| Model | How It Works | Rate |
|-------|-------------|------|
| **Pay-as-you-go (PAYG)** | Link a Power Platform environment to an Azure subscription. Pay at month-end for actual usage. | **$0.01 per Copilot Credit** ([source](https://learn.microsoft.com/power-platform/admin/pay-as-you-go-meters#how-do-meters-work)) |
| **Prepaid Copilot Credit pack** | Purchase via M365 Admin Center. Each pack = **25,000 Copilot Credits / month**. Credits pool tenant-wide. Unused credits do not roll over. | $250/pack/month at PAYG-equivalent rate ([source](https://learn.microsoft.com/copilot/microsoft-365/pay-as-you-go/copilot-capacity-packs)) |
| **Pre-purchase plan** | One-year Azure commitment for Copilot Credit Commit Units (CCCUs). ~6% savings over PAYG. | Varies by tier ([source](https://learn.microsoft.com/azure/cost-management-billing/reservations/copilot-credit-p3)) |

#### 4. Copilot Credit Consumption Rates

Each agent interaction consumes different amounts of Copilot Credits
depending on the features used
([source](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management)):

| Agent Feature | Rate |
|--------------|------|
| Classic (predefined) answer | 1 Copilot Credit |
| Generative answer (AI-generated) | 2 Copilot Credits |
| Agent action (trigger, reasoning, topic transition) | 5 Copilot Credits |
| Tenant graph grounding | 10 Copilot Credits |
| Agent flow actions (per 100) | 13 Copilot Credits |

**For a SharePoint Q&A agent**, each question typically uses a
**generative answer** (2 credits). If tenant graph grounding is enabled,
each question uses **12 credits** (10 + 2).

#### 5. Capacity Enforcement

> *"Enforcement is triggered when a tenant reaches 125% of their prepaid
> capacity."* Custom agents are then **disabled** until capacity is
> increased.
> — [Billing rates and management](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management)

#### 6. F1/F3 Frontline Licences — Copilot Studio for Teams Compatibility

Not all M365 plans include the same Copilot Studio capabilities
([source](https://learn.microsoft.com/microsoft-365/frontline/switch-from-enterprise-to-frontline)):

| Capability | M365 F3 (with Teams) | M365 F1 (with Teams) |
|-----------|---------------------|---------------------|
| **Copilot Studio for Teams** (authoring, limited) | ✅ Yes | ❌ No |
| **Dataverse for Teams** | ✅ Yes | ❌ No |
| **Power Apps for M365** | ✅ Yes | ❌ No |
| **Power Automate for M365** | ✅ Yes | ❌ No |
| **Use published agents** (as end-user) | ✅ Yes | ✅ Yes |

**Important:** "Copilot Studio for Teams" (included with F3) is a
**limited subset** — Teams channel only, no generative orchestration, no
premium connectors, no Power Automate flows, no Bot Framework skills, no
live agent handoff
([source](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing-subscriptions#copilot-studio-for-microsoft-teams-plans)).
For the full Copilot Studio feature set (including the SharePoint Grounding
needed for this use case), you need the **standalone Copilot Studio
subscription** (tenant licence + prepaid Copilot Credit pack).

#### 7. M365 Copilot Licensed Users — Zero-Rated Usage

If a user has a **Microsoft 365 Copilot licence** ($30/user/month), their
agent interactions for classic answers, generative answers, and Graph
tenant grounding are **zero-rated** — no Copilot Credits consumed
([source](https://learn.microsoft.com/microsoft-copilot-studio/billing-licensing)).
This is irrelevant for Frontline Workers (who don't have M365 Copilot).

### Summary: What You Actually Need for Copilot Studio

| Line Item | Required? | Who Pays |
|-----------|-----------|----------|
| Copilot Studio tenant licence (prepaid pack) | ✅ | Organisation |
| Copilot Studio user licence (for makers) | ✅ ($0/user) | Organisation assigns |
| M365 F1/F3 for Frontline Workers | ✅ (already have) | Organisation |
| **Additional end-user licence** | **❌ Not required** | — |
| Copilot Credits (consumption) | ✅ | Organisation (PAYG or prepaid) |

> **Key Insight:** Copilot Studio does **not** require per-user licensing
> for **end users**. But every interaction still costs the organisation
> **Copilot Credits** ($0.01/credit at PAYG). At 2,000 users with 20
> questions/day, that's 2,000 × 20 × 22 × 2 credits = **1,760,000
> Copilot Credits/month = ~$17,600/month at PAYG** (or ~$10,560/month
> with 12 credits per question if using tenant graph grounding, depending
> on configuration).

---

## Cost at Scale (Using Copilot Credit Rates)

> Copilot Studio costs assume generative answers (2 Copilot Credits per
> question, $0.01/credit PAYG). If tenant graph grounding is enabled,
> multiply Copilot Studio costs by ~6× (12 credits/question instead of 2).
> See [billing rates](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management).

### Scenario A: 50 users, ~20 questions/user/day, 22 working days/month

| | Pro-Code | Copilot Studio (PAYG, 2 credits/q) |
|---|---:|---:|
| Usage | ~22,000 questions | 44,000 Copilot Credits |
| Token / credit cost | ~$30 | **$440** |
| Infrastructure | ~$55 | $0 (platform-managed) |
| Tenant licence | $0 | Required (prepaid pack or PAYG) |
| **Monthly total** | **~$85** | **~$440** |

### Scenario B: 500 users, same usage pattern

| | Pro-Code | Copilot Studio (PAYG, 2 credits/q) |
|---|---:|---:|
| Usage | ~220,000 questions | 440,000 Copilot Credits |
| Token / credit cost | ~$300 | **$4,400** |
| Infrastructure | ~$55 | $0 |
| **Monthly total** | **~$355** | **~$4,400** |

### Scenario C: 2,000 users

| | Pro-Code | Copilot Studio (PAYG, 2 credits/q) |
|---|---:|---:|
| Usage | ~880,000 questions | 1,760,000 Copilot Credits |
| Token / credit cost | ~$1,200 | **$17,600** |
| Infrastructure | ~$55 | $0 |
| **Monthly total** | **~$1,255** | **~$17,600** |

> **Note on prepaid packs:** At $250/pack (25,000 credits), the
> organisation would need **~70 packs/month** (~1,760,000 ÷ 25,000) =
> **~$17,500/month**. Prepaid packs provide no discount over PAYG at
> this scale; the pre-purchase plan (1-year Azure commitment) offers
> ~6% savings ([source](https://learn.microsoft.com/azure/cost-management-billing/reservations/copilot-credit-p3)).

At the organisation's scale (2,000 Frontline Workers), the pro-code path is
roughly **14× cheaper** than Copilot Studio PAYG.

---

## What You Trade

| Factor | Pro-Code Advantage | Copilot Studio Advantage |
|--------|-------------------|-------------------------|
| **Cost** | 3–7× cheaper at scale | No infrastructure to manage |
| **Time to build** | Days (first time) | Hours |
| **Maintenance** | You own it — secret rotation, deployments, monitoring | Platform-managed, auto-updates |
| **Flexibility** | Full SDK — any tool, any logic, any UI | Limited to Power Automate actions |
| **Developer dependency** | Needs Python / Azure expertise | Business users can build and iterate |
| **Risk** | Code to maintain, dependencies to update | Platform changes outside your control |

---

## Honest Recommendation

### For most organisations: **Start with Copilot Studio**

If your requirements are:
- SharePoint Q&A chatbot for Frontline Workers
- Per-user security trimming
- Teams delivery
- Fast time-to-value
- No dedicated development team

**Copilot Studio with PAYG billing is the right choice.** It delivers
all core features in hours with zero code. The per-message cost
(~$0.01/message) is reasonable for low-to-moderate usage patterns.

### When pro-code makes sense

| Scenario | Why Pro-Code Wins |
|----------|-------------------|
| **High volume (>50K questions/month)** | Cost savings compound — 5–14× cheaper than Copilot Studio PAYG ([billing rates](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management)) |
| **Large Frontline Worker base (1,000+)** | The absolute dollar savings justify the development investment |
| **Custom tool orchestration** | Need to call internal APIs, databases, or services beyond SharePoint |
| **Multiple frontends** | Need both Teams AND a custom web UI (e.g., existing OpenWebUI deployment) |
| **Full control over prompts & behaviour** | Need precise system prompts, tool-forcing, or custom response formatting |
| **Existing developer team** | Already have Azure/Python expertise — marginal cost to build is low |

### For this specific deployment

The organisation had **2,000 Frontline Workers** already using **OpenWebUI
with Entra ID OIDC login**. Three factors made the pro-code path the
clear winner:

1. **Existing OpenWebUI deployment** — 2,000 users already onboarded.
   Copilot Studio would require migrating everyone to a different chat
   interface. The pro-code pipeline server plugs directly into OpenWebUI
   as an OpenAI-compatible backend — zero user disruption.

2. **Scale** — At 2,000 users with generative answers:
   - Copilot Studio PAYG: ~$17,600/month (1,760,000 Copilot Credits)
   - Pro-code path: ~$1,255/month (AI Foundry tokens + App Service)
   - **Annual savings: ~$196,000**

3. **Per-user security trimming on a custom frontend** — Copilot Studio's
   built-in SharePoint security trimming works via user identity
   ([source](https://learn.microsoft.com/microsoft-copilot-studio/knowledge-add-sharepoint)),
   but only within its own managed channels. The pro-code path achieves
   the same via the `PassthroughCredential` + `SharePointOBO` flow
   inside OpenWebUI — verified working.

**However**, if the organisation had 50 users and no existing infrastructure,
Copilot Studio would have been the obvious right answer — faster to deploy,
cheaper to maintain, and good enough for the use case.

---

## One Sentence

> **Copilot Studio is the right default choice for SharePoint Q&A chatbots.
> The pro-code path earns its place when scale, cost, or custom requirements
> push beyond what a managed platform can efficiently deliver.**

---

## References (MS Learn Citations)

| Topic | Source |
|-------|--------|
| Copilot Studio licensing overview | [billing-licensing](https://learn.microsoft.com/microsoft-copilot-studio/billing-licensing) |
| Author licence requirements | [requirements-licensing](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing) |
| End-user licence (not required) | [requirements-licensing](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing) |
| Copilot Credit billing rates | [requirements-messages-management](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management) |
| PAYG meter ($0.01/credit) | [pay-as-you-go-meters](https://learn.microsoft.com/power-platform/admin/pay-as-you-go-meters) |
| Prepaid packs (25,000 credits/month) | [copilot-capacity-packs](https://learn.microsoft.com/copilot/microsoft-365/pay-as-you-go/copilot-capacity-packs) |
| Pre-purchase plan (~6% savings) | [copilot-credit-p3](https://learn.microsoft.com/azure/cost-management-billing/reservations/copilot-credit-p3) |
| F1/F3 plan capabilities | [switch-from-enterprise-to-frontline](https://learn.microsoft.com/microsoft-365/frontline/switch-from-enterprise-to-frontline) |
| Copilot Studio for Teams (limited) | [requirements-licensing-subscriptions](https://learn.microsoft.com/microsoft-copilot-studio/requirements-licensing-subscriptions) |
| SharePoint knowledge source | [knowledge-add-sharepoint](https://learn.microsoft.com/microsoft-copilot-studio/knowledge-add-sharepoint) |
| SharePoint security trimming FAQ | [security-faq](https://learn.microsoft.com/microsoft-copilot-studio/security-faq) |
| Capacity enforcement (125%) | [requirements-messages-management](https://learn.microsoft.com/microsoft-copilot-studio/requirements-messages-management) |
| M365 Copilot zero-rated usage | [billing-licensing](https://learn.microsoft.com/microsoft-copilot-studio/billing-licensing) |
| Copilot Credits estimator tool | [copilot-studio-estimator](https://microsoft.github.io/copilot-studio-estimator/) |
