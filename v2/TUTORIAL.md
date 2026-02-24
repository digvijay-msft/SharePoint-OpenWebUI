# Tutorial v2 — SharePoint Agent via One-Click Publish

> **Goal**: Build a custom AI agent that answers Frontline Worker questions
> from SharePoint documents — deployed to Teams and Copilot Chat with
> Foundry's built-in publish, no custom infrastructure needed.
>
> **Time**: ~15–30 minutes.
>
> **Prerequisites**: Azure subscription with AI Foundry, M365 tenant with
> SharePoint Online, admin access for PAYG enablement and Teams app approval.

---

## Table of Contents

1.  [Enable Pay-As-You-Go (PAYG) for Copilot Chat](#step-1--enable-pay-as-you-go-payg-for-copilot-chat)
2.  [Create (or Reuse) an Azure AI Foundry Project](#step-2--create-or-reuse-an-azure-ai-foundry-project)
3.  [Deploy a Model](#step-3--deploy-a-model)
4.  [Create the SharePoint Connection](#step-4--create-the-sharepoint-connection)
5.  [Assign RBAC Roles](#step-5--assign-rbac-roles)
6.  [Create the Agent with SharePoint Grounding](#step-6--create-the-agent-with-sharepoint-grounding)
7.  [Test in the Playground](#step-7--test-in-the-playground)
8.  [One-Click Publish to Teams & Copilot](#step-8--one-click-publish-to-teams--copilot)
9.  [Admin Approval in Teams Admin Center](#step-9--admin-approval-in-teams-admin-center)
10. [Test in Microsoft Teams](#step-10--test-in-microsoft-teams)
11. [Test in Microsoft 365 Copilot Chat](#step-11--test-in-microsoft-365-copilot-chat)
12. [Org-Wide Rollout](#step-12--org-wide-rollout)
13. [SDK Testing (Optional)](#step-13--sdk-testing-optional)

---

## Step 1 — Enable Pay-As-You-Go (PAYG) for Copilot Chat

PAYG allows F1/F2/E3 users to access Microsoft 365 Copilot Chat without
a per-seat Copilot licence. Users pay only for the messages they consume
(~$1 per metered message).

### Why This Matters

Without PAYG, only users with a $30/month M365 Copilot licence can use
Copilot Chat. Enabling PAYG opens Copilot Chat to **all licenced M365
users** on a consumption basis — perfect for Frontline Workers who need
occasional access.

### Steps

1. Go to the **[Microsoft 365 Admin Center](https://admin.microsoft.com)**
   → **Billing** → **Purchase services**.
2. Search for **Microsoft 365 Copilot Chat** (pay-as-you-go).
3. Click **Details** → **Start free trial** or **Buy**.
4. Link it to your Azure subscription for billing.
5. Under **Settings** → **Copilot**, confirm that Copilot Chat is enabled
   for the target user groups (e.g., Frontline Workers).

> **Note**: PAYG enablement can take up to 24 hours to propagate across
> the tenant. Plan ahead.

---

## Step 2 — Create (or Reuse) an Azure AI Foundry Project

If you already have an AI Foundry hub and project from v1, you can reuse
them. Otherwise:

### Steps

1. Go to **[Azure AI Foundry](https://ai.azure.com)** → **+ Create project**.
2. Enter a project name (e.g., `sharepoint-frontline`).
3. Select or create a **Hub**:
   - Region: choose one that supports gpt-4.1 (e.g., East US 2, Sweden Central)
   - Resource group: your choice (e.g., `rg-ai`)
4. Click **Create**.
5. Once created, note the **Project endpoint** from the Overview page.

> **Save**: Copy the **Endpoint URL** — you'll need it for SDK testing later.
> It looks like: `https://your-ai-services.services.ai.azure.com/api/projects/your-project`

---

## Step 3 — Deploy a Model

The agent needs a language model for reasoning and response generation.

### Steps

1. In your AI Foundry project, go to **Model catalog** (left sidebar).
2. Search for **gpt-4.1** (or your preferred model).
3. Click **Deploy** → **Deploy to project**.
4. Deployment name: `gpt-4.1` (or your preference).
5. Set token rate limits as appropriate (start with defaults).
6. Click **Deploy**.

> **Tip**: gpt-4.1 gives the best grounding accuracy. gpt-4o-mini is
> cheaper but may skip the SharePoint tool more often.

---

## Step 4 — Create the SharePoint Connection

This is the key piece: a **SharePoint (On-Behalf-Of)** connection that
lets the agent search SharePoint as the signed-in user.

### Steps

1. In your AI Foundry project, go to **Management Center** (gear icon)
   → **Connected resources** → **+ New connection**.
2. Connection type: **SharePoint**.
3. Fill in:

   | Field              | Value                                                      |
   |--------------------|------------------------------------------------------------|
   | **Name**           | `SharePointOBO` (or your preference)                       |
   | **SharePoint URL** | `https://yourtenant.sharepoint.com/sites/YourSite`         |
   | **Authentication** | *On-Behalf-Of (OBO)* — this is the first-party connection  |

4. Click **Create**.

> **Important**: The OBO authentication means the agent acts as the
> signed-in user. Users only see documents they have permission to access.
> No service principal or app secret is needed — this is a first-party
> Microsoft connection.

---

## Step 5 — Assign RBAC Roles

The user (or service principal if using SDK) needs appropriate roles on
the AI Foundry resource.

### Required Roles

| Role                                    | Scope                        | Who                     |
|-----------------------------------------|------------------------------|-------------------------|
| **Azure AI Developer**                  | AI Foundry project           | You (for setup/testing) |
| **Cognitive Services OpenAI User**      | AI Services account          | You (for model access)  |
| **Azure AI User**                       | AI Foundry project           | Every end-user calling the agent via SDK |

### Steps

1. In the **Azure Portal**, navigate to your AI Foundry resource.
2. Go to **Access control (IAM)** → **+ Add role assignment**.
3. Assign the roles listed above to your user account.

> **Teams vs SDK access**:
> - **Teams / Copilot Chat** — The published agent runs under the
>   platform's own identity. End users do **not** need any Azure RBAC
>   role; SharePoint permissions are enforced via the OBO token.
> - **SDK (`AIProjectClient`)** — Each calling identity authenticates
>   directly against AI Foundry. Every user (including Frontline Workers)
>   must have the **Azure AI User** role on the AI Foundry **project**
>   to create threads and invoke the agent.
>
> ```powershell
> # Example: grant Azure AI User to a Frontline Worker
> az role assignment create `
>   --assignee "user@yourtenant.onmicrosoft.com" `
>   --role "Azure AI User" `
>   --scope "/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.CognitiveServices/accounts/<account>/projects/<project>"
> ```

---

## Step 6 — Create the Agent with SharePoint Grounding

### Steps

1. In AI Foundry, go to **Build** → **Agents** (left sidebar).
2. Click **+ New agent**.
3. Configure:

   | Field              | Value                                                             |
   |--------------------|-------------------------------------------------------------------|
   | **Name**           | `SharePoint-Frontline-Agent` (or your preference)                 |
   | **Model**          | Select your gpt-4.1 deployment                                   |
   | **Instructions**   | See below                                                         |

4. Under **Tools**, click **+ Add tool** → **SharePoint Grounding**.
5. Select your `SharePointOBO` connection.
6. Click **Save**.

### Recommended Instructions

```text
You are a helpful assistant for Frontline Workers.

IMPORTANT: You MUST use the sharepoint_grounding tool for EVERY user question.
Always search SharePoint first before responding.

When a user asks any question:
1. ALWAYS call the sharepoint_grounding tool to search for relevant documents.
2. If the tool returns results, answer based on the documents found. Cite document names.
3. If the tool returns no results, respond with:
   "I couldn't find information about that in the documents available to you."

NEVER answer a question without first calling the sharepoint_grounding tool.
Do not use your general knowledge.
```

> **Save**: Note the **Agent ID** (starts with `asst_`) — you'll need it
> for SDK testing.

---

## Step 7 — Test in the Playground

Before publishing, verify the agent works correctly:

1. In the agent blade, click **Test** (or use the Playground panel).
2. Ask: *"What does the AI policy say about academic integrity?"*
3. Verify the response:
   - The **SharePoint Grounding tool** should be invoked (visible in the
     step trace / tool call indicators).
   - The response should cite specific SharePoint documents.
   - If it responds with general knowledge, check your instructions.

4. Try 2–3 more questions to confirm consistent tool invocation.

> **Troubleshooting**: If the tool isn't firing, check that:
> - The SharePoint connection is correctly linked to the agent
> - The connection's SharePoint URL points to a site with content
> - The user you're logged in as has read access to that SharePoint site

---

## Step 8 — One-Click Publish to Teams & Copilot

This is the key v2 advantage — **no App Registration, no Bot Service,
no App Service, no manifest to build**.

### Steps

1. In the agent blade, click **Publish** (top bar).
2. Select **Microsoft Teams & Microsoft 365 Copilot**.
3. Configure the app metadata:

   | Field               | Value                                            |
   |---------------------|--------------------------------------------------|
   | **App name**        | `SharePoint Agent`                               |
   | **Short description** | *Ask questions about company SharePoint documents* |
   | **Icon**            | Upload a 192×192 color icon (optional)           |

4. Click **Publish**.

### What Happens Behind the Scenes

Foundry automatically:
- Creates an **Entra ID App Registration** (managed, no secret to rotate)
- Provisions an **Azure Bot Service** resource
- Generates a **Teams app manifest** (v1.19 with copilotAgents)
- Registers the bot with the **Teams channel**
- Submits the app for **admin approval** in your tenant

You'll see a confirmation with the app's status. The app goes to the
Teams Admin Center for approval.

> **Note**: This replaces Steps 1–7 and Step 12 from the v1 tutorial —
> all done in a single click.

---

## Step 9 — Admin Approval in Teams Admin Center

The auto-generated app needs admin approval before users can access it.

### Steps

1. Go to **[Teams Admin Center](https://admin.teams.microsoft.com)**
   → **Teams apps** → **Manage apps**.
2. Find `SharePoint Agent` (it will show status "Submitted" or "Pending").
3. Click on the app → **Publish** (or **Allow**).
4. The app is now available in the Teams app store under "Built for your org".

> **Timing**: Approval propagation can take up to 24 hours, though it's
> usually much faster (minutes to a few hours).

---

## Step 10 — Test in Microsoft Teams

1. Open **Microsoft Teams**.
2. Go to the **Apps** store (left sidebar) → search for "SharePoint Agent"
   under "Built for your org."
3. Click **Add** to install.
4. Open the bot chat and ask: *"What is the AI Policy?"*
5. Verify:
   - The bot responds with content from your SharePoint site.
   - The response cites document names.
   - A different user sees different results based on their SharePoint
     permissions (OBO working correctly).

---

## Step 11 — Test in Microsoft 365 Copilot Chat

1. Open **[Copilot Chat](https://copilot.microsoft.com)** or the
   **Copilot app in Teams**.
2. Click the **agent picker** (right side of the prompt box).
3. Select **SharePoint Agent**.
4. Ask: *"What does the AI policy say about academic integrity?"*
5. Verify the response is grounded in your SharePoint content.

> **Requirements**: The user needs PAYG enabled (Step 1) or a M365
> Copilot licence. F1/F3 users with PAYG can use this — that's the
> whole point.

---

## Step 12 — Org-Wide Rollout

To push the agent to all Frontline Workers without manual install:

### Steps

1. In **[Teams Admin Center](https://admin.teams.microsoft.com)**
   → **Teams apps** → **Setup policies**.
2. Create a new policy (e.g., `Frontline Worker Apps`) or edit an existing one.
3. Under **Installed apps**, click **+ Add apps** → find **SharePoint Agent**.
4. Under **Pinned apps**, add it to the sidebar.
5. Assign the policy to the relevant user groups (e.g., Frontline Workers
   security group).

> **Propagation**: Policy changes can take up to 24 hours. Users will see
> the app pinned in their Teams sidebar.

---

## Step 13 — SDK Testing (Optional)

For CI/CD pipelines, smoke tests, or programmatic agent management, use
the Python SDK scripts included in this folder.

### Setup

```bash
cd v2
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # Windows
# source .venv/bin/activate       # Linux/macOS
pip install -e .

# Copy env template and fill in your values
Copy-Item .env.example .env
# Edit .env
```

### Run Tests

```bash
# Single query with full step trace
python -m sharepoint_agent.test_agent

# Multi-query smoke test (3 questions, checks tool invocation)
python -m sharepoint_agent.test_agent_multi
```

### Create / Update Agent via SDK

You can also create or update the agent programmatically:

```bash
# Create a new agent (or get existing one)
python -m sharepoint_agent.agent
```

See [v2/src/sharepoint_agent/agent.py](src/sharepoint_agent/agent.py) for
the factory code that uses `SharepointToolDefinition`.

---

## v1 vs v2 — Side-by-Side

| Aspect                     | v1 (root/)                              | v2 (this folder)                          |
|----------------------------|-----------------------------------------|-------------------------------------------|
| **Entra ID App Reg**       | Manual (portal, 4 steps)                | Auto (Foundry Publish)                    |
| **Client Secret**          | Manual creation + rotation              | Managed by platform                       |
| **API Permissions**        | 6+ delegated permissions, admin consent | Built-in (first-party connection)         |
| **Azure Bot Service**      | Manual creation (portal)                | Auto-provisioned                          |
| **OAuth Connection**       | Manual on Bot blade                     | Built-in OBO via SharePoint connection    |
| **App Service**            | Required (bot.py bridge, Python 3.12)   | **Not needed**                            |
| **Teams Manifest**         | Hand-built, sideloaded                  | Auto-generated                            |
| **Deployment**             | 9-step Kudu zipdeploy script            | One click in Foundry portal               |
| **Env vars needed**        | 10+                                     | 4 (SDK testing only)                      |
| **Setup time**             | 60–90 minutes                           | 15–30 minutes                             |
| **Maintenance**            | Secret rotation, App Service monitoring | Minimal (platform-managed)                |

---

## What's Next?

After completing Steps 1–12:

- **Monitor usage** in the M365 Admin Center → Copilot → Usage reports.
- **Track costs** in Azure Cost Management (PAYG consumption).
- **Iterate on instructions** in the Foundry Agents playground — changes
  are live immediately, no redeployment needed.
- **Add more SharePoint sites** by creating additional SharePoint connections
  and attaching them to the agent.
- **Test with F1/F3 accounts** to verify OBO permissions work correctly —
  users should only see documents they have access to.

---

## Troubleshooting

### Agent doesn't appear in Teams after publishing

- Check the Teams Admin Center — the app may be pending approval.
- Propagation can take up to 24 hours.
- Ensure the user is in the correct security group / setup policy.

### Agent doesn't appear in Copilot Chat agent picker

- Verify PAYG is enabled for the user (Step 1).
- The app must be approved in the Teams Admin Center.
- Try refreshing Copilot or signing out and back in.

### Agent responds with general knowledge instead of SharePoint content

- Check the agent instructions (Step 6) — ensure the "ALWAYS use
  sharepoint_grounding" directive is present.
- Verify the SharePoint connection is active in the agent's tools.
- Confirm the SharePoint site has content and the user has read access.

### SharePoint Grounding tool returns no results

- Verify the SharePoint URL in the connection is correct.
- Check that the site has been indexed (new sites may take time).
- Ensure the signed-in user has at least read permissions on the site.
