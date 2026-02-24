<#
.SYNOPSIS
    Run the smoke-test suite against the live agent.

.DESCRIPTION
    Executes a single detailed trace query followed by the multi-question
    consistency check.  Use this to verify the agent is healthy after
    any configuration change.

.EXAMPLE
    .\scripts\test.ps1
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $RepoRoot
try {
    & .\.venv\Scripts\Activate.ps1

    Write-Host '══════════════════════════════════════════════════════════' -ForegroundColor Cyan
    Write-Host '  Single-query trace (test_agent)' -ForegroundColor Cyan
    Write-Host '══════════════════════════════════════════════════════════' -ForegroundColor Cyan
    python -m sharepoint_agent.test_agent

    Write-Host ''
    Write-Host '══════════════════════════════════════════════════════════' -ForegroundColor Cyan
    Write-Host '  Multi-query consistency check (test_agent_multi)' -ForegroundColor Cyan
    Write-Host '══════════════════════════════════════════════════════════' -ForegroundColor Cyan
    python -m sharepoint_agent.test_agent_multi
}
finally {
    Pop-Location
}
