<#
.SYNOPSIS
    Creates and configures an Entra ID App Registration for OpenWebUI + SharePoint Agent.

.DESCRIPTION
    This script creates a NEW app registration (separate from other app registrations)
    with the exact permissions needed for:
      1. OpenWebUI OIDC login  (openid, email, profile)
      2. AI Foundry token pass-through  (ai.azure.com/user_impersonation)
      3. SharePoint Grounding via per-user OBO  (handled by AI Foundry)

    Architecture (token pass-through — no OBO in the pipeline)::

        User  --OIDC-->  OpenWebUI  --Bearer token-->  Pipeline  --pass-through-->  AI Foundry
        (aud=ai.azure.com)                                                              |
                                                                              SharePointOBO (single hop)
                                                                                         |
                                                                                Microsoft Graph
                                                                             (user's SP permissions)

    The OIDC scope ``https://ai.azure.com/user_impersonation`` causes Azure AD
    to issue an access_token with ``aud=ai.azure.com`` at login.  The pipeline
    passes this token through to the AI Foundry SDK.  AI Foundry's SharePointOBO
    connection performs a single-hop OBO to Graph, preserving per-user permissions.

    It also:
      - Ensures the service principal exists
      - Grants admin consent with retry logic
      - Writes .env.docker with all required values

    The script is **idempotent** — re-running it will reuse an existing app
    registration with the same display name instead of creating a duplicate.

.PARAMETER AppName
    Display name for the app registration. Default: "SharePoint-OpenWebUI"

.PARAMETER TenantId
    Your Entra tenant ID. Default: reads from MICROSOFT_APP_TENANT_ID env var,
    or prompts interactively.

.PARAMETER Endpoint
    Your AI Foundry project endpoint URL. Default: reads from AGENT_ENDPOINT
    env var, or prompts interactively.

.PARAMETER AgentId
    Your AI Foundry Agent ID (asst_…). Default: reads from AGENT_ID
    env var, or prompts interactively.

.EXAMPLE
    .\setup-entra-app.ps1
    # Prompts for Tenant ID, Endpoint, and Agent ID interactively

.EXAMPLE
    .\setup-entra-app.ps1 -TenantId "<your-tenant-id>" -Endpoint "https://<your-endpoint>.openai.azure.com" -AgentId "asst_<your-agent-id>"
#>

param(
    [string]$AppName = "SharePoint-OpenWebUI",
    [string]$TenantId = $env:MICROSOFT_APP_TENANT_ID,
    [string]$Endpoint = $env:AGENT_ENDPOINT,
    [string]$AgentId = $env:AGENT_ID
)

$ErrorActionPreference = "Stop"

# ── Helpers ─────────────────────────────────────────────────────────

function Assert-AzSuccess {
    <#
    .SYNOPSIS  Checks $LASTEXITCODE after an az CLI call and throws on failure.
    #>
    param([string]$StepName)
    if ($LASTEXITCODE -ne 0) {
        throw "az CLI failed at step '$StepName' (exit code $LASTEXITCODE). See the output above for details."
    }
}

function Write-Step  { param([string]$Num, [string]$Text) Write-Host ""; Write-Host "[$Num] $Text" -ForegroundColor Green }
function Write-Detail{ param([string]$Text) Write-Host "  $Text" -ForegroundColor Gray }
function Write-Ok    { param([string]$Text) Write-Host "  ✓ $Text" -ForegroundColor DarkGreen }
function Write-Warn  { param([string]$Text) Write-Host "  ⚠ $Text" -ForegroundColor Yellow }
function Write-Err   { param([string]$Text) Write-Host "  ✗ $Text" -ForegroundColor Red }

$warnings = [System.Collections.Generic.List[string]]::new()   # Collected for the final summary

# ── Resolve Tenant ──────────────────────────────────────────────────

if (-not $TenantId) {
    Write-Host ""
    Write-Host "  Your Entra tenant ID (Azure portal → Entra ID → Overview → Tenant ID)" -ForegroundColor Cyan
    $TenantId = Read-Host "  Tenant ID"
    if (-not $TenantId) {
        Write-Err "Tenant ID is required."
        exit 1
    }
}

# ── Resolve AI Foundry settings ─────────────────────────────────────

if (-not $Endpoint) {
    Write-Host ""
    Write-Host "  Your AI Foundry project endpoint" -ForegroundColor Cyan
    Write-Host "  (Azure portal → AI Foundry → your project → Overview → Endpoint)" -ForegroundColor Gray
    $Endpoint = Read-Host "  Endpoint (e.g. https://<name>.services.ai.azure.com/api/projects/<proj>)"
    if (-not $Endpoint) {
        Write-Err "AI Foundry endpoint is required."
        exit 1
    }
}

if (-not $AgentId) {
    Write-Host ""
    Write-Host "  Your AI Foundry Agent ID" -ForegroundColor Cyan
    Write-Host "  (AI Foundry portal → Agents → your agent → Agent ID)" -ForegroundColor Gray
    $AgentId = Read-Host "  Agent ID (e.g. asst_xxxxx)"
    if (-not $AgentId) {
        Write-Err "Agent ID is required."
        exit 1
    }
}

Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host "  Entra App Registration: $AppName"                         -ForegroundColor Cyan
Write-Host "  Tenant:   $TenantId"                                      -ForegroundColor Cyan
Write-Host "  Endpoint: $Endpoint"                                      -ForegroundColor Cyan
Write-Host "  Agent:    $AgentId"                                       -ForegroundColor Cyan
Write-Host "═══════════════════════════════════════════════════════════" -ForegroundColor Cyan

# ── Step 1: Prerequisite — Azure CLI installed & logged in ──────────

Write-Step "1/6" "Checking Azure CLI..."

$azCmd = Get-Command az -ErrorAction SilentlyContinue
if (-not $azCmd) {
    Write-Err "Azure CLI (az) is not installed or not on PATH."
    Write-Host ""
    Write-Host "  Install it from: https://aka.ms/installazurecliwindows" -ForegroundColor White
    Write-Host "  Then re-run this script." -ForegroundColor White
    exit 1
}
Write-Detail "az CLI found at: $($azCmd.Source)"

$accountJson = az account show -o json 2>$null
if ($LASTEXITCODE -ne 0 -or -not $accountJson) {
    Write-Warn "Not logged in. Running 'az login --tenant $TenantId'..."
    az login --tenant $TenantId --output none
    Assert-AzSuccess "az login"
    $accountJson = az account show -o json
    Assert-AzSuccess "az account show"
}
$account = $accountJson | ConvertFrom-Json
Write-Ok "Logged in: $($account.user.name) | subscription: $($account.name) | tenant: $($account.tenantId)"

if ($account.tenantId -ne $TenantId) {
    Write-Warn "Current tenant ($($account.tenantId)) differs from target ($TenantId)."
    Write-Detail "Switching tenant..."
    az login --tenant $TenantId --output none
    Assert-AzSuccess "az login (switch tenant)"
}

# ── Step 2: Create (or reuse) App Registration ─────────────────────

Write-Step "2/6" "App registration '$AppName'..."

$redirectUris = @(
    "http://localhost:3000/oauth/oidc/callback"
    "http://localhost:8080/oauth/oidc/callback"
    "http://localhost:3000/oauth/microsoft/callback"
    "http://localhost:8080/oauth/microsoft/callback"
)

# Idempotency: check if the app already exists
$existingJson = az ad app list --display-name $AppName --query "[?displayName=='$AppName'].{appId:appId, id:id}" -o json 2>$null
$existing = $existingJson | ConvertFrom-Json

if ($existing -and $existing.Count -gt 0) {
    $clientId = $existing[0].appId
    $objectId = $existing[0].id
    Write-Ok "Reusing existing app registration (Client ID: $clientId)"

    # Ensure redirect URIs and token settings are up-to-date
    az ad app update --id $objectId `
        --web-redirect-uris $redirectUris `
        --enable-id-token-issuance true `
        --enable-access-token-issuance true `
        --output none 2>&1
    Assert-AzSuccess "update existing app"
} else {
    $createJson = az ad app create `
        --display-name $AppName `
        --sign-in-audience "AzureADMyOrg" `
        --web-redirect-uris $redirectUris `
        --enable-id-token-issuance true `
        --enable-access-token-issuance true `
        --query "{appId:appId, id:id}" `
        -o json 2>$null
    Assert-AzSuccess "az ad app create"
    $created = $createJson | ConvertFrom-Json
    $clientId = $created.appId
    $objectId = $created.id
    Write-Ok "Created new app (Client ID: $clientId)"
}

Write-Detail "Object ID: $objectId"

# ── Step 3: Client Secret ──────────────────────────────────────────

Write-Step "3/6" "Creating client secret..."

# Use 'credential reset --append' to avoid wiping existing creds when
# the app already existed.  Fall back to plain 'reset' for older az versions.
#
# NOTE: az outputs a WARNING about credential protection to stderr.
# We must NOT merge stderr into the capture variable (no 2>&1 on the
# JSON-producing call) so ConvertFrom-Json only sees clean JSON.

$secretRaw = $null
$secretRaw = az ad app credential reset `
    --id $objectId `
    --display-name "openwebui-secret" `
    --years 1 `
    --append `
    --query "{password:password}" `
    -o json 2>$null

if ($LASTEXITCODE -ne 0 -or -not $secretRaw) {
    # --append may not exist in older CLI versions; retry without it
    Write-Detail "Retrying without --append (older az CLI)..."
    $secretRaw = az ad app credential reset `
        --id $objectId `
        --display-name "openwebui-secret" `
        --years 1 `
        --query "{password:password}" `
        -o json 2>$null
    Assert-AzSuccess "az ad app credential reset"
}

$secretParsed = $secretRaw | ConvertFrom-Json
$clientSecret  = $secretParsed.password
if (-not $clientSecret) {
    Write-Err "Failed to retrieve client secret from az output."
    Write-Host "  Raw output: $secretRaw" -ForegroundColor Red
    exit 1
}
Write-Ok "Secret created (expires in 1 year)"

# ── Step 4: API Permissions (delegated) ─────────────────────────────

Write-Step "4/6" "Adding delegated API permissions..."

# ── 4a: Microsoft Graph permissions ──
$graphPerms = [ordered]@{
    "e1fe6dd8-ba31-4d61-89e7-88639da4683d" = "User.Read"
    "205e70e5-aba6-4c52-a976-6d2d46c48043" = "Sites.Read.All"
    "df85f4d6-205c-4ac5-a5ea-6bf408dba283" = "Files.Read.All"
    "7427e0e9-2fba-42fe-b0c0-848c9e6a8182" = "offline_access"
    "37f7f235-527c-4136-accd-4a02d197296e" = "openid"
    "14dad69e-099b-42c9-810b-d002981feec1" = "profile"
    "64a6cdd6-aab1-4aaf-94b8-3cc8405e90d0" = "email"
}

$graphFailed = @()
foreach ($entry in $graphPerms.GetEnumerator()) {
    az ad app permission add --id $objectId `
        --api "00000003-0000-0000-c000-000000000000" `
        --api-permissions "$($entry.Key)=Scope" `
        --output none 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { $graphFailed += $entry.Value }
}

if ($graphFailed.Count -eq 0) {
    Write-Ok "Graph: $($graphPerms.Values -join ', ')"
} else {
    Write-Warn "Some Graph permissions failed to add: $($graphFailed -join ', ')"
    Write-Detail "These may already exist (which is fine) or you may need to add them manually."
    $warnings.Add("Graph permissions that may need manual review: $($graphFailed -join ', ')")
}

# ── 4b: Cognitive Services — user_impersonation ──
#   Required for Azure AI Services / AI Foundry backend.
#   The CogSvc first-party app ID varies across tenants/clouds.
#   We DISCOVER the correct one dynamically by looking up the SP that owns
#   the https://cognitiveservices.azure.com identifier URI.

# First: clean up any stale wrong-appId CogSvc permissions that block consent
$staleAppId = "7d4f4366-3c01-4a77-8da3-319b5dd8f05c"
$currentResources = az ad app permission list --id $objectId --query "[].resourceAppId" -o json 2>$null | ConvertFrom-Json
if ($currentResources -contains $staleAppId) {
    Write-Detail "Removing stale CogSvc permission ($staleAppId — wrong appId for this tenant)..."
    az ad app permission delete --id $objectId --api $staleAppId --output none 2>&1 | Out-Null
    Start-Sleep -Seconds 3
}

# Discover the real CogSvc SP in this tenant
Write-Detail "Discovering Cognitive Services service principal..."
$cogSvcSp = az ad sp list --all `
    --filter "displayName eq 'Microsoft Cognitive Services'" `
    --query "[?servicePrincipalNames[?contains(@,'cognitiveservices.azure.com')]].{appId:appId, displayName:displayName}" `
    -o json 2>$null | ConvertFrom-Json

$hasCogSvc = $false
if ($cogSvcSp -and $cogSvcSp.Count -gt 0) {
    $cogSvcAppId = $cogSvcSp[0].appId
    Write-Ok "Found CogSvc SP: $($cogSvcSp[0].displayName) (appId: $cogSvcAppId)"

    # Get the user_impersonation scope ID
    $cogSvcScopeId = az ad sp show --id $cogSvcAppId `
        --query "oauth2PermissionScopes[?value=='user_impersonation'].id | [0]" -o tsv 2>$null
    if ($cogSvcScopeId) {
        # Remove stale permission if it pointed to the same (correct) appId but needs refresh
        if ($currentResources -contains $cogSvcAppId) {
            az ad app permission delete --id $objectId --api $cogSvcAppId --output none 2>&1 | Out-Null
            Start-Sleep -Seconds 2
        }
        az ad app permission add --id $objectId `
            --api $cogSvcAppId `
            --api-permissions "$cogSvcScopeId=Scope" `
            --output none 2>&1 | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Ok "Cognitive Services: user_impersonation (appId: $cogSvcAppId)"
            $hasCogSvc = $true
        } else {
            Write-Warn "Could not add Cognitive Services permission"
            $warnings.Add("Cognitive Services permission not added. Add it manually in the portal.")
        }
    } else {
        Write-Warn "user_impersonation scope not found on CogSvc SP"
        $warnings.Add("CogSvc user_impersonation scope not found")
    }
} else {
    Write-Warn "Cognitive Services SP not found in tenant."
    Write-Detail "This means no Azure AI Services resource has been provisioned."
    Write-Detail "Deploy an Azure AI Services resource first."
    $warnings.Add("Cognitive Services SP not found — deploy an Azure AI Services resource, then re-run this script")
}

# ── 4c: AI Foundry (Azure Machine Learning Services) — user_impersonation ──
#   The OIDC scope https://ai.azure.com/user_impersonation requests
#   delegated access to AI Foundry.  This permission must be declared
#   on the app registration so Azure AD can issue the token.

Write-Detail "Adding AI Foundry (Azure Machine Learning Services) permission..."
$aiFoundryAppId = "18a66f5f-dbdf-4c17-9dd7-1634712a9cbe"
$aiFoundryScopeId = az ad sp show --id $aiFoundryAppId `
    --query "oauth2PermissionScopes[?value=='user_impersonation'].id | [0]" -o tsv 2>$null

if ($aiFoundryScopeId) {
    az ad app permission add --id $objectId `
        --api $aiFoundryAppId `
        --api-permissions "$aiFoundryScopeId=Scope" `
        --output none 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "AI Foundry: user_impersonation (appId: $aiFoundryAppId)"
    } else {
        Write-Warn "Could not add AI Foundry permission (may already exist)"
    }
} else {
    Write-Warn "AI Foundry SP not found in tenant."
    Write-Detail "Ensure Azure Machine Learning Services SP is provisioned."
    $warnings.Add("AI Foundry permission not added — add user_impersonation for appId $aiFoundryAppId manually")
}

# ── Step 5: Ensure Service Principal & Grant Admin Consent ─────────

Write-Step "5/6" "Granting admin consent..."
Write-Detail "Requires Global Admin or Privileged Role Administrator"

# 5a: Ensure a service principal exists for this app.
#     admin-consent requires the SP; 'az ad sp create' is idempotent-safe
#     (returns exit 0 if it already exists, or creates it).
Write-Detail "Ensuring service principal exists for $clientId..."
$spCheck = az ad sp show --id $clientId --query "appId" -o tsv 2>$null
if ($LASTEXITCODE -ne 0 -or -not $spCheck) {
    az ad sp create --id $clientId --output none 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "Service principal created"
        Start-Sleep -Seconds 5   # Allow propagation
    } else {
        Write-Warn "Could not create service principal — admin consent may fail"
        $warnings.Add("Service principal creation failed — create it manually in the portal")
    }
} else {
    Write-Ok "Service principal already exists"
}

# 5b: Grant admin consent for all permissions.
$consentOk = $false
$maxRetries = 2
for ($attempt = 1; $attempt -le $maxRetries; $attempt++) {
    az ad app permission admin-consent --id $objectId --output none 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        Write-Ok "Admin consent granted for all permissions"
        $consentOk = $true
        break
    }
    if ($attempt -lt $maxRetries) {
        Write-Warn "Admin consent attempt $attempt failed — retrying in 5s..."
        Start-Sleep -Seconds 5
    }
}

if (-not $consentOk) {
    Write-Warn "Could not auto-grant admin consent after $maxRetries attempts."
    Write-Host ""
    Write-Host "  An admin must visit this URL to grant consent:" -ForegroundColor White
    Write-Host "  https://login.microsoftonline.com/$TenantId/adminconsent?client_id=$clientId" -ForegroundColor Cyan
    Write-Host ""
    $warnings.Add("Admin consent not granted — an admin must visit the consent URL")
}

# ── Step 6: Verify & Write .env.docker ─────────────────────────

Write-Step "6/6" "Verification & output..."

# Final verification: check the three critical properties
$finalApp = az ad app show --id $objectId `
    --query "{appId:appId, permsCount:length(requiredResourceAccess), permApis:requiredResourceAccess[].resourceAppId}" `
    -o json 2>$null | ConvertFrom-Json

$hasAiFoundryPerm = $finalApp.permApis -contains "18a66f5f-dbdf-4c17-9dd7-1634712a9cbe"

$checks = @(
    @{ Name = "Client ID";        Ok = [bool]$clientId;                               Detail = $clientId }
    @{ Name = "Client Secret";    Ok = [bool]$clientSecret;                            Detail = if($clientSecret){"(hidden)"} else {"MISSING"} }
    @{ Name = "API permissions";  Ok = $finalApp.permsCount -gt 0;                     Detail = "$($finalApp.permsCount) resource(s)" }
    @{ Name = "AI Foundry perm";  Ok = $hasAiFoundryPerm;                              Detail = if($hasAiFoundryPerm){"user_impersonation"} else {"MISSING"} }
    @{ Name = "Admin consent";    Ok = $consentOk;                                     Detail = if($consentOk){"granted"} else {"PENDING"} }
)

Write-Host ""
foreach ($c in $checks) {
    if ($c.Ok) { Write-Ok "$($c.Name): $($c.Detail)" }
    else       { Write-Err "$($c.Name): $($c.Detail)" }
}

# ── Write .env.docker ──
$envFile = Join-Path $PSScriptRoot ".env.docker"
$envContent = @"
# ─────────────────────────────────────────────────────────────────────
# Auto-generated by setup-entra-app.ps1 on $(Get-Date -Format "yyyy-MM-dd HH:mm")
# ─────────────────────────────────────────────────────────────────────

# ── Entra ID ────────────────────────────────────────────────────────
MICROSOFT_APP_TENANT_ID=$TenantId
OPENWEBUI_CLIENT_ID=$clientId
OPENWEBUI_CLIENT_SECRET=$clientSecret

# ── Azure AI Foundry ────────────────────────────────────────────────
AGENT_ENDPOINT=$Endpoint
AGENT_ID=$AgentId

# ── Pipeline ────────────────────────────────────────────────────────
PIPELINE_API_KEY=change-me-$(Get-Random -Minimum 100000 -Maximum 999999)
PIPELINE_PORT=9099
"@
# Write without BOM (compatible with Docker / Linux containers)
[System.IO.File]::WriteAllText($envFile, $envContent, (New-Object System.Text.UTF8Encoding $false))
Write-Ok ".env.docker → $envFile"

# ── Final summary ──

Write-Host ""
Write-Host "═══════════════════════════════════════════════════════════" -ForegroundColor Cyan
if ($warnings.Count -eq 0) {
    Write-Host "  ✓ DONE — All steps completed successfully"                -ForegroundColor Green
} else {
    Write-Host "  DONE — Completed with $($warnings.Count) warning(s)"     -ForegroundColor Yellow
}
Write-Host "═══════════════════════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""
Write-Host "  App Name     : $AppName"     -ForegroundColor White
Write-Host "  Client ID    : $clientId"    -ForegroundColor White
Write-Host "  Tenant ID    : $TenantId"    -ForegroundColor White
Write-Host "  Endpoint     : $Endpoint"    -ForegroundColor White
Write-Host "  Agent ID     : $AgentId"     -ForegroundColor White
Write-Host ""
Write-Host "  Redirect URIs:" -ForegroundColor Gray
foreach ($uri in $redirectUris) { Write-Host "    $uri" -ForegroundColor Gray }

if ($warnings.Count -gt 0) {
    Write-Host ""
    Write-Host "  Warnings:" -ForegroundColor Yellow
    foreach ($w in $warnings) { Write-Host "    • $w" -ForegroundColor Yellow }
}

Write-Host ""
Write-Host "  Next steps:" -ForegroundColor White
Write-Host "    1. docker compose --env-file .env.docker up --build" -ForegroundColor White
Write-Host "    2. Open http://localhost:3000" -ForegroundColor White
Write-Host "    3. Sign in with Microsoft → select 'SharePoint Agent'" -ForegroundColor White
Write-Host ""
