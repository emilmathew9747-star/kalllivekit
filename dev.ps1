# Start the Kall agent and the React frontend together.
#
#   powershell -ExecutionPolicy Bypass -File .\dev.ps1
#
# Each service opens in its own PowerShell window so you can read its logs and
# stop it with Ctrl+C. Keep both windows open while you talk to Kall.

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

if (-not (Get-Command lk -ErrorAction SilentlyContinue)) {
    throw 'LiveKit CLI (lk) was not found. Install it with: winget install LiveKit.LiveKitCLI'
}
if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    throw 'pnpm was not found. Install it with: npm install -g pnpm@9.15.9'
}

Write-Host 'Starting the Kall agent (lk agent dev --deployment production)...' -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    '-NoExit',
    '-NoProfile',
    '-Command',
    "Set-Location -LiteralPath '$root'; lk agent dev --deployment production"
)

Start-Sleep -Seconds 2

Write-Host 'Starting the frontend (pnpm dev)...' -ForegroundColor Cyan
Start-Process powershell -ArgumentList @(
    '-NoExit',
    '-NoProfile',
    '-Command',
    "Set-Location -LiteralPath '$root\frontend'; pnpm dev"
)

Write-Host ''
Write-Host 'Once both windows report ready, open http://localhost:3000' -ForegroundColor Green
Write-Host 'and click "Start call". Close both windows to stop everything.'
