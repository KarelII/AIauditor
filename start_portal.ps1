$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

Write-Host "=== Start AI Auditing Platform ===" -ForegroundColor Cyan

function Test-DockerReady {
    docker info *> $null
    return ($LASTEXITCODE -eq 0)
}

if (-not (Test-DockerReady)) {
    $dockerExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
    if (-not (Test-Path $dockerExe)) {
        Write-Host "CHYBA: Docker Desktop nebyl nalezen na $dockerExe" -ForegroundColor Red
        Read-Host "Stisknete Enter pro ukonceni"
        exit 1
    }

    Write-Host "Spoustim Docker Desktop..." -ForegroundColor Yellow
    Start-Process -FilePath $dockerExe

    $waited = 0
    $maxWait = 90
    while (-not (Test-DockerReady)) {
        if ($waited -ge $maxWait) {
            Write-Host "CHYBA: Docker Desktop nenabehl do $maxWait sekund." -ForegroundColor Red
            Read-Host "Stisknete Enter pro ukonceni"
            exit 1
        }
        Start-Sleep -Seconds 2
        $waited += 2
    }
    Write-Host "Docker Desktop je pripraven." -ForegroundColor Green
}

Write-Host "Spoustim kontejnery (docker compose up -d)..." -ForegroundColor Yellow
docker compose up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host "CHYBA: docker compose up -d selhal." -ForegroundColor Red
    Read-Host "Stisknete Enter pro ukonceni"
    exit 1
}

Write-Host "Cekam na nabehnuti portalu (http://localhost/api/health)..." -ForegroundColor Yellow
$portalReady = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            $portalReady = $true
            break
        }
    } catch {
    }
    Start-Sleep -Seconds 2
}

if ($portalReady) {
    Write-Host "Portal bezi! Oteviram http://localhost ..." -ForegroundColor Green
} else {
    Write-Host "Portal jeste neodpovida na /api/health, oteviram prohlizec i tak..." -ForegroundColor Yellow
}

Start-Process "http://localhost"
Start-Sleep -Seconds 2
