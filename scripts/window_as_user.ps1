# The installed app's window, started as a standard user (#654), for the installers workflow
# on the hosted Windows runner:
#
#     scripts/window_as_user.ps1 start -App PROGRAM -Port PORT
#     scripts/window_as_user.ps1 stop
#
# Every process of the hosted runner is elevated, and an elevated WebView2 ignores
# WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS, so a debugging port set there never reaches the
# window. `start` makes a standard local user, starts the app as that user through a
# scheduled task that runs without elevation, and returns once the engine's own command
# line carries the debugging port and the SmartScreen switch (#644) and the port answers;
# Playwright then attaches to it. `stop` ends the app and removes the task and the user.
#
# Windows PowerShell (5.1): it has the local-account commands. ASCII only: it reads a
# script without a byte order mark in the system's code page.
param(
    [Parameter(Mandatory = $true, Position = 0)][ValidateSet('start', 'stop')][string]$Action,
    [string]$App,
    [int]$Port
)

$ErrorActionPreference = 'Stop'
$name = 's2a-window'  # the user and the task
$folder = Join-Path $env:SystemDrive 's2a-window'  # the task's start file and what it wrote
$engine = 'msedgewebview2.exe'
$medium = 'S-1-16-8192'  # Medium Mandatory Level: not elevated
$scheduler = 'Microsoft-Windows-TaskScheduler/Operational'

function Say([string]$text) { Write-Host "window_as_user: $text" }

function Get-Owned([string]$filter) {
    # the processes of the standard user; an administrator reads every command line
    Get-CimInstance Win32_Process -Filter $filter | Where-Object {
        # a process that ended meanwhile has no owner to name
        $owner = Invoke-CimMethod -InputObject $_ -MethodName GetOwner `
            -ErrorAction SilentlyContinue
        $owner -and $owner.User -eq $name
    }
}

function Get-Engine {
    # the engine's main process: its children carry --type=
    Get-Owned "Name = '$engine'" | Where-Object { $_.CommandLine -notmatch '--type=' } |
        Select-Object -First 1
}

function Show-State {
    Say 'what is known:'
    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($task) { Say "the task is $($task.State), logon type $($task.Principal.LogonType)" }
    $info = Get-ScheduledTaskInfo -TaskName $name -ErrorAction SilentlyContinue
    if ($info) { Say ('the task last ended with 0x{0:X}' -f $info.LastTaskResult) }
    # a task that never starts says why only here (enabled in Start-Window)
    Get-WinEvent -LogName $scheduler -MaxEvents 200 -ErrorAction SilentlyContinue |
        Where-Object { $_.Message -match $name } | Sort-Object TimeCreated |
        ForEach-Object { Say "event $($_.Id): $($_.Message -replace '\s+', ' ')" }
    $groups = Join-Path $folder 'groups.txt'
    if (Test-Path $groups) { Get-Content $groups | Write-Host }
    Get-Owned "Name LIKE '%'" | ForEach-Object { Say "$($_.Name): $($_.CommandLine)" }
    $log = Join-Path $env:SystemDrive "Users\$name\AppData\Local\sci2audio\Logs\app.log"
    if (Test-Path $log) { Get-Content $log -Tail 40 | Write-Host }
}

function Stop-With([string]$problem) {
    Show-State
    throw "window_as_user: $problem"
}

function Grant-BatchLogon([string]$account) {
    # a task with a stored password logs on as a batch job, a right the runner's policy
    # gives administrators only: without it the task never starts (event 101, 0x80070569)
    $sid = (New-Object Security.Principal.NTAccount $account).Translate(
        [Security.Principal.SecurityIdentifier]).Value
    $inf = Join-Path $folder 'rights.inf'
    secedit /export /cfg $inf /areas USER_RIGHTS | Out-Null
    if ($LASTEXITCODE) { throw "secedit /export ended with $LASTEXITCODE" }
    $right = 'SeBatchLogonRight'
    $lines = @(Get-Content $inf)
    if ($lines -match "^$right\s*=") {
        $lines = $lines | ForEach-Object { if ($_ -match "^$right\s*=") { "$_,*$sid" } else { $_ } }
    } else {
        $lines = $lines | ForEach-Object { $_; if ($_ -eq '[Privilege Rights]') { "$right = *$sid" } }
    }
    Set-Content -Path $inf -Value $lines -Encoding Unicode
    secedit /configure /db (Join-Path $folder 'rights.sdb') /cfg $inf /areas USER_RIGHTS |
        Out-Null
    if ($LASTEXITCODE) { throw "secedit /configure ended with $LASTEXITCODE" }
}

function Start-Window {
    $program = (Resolve-Path $App).Path
    $bytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    # the four characters in front meet the password rules whatever the random part holds
    $password = 'aA1!' + [Convert]::ToBase64String($bytes)
    Write-Output "::add-mask::$password"

    $secret = ConvertTo-SecureString $password -AsPlainText -Force
    New-LocalUser -Name $name -Password $secret -AccountNeverExpires -PasswordNeverExpires |
        Out-Null
    $users = (New-Object Security.Principal.SecurityIdentifier 'S-1-5-32-545').Translate(
        [Security.Principal.NTAccount]).Value.Split('\')[-1]
    Add-LocalGroupMember -Group $users -Member $name

    # the app is installed for the runner's user alone: the standard user may read and
    # run it, nothing more
    New-Item -ItemType Directory -Force -Path $folder | Out-Null
    icacls $folder /grant "${name}:(OI)(CI)M" | Out-Null
    if ($LASTEXITCODE) { throw "icacls $folder ended with $LASTEXITCODE" }
    icacls (Split-Path $program) /grant "${name}:(OI)(CI)RX" | Out-Null
    if ($LASTEXITCODE) { throw "icacls on the program folder ended with $LASTEXITCODE" }
    Grant-BatchLogon "$env:COMPUTERNAME\$name"

    # the debugging port is the test's, for this one start; the app adds its own switches
    wevtutil set-log $scheduler /enabled:true
    $start = Join-Path $folder 'start.cmd'
    Set-Content -Path $start -Encoding ASCII -Value @(
        '@echo off',
        'whoami /groups /fo csv /nh > "%~dp0groups.txt" 2>&1',
        "set WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=$Port",
        "`"$program`""
    )
    $run = New-ScheduledTaskAction -Execute $env:ComSpec -Argument "/d /c `"$start`""
    Register-ScheduledTask -TaskName $name -Action $run -RunLevel Limited `
        -User "$env:COMPUTERNAME\$name" -Password $password | Out-Null
    Start-ScheduledTask -TaskName $name
    Say "the app was started as the standard user $name by a task without elevation"

    $found = $null
    foreach ($try in 1..180) {
        $found = Get-Engine
        if ($found) { break }
        # a task that is not running any more starts no engine
        if ($try -gt 10 -and (Get-ScheduledTask -TaskName $name).State -ne 'Running') { break }
        Start-Sleep -Seconds 1
    }
    if (-not $found) { Stop-With 'the app opened no WebView2 window' }
    Say "the engine's command line: $($found.CommandLine)"

    $groups = Join-Path $folder 'groups.txt'
    if (-not (Test-Path $groups) -or (Get-Content $groups -Raw) -notmatch $medium) {
        Stop-With "the task's processes are not at Medium Mandatory Level ($medium)"
    }
    if (-not $found.CommandLine.Contains("--remote-debugging-port=$Port")) {
        Stop-With 'the engine ignored WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: no debugging port'
    }
    if (-not $found.CommandLine.Contains("msSmartScreenProtection")) {
        Stop-With "the engine's command line does not switch SmartScreen off (#644)"
    }

    foreach ($try in 1..60) {
        try {
            $answer = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 `
                -Uri "http://127.0.0.1:$Port/json/version"
            if ($answer.StatusCode -eq 200) {
                Say "not elevated, SmartScreen off, the debugging port $Port answers"
                return
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    Stop-With "the debugging port $Port never answered"
}

function Stop-Window {
    $ErrorActionPreference = 'SilentlyContinue'
    Show-State
    Stop-ScheduledTask -TaskName $name
    foreach ($try in 1..20) {
        $left = @(Get-Owned "Name LIKE '%'")
        if ($left.Count -eq 0) { break }
        $left | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
        Start-Sleep -Seconds 1
    }
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Remove-LocalUser -Name $name
    Say 'the app is stopped; the task and the user are removed'
}

if ($Action -eq 'start') {
    if (-not $App -or -not $Port) { throw 'start needs -App and -Port' }
    Start-Window
} else {
    Stop-Window
}
