$ErrorActionPreference = "Stop"
$ApiDir = Resolve-Path (Join-Path $PSScriptRoot "..\apps\api")
Set-Location $ApiDir
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
& .\.venv\Scripts\python.exe -m pytest -q
