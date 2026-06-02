@echo off
setlocal

cd /d "%~dp0\.."

if "%PYTHON_BIN%"=="" (
  set "PYTHON_BIN=py"
)

if "%PYTHON_BIN%"=="py" (
  %PYTHON_BIN% -3 -m venv .venv
) else (
  %PYTHON_BIN% -m venv .venv
)
if errorlevel 1 exit /b 1

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
if errorlevel 1 exit /b 1

python -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

echo Setup complete.
echo Activate with: .venv\Scripts\activate.bat
echo Create src\.env with TMDB_TOKEN and OMDB_API_KEY before running the workflow.
