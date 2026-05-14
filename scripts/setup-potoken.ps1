#requires -Version 5.1
<#
.SYNOPSIS
  Start the BgUtils PO-token provider in Docker and wire scrape.py to it.
.DESCRIPTION
  Idempotent. Pulls the image, (re)starts a container named yt-bgutil-potoken
  on localhost:4416, and writes the base URL to skill/.potoken-url so that
  scrape.py auto-detects it.

  Requires Docker Desktop running.
#>

param(
  [int]$Port = 4416,
  [string]$ContainerName = "yt-bgutil-potoken",
  [string]$Image = "brainicism/bgutil-ytdlp-pot-provider"
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
  throw "docker not found on PATH. Install Docker Desktop from https://www.docker.com/products/docker-desktop/ and ensure it is running."
}

try {
  docker info --format '{{.ServerVersion}}' | Out-Null
} catch {
  throw "docker daemon not reachable. Start Docker Desktop first."
}

Write-Host "Pulling $Image ..."
docker pull $Image | Out-Null

$existing = docker ps -a --filter "name=^/$ContainerName$" --format "{{.Names}}"
if ($existing) {
  Write-Host "Removing existing container '$ContainerName' ..."
  docker rm -f $ContainerName | Out-Null
}

Write-Host "Starting '$ContainerName' on :$Port ..."
docker run -d `
  --name $ContainerName `
  --restart unless-stopped `
  -p "${Port}:4416" `
  $Image | Out-Null

# Health check — try a few times because the container needs a moment.
$ok = $false
for ($i = 0; $i -lt 10; $i++) {
  Start-Sleep -Seconds 1
  try {
    $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/ping" -UseBasicParsing -TimeoutSec 2
    if ($resp.StatusCode -eq 200) { $ok = $true; break }
  } catch { }
}
if (-not $ok) {
  Write-Warning "PO-token server did not respond on :$Port after 10s. Diagnose with:"
  Write-Warning "  docker logs $ContainerName"
  throw "PO-token server health check failed."
}

# Project skill/ folder = sibling of scripts/ — write .potoken-url there so the
# dev copy picks it up. After install.ps1 runs, the installed copy will see the
# same file. Also write to the installed location directly if it exists.
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DevSkillDir = Join-Path $ProjectRoot "skill"
$InstalledSkillDir = Join-Path $env:USERPROFILE ".claude\skills\yt-transcript"
$Url = "http://127.0.0.1:$Port"

foreach ($dir in @($DevSkillDir, $InstalledSkillDir)) {
  if (Test-Path $dir) {
    $f = Join-Path $dir ".potoken-url"
    [System.IO.File]::WriteAllText($f, $Url)
    Write-Host "Wrote $f"
  }
}

Write-Host ""
Write-Host "PO-token provider is up at $Url."
Write-Host "scrape.py will pick it up automatically on next invocation."
Write-Host ""
Write-Host "Diagnostics:"
Write-Host "  docker ps --filter name=$ContainerName"
Write-Host "  docker logs $ContainerName --tail 50"
Write-Host "  curl http://127.0.0.1:$Port/ping"
Write-Host ""
Write-Host "Stop:    docker stop $ContainerName"
Write-Host "Remove:  docker rm -f $ContainerName; Remove-Item `"$DevSkillDir\.potoken-url`", `"$InstalledSkillDir\.potoken-url`" -ErrorAction SilentlyContinue"
