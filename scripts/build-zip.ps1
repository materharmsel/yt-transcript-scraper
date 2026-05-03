#Requires -Version 5.1
<#
.SYNOPSIS
  Build dist/yt-transcript-skill.zip for upload to Claude.ai webchat or Claude Cowork.

.DESCRIPTION
  Zips the contents of skill/ (NOT the folder itself - Anthropic's skill
  uploads expect SKILL.md at the zip root) into dist/yt-transcript-skill.zip.

  Usage:
    .\scripts\build-zip.ps1
#>

$ErrorActionPreference = 'Stop'

$repoRoot  = Split-Path -Parent $PSScriptRoot
$skillDir  = Join-Path $repoRoot 'skill'
$distDir   = Join-Path $repoRoot 'dist'
$zipPath   = Join-Path $distDir  'yt-transcript-skill.zip'

if (-not (Test-Path $skillDir)) {
    throw "skill/ folder not found at $skillDir"
}
if (-not (Test-Path (Join-Path $skillDir 'SKILL.md'))) {
    throw "skill/SKILL.md missing - refusing to build an empty bundle"
}

New-Item -ItemType Directory -Force -Path $distDir | Out-Null
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

Compress-Archive -Path (Join-Path $skillDir '*') -DestinationPath $zipPath -CompressionLevel Optimal

$sizeKb = [math]::Round((Get-Item $zipPath).Length / 1KB, 1)
Write-Host ("Built {0} ({1} KB)" -f $zipPath, $sizeKb)
Write-Host "Upload this file in Claude.ai (Settings -> Capabilities -> Skills) or Claude Cowork (plugins/skills)."
