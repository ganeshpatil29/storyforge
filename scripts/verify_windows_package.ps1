[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$installer = Join-Path $repoRoot 'dist\installers\StoryForgeAI-Setup-0.1.0.exe'
if (-not (Test-Path $installer)) { throw "Build the package first: $installer was not found." }
$token = [guid]::NewGuid().ToString('N')
$installRoot = Join-Path $env:LOCALAPPDATA "Programs\StoryForge-QA-$token"
$dataRoot = Join-Path $env:TEMP "StoryForge-QA-Data-$token"
$logsRoot = Join-Path $env:TEMP "StoryForge-QA-Logs-$token"
$previousDataOverride = $env:STORYFORGE_DATA_DIR
$previousLogOverride = $env:STORYFORGE_LOG_DIR
$installArgs = @('--install-root', "`"$installRoot`"", '--data-root', "`"$dataRoot`"", '--skip-launch', '--skip-registration', '--quiet')
$portProbe = $null
$appProcess = $null

function Invoke-QAInstaller {
    $process = Start-Process -FilePath $installer -ArgumentList $installArgs -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "Setup executable failed with exit code $($process.ExitCode)." }
    if (-not (Test-Path (Join-Path $installRoot 'StoryForge AI.exe'))) { throw 'Setup did not install the desktop executable.' }
    if (-not (Test-Path (Join-Path $installRoot 'resources\backend\runtime\python.exe'))) { throw 'Setup did not install the bundled Python runtime.' }
}

function Wait-QAHealth([int]$Seconds = 45) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        if ($appProcess.HasExited) { throw 'The packaged desktop app exited before the backend became healthy.' }
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/health' -TimeoutSec 2
            if ($health.data.status -eq 'ok' -and $health.data.database -eq 'ok') { return }
        } catch {}
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $deadline)
    throw 'The packaged backend did not become healthy.'
}

function Start-QADesktop {
    $env:STORYFORGE_DATA_DIR = $dataRoot
    $env:STORYFORGE_LOG_DIR = $logsRoot
    $script:appProcess = Start-Process -FilePath (Join-Path $installRoot 'StoryForge AI.exe') -WorkingDirectory $installRoot -PassThru
    Wait-QAHealth
}

function Stop-QADesktop {
    if (-not $script:appProcess -or $script:appProcess.HasExited) { return }
    if (-not $script:appProcess.CloseMainWindow()) { throw 'Could not request a graceful close of the packaged desktop window.' }
    if (-not $script:appProcess.WaitForExit(30000)) { throw 'Desktop app did not exit after the graceful close request.' }
    $script:appProcess = $null
    $deadline = (Get-Date).AddSeconds(10)
    do {
        try { Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/health' -TimeoutSec 1 | Out-Null; Start-Sleep -Milliseconds 250 }
        catch { return }
    } while ((Get-Date) -lt $deadline)
    throw 'Backend remained listening after the desktop app exited.'
}

try {
    $portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 8000)
    $portProbe.Start()
    $portProbe.Stop()
    $portProbe = $null

    Invoke-QAInstaller
    Start-QADesktop
    $created = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/v1/projects' -ContentType 'application/json' -Body '{"name":"Windows package QA persistence"}'
    $projectId = $created.data.id
    Stop-QADesktop

    $marker = Join-Path $installRoot 'old-version-marker.txt'
    Set-Content -LiteralPath $marker -Value 'old-install marker' -Encoding Ascii
    Invoke-QAInstaller
    if (Test-Path $marker) { throw 'Upgrade did not replace prior application files.' }
    if (-not (Test-Path (Join-Path $dataRoot 'storyforge.sqlite3'))) { throw 'Upgrade did not preserve the database.' }

    Start-QADesktop
    $projects = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/v1/projects'
    if (-not (@($projects.data | Where-Object id -eq $projectId).Count -eq 1)) { throw 'Project data did not survive the application upgrade.' }
    Stop-QADesktop

    & powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File (Join-Path $installRoot 'uninstall.ps1') -SkipRegistrationCleanup
    if ($LASTEXITCODE -ne 0) { throw 'Uninstaller failed.' }
    if (Test-Path $installRoot) { throw 'Uninstall left application files behind.' }
    if (-not (Test-Path (Join-Path $dataRoot 'storyforge.sqlite3'))) { throw 'Uninstall removed user data without an explicit remove-data option.' }
    Write-Output 'PASS: isolated install, backend health/database, project creation, upgrade persistence, graceful shutdown and data-preserving uninstall.'
} finally {
    if ($portProbe) { $portProbe.Stop() }
    if ($appProcess -and -not $appProcess.HasExited) {
        try { $null = $appProcess.CloseMainWindow(); $null = $appProcess.WaitForExit(10000) } catch {}
    }
    Remove-Item -LiteralPath $installRoot -Recurse -Force -ErrorAction SilentlyContinue
    $programsRoot = [IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA 'Programs'))
    Get-ChildItem -LiteralPath $programsRoot -Directory -Filter '.storyforge-stage-*' -ErrorAction SilentlyContinue | ForEach-Object {
        $candidate = [IO.Path]::GetFullPath($_.FullName)
        if ($candidate.StartsWith($programsRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -and $_.Name -match '^\.storyforge-stage-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $candidate -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    Remove-Item -LiteralPath $dataRoot -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $logsRoot -Recurse -Force -ErrorAction SilentlyContinue
    if ($null -eq $previousDataOverride) { Remove-Item Env:STORYFORGE_DATA_DIR -ErrorAction SilentlyContinue } else { $env:STORYFORGE_DATA_DIR = $previousDataOverride }
    if ($null -eq $previousLogOverride) { Remove-Item Env:STORYFORGE_LOG_DIR -ErrorAction SilentlyContinue } else { $env:STORYFORGE_LOG_DIR = $previousLogOverride }
}
