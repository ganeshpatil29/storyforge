[CmdletBinding()]
param([switch]$SkipBuild)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$stageRoot = Join-Path $repoRoot 'packaging\stage'
$installerSource = Join-Path $repoRoot 'packaging\installer-source'
$pythonRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312'
$venvPython = Join-Path $repoRoot '.venv\Scripts\python.exe'

function Copy-DirectoryFast([string]$Source, [string]$Destination, [string[]]$ExcludeDirectories = @()) {
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    $args = @($Source, $Destination, '/E', '/MT:16', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NC', '/NS')
    if ($ExcludeDirectories.Count) { $args += '/XD'; $args += $ExcludeDirectories }
    & robocopy.exe @args | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed copying $Source to $Destination (exit $LASTEXITCODE)." }
}

if (-not (Test-Path (Join-Path $pythonRoot 'python.exe')) -or -not (Test-Path $venvPython)) {
    throw 'Python 3.12 and the repository virtual environment are required on the build machine.'
}
$pythonVersion = & $venvPython -c 'import sys; print(".".join(map(str, sys.version_info[:2])))'
if ($pythonVersion -ne '3.12') { throw "Expected build venv Python 3.12, got $pythonVersion." }
if (-not (Get-Command tar.exe -ErrorAction SilentlyContinue)) { throw 'Windows tar.exe is required to create the installer payload archive.' }
if (-not $SkipBuild) {
    Push-Location $repoRoot
    try {
        npm run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend production build failed.' }
    } finally { Pop-Location }
}

$backendStage = Join-Path $stageRoot 'resources\backend'
New-Item -ItemType Directory -Path $backendStage -Force | Out-Null
foreach ($item in Get-ChildItem -LiteralPath $backendStage -Force | Where-Object Name -ne 'README.md') {
    Remove-Item -LiteralPath $item.FullName -Recurse -Force
}
$payloadRoot = Join-Path $stageRoot 'payload'
if (Test-Path -LiteralPath $payloadRoot) { Remove-Item -LiteralPath $payloadRoot -Recurse -Force }
$installerSourceFull = [IO.Path]::GetFullPath($installerSource)
if (-not $installerSourceFull.StartsWith($repoRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to clear a staging path outside the repository: $installerSourceFull"
}
if (Test-Path -LiteralPath $installerSourceFull) { Remove-Item -LiteralPath $installerSourceFull -Recurse -Force }
New-Item -ItemType Directory -Path $installerSourceFull | Out-Null
$runtimeStage = Join-Path $backendStage 'runtime'
New-Item -ItemType Directory -Path $runtimeStage | Out-Null
Copy-DirectoryFast $pythonRoot $runtimeStage @('Scripts', 'Doc', 'include', 'libs')
$sitePackages = Join-Path $repoRoot '.venv\Lib\site-packages'
Copy-DirectoryFast $sitePackages (Join-Path $runtimeStage 'Lib\site-packages')

$pathFile = @('python312.zip', '.', '..', 'DLLs', 'Lib', 'Lib\site-packages', 'import site') -join "`r`n"
[IO.File]::WriteAllText((Join-Path $runtimeStage 'python312._pth'), $pathFile + "`r`n", [Text.UTF8Encoding]::new($false))
Copy-Item (Join-Path $repoRoot 'backend\app') (Join-Path $backendStage 'app') -Recurse -Force
Copy-Item (Join-Path $repoRoot 'backend\migrations') (Join-Path $backendStage 'migrations') -Recurse -Force
Copy-Item (Join-Path $repoRoot 'backend\alembic.ini') (Join-Path $backendStage 'alembic.ini') -Force
Copy-Item (Join-Path $repoRoot 'backend\backup_before_upgrade.py') (Join-Path $backendStage 'backup_before_upgrade.py') -Force
& (Join-Path $runtimeStage 'python.exe') -c 'import alembic, fastapi, sqlalchemy, uvicorn; print("Bundled backend dependencies import successfully")'
if ($LASTEXITCODE -ne 0) { throw 'The staged Python runtime could not import backend dependencies.' }
Push-Location $backendStage
try {
    & (Join-Path $runtimeStage 'python.exe') -c 'import app.main; print("StoryForge backend imports successfully")'
    if ($LASTEXITCODE -ne 0) { throw 'The staged backend could not import.' }
} finally { Pop-Location }
& $venvPython -m pip freeze | Set-Content -Encoding utf8 (Join-Path $backendStage 'runtime-packages.txt')

$tauriExe = Join-Path $repoRoot 'src-tauri\target\release\storyforge-ai.exe'
if (-not $SkipBuild) {
    Push-Location $repoRoot
    try {
        cargo build --release --manifest-path src-tauri\Cargo.toml
        if ($LASTEXITCODE -ne 0) { throw 'Tauri release build failed.' }
    } finally { Pop-Location }
}
if (-not (Test-Path $tauriExe)) { throw 'Tauri release executable was not built.' }

New-Item -ItemType Directory -Path (Join-Path $payloadRoot 'resources') -Force | Out-Null
Copy-Item $tauriExe (Join-Path $payloadRoot 'StoryForge AI.exe') -Force
Copy-DirectoryFast $backendStage (Join-Path $payloadRoot 'resources\backend')
Copy-Item (Join-Path $repoRoot 'scripts\uninstall_windows.ps1') (Join-Path $payloadRoot 'uninstall.ps1') -Force
Copy-Item (Join-Path $repoRoot 'docs\THIRD_PARTY_NOTICES.md') (Join-Path $payloadRoot 'THIRD_PARTY_NOTICES.md') -Force
$installerSourceFull = [IO.Path]::GetFullPath($installerSource)
if (-not $installerSourceFull.StartsWith($repoRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to clear a staging path outside the repository: $installerSourceFull"
}
if (Test-Path -LiteralPath $installerSourceFull) { Remove-Item -LiteralPath $installerSourceFull -Recurse -Force }
New-Item -ItemType Directory -Path $installerSourceFull | Out-Null
$payloadZip = Join-Path $installerSource 'payload.zip'
tar.exe -a -c -f $payloadZip -C $payloadRoot .
if ($LASTEXITCODE -ne 0) { throw "Windows tar.exe failed to create the installer payload (exit $LASTEXITCODE)." }
Copy-Item (Join-Path $repoRoot 'scripts\install_windows.ps1') (Join-Path $installerSource 'install_windows.ps1') -Force
$installerDir = Join-Path $repoRoot 'dist\installers'
New-Item -ItemType Directory -Path $installerDir -Force | Out-Null
$installerPath = Join-Path $installerDir 'StoryForgeAI-Setup-0.1.0.exe'
Push-Location $repoRoot
try {
    rustc --edition=2021 -C opt-level=z -C strip=symbols scripts\installer_bootstrap.rs -o $installerPath
    if ($LASTEXITCODE -ne 0) { throw 'Rust installer bootstrapper build failed.' }
} finally { Pop-Location }
if (-not (Test-Path $installerPath)) { throw 'Rust installer bootstrapper did not create the setup executable.' }
Write-Output "Installer created: $installerPath"
Write-Output "Installer size: $([math]::Round((Get-Item $installerPath).Length / 1MB, 1)) MB"
