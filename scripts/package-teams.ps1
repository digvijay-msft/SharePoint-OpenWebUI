<#
.SYNOPSIS
    Packages the Teams app manifest into a .zip ready for sideloading or
    uploading to the Teams Admin Center / Microsoft 365 Admin Center.

.DESCRIPTION
    1. Reads the Microsoft App ID from .env or prompts for it.
    2. Stamps the manifest.json template with the real App ID.
    3. Bundles manifest.json + declarativeAgent.json + icons into
       teams/SharePointAgent.zip.

    The resulting package works as BOTH:
    - A standalone Teams bot (personal / team / group chat)
    - A declarative agent in Microsoft 365 Copilot Chat

.EXAMPLE
    .\scripts\package-teams.ps1
    .\scripts\package-teams.ps1 -AppId "<your-client-id>"
#>
param(
    [string]$AppId
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $root) { $root = (Get-Location).Path }
$teamsDir = Join-Path $root "teams"

# ── Resolve App ID ──────────────────────────────────────────────────
if (-not $AppId) {
    # Try .env
    $envFile = Join-Path $root ".env"
    if (Test-Path $envFile) {
        $match = Select-String -Path $envFile -Pattern '^\s*MICROSOFT_APP_ID\s*=\s*(.+)' | Select-Object -First 1
        if ($match) { $AppId = $match.Matches.Groups[1].Value.Trim('"', "'", ' ') }
    }
}
if (-not $AppId) {
    $AppId = Read-Host "Enter your Microsoft App (client) ID"
}
if (-not $AppId -or $AppId -eq "{{MICROSOFT_APP_ID}}") {
    Write-Error "A valid Microsoft App ID is required. Pass -AppId or set MICROSOFT_APP_ID in .env"
    exit 1
}

Write-Host "App ID : $AppId"

# ── Stamp manifest ──────────────────────────────────────────────────
$template = Get-Content (Join-Path $teamsDir "manifest.json") -Raw
$stamped  = $template -replace '\{\{MICROSOFT_APP_ID\}\}', $AppId

$staging = Join-Path $teamsDir "_staging"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item $staging -ItemType Directory | Out-Null

$stamped | Set-Content (Join-Path $staging "manifest.json") -Encoding UTF8
Copy-Item (Join-Path $teamsDir "declarativeAgent.json") (Join-Path $staging "declarativeAgent.json")
Copy-Item (Join-Path $teamsDir "color.png")   (Join-Path $staging "color.png")
Copy-Item (Join-Path $teamsDir "outline.png") (Join-Path $staging "outline.png")

# ── Create zip ──────────────────────────────────────────────────────
$zipPath = Join-Path $teamsDir "SharePointAgent.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath
Remove-Item $staging -Recurse -Force

Write-Host ""
Write-Host "Teams app package created: $zipPath"
Write-Host "  Contains: manifest.json, declarativeAgent.json, color.png, outline.png"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Open Microsoft Teams"
Write-Host "  2. Go to Apps -> Manage your apps -> Upload a custom app"
Write-Host "  3. Select '$zipPath'"
Write-Host "  4. Or upload via Teams Admin Center / M365 Admin Center for org-wide deployment"
Write-Host ""
Write-Host "The app will appear as:"
Write-Host "  - A standalone bot in Teams (personal chat)"
Write-Host "  - A declarative agent in Microsoft 365 Copilot Chat (agent picker)"
