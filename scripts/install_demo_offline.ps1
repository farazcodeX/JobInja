[CmdletBinding()]
param(
    [switch]$Verification,
    [string]$VenvPath = (Join-Path (Split-Path -Parent $PSScriptRoot) ".venv-jobinja"),
    [string]$WheelhouseRoot = (Join-Path (Split-Path -Parent $PSScriptRoot) "wheelhouse\windows-x86_64")
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

function Fail([string]$Message) {
    Write-Error $Message
    exit 1
}

$PythonCommand = Get-Command py -ErrorAction SilentlyContinue
if ($PythonCommand) {
    & py -3.13 -c "import platform,sys; assert sys.version_info[:2] == (3,13); assert platform.machine().lower() in ('amd64','x86_64'); assert sys.platform == 'win32'"
    if ($LASTEXITCODE -ne 0) { Fail "Python 3.13 x64 for Windows was not found through the py launcher." }
    $BasePythonArgs = @("-3.13")
    $BasePython = "py"
} else {
    $PythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PythonCommand) { Fail "Python 3.13 x64 was not found. Install CPython 3.13 x64 first." }
    & python -c "import platform,sys; assert sys.version_info[:2] == (3,13); assert platform.machine().lower() in ('amd64','x86_64'); assert sys.platform == 'win32'"
    if ($LASTEXITCODE -ne 0) { Fail "The python command is not CPython 3.13 x64 on Windows." }
    $BasePython = "python"
    $BasePythonArgs = @()
}

if (Test-Path -LiteralPath $VenvPath) {
    if (-not (Test-Path -LiteralPath (Join-Path $VenvPath "pyvenv.cfg"))) {
        Fail "Refusing to reuse '$VenvPath': it exists but is not a Python virtual environment."
    }
} else {
    & $BasePython @BasePythonArgs -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { Fail "Failed to create virtual environment at '$VenvPath'." }
}

$VenvPython = Join-Path $VenvPath "Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) { Fail "Virtual environment interpreter is missing: $VenvPython" }
& $VenvPython -c "import platform,sys; assert sys.version_info[:2] == (3,13); assert platform.machine().lower() in ('amd64','x86_64'); assert sys.platform == 'win32'"
if ($LASTEXITCODE -ne 0) { Fail "The existing virtual environment is not CPython 3.13 x64 for Windows." }

$DemoWheels = Join-Path $WheelhouseRoot "demo"
if (-not (Test-Path -LiteralPath $DemoWheels)) { Fail "Demo wheelhouse not found: $DemoWheels" }
& $VenvPython (Join-Path $Root "scripts\verify_wheelhouse.py") --wheelhouse $DemoWheels --requirements (Join-Path $Root "requirements-demo.txt") --target-platform native --verify-manifest --resolve
if ($LASTEXITCODE -ne 0) { Fail "Demo wheelhouse integrity or native offline dependency-closure validation failed." }

& $VenvPython -m pip install --no-index --only-binary=:all: --find-links $DemoWheels -r (Join-Path $Root "requirements-demo.txt")
if ($LASTEXITCODE -ne 0) { Fail "Offline Demo Mode dependency installation failed." }
& $VenvPython (Join-Path $Root "scripts\check_demo_environment.py")
if ($LASTEXITCODE -ne 0) { Fail "Demo Mode dependency validation failed." }
& $VenvPython -m pip check
if ($LASTEXITCODE -ne 0) { Fail "pip check reported an installed dependency conflict." }

if ($Verification) {
    $VerifyWheels = Join-Path $WheelhouseRoot "verification"
    if (-not (Test-Path -LiteralPath $VerifyWheels)) { Fail "Verification wheelhouse not found: $VerifyWheels" }
    & $VenvPython (Join-Path $Root "scripts\verify_wheelhouse.py") --wheelhouse $VerifyWheels --requirements (Join-Path $Root "requirements-verification.txt") --target-platform native --verify-manifest --resolve
    if ($LASTEXITCODE -ne 0) { Fail "Verification wheelhouse integrity or native offline dependency-closure validation failed." }
    & $VenvPython -m pip install --no-index --only-binary=:all: --find-links $VerifyWheels -r (Join-Path $Root "requirements-verification.txt")
    if ($LASTEXITCODE -ne 0) { Fail "Offline verification dependency installation failed." }
    & $VenvPython -m pip check
    if ($LASTEXITCODE -ne 0) { Fail "pip check reported an installed dependency conflict." }
}

Write-Host "Offline installation completed successfully."
Write-Host "Virtual environment: $VenvPath"
if ($Verification) {
    Write-Host "Installed Demo Mode and verification dependencies."
} else {
    Write-Host "Installed Demo Mode dependencies. Add -Verification to install test/browser dependencies."
}
