#!/bin/bash
# Azure App Service startup script for SharePoint Agent bot.
# Installs the package in dev mode (so sharepoint_agent is importable)
# then starts the aiohttp web server.

cd /home/site/wwwroot

# Install the package itself (dependencies already installed by Oryx from requirements.txt)
pip install --no-deps -e . 2>/dev/null || pip install --no-deps . 2>/dev/null || true

# Start the bot
python -m sharepoint_agent.app
