# install.ps1 — install the yt-transcript skill into ~/.claude/skills/yt-transcript/
# Usage (from the project root):
#   powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
# Or:
#   .\scripts\install.ps1 -Symlink   # developer mode (live edits reflected)
#   .\scripts\install.ps1 -Uninstall
param(
    [switch]$Symlink,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$SkillName = "yt-transcript"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Source = Join-Path $ProjectRoot "skill"
$Target = Join-Path $env:USERPROFILE ".claude\skills\$SkillName"

if ($Uninstall) {
    if (Test-Path $Target) {
        Write-Host "Removing $Target"
        Remove-Item -Recurse -Force $Target
        Write-Host "Uninstalled."
    } else {
        Write-Host "Nothing to uninstall at $Target"
    }
    exit 0
}

if (-not (Test-Path $Source)) {
    Write-Error "Source folder not found: $Source"
    exit 1
}

$SkillsRoot = Split-Path -Parent $Target
if (-not (Test-Path $SkillsRoot)) {
    New-Item -ItemType Directory -Path $SkillsRoot | Out-Null
}

if (Test-Path $Target) {
    Write-Host "Removing existing install at $Target"
    Remove-Item -Recurse -Force $Target
}

if ($Symlink) {
    Write-Host "Creating symlink: $Target -> $Source"
    try {
        New-Item -ItemType SymbolicLink -Path $Target -Target $Source | Out-Null
    } catch {
        Write-Warning "Symlink failed (needs Developer Mode or admin). Falling back to copy."
        Copy-Item -Recurse -Force $Source $Target
    }
} else {
    Write-Host "Copying $Source -> $Target"
    Copy-Item -Recurse -Force $Source $Target
}

Write-Host ""
Write-Host "Installed yt-transcript skill at: $Target"
Write-Host "Use it in any Claude Code session by asking to scrape YouTube URLs."
