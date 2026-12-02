[CmdletBinding()]
param([switch]$RemoveData, [switch]$SkipRegistrationCleanup)

$ErrorActionPreference = 'Stop'
$installRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$expectedParent = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs'))
if (-not $installRoot.StartsWith($expectedParent + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to remove an install path outside the per-user programs directory: $installRoot"
}
$installedExe = Join-Path $installRoot 'StoryForge AI.exe'
if (Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and [IO.Path]::GetFullPath($_.Path) -eq $installedExe }) { throw 'Close StoryForge AI before uninstalling.' }
$dataRoot = Join-Path $env:APPDATA 'ai.storyforge.desktop\data'
$startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\StoryForge AI'
if (-not $SkipRegistrationCleanup) {
    Remove-Item -LiteralPath $startMenu -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\StoryForgeAI' -Recurse -Force -ErrorAction SilentlyContinue
}
if ($RemoveData) {
    $appDataBase = [IO.Path]::GetFullPath((Join-Path $env:APPDATA 'ai.storyforge.desktop'))
    if (-not $dataRoot.StartsWith($appDataBase + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'Refusing to delete data outside StoryForge per-user storage.' }
    Remove-Item -LiteralPath $appDataBase -Recurse -Force
    Write-Output 'Removed StoryForge user data because -RemoveData was explicitly supplied.'
} else {
    Write-Output "Preserved StoryForge project data at $dataRoot. Pass -RemoveData only if you explicitly want to delete it."
}
Set-Location $env:TEMP
Remove-Item -LiteralPath $installRoot -Recurse -Force
