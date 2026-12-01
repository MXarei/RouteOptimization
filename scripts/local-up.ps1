# Bring up API (3847) and Web (3848) on Windows PowerShell.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not $Root) { $Root = Resolve-Path (Join-Path $PSScriptRoot "..") }
# scripts/ is under Root
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$ApiDir = Join-Path $Root "apps\api"
$WebDir = Join-Path $Root "apps\web"

Write-Host "==> API setup"
Set-Location $ApiDir
if (-not (Test-Path ".venv")) {
  python -m venv .venv
}
& .\.venv\Scripts\python.exe -m pip install -q -r requirements.txt

Write-Host "==> Starting API on :3847"
$api = Start-Process -PassThru -NoNewWindow -FilePath ".\\.venv\\Scripts\\uvicorn.exe" `
  -ArgumentList "app.main:app","--host","0.0.0.0","--port","3847","--reload" `
  -WorkingDirectory $ApiDir

Write-Host "==> Web setup"
Set-Location $WebDir
if (-not (Test-Path "node_modules")) {
  npm install
}

Write-Host "==> Starting Web on :3848"
Write-Host "Open http://localhost:3848"
try {
  npm run dev -- --port 3848 --host
} finally {
  if ($api -and -not $api.HasExited) {
    Write-Host "==> Stopping API (pid $($api.Id))"
    Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
  }
}
