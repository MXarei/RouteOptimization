$ErrorActionPreference = "Stop"
$ApiDir = Resolve-Path (Join-Path $PSScriptRoot "..\apps\api")
Set-Location $ApiDir
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
