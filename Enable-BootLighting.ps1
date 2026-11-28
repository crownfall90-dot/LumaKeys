param(
    [switch]$Disable,
    [string]$UserSid,
    [string]$ConfigPath
)

$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not $UserSid) { $UserSid = $identity.User.Value }
if (-not $ConfigPath) { $ConfigPath = Join-Path $env:LOCALAPPDATA 'LumaKeys\settings.json' }
if (-not $elevated) {
    $arguments = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
        ('"' + $PSCommandPath + '"'), '-UserSid', $UserSid, '-ConfigPath', ('"' + $ConfigPath + '"'))
    if ($Disable) { $arguments += '-Disable' }
    $child = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -Verb RunAs -ArgumentList $arguments -WindowStyle Hidden -PassThru -Wait
    exit $child.ExitCode
}

$taskName = 'LumaKeys - Restore lighting at boot - ' + $UserSid
if ($Disable) {
    if (Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $taskName
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false
    }
    exit 0
}
$exe = Join-Path $PSScriptRoot 'LumaKeys.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'LumaKeys.exe is missing.' }
if (-not (Test-Path -LiteralPath $ConfigPath -PathType Leaf)) { throw 'Start LumaKeys and select a keyboard first.' }
$action = New-ScheduledTaskAction -Execute $exe -Argument ('--boot-restore "' + $ConfigPath + '"') -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -AtStartup
$runAs = New-ScheduledTaskPrincipal -UserId $UserSid -LogonType S4U -RunLevel Limited
$options = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $runAs -Settings $options -Description 'Restore saved LumaKeys keyboard lighting before Windows sign-in.' -Force | Out-Null
