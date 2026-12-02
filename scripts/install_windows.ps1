[CmdletBinding()]
param(
    [string]$InstallRoot = (Join-Path $env:LOCALAPPDATA 'Programs\StoryForge AI'),
    [string]$DataRoot = (Join-Path $env:APPDATA 'ai.storyforge.desktop\data'),
    [switch]$SkipLaunch,
    [switch]$SkipRegistration
)

$ErrorActionPreference = 'Stop'
$InstallRoot = [IO.Path]::GetFullPath($InstallRoot)
$parent = Split-Path -Parent $InstallRoot
$installedExe = [IO.Path]::GetFullPath((Join-Path $InstallRoot 'StoryForge AI.exe'))
$webViewGuid = '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$webViewInstalled = $false
foreach ($key in @("HKLM:\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\$webViewGuid", "HKCU:\Software\Microsoft\EdgeUpdate\Clients\$webViewGuid", "HKLM:\SOFTWARE\Microsoft\EdgeUpdate\Clients\$webViewGuid")) {
    if ((Get-ItemProperty -Path $key -Name pv -ErrorAction SilentlyContinue).pv) { $webViewInstalled = $true; break }
}
if (-not [Environment]::Is64BitOperatingSystem) { throw 'StoryForge AI requires Windows x64.' }
if (-not $webViewInstalled) { throw 'Microsoft Edge WebView2 Evergreen Runtime is required. Install it from https://developer.microsoft.com/microsoft-edge/webview2/ and rerun setup.' }
$running = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and [IO.Path]::GetFullPath($_.Path) -eq $installedExe }
if ($running) { throw 'Close StoryForge AI before installing or upgrading.' }
$payloadZip = Join-Path $PSScriptRoot 'payload.zip'
if (-not (Test-Path $payloadZip)) { throw "Installer payload is missing: $payloadZip" }
New-Item -ItemType Directory -Path $parent -Force | Out-Null
$stage = Join-Path $parent ('.storyforge-stage-' + [guid]::NewGuid().ToString('N'))
$backup = Join-Path $parent ('.storyforge-backup-' + [guid]::NewGuid().ToString('N'))
$movedOld = $false
try {
    New-Item -ItemType Directory -Path $stage | Out-Null
    $tar = Get-Command tar.exe -ErrorAction SilentlyContinue
    if (-not $tar) { throw 'Windows tar.exe is required to extract the application payload.' }
    & $tar.Source -xf $payloadZip -C $stage
    if ($LASTEXITCODE -ne 0) { throw "Payload extraction failed (tar exit $LASTEXITCODE)." }
    $exe = Join-Path $stage 'StoryForge AI.exe'
    $runtime = Join-Path $stage 'resources\backend\runtime\python.exe'
    if (-not (Test-Path $exe) -or -not (Test-Path $runtime)) { throw 'Payload validation failed; expected app and bundled backend runtime files were absent.' }
    if (Test-Path -LiteralPath $InstallRoot) {
        Move-Item -LiteralPath $InstallRoot -Destination $backup
        $movedOld = $true
    }
    try { Move-Item -LiteralPath $stage -Destination $InstallRoot }
    catch {
        if ($movedOld -and (Test-Path $backup)) { Move-Item -LiteralPath $backup -Destination $InstallRoot }
        throw
    }

    New-Item -ItemType Directory -Path $DataRoot -Force | Out-Null
    foreach ($folder in @('projects', 'assets', 'models', 'cache', 'logs', 'exports', 'backups', 'temp')) {
        New-Item -ItemType Directory -Path (Join-Path $DataRoot $folder) -Force | Out-Null
    }
    if (-not $SkipRegistration) {
        $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\StoryForge AI'
        New-Item -ItemType Directory -Path $startMenu -Force | Out-Null
        $shell = New-Object -ComObject WScript.Shell
        $shortcut = $shell.CreateShortcut((Join-Path $startMenu 'StoryForge AI.lnk'))
        $shortcut.TargetPath = Join-Path $InstallRoot 'StoryForge AI.exe'
        $shortcut.WorkingDirectory = $InstallRoot
        $shortcut.IconLocation = "$($shortcut.TargetPath),0"
        $shortcut.Save()
        $uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\StoryForgeAI'
        New-Item -Path $uninstallKey -Force | Out-Null
        Set-ItemProperty -Path $uninstallKey -Name DisplayName -Value 'StoryForge AI'
        Set-ItemProperty -Path $uninstallKey -Name DisplayVersion -Value '0.1.0'
        Set-ItemProperty -Path $uninstallKey -Name Publisher -Value 'StoryForge'
        Set-ItemProperty -Path $uninstallKey -Name InstallLocation -Value $InstallRoot
        Set-ItemProperty -Path $uninstallKey -Name UninstallString -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$(Join-Path $InstallRoot 'uninstall.ps1')`""
    }
    if ($movedOld) { Remove-Item -LiteralPath $backup -Recurse -Force -ErrorAction SilentlyContinue }
    Write-Output "Installed StoryForge AI to $InstallRoot"
    Write-Output "Project data is stored under $DataRoot and is separate from the application files."
    if (-not $SkipLaunch) { Start-Process -FilePath (Join-Path $InstallRoot 'StoryForge AI.exe') -WorkingDirectory $InstallRoot }
} catch {
    if ($movedOld -and (Test-Path $backup)) {
        if (Test-Path -LiteralPath $InstallRoot) { Remove-Item -LiteralPath $InstallRoot -Recurse -Force }
        Move-Item -LiteralPath $backup -Destination $InstallRoot
    }
    throw
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
}
