<#
.SYNOPSIS
    Configure OpenWebUI to use system_oauth auth type for the agent pipeline.

.DESCRIPTION
    After the Docker stack is running and you've signed in as admin,
    this script sets OPENAI_API_CONFIGS.auth_type = "system_oauth" via
    the OpenWebUI Admin API so that each chat request forwards the
    user's Entra OAuth access_token to the pipeline server.

    This only needs to be run ONCE — the setting is persisted in the
    OpenWebUI database.

.PARAMETER Token
    Your OpenWebUI admin JWT (from browser cookies, key: "token").
    If not provided, the script will prompt for it.

.PARAMETER BaseUrl
    OpenWebUI base URL. Default: http://localhost:3000

.EXAMPLE
    .\configure-openwebui.ps1
    # Prompts for the admin JWT token

.EXAMPLE
    .\configure-openwebui.ps1 -Token "eyJhbGc..."
#>

param(
    [string]$Token,
    [string]$BaseUrl = "http://localhost:3000"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ── Prompt for token if not provided ─────────────────────────────────
if (-not $Token) {
    Write-Host ""
    Write-Host "╔═══════════════════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "║  How to get your admin JWT token                         ║" -ForegroundColor Cyan
    Write-Host "╠═══════════════════════════════════════════════════════════╣" -ForegroundColor Cyan
    Write-Host "║                                                           ║" -ForegroundColor Cyan
    Write-Host "║  1. Open $BaseUrl in your browser" -ForegroundColor Cyan -NoNewline; Write-Host "".PadRight(46 - $BaseUrl.Length) -NoNewline; Write-Host "║" -ForegroundColor Cyan
    Write-Host "║  2. Sign in (create a local admin account on first run)  ║" -ForegroundColor Cyan
    Write-Host "║  3. Press F12 to open DevTools                           ║" -ForegroundColor Cyan
    Write-Host "║  4. Go to: Application tab → Cookies → $BaseUrl" -ForegroundColor Cyan -NoNewline; Write-Host "".PadRight(35 - $BaseUrl.Length) -NoNewline; Write-Host "║" -ForegroundColor Cyan
    Write-Host "║  5. Find the cookie named 'token'                        ║" -ForegroundColor Cyan
    Write-Host "║  6. Double-click its Value and copy it (Ctrl+C)          ║" -ForegroundColor Cyan
    Write-Host "║                                                           ║" -ForegroundColor Cyan
    Write-Host "╚═══════════════════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Tip: The first user to sign up becomes the admin." -ForegroundColor DarkGray
    Write-Host "  You can create a local account (email + password) just" -ForegroundColor DarkGray
    Write-Host "  for this step, then use 'Sign in with Microsoft' later." -ForegroundColor DarkGray
    Write-Host ""
    $Token = Read-Host "Paste your admin JWT token"
    if (-not $Token) {
        Write-Host "ERROR: Token is required." -ForegroundColor Red
        exit 1
    }
}

# ── Read current config ──────────────────────────────────────────────
Write-Host ""
Write-Host "[1/3] Reading current OpenAI connection config..." -ForegroundColor Yellow

try {
    $current = Invoke-RestMethod -Uri "$BaseUrl/openai/config" `
        -Method Get `
        -Headers @{ Authorization = "Bearer $Token" } `
        -ContentType "application/json"
} catch {
    Write-Host "ERROR: Failed to read config. Is OpenWebUI running? Is the token valid?" -ForegroundColor Red
    Write-Host "  Detail: $_" -ForegroundColor DarkGray
    exit 1
}

$urls  = $current.OPENAI_API_BASE_URLS
$keys  = $current.OPENAI_API_KEYS
Write-Host "  Current URLs: $($urls -join ', ')" -ForegroundColor DarkGray
Write-Host "  Current auth_type: $($current.OPENAI_API_CONFIGS.'0'.auth_type ?? 'bearer (default)')" -ForegroundColor DarkGray

# ── Check if already configured ──────────────────────────────────────
if ($current.OPENAI_API_CONFIGS.'0'.auth_type -eq "system_oauth") {
    Write-Host ""
    Write-Host "[OK] system_oauth is already configured!" -ForegroundColor Green
    Write-Host "  No changes needed." -ForegroundColor DarkGray
    exit 0
}

# ── Set system_oauth ─────────────────────────────────────────────────
Write-Host ""
Write-Host "[2/3] Setting auth_type = system_oauth..." -ForegroundColor Yellow

$body = @{
    ENABLE_OPENAI_API    = $true
    OPENAI_API_BASE_URLS = @($urls)
    OPENAI_API_KEYS      = @($keys)
    OPENAI_API_CONFIGS   = @{
        "0" = @{
            auth_type = "system_oauth"
        }
    }
} | ConvertTo-Json -Depth 5

try {
    $result = Invoke-RestMethod -Uri "$BaseUrl/openai/config/update" `
        -Method Post `
        -Headers @{ Authorization = "Bearer $Token" } `
        -ContentType "application/json" `
        -Body $body
} catch {
    Write-Host "ERROR: Failed to update config." -ForegroundColor Red
    Write-Host "  Detail: $_" -ForegroundColor DarkGray
    exit 1
}

# ── Verify ───────────────────────────────────────────────────────────
Write-Host ""
Write-Host "[3/3] Verifying..." -ForegroundColor Yellow

$verify = Invoke-RestMethod -Uri "$BaseUrl/openai/config" `
    -Method Get `
    -Headers @{ Authorization = "Bearer $Token" } `
    -ContentType "application/json"

$authType = $verify.OPENAI_API_CONFIGS.'0'.auth_type
if ($authType -eq "system_oauth") {
    Write-Host ""
    Write-Host "SUCCESS: system_oauth configured!" -ForegroundColor Green
    Write-Host ""
    Write-Host "  OpenWebUI will now forward each user's Entra OAuth" -ForegroundColor Cyan
    Write-Host "  access_token to the pipeline server on every chat request." -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Next: Sign in with Entra ID and send a message to" -ForegroundColor DarkGray
    Write-Host "  'SharePoint Agent' to test." -ForegroundColor DarkGray
} else {
    Write-Host "WARNING: Verification shows auth_type = '$authType' (expected 'system_oauth')" -ForegroundColor Red
    Write-Host "  You may need to set it manually via the API." -ForegroundColor DarkGray
    exit 1
}
