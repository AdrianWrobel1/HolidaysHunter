# HolidaysHunter - lokalne uruchomienie na Windows (bez budowania obrazow Dockera).
# Uzycie:  powershell -ExecutionPolicy Bypass -File .\start-local.ps1
#
# - Postgres: kontener "holidays_hunter_db" (docker-compose.yml, tylko obraz postgres:16-alpine)
# - Backend:  FastAPI + scheduler + bot Telegram, http://localhost:8010  (port 8000 bywa zajety)
# - Frontend: Next.js (tryb dev), http://localhost:3000
# Kazda usluga otwiera sie w osobnym oknie PowerShell; zamkniecie okna ja zatrzymuje.

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backendPort = 8010
$frontendPort = 3000

function Test-PortBusy($port) {
    [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

Write-Host "== 1/4 Baza danych (Docker: holidays_hunter_db)" -ForegroundColor Cyan
docker info *> $null
if ($LASTEXITCODE -ne 0) { throw "Docker Desktop nie dziala. Uruchom go i sprobuj ponownie." }
$state = docker inspect -f "{{.State.Running}}" holidays_hunter_db 2>$null
if ($state -ne "true") {
    Push-Location $root; docker compose up -d postgres; Pop-Location
}
for ($i = 0; $i -lt 30; $i++) {
    docker exec holidays_hunter_db pg_isready -U postgres *> $null
    if ($LASTEXITCODE -eq 0) { break }
    Start-Sleep 1
}

$py = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    Write-Host "== Tworze venv backendu" -ForegroundColor Cyan
    Push-Location (Join-Path $root "backend")
    py -3 -m venv .venv
    & $py -m pip install -e ".[dev]"
    & $py -m playwright install chromium
    Pop-Location
}

Write-Host "== 2/4 Migracje bazy (alembic upgrade head)" -ForegroundColor Cyan
Push-Location (Join-Path $root "backend")
& $py -m alembic upgrade head
Pop-Location

Write-Host "== 3/4 Backend na porcie $backendPort" -ForegroundColor Cyan
if (Test-PortBusy $backendPort) {
    Write-Host "Port $backendPort juz zajety - zakladam, ze backend dziala (jedna instancja bota Telegram)." -ForegroundColor Yellow
} else {
    $cmd = "Set-Location '$root\backend'; `$host.UI.RawUI.WindowTitle='HolidaysHunter backend'; & '$py' -m uvicorn app.main:app --host 0.0.0.0 --port $backendPort"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmd
}

Write-Host "== 4/4 Frontend na porcie $frontendPort" -ForegroundColor Cyan
$envLocal = Join-Path $root "frontend\.env.local"
if (-not (Test-Path $envLocal)) { "NEXT_PUBLIC_API_URL=http://localhost:$backendPort" | Set-Content -Encoding ascii $envLocal }
if (-not (Test-Path (Join-Path $root "frontend\node_modules"))) {
    Push-Location (Join-Path $root "frontend"); npm install; Pop-Location
}
if (Test-PortBusy $frontendPort) {
    Write-Host "Port $frontendPort juz zajety - zakladam, ze frontend dziala." -ForegroundColor Yellow
} else {
    $cmd = "Set-Location '$root\frontend'; `$host.UI.RawUI.WindowTitle='HolidaysHunter frontend'; npm run dev -- -p $frontendPort"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmd
}

Write-Host ""
Write-Host "Gotowe. Aplikacja:  http://localhost:$frontendPort" -ForegroundColor Green
Write-Host "API (Swagger):     http://localhost:$backendPort/docs" -ForegroundColor Green
Write-Host "Pierwsze pobieranie ofert startuje ok. 30 s po uruchomieniu backendu, potem co 60 min."
