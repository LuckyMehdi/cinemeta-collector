$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

$PythonBin = if ($env:PYTHON_BIN) { $env:PYTHON_BIN } else { "py" }

if ($PythonBin -eq "py") {
    & $PythonBin -3 -m venv .venv
} else {
    & $PythonBin -m venv .venv
}
& .\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r requirements.txt

Write-Host "Setup complete."
Write-Host "Activate with: .\.venv\Scripts\Activate.ps1"
Write-Host "Create src\.env with TMDB_TOKEN and OMDB_API_KEY before running the workflow."
