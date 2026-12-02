# AutoTrade2 작업 스케줄러 등록/해제/상태. 평일 08:00에 UI를 띄운다 (설계서 11절).
# 등록: powershell -ExecutionPolicy Bypass -File scripts\register_task.ps1
# 해제: ... -Remove    상태: ... -Status
param([switch]$Remove, [switch]$Status)
$ErrorActionPreference = "Stop"
$TaskName = "AutoTrade2"
$Root = Split-Path -Parent $PSScriptRoot
$Pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Output "removed: $TaskName"
    return
}
if ($Status) {
    $task = Get-ScheduledTask -TaskName $TaskName
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    Write-Output "state: $($task.State)"
    Write-Output "next run: $($info.NextRunTime)"
    Write-Output "last run: $($info.LastRunTime)  result: $($info.LastTaskResult)"
    Write-Output "wake to run: $($task.Settings.WakeToRun)"
    return
}
if (-not (Test-Path $Pythonw)) { throw "pythonw not found: $Pythonw" }

$action = New-ScheduledTaskAction -Execute $Pythonw -Argument "-m scripts.run_ui" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday, Tuesday, Wednesday, Thursday, Friday -At "08:00"
# 놓치면 가능한 빨리 실행, 절전이면 깨움, 배터리에서도 실행, 실행 시간 제한 없음(앱이 계속 떠 있어야 한다)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
# 창이 있는 앱이라 로그온한 현재 사용자 세션에서만 실행한다. 관리자 권한 불필요
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "AutoTrade2 UI, weekdays 08:00" -Force | Out-Null
Write-Output "registered: $TaskName"
