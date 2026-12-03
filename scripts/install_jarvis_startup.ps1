# Start Jarvis (Control Center, voice mode and the Sentinel) when Ethan signs in to Windows.
#   Install:  powershell -ExecutionPolicy Bypass -File scripts\install_jarvis_startup.ps1
#   Remove:   powershell -ExecutionPolicy Bypass -File scripts\install_jarvis_startup.ps1 -Remove
# Uses a shortcut in this user's Startup folder: no admin rights, nothing system-wide,
# and it also shows up (and can be switched off) in Task Manager > Startup apps.
param(
    [switch]$Remove,
    [int]$DelaySeconds = 15  # let sign-in, audio and network settle before the mic opens
)

$root = Split-Path -Parent $PSScriptRoot
$startup = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startup "Jarvis.lnk"

if ($Remove) {
    if (Test-Path $shortcutPath) {
        Remove-Item $shortcutPath
        Write-Output "Jarvis will no longer start with Windows."
    } else {
        Write-Output "Jarvis wasn't set to start with Windows."
    }
    exit 0
}

$script = Join-Path $root "scripts\start_jarvis_background.ps1"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = "powershell.exe"
$shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"Start-Sleep -Seconds $DelaySeconds; & '$script'`""
$shortcut.WorkingDirectory = $root
$shortcut.Description = "Start Jarvis (Control Center, voice mode and the Sentinel) at sign-in."
$shortcut.IconLocation = "$env:SystemRoot\System32\shell32.dll,220"
$shortcut.WindowStyle = 7  # minimized
$shortcut.Save()

if (-not (Test-Path $shortcutPath)) {
    throw "Failed to create $shortcutPath"
}
Write-Output "Jarvis will start $DelaySeconds seconds after you sign in to Windows."
