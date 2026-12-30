$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

Write-Host "=== Stop AI Auditing Platform ===" -ForegroundColor Cyan

docker info *> $null
if ($LASTEXITCODE -eq 0) {
    Write-Host "Zastavuji Docker Compose stack (docker compose down)..." -ForegroundColor Yellow
    docker compose down
} else {
    Write-Host "Docker engine nebezi, preskakuji docker compose down." -ForegroundColor DarkGray
}

# Ukonceni pripadneho demo-target procesu
$demoProcs = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='aiaudit.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match "demo-target" }
foreach ($p in $demoProcs) {
    Write-Host "Ukoncuji demo-target (PID $($p.ProcessId))..." -ForegroundColor Yellow
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}

# Ukonceni Docker Desktopu
$dockerProcs = @("Docker Desktop", "com.docker.backend")
foreach ($name in $dockerProcs) {
    $procs = Get-Process -Name $name -ErrorAction SilentlyContinue
    if ($procs) {
        Write-Host "Ukoncuji $name..." -ForegroundColor Yellow
        $procs | Stop-Process -Force -ErrorAction SilentlyContinue
    }
}

# Vypnuti WSL 2 VM (uvolni VmmemWSL z RAM)
Write-Host "Vypinam WSL 2 (wsl --shutdown)..." -ForegroundColor Yellow
wsl --shutdown

Write-Host "Vse bylo zastaveno a pamet uvolnena." -ForegroundColor Green
Start-Sleep -Seconds 2
