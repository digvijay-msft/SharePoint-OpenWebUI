<#
.SYNOPSIS
    Deploy the SharePoint Agent bot to Azure App Service.

.DESCRIPTION
    End-to-end deployment script:

    1. Creates (or reuses) a Linux App Service Plan (F1 Free tier).
    2. Creates a Web App running Python 3.12.
    3. Enables Oryx remote build (SCM_DO_BUILD_DURING_DEPLOYMENT).
    4. Sets all required app settings from .env.
    5. Builds a flat deployment zip (sharepoint_agent/ at root + requirements.txt).
    6. Deploys via Kudu zipdeploy (triggers Oryx pip install).
    7. Enables system-assigned Managed Identity on the Web App.
    8. Grants the Managed Identity "Cognitive Services User" on the AI Foundry resource.
    9. Updates the Azure Bot messaging endpoint.

    NOTE: The deploy uses the Kudu /api/zipdeploy endpoint (bearer-token auth)
    rather than `az webapp deploy --type zip` (OneDeploy).  OneDeploy does
    NOT trigger the Oryx build pipeline, so pip dependencies would not be
    installed and the app would fail to start with ModuleNotFoundError.

.PARAMETER AppName
    The App Service name (must be globally unique). Default: sharepoint-agent-bot

.PARAMETER ResourceGroup
    Azure resource group. Default: from .env or <your-resource-group>

.PARAMETER Location
    Azure region. Default: swedencentral

.PARAMETER BotName
    The Azure Bot resource name. Default: sharepoint-copilot-bot

.EXAMPLE
    .\scripts\deploy-appservice.ps1
    .\scripts\deploy-appservice.ps1 -AppName "my-agent-bot" -ResourceGroup "my-rg"
#>
param(
    [string]$AppName = "sharepoint-agent-bot",
    [string]$ResourceGroup,
    [string]$Location = "swedencentral",
    [string]$BotName = "sharepoint-copilot-bot"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# ── Load .env ───────────────────────────────────────────────────────
$envFile = Join-Path $root ".env"
$envVars = @{}
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*([A-Z_][A-Z0-9_]*)\s*=\s*(.+)') {
            $envVars[$matches[1]] = $matches[2].Trim('"', "'", ' ')
        }
    }
}

if (-not $ResourceGroup) {
    $ResourceGroup = $envVars["AZURE_RESOURCE_GROUP"]
    if (-not $ResourceGroup) { $ResourceGroup = "<your-resource-group>" }
}

$appId       = $envVars["MICROSOFT_APP_ID"]
$appPassword = $envVars["MICROSOFT_APP_PASSWORD"]
$tenantId    = $envVars["MICROSOFT_APP_TENANT_ID"]
$endpoint    = $envVars["AGENT_ENDPOINT"]
$agentId     = $envVars["AGENT_ID"]
$subId       = $envVars["AZURE_SUBSCRIPTION_ID"]
$aiAccount   = $envVars["AI_SERVICES_ACCOUNT"]
$aiProject   = $envVars["AI_FOUNDRY_PROJECT"]
$spConn      = $envVars["SHAREPOINT_CONNECTION_NAME"]

if (-not $appId -or -not $appPassword) {
    Write-Error "MICROSOFT_APP_ID and MICROSOFT_APP_PASSWORD must be set in .env"
    exit 1
}

Write-Host "=== SharePoint Agent — Azure App Service Deployment ==="
Write-Host "App Service : $AppName"
Write-Host "Resource Group: $ResourceGroup"
Write-Host "Location    : $Location"
Write-Host "Bot Name    : $BotName"
Write-Host ""

# ── 1. Create App Service Plan (Free tier) ──────────────────────────
$planName = "${AppName}-plan"
Write-Host "[1/9] Creating App Service Plan: $planName (F1 Free) ..."
az appservice plan create `
    --name $planName `
    --resource-group $ResourceGroup `
    --location $Location `
    --sku F1 `
    --is-linux `
    --output none 2>&1

# ── 2. Create Web App ──────────────────────────────────────────────
Write-Host "[2/9] Creating Web App: $AppName (Python 3.12) ..."
az webapp create `
    --name $AppName `
    --resource-group $ResourceGroup `
    --plan $planName `
    --runtime "PYTHON:3.12" `
    --output none 2>&1

# Set startup command
az webapp config set `
    --name $AppName `
    --resource-group $ResourceGroup `
    --startup-file "python -m sharepoint_agent.app" `
    --output none 2>&1

# ── 3. Enforce HTTPS-only & enable remote build ────────────────────
Write-Host "[3/9] Enforcing HTTPS-only & enabling Oryx remote-build ..."
az webapp update `
    --name $AppName `
    --resource-group $ResourceGroup `
    --https-only true `
    --output none 2>&1

az webapp config appsettings set `
    --name $AppName `
    --resource-group $ResourceGroup `
    --settings SCM_DO_BUILD_DURING_DEPLOYMENT=true `
    --output none 2>&1

# ── 4. Configure app settings ──────────────────────────────────────
Write-Host "[4/9] Setting app configuration ..."
$settings = @(
    "MICROSOFT_APP_ID=$appId",
    "MICROSOFT_APP_PASSWORD=$appPassword",
    "PORT=8000"
)
if ($tenantId)  { $settings += "MICROSOFT_APP_TENANT_ID=$tenantId" }
if ($endpoint)  { $settings += "AGENT_ENDPOINT=$endpoint" }
if ($agentId)   { $settings += "AGENT_ID=$agentId" }
if ($subId)     { $settings += "AZURE_SUBSCRIPTION_ID=$subId" }
if ($ResourceGroup) { $settings += "AZURE_RESOURCE_GROUP=$ResourceGroup" }
if ($aiAccount) { $settings += "AI_SERVICES_ACCOUNT=$aiAccount" }
if ($aiProject) { $settings += "AI_FOUNDRY_PROJECT=$aiProject" }
if ($spConn)    { $settings += "SHAREPOINT_CONNECTION_NAME=$spConn" }

az webapp config appsettings set `
    --name $AppName `
    --resource-group $ResourceGroup `
    --settings @settings `
    --output none 2>&1

# ── 5. Build FLAT deployment zip ────────────────────────────────────
# IMPORTANT: The package directory (sharepoint_agent/) must sit at the
# zip root — NOT under src/.  App Service runs "python -m sharepoint_agent.app"
# from /home/site/wwwroot, so the module must be importable from there.
# We also write an explicit requirements.txt (not "-e .") because App
# Service Oryx reads this file to pip-install dependencies.
Write-Host "[5/9] Building flat deployment zip ..."

$staging = Join-Path $env:TEMP "sp-agent-deploy"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item $staging -ItemType Directory | Out-Null

# Copy the package directory (flat — no src/ wrapper)
Copy-Item -Recurse (Join-Path $root "src\sharepoint_agent") (Join-Path $staging "sharepoint_agent")

# Use requirements.txt from root if it exists, else generate one
$reqPath = Join-Path $root "requirements.txt"
if (Test-Path $reqPath) {
    Copy-Item $reqPath (Join-Path $staging "requirements.txt")
} else {
    @"
# Auto-generated for App Service deployment
azure-ai-projects>=1.0.0b11
azure-ai-agents>=1.0.0
azure-identity>=1.20.0
python-dotenv>=1.0.1
aiohttp>=3.9,<4
botbuilder-core>=4.15,<5
botbuilder-integration-aiohttp>=4.15,<5
"@ | Set-Content (Join-Path $staging "requirements.txt") -Encoding UTF8
}

$zipPath = Join-Path $env:TEMP "sp-agent-deploy.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath

# ── 6. Deploy via Kudu zipdeploy (triggers Oryx build) ─────────────
# NOTE: We use the Kudu /api/zipdeploy endpoint — NOT `az webapp deploy`.
# `az webapp deploy --type zip` uses OneDeploy which does NOT trigger
# the Oryx build pipeline, so pip dependencies would not be installed.
Write-Host "[6/9] Deploying via Kudu zipdeploy (this triggers Oryx build) ..."
Write-Host "      On F1 Free tier, the Oryx build takes ~2-4 minutes."

$token = (az account get-access-token --query accessToken -o tsv)
$kuduUrl = "https://${AppName}.scm.azurewebsites.net/api/zipdeploy"

Invoke-WebRequest `
    -Uri $kuduUrl `
    -Method PUT `
    -Headers @{ Authorization = "Bearer $token" } `
    -InFile $zipPath `
    -ContentType "application/zip" `
    -UseBasicParsing | Out-Null

Remove-Item $staging -Recurse -Force
Remove-Item $zipPath -Force

# ── 7. Enable Managed Identity ─────────────────────────────────────
Write-Host "[7/9] Enabling system-assigned Managed Identity ..."
$identity = az webapp identity assign `
    --name $AppName `
    --resource-group $ResourceGroup `
    --query principalId -o tsv 2>&1

if ($identity) {
    Write-Host "      Managed Identity principal: $identity"
    # Grant "Cognitive Services User" on the AI Foundry / AI Services account
    if ($aiAccount) {
        Write-Host "      Assigning 'Cognitive Services User' role on $aiAccount ..."
        $aiResourceId = "/subscriptions/${subId}/resourceGroups/${ResourceGroup}/providers/Microsoft.CognitiveServices/accounts/${aiAccount}"
        az role assignment create `
            --assignee $identity `
            --role "Cognitive Services User" `
            --scope $aiResourceId `
            --output none 2>&1
    }
}

# ── 8. Wait for the app to become healthy ───────────────────────────
Write-Host "[8/9] Waiting for app to start (Oryx build may be running) ..."
$healthUrl = "https://${AppName}.azurewebsites.net"
$maxRetries = 20
$retryDelay = 15  # seconds

for ($i = 1; $i -le $maxRetries; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 10
        if ($resp.StatusCode -eq 200) {
            Write-Host "      Health check passed (HTTP 200) after $($i * $retryDelay)s"
            break
        }
    } catch {
        Write-Host "      Attempt $i/$maxRetries - not ready yet, retrying in ${retryDelay}s ..."
        Start-Sleep -Seconds $retryDelay
    }
}

# ── 9. Update Bot messaging endpoint ───────────────────────────────
$botEndpoint = "https://${AppName}.azurewebsites.net/api/messages"
Write-Host "[9/9] Setting Bot messaging endpoint: $botEndpoint ..."
az bot update `
    --name $BotName `
    --resource-group $ResourceGroup `
    --endpoint $botEndpoint `
    --output none 2>&1

Write-Host ""
Write-Host "=== Deployment Complete ==="
Write-Host "Web App URL       : https://${AppName}.azurewebsites.net"
Write-Host "Messaging endpoint: $botEndpoint"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Verify health : Invoke-WebRequest https://${AppName}.azurewebsites.net"
Write-Host "  2. Check logs    : az webapp log tail -n $AppName -g $ResourceGroup"
Write-Host "  3. Test in Teams : open your SharePoint Agent app and send a question"
Write-Host ""
Write-Host "Troubleshooting:"
Write-Host "  - If the app returns 503, the Oryx build may still be running."
Write-Host "    Wait 2-4 min and retry, or check build logs in Kudu (Advanced Tools)."
Write-Host "  - If you see ModuleNotFoundError, ensure the zip has sharepoint_agent/"
Write-Host "    at the root (not under src/) and requirements.txt lists all deps."
Write-Host "  - Stream live logs:  az webapp log tail -n $AppName -g $ResourceGroup"
