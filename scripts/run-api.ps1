$ErrorActionPreference = "Stop"
$ApiDir = Resolve-Path (Join-Path $PSScriptRoot "..\apps\api")
Set-Location $ApiDir
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 3847 --reload
