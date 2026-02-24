<#
.SYNOPSIS
    One-time environment setup for the SharePoint Agent project.

.DESCRIPTION
    Creates a Python virtual-environment (.venv), installs the project in
    editable mode (with dev extras), and prints next-step instructions.

    Run from the repository root:
        .\scripts\setup.ps1

.NOTES
    Requires Python 3.11+ on PATH.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $RepoRoot
try {
    # ── Virtual environment ─────────────────────────────────────────
    if (-not (Test-Path '.venv')) {
        Write-Host '▸ Creating virtual environment (.venv) …' -ForegroundColor Cyan
        python -m venv .venv
    } else {
        Write-Host '▸ .venv already exists — skipping creation.' -ForegroundColor Yellow
    }

    # ── Activate ────────────────────────────────────────────────────
    Write-Host '▸ Activating .venv …' -ForegroundColor Cyan
    & .\.venv\Scripts\Activate.ps1

    # ── Upgrade pip ─────────────────────────────────────────────────
    Write-Host '▸ Upgrading pip …' -ForegroundColor Cyan
    python -m pip install --upgrade pip --quiet

    # ── Install project (editable + dev extras) ─────────────────────
    Write-Host '▸ Installing sharepoint-agent in editable mode …' -ForegroundColor Cyan
    pip install --only-binary :all: -e '.[dev]'

    # ── Done ────────────────────────────────────────────────────────
    Write-Host ''
    Write-Host '✓ Setup complete.' -ForegroundColor Green
    Write-Host ''
    Write-Host 'Available CLI commands (after activating .venv):' -ForegroundColor Cyan
    Write-Host '  sp-configure   — attach SharePoint Grounding tool to the agent'
    Write-Host '  sp-fix         — update agent instructions'
    Write-Host '  sp-test        — run a single query with full step trace'
    Write-Host '  sp-test-multi  — run smoke-test across several queries'
    Write-Host ''
    Write-Host 'Or run the automation scripts:'
    Write-Host '  .\scripts\configure.ps1'
    Write-Host '  .\scripts\test.ps1'
}
finally {
    Pop-Location
}
