<#
.SYNOPSIS
    Configure the AI Foundry agent: attach the SharePoint Grounding tool
    and set the proven system instructions.

.DESCRIPTION
    Runs both configuration steps in order:
      1. Attach SharePoint Grounding tool  (idempotent — safe to re-run)
      2. Update system instructions to force tool invocation

    Requires an active Azure login (az login / DefaultAzureCredential).

.EXAMPLE
    .\scripts\configure.ps1
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $RepoRoot
try {
    & .\.venv\Scripts\Activate.ps1

    Write-Host '──────────────────────────────────────────────────────────' -ForegroundColor Cyan
    Write-Host 'Step 1/2 — Attach SharePoint Grounding tool' -ForegroundColor Cyan
    Write-Host '──────────────────────────────────────────────────────────' -ForegroundColor Cyan
    python -m sharepoint_agent.configure_agent

    Write-Host ''
    Write-Host '──────────────────────────────────────────────────────────' -ForegroundColor Cyan
    Write-Host 'Step 2/2 — Update agent instructions' -ForegroundColor Cyan
    Write-Host '──────────────────────────────────────────────────────────' -ForegroundColor Cyan
    python -m sharepoint_agent.fix_agent

    Write-Host ''
    Write-Host '✓ Agent fully configured.' -ForegroundColor Green
}
finally {
    Pop-Location
}
