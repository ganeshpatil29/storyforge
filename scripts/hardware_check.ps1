[CmdletBinding()]
param([switch]$Json)

$ErrorActionPreference = 'Continue'

function Get-SafeValue([scriptblock]$Action, $Fallback = 'Unknown') {
    try {
        $value = & $Action
        if ($null -eq $value -or [string]::IsNullOrWhiteSpace([string]$value)) { return $Fallback }
        return $value
    } catch { return $Fallback }
}

function Get-CommandInfo([string]$Name, [string[]]$Arguments = @('--version')) {
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if (!$command) { return [pscustomobject]@{ Found = $false; Succeeded = $false; Path = $null; Version = 'Not installed or not on PATH' } }
    $output = @(& $command.Source @Arguments 2>&1)
    $exitCode = $LASTEXITCODE
    $version = if ($output.Count) { [string]$output[0] } else { 'No version output' }
    return [pscustomobject]@{ Found = $true; Succeeded = ($null -eq $exitCode -or $exitCode -eq 0); Path = $command.Source; Version = $version.Trim(); ExitCode = $exitCode }
}

function Get-MsvcInfo {
    $vswhereCandidates = @(
        (Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'),
        (Join-Path $env:ProgramFiles 'Microsoft Visual Studio\Installer\vswhere.exe')
    )
    foreach ($vswhere in $vswhereCandidates) {
        if (!(Test-Path $vswhere)) { continue }
        $instance = & $vswhere -latest -products '*' -property installationPath 2>$null
        if (!$instance) { continue }
        $compiler = Get-ChildItem (Join-Path $instance 'VC\Tools\MSVC') -Filter cl.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($compiler) {
            $compilerVersion = $compiler.Directory.Parent.Parent.Parent.Name
            return [pscustomobject]@{ Found = $true; Succeeded = $true; Path = $compiler.FullName; Version = $compilerVersion }
        }
    }
    return [pscustomobject]@{ Found = $false; Succeeded = $false; Path = $null; Version = 'MSVC compiler not found' }
}

$os = Get-SafeValue { Get-CimInstance Win32_OperatingSystem -ErrorAction Stop } $null
$cpu = @(Get-SafeValue { Get-CimInstance Win32_Processor -ErrorAction Stop } @()) | Select-Object -First 1
$memoryModules = @(Get-SafeValue { Get-CimInstance Win32_PhysicalMemory -ErrorAction Stop } @())
$gpus = @(Get-SafeValue { Get-CimInstance Win32_VideoController -ErrorAction Stop } @())
$volumes = @(Get-SafeValue { Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' -ErrorAction Stop } @())

$ramInstalled = if ($memoryModules.Count) { [math]::Round((($memoryModules | Measure-Object -Property Capacity -Sum).Sum / 1GB), 2) } else { 'Unknown' }
$ramAvailable = if ($os -and $os.FreePhysicalMemory) { [math]::Round(($os.FreePhysicalMemory / 1MB), 2) } else { 'Unknown' }

$diskInfo = foreach ($volume in $volumes) {
    [pscustomobject]@{
        Drive = $volume.DeviceID
        Label = $volume.VolumeName
        FileSystem = $volume.FileSystem
        CapacityGB = [math]::Round(($volume.Size / 1GB), 2)
        FreeGB = [math]::Round(($volume.FreeSpace / 1GB), 2)
    }
}

$dxVersion = 'Unknown'
$dxdiag = Get-Command dxdiag.exe -ErrorAction SilentlyContinue
if ($dxdiag) {
    $dxFile = Join-Path ([IO.Path]::GetTempPath()) ("storyforge-dxdiag-{0}.txt" -f [guid]::NewGuid())
    try {
        $process = Start-Process -FilePath $dxdiag.Source -ArgumentList @('/whql:off', '/t', $dxFile) -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop
        if ($process.ExitCode -eq 0 -and (Test-Path $dxFile)) {
            $line = Select-String -Path $dxFile -Pattern '^DirectX Version:' -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($line) { $dxVersion = ($line.Line -split ':', 2)[1].Trim() }
        }
    } catch { } finally { Remove-Item -LiteralPath $dxFile -Force -ErrorAction SilentlyContinue }
}

$software = [ordered]@{
    Git = (Get-CommandInfo 'git')
    Python = (Get-CommandInfo 'python')
    Python312 = (Get-CommandInfo 'python3.12')
    Node = (Get-CommandInfo 'node')
    Rust = (Get-CommandInfo 'rustc')
    CppCompiler = (Get-MsvcInfo)
    Blender = (Get-CommandInfo 'blender')
    FFmpeg = (Get-CommandInfo 'ffmpeg' @('-version'))
}
if (!$software.Python312.Found) {
    $pythonOnPath = Get-Command python -ErrorAction SilentlyContinue
    $candidatePaths = @((Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'), (Join-Path $env:ProgramFiles 'Python312\python.exe'))
    if ($pythonOnPath) { $candidatePaths += [IO.Path]::GetFullPath((Join-Path (Split-Path $pythonOnPath.Source -Parent) '..\Python312\python.exe')) }
    foreach ($candidate in $candidatePaths) {
        if (Test-Path $candidate) { $software.Python312 = Get-CommandInfo $candidate; break }
    }
}
$vulkan = Get-CommandInfo 'vulkaninfo' @('--summary')
if ($vulkan.Version -match '^(ERROR|Failed|Error):') { $vulkan.Succeeded = $false }

$report = [ordered]@{
    CollectedAt = (Get-Date).ToString('o')
    OperatingSystem = [ordered]@{
        Name = if ($os) { $os.Caption } else { 'Unknown' }
        Version = if ($os) { $os.Version } else { 'Unknown' }
        Build = if ($os) { $os.BuildNumber } else { 'Unknown' }
        Architecture = if ($os) { $os.OSArchitecture } else { $env:PROCESSOR_ARCHITECTURE }
    }
    CPU = [ordered]@{
        Name = if ($cpu) { $cpu.Name.Trim() } else { 'Unknown' }
        Cores = if ($cpu) { $cpu.NumberOfCores } else { 'Unknown' }
        LogicalProcessors = if ($cpu) { $cpu.NumberOfLogicalProcessors } else { 'Unknown' }
    }
    Memory = [ordered]@{ InstalledGB = $ramInstalled; AvailableGB = $ramAvailable }
    GPUs = @($gpus | ForEach-Object {
        [pscustomobject]@{
            Name = $_.Name
            DriverVersion = $_.DriverVersion
            AdapterRAMBytes = $_.AdapterRAM
            DedicatedMemoryGB = 'Unknown: Windows CIM may not expose the actual GPU memory budget'
            SharedMemoryGB = 'Unknown: query the Windows graphics memory budget or vendor utility'
        }
    })
    Graphics = [ordered]@{
        DirectXVersion = $dxVersion
        Vulkan = $vulkan
    }
    FixedDisks = @($diskInfo)
    Software = $software
    Notes = @(
        'AdapterRAMBytes is included as reported by Windows CIM and may be incomplete or capped; it is not treated as confirmed VRAM.',
        'Missing commands may be installed but unavailable on PATH.',
        'This script reads system information only and does not install software or models.'
    )
}

if ($Json) {
    $report | ConvertTo-Json -Depth 8
} else {
    $report | ConvertTo-Json -Depth 8
}
