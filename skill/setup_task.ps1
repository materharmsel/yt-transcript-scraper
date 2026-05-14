#requires -Version 5.1
<#
.SYNOPSIS
  Register (or refresh) the YtTranscriptQueueWorker scheduled task.
.DESCRIPTION
  Idempotent. Re-running replaces the task with current paths. Triggers:
    - Hourly repetition (catches up via StartWhenAvailable after sleep/off)
    - At-logon (immediate run after wake-up / boot)
  User-context only, no admin / no stored password.
#>

$ErrorActionPreference = "Stop"

$TaskName = "YtTranscriptQueueWorker"
$SkillDir = $PSScriptRoot
$WorkerPath = Join-Path $SkillDir "worker.py"

if (-not (Test-Path $WorkerPath)) {
  throw "worker.py not found at $WorkerPath"
}

$PythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $PythonCmd) {
  throw "python not found on PATH. Install Python 3.10+ or open a new shell after install."
}
$PythonExe = $PythonCmd.Source

$QueueDir = Join-Path $env:USERPROFILE ".claude\yt-queue"
New-Item -ItemType Directory -Path $QueueDir -Force | Out-Null

$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
  Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
  Write-Host "Removed existing task '$TaskName'."
}

$action = New-ScheduledTaskAction `
  -Execute $PythonExe `
  -Argument "`"$WorkerPath`"" `
  -WorkingDirectory $SkillDir

$hourlyTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) `
  -RepetitionInterval (New-TimeSpan -Hours 1)
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 15) `
  -MultipleInstances IgnoreNew

$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive

Register-ScheduledTask `
  -TaskName $TaskName `
  -Action $action `
  -Trigger @($hourlyTrigger, $logonTrigger) `
  -Settings $settings `
  -Principal $principal `
  -Description "Hourly + on-logon drain of yt-transcript queue (~/.claude/yt-queue/queue.tsv)." | Out-Null

Write-Host ""
Write-Host "Registered scheduled task '$TaskName'."
Write-Host "  Python:    $PythonExe"
Write-Host "  Worker:    $WorkerPath"
Write-Host "  Queue dir: $QueueDir"
Write-Host ""
Write-Host "Diagnostics:"
Write-Host "  schtasks /Query /TN $TaskName /V /FO LIST"
Write-Host "  Get-Content `"$QueueDir\worker.log`" -Tail 20"
Write-Host "  Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false   # to remove"
