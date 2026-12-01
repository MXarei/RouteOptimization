$ErrorActionPreference = "Stop"
$WebDir = Resolve-Path (Join-Path $PSScriptRoot "..\apps\web")
Set-Location $WebDir
if (-not (Test-Path "node_modules")) { npm install }
npm run dev -- --port 3848 --host
