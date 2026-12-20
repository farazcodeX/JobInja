[CmdletBinding()]
param(
    [string]$OutputRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) "wheelhouse"),
    [string]$ArchiveOutput = (Join-Path (Split-Path -Parent $PSScriptRoot) "dist-dependency-recovery"),
    [string]$IndexUrl = "",
    [switch]$SkipPipUpgrade
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Fail([string]$Message) {
    Write-Error $Message
    exit 1
}
function Invoke-PipDownload([string[]]$Arguments, [string]$LogPath) {
    Write-Host "`n> python -m pip download $($Arguments -join ' ')"
    & py -3.13 -m pip download @Arguments 2>&1 | Tee-Object -FilePath $LogPath -Append
    if ($LASTEXITCODE -ne 0) { Fail "pip download failed. See $LogPath. No partial wheelhouse is marked complete." }
}
function Invoke-Manifest([string]$WheelDir, [string]$Requirements, [string]$Target, [string]$LogPath) {
    & py -3.13 (Join-Path $Root "scripts\verify_wheelhouse.py") --wheelhouse $WheelDir --requirements (Join-Path $Root $Requirements) --target-platform $Target --write-manifest 2>&1 | Tee-Object -FilePath $LogPath -Append
    if ($LASTEXITCODE -ne 0) { Fail "Wheel metadata, pin, platform-tag, or integrity validation failed for $WheelDir. See $LogPath." }
}
function Write-HashManifest([string]$Directory) {
    $lines = @()
    Get-ChildItem -LiteralPath $Directory -File -Recurse | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | Sort-Object FullName | ForEach-Object {
        $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        $relative = $_.FullName.Substring($Directory.Length).TrimStart('\','/')
        $lines += "$hash  $relative"
    }
    Set-Content -LiteralPath (Join-Path $Directory "SHA256SUMS.txt") -Value $lines -Encoding utf8
}
function New-PlatformArchive([string]$PlatformName) {
    $source = Join-Path $OutputRoot $PlatformName
    $zip = Join-Path $ArchiveOutput "jobinja-wheelhouse-$PlatformName-py313.zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
    Compress-Archive -Path (Join-Path $source "*") -DestinationPath $zip -CompressionLevel Optimal
    $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    Add-Content -LiteralPath (Join-Path $ArchiveOutput "ARCHIVE_SHA256SUMS.txt") -Value "$hash  $(Split-Path -Leaf $zip)" -Encoding utf8
    Write-Host "Created $zip ($hash)"
}

# This bootstrap runs on Windows x64 so it can resolve target markers and validate the Windows interpreter.
& py -3.13 -c "import platform,sys; print(sys.version); print(platform.platform(), platform.machine()); assert sys.version_info[:2] == (3,13); assert platform.machine().lower() in ('amd64','x86_64'); assert sys.platform == 'win32'"
if ($LASTEXITCODE -ne 0) { Fail "Install CPython 3.13 x64 for Windows and the Python launcher before running this script." }

if (-not $SkipPipUpgrade) {
    & py -3.13 -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { Fail "Could not upgrade pip. Re-run with -SkipPipUpgrade only if the existing pip is sufficiently current." }
}
& py -3.13 -m pip --version
if ($LASTEXITCODE -ne 0) { Fail "pip is unavailable for Python 3.13." }

$Platforms = @("linux-x86_64", "windows-x86_64")
New-Item -ItemType Directory -Force -Path $ArchiveOutput | Out-Null
$Sets = @(
    @{ Name = "demo"; Requirements = "requirements-demo.txt" },
    @{ Name = "verification"; Requirements = "requirements-verification.txt" }
)
foreach ($platformName in $Platforms) {
    foreach ($set in $Sets) {
        $targetDir = Join-Path (Join-Path $OutputRoot $platformName) $set.Name
        New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
        $logPath = Join-Path (Join-Path $OutputRoot $platformName) "$($set.Name)-download.log"
        if (Test-Path -LiteralPath $logPath) { Remove-Item -LiteralPath $logPath -Force }
        $args = @(
            "--only-binary=:all:",
            "--dest", $targetDir,
            "-r", (Join-Path $Root $set.Requirements)
        )
        if ($platformName -eq "windows-x86_64") {
            $args += @("--platform", "win_amd64", "--python-version", "3.13", "--implementation", "cp", "--abi", "cp313")
        } else {
            $args += @(
                "--platform", "manylinux_2_28_x86_64",
                "--platform", "manylinux_2_17_x86_64",
                "--platform", "manylinux2014_x86_64",
                "--python-version", "3.13",
                "--implementation", "cp",
                "--abi", "cp313"
            )
        }
        if ($IndexUrl) { $args += @("--index-url", $IndexUrl) }
        Invoke-PipDownload -Arguments $args -LogPath $logPath
        $target = if ($platformName -eq "linux-x86_64") { "linux-x86_64" } else { "windows-x86_64" }
        Invoke-Manifest -WheelDir $targetDir -Requirements $set.Requirements -Target $target -LogPath $logPath
    }
    $platformDir = Join-Path $OutputRoot $platformName
    $downloadEvidence = @{
        target = $platformName
        python = "CPython 3.13"
        architecture = "x86_64"
        downloaded_on = "Windows x86_64 CPython 3.13 connected host"
        download_resolver = "pip download --only-binary=:all: with explicit target tags"
        cross_target_download_completed = $true
        native_dependency_closure_verified = $false
        requirement_sets = @("demo", "verification")
        native_target_install_test = $false
    } | ConvertTo-Json -Depth 6
    Set-Content -LiteralPath (Join-Path $platformDir "download-status.json") -Value $downloadEvidence -Encoding utf8
    Write-HashManifest -Directory $platformDir
}
if (Test-Path -LiteralPath (Join-Path $ArchiveOutput "ARCHIVE_SHA256SUMS.txt")) {
    Remove-Item -LiteralPath (Join-Path $ArchiveOutput "ARCHIVE_SHA256SUMS.txt") -Force
}
foreach ($platformName in $Platforms) { New-PlatformArchive -PlatformName $platformName }

Write-Host "`nRecovery artifacts created:"
Get-ChildItem -LiteralPath $ArchiveOutput -File | Select-Object Name,Length
Write-Host "The Windows wheelhouse is cross-target downloaded but this script does not claim Linux native installation acceptance."
Write-Host "The Linux wheelhouse is cross-target downloaded; install and run scripts/install_demo_offline.sh on the actual Linux target."
