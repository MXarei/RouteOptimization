$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  RouteOptimization - Auto Start" -ForegroundColor Cyan
Write-Host "============================================"

$py = Join-Path $Root "apps\api\.venv\Scripts\python.exe"
$pipReq = Join-Path $Root "apps\api\requirements.txt"
$apiDir = Join-Path $Root "apps\api"
$webDir = Join-Path $Root "apps\web"

if (-not (Test-Path $py)) {
  Write-Host "[1/5] Creating Python venv..."
  Push-Location $apiDir
  python -m venv .venv
  Pop-Location
} else {
  Write-Host "[1/5] Python venv OK"
}

Write-Host "[2/5] Installing/updating API packages..."
& $py -m pip install -q -r $pipReq

Write-Host "[3/5] Applying DB schema RouteOptimization..."
try {
  & $py (Join-Path $Root "scripts\apply_schema.py")
} catch {
  Write-Host "WARNING: schema apply failed: $_" -ForegroundColor Yellow
}

if (-not (Test-Path (Join-Path $webDir "node_modules"))) {
  Write-Host "[4/5] npm install..."
  Push-Location $webDir
  npm install
  Pop-Location
} else {
  Write-Host "[4/5] node_modules OK"
}

Write-Host "[5/5] Starting API :8000 and Web :5173 ..."

Start-Process cmd -ArgumentList "/k", "cd /d `"$apiDir`" && .venv\Scripts\activate.bat && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload" -WindowStyle Normal
Start-Sleep -Seconds 3
Start-Process cmd -ArgumentList "/k", "cd /d `"$webDir`" && npm run dev" -WindowStyle Normal
Start-Sleep -Seconds 4
Start-Process "http://localhost:5173"

Write-Host ""
Write-Host "API: http://localhost:8000/health" -ForegroundColor Green
Write-Host "Web: http://localhost:5173" -ForegroundColor Green
Write-Host "Close the two opened consoles to stop services."
