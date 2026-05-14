#requires -Version 5.1
<#
.SYNOPSIS
  Import a YouTube cookies.txt (Netscape format) so scrape.py uses it.
.DESCRIPTION
  Copies the given cookies.txt into the skill folder. scrape.py will pick it
  up automatically on next run. Use cookies from a burner Google account —
  never your personal account.

  How to get cookies.txt:
    1. Open an Incognito / Private window.
    2. Sign in to your burner Google account.
    3. Visit youtube.com/robots.txt (prevents YouTube from rotating cookies).
    4. Use a browser extension like "Get cookies.txt LOCALLY" to export.
    5. Run:  .\import-cookies.ps1 -Path C:\path\to\cookies.txt
#>

param(
  [Parameter(Mandatory = $true)][string]$Path
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $Path)) {
  throw "Cookies file not found: $Path"
}

$content = Get-Content $Path -Raw -ErrorAction Stop
if ($content -notmatch '\.youtube\.com|youtube\.com') {
  Write-Warning "File does not appear to contain youtube.com cookies. Proceeding anyway."
}

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$DevSkillDir = Join-Path $ProjectRoot "skill"
$InstalledSkillDir = Join-Path $env:USERPROFILE ".claude\skills\yt-transcript"

$wrote = @()
foreach ($dir in @($DevSkillDir, $InstalledSkillDir)) {
  if (Test-Path $dir) {
    $dst = Join-Path $dir "cookies.txt"
    Copy-Item -Force $Path $dst
    $wrote += $dst
  }
}

if ($wrote.Count -eq 0) {
  throw "Neither '$DevSkillDir' nor '$InstalledSkillDir' exists. Install the skill first."
}

Write-Host "Cookies imported:"
$wrote | ForEach-Object { Write-Host "  $_" }
Write-Host ""
Write-Host "scrape.py will use them automatically. Remove with:"
Write-Host "  Remove-Item '$DevSkillDir\cookies.txt', '$InstalledSkillDir\cookies.txt' -ErrorAction SilentlyContinue"
