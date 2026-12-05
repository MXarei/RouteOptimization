# Bring up API (8000) and Web (5173) on Windows PowerShell.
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

Write-Host "==> Starting API on :8000"
$api = Start-Process -PassThru -NoNewWindow -FilePath ".\\.venv\\Scripts\\python.exe" `
  -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000","--reload" `
  -WorkingDirectory $ApiDir

Write-Host "==> Web setup"
Set-Location $WebDir
if (-not (Test-Path "node_modules")) {
  npm install
}

Write-Host "==> Starting Web on :5173"
Write-Host "Open http://localhost:5173"
try {
  npm run dev
} finally {
  if ($api -and -not $api.HasExited) {
    Write-Host "==> Stopping API (pid $($api.Id))"
    Stop-Process -Id $api.Id -Force -ErrorAction SilentlyContinue
  }
}
