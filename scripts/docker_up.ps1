<#
.SYNOPSIS
  Build and start the full stack with Docker Compose, wait until it is healthy, then run the smoke test.

.EXAMPLE
  .\scripts\docker_up.ps1                 # build + start + smoke test
  .\scripts\docker_up.ps1 -NoBuild        # reuse the images you already built
#>
param([switch]$NoBuild)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "Created .env from .env.example (local development defaults)."
}

$buildArg = if ($NoBuild) { @() } else { @("--build") }
docker compose up -d @buildArg
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

# The smoke test itself waits for /health, so a slow first start (migrations) is fine.
python scripts/smoke_test.py --api http://localhost:8000 --timeout 240 --out results/smoke_test_docker.json
if ($LASTEXITCODE -ne 0) {
    docker compose ps
    docker compose logs --tail 50 backend worker
    throw "smoke test failed"
}
docker compose ps
Write-Host "App: http://localhost:3000   API docs: http://localhost:8000/docs"
