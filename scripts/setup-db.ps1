$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path (Join-Path $PSScriptRoot ".."))

Write-Host "=== RouteOptimization DB setup ===" -ForegroundColor Cyan

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  Write-Host "Docker not found. Install Docker Desktop, or use scripts/setup-db-psql.cmd with local PostgreSQL." -ForegroundColor Yellow
  exit 1
}

Write-Host "Starting PostgreSQL with Docker..."
docker compose -f docker-compose.db.yml up -d

Write-Host "Waiting for health..."
Start-Sleep -Seconds 5

Write-Host ""
Write-Host "============================================" -ForegroundColor Green
Write-Host "Database is up."
Write-Host ""
Write-Host "Connection URL (copy and send this):"
Write-Host "postgresql://RouteOptimization:RouteOptimization@localhost:5433/RouteOptimization" -ForegroundColor Yellow
Write-Host ""
Write-Host "Host:     localhost"
Write-Host "Port:     5433"
Write-Host "Database: RouteOptimization"
Write-Host "User:     RouteOptimization"
Write-Host "Password: RouteOptimization"
Write-Host "============================================" -ForegroundColor Green
