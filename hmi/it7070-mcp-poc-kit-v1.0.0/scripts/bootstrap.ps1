[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$PythonExe
)
$ErrorActionPreference = 'Stop'
$kitRoot = Split-Path -Parent $PSScriptRoot

if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    $cmd = Get-Command $PythonExe -ErrorAction SilentlyContinue
    if (-not $cmd) { throw "Python executable not found: $PythonExe" }
    $PythonExe = $cmd.Source
}
Write-Host "Using Python: $PythonExe"
& $PythonExe -c "import sys; print('Python %d.%d.%d' % sys.version_info[:3]); sys.exit(0 if sys.version_info >= (3,11) else 3)" 2>&1 | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) { throw "Python 3.11 or newer is required (do not install anything automatically)." }

$venvDir = Join-Path $kitRoot '.venv'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    Write-Host "Creating kit-local virtual environment: $venvDir"
    & $PythonExe -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { throw "python -m venv failed with exit code $LASTEXITCODE" }
}
$wheel = Join-Path $kitRoot 'dist\itpeasy-0.7.9+guardrails.20261221-py3-none-any.whl'
if (-not (Test-Path -LiteralPath $wheel -PathType Leaf)) { throw "Missing bundled wheel: $wheel" }
Write-Host "Installing bundled wheel offline into the kit-local .venv only ..."
& $venvPython -m pip install --no-index --no-deps --disable-pip-version-check --force-reinstall $wheel
if ($LASTEXITCODE -ne 0) { throw "Offline pip install failed with exit code $LASTEXITCODE" }
& $venvPython -c "import importlib.metadata as m; print('itpeasy in .venv:', m.version('itpeasy'))"
if ($LASTEXITCODE -ne 0) { throw "itpeasy import check failed" }

foreach ($d in @('logs', 'work', 'itpeasy-data')) {
    $p = Join-Path $kitRoot $d
    if (-not (Test-Path -LiteralPath $p)) { New-Item -ItemType Directory -Path $p | Out-Null }
}
$cfg = [ordered]@{
    command = $venvPython
    args = @('-m', 'itpeasy', 'mcp')
    env = [ordered]@{
        ITP_DATA_DIR = (Join-Path $kitRoot 'itpeasy-data')
        PYTHONUTF8 = '1'
    }
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$cfgPath = Join-Path $kitRoot 'mcp-config.local.json'
[System.IO.File]::WriteAllText($cfgPath, ($cfg | ConvertTo-Json -Depth 5), $utf8NoBom)
Write-Host "Bootstrap OK. Wrote mcp-config.local.json (generic stdio config; not registered anywhere)."
Write-Host "Next: & '$venvPython' '$kitRoot\scripts\check_environment.py'"
