<#
Runs Awaaz on this PC for a frontend hosted elsewhere (Vercel), with the trained models on this machine's GPU.

  ML server  127.0.0.1:8100   never reachable from outside
  Backend    127.0.0.1:8000   reachable only through the Tailscale Funnel address (HTTPS)
  Funnel     https://<this-pc>.<tailnet>.ts.net  ->  127.0.0.1:8000

Usage (from the repository root):
  .\scripts\serve_public.ps1 -Origin https://awaaz.vercel.app     start everything
  .\scripts\serve_public.ps1 -Status                               show what is running and the public address
  .\scripts\serve_public.ps1 -Stop                                 stop everything and close the public address

Secrets stay in .env. PUBLIC_DEPLOYMENT is switched on here, so the backend refuses to start while any demo
password or key is unchanged (it names the settings, never their values). See docs/DEPLOYMENT.md.
#>
param(
    [string]$Origin = "",          # the hosted frontend, e.g. https://awaaz.vercel.app
    [string]$PreviewPattern = "",  # optional regex for its preview builds
    [switch]$NoModels,             # run without the ML server (the trained models stay off)
    [switch]$Status,
    [switch]$Stop
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Logs = Join-Path $Root "logs"
New-Item -ItemType Directory -Force $Logs | Out-Null

function Find-Tailscale {
    $cmd = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $default = "C:\Program Files\Tailscale\tailscale.exe"
    if (Test-Path $default) { return $default }
    throw "Tailscale is not installed. Run: winget install Tailscale.Tailscale   then sign in (docs/DEPLOYMENT.md)."
}

function Stop-Port([int]$Port) {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { & taskkill /PID $_.OwningProcess /T /F | Out-Null }
}

function Test-Up([string]$Url) {
    try { Invoke-RestMethod $Url -TimeoutSec 3 | Out-Null; return $true } catch { return $false }
}

function Wait-Up([string]$Url, [string]$Name, [int]$Seconds, [string]$Log) {
    for ($i = 0; $i -lt $Seconds; $i++) {
        if (Test-Up $Url) { Write-Host "  $Name is up"; return }
        Start-Sleep -Seconds 1
    }
    Write-Host "  $Name did not start. Last lines of ${Log}:" -ForegroundColor Red
    Get-Content $Log -Tail 15
    exit 1
}

function Public-Url($ts) {
    $json = & $ts status --json | ConvertFrom-Json
    return "https://" + $json.Self.DNSName.TrimEnd(".")
}

$ts = Find-Tailscale

if ($Stop) {
    & $ts funnel reset | Out-Null
    Stop-Port 8000; Stop-Port 8100
    Write-Host "Stopped. The public address is closed."
    exit 0
}

if ($Status) {
    Write-Host ("ML server : " + $(if (Test-Up "http://127.0.0.1:8100/health") { "up" } else { "down" }))
    Write-Host ("Backend   : " + $(if (Test-Up "http://127.0.0.1:8000/healthz") { "up" } else { "down" }))
    & $ts funnel status
    exit 0
}

if (-not $Origin) { throw "Pass -Origin with the hosted frontend's address, e.g. -Origin https://awaaz.vercel.app" }

# 1. Trained models (GPU). Loading all six takes about a minute.
if (-not $NoModels) {
    if (Test-Up "http://127.0.0.1:8100/health") {
        Write-Host "ML server already running"
    } else {
        Write-Host "Starting the ML server..."
        $env:HF_HUB_OFFLINE = "1"
        Start-Process -WindowStyle Hidden -WorkingDirectory (Join-Path $Root "ml") -FilePath "uv" `
            -ArgumentList "run", "uvicorn", "awaazbench.serve:app", "--host", "127.0.0.1", "--port", "8100" `
            -RedirectStandardOutput "$Logs\ml.log" -RedirectStandardError "$Logs\ml.err.log"
        Wait-Up "http://127.0.0.1:8100/health" "ML server" 300 "$Logs\ml.err.log"
    }
}

# 2. Backend, public mode. Restarted so it always runs with these settings.
Stop-Port 8000
$env:PUBLIC_DEPLOYMENT = "true"
$env:CORS_ORIGINS = "$Origin,http://localhost:3000,https://localhost:3000"
if ($PreviewPattern) { $env:CORS_ORIGIN_REGEX = $PreviewPattern }
$env:ML_SERVER_URL = $(if ($NoModels) { "" } else { "http://127.0.0.1:8100" })
Write-Host "Starting the backend..."
# --proxy-headers from 127.0.0.1 only: the client address comes from the Funnel's X-Forwarded-For, and no client
# can set its own, because the backend listens only on 127.0.0.1.
Start-Process -WindowStyle Hidden -WorkingDirectory (Join-Path $Root "backend") -FilePath "uv" `
    -ArgumentList "run", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", `
                  "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1" `
    -RedirectStandardOutput "$Logs\backend.log" -RedirectStandardError "$Logs\backend.err.log"
Wait-Up "http://127.0.0.1:8000/healthz" "Backend" 90 "$Logs\backend.err.log"

# 3. Public HTTPS address.
& $ts funnel --bg 8000 | Out-Null
$url = Public-Url $ts
Write-Host ""
Write-Host "Public backend: $url" -ForegroundColor Green
Write-Host "Set this on Vercel as NEXT_PUBLIC_API_URL (once; it does not change), then redeploy."
Write-Host "Logs: $Logs"
