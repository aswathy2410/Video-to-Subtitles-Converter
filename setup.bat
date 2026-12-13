@echo off
REM Creates the private Python environment for TextIT (run once).
REM Everything goes into this folder: .tools (uv + Python 3.12) and .venv (libraries).
REM System Python is never used or changed. Delete .tools and .venv to remove it all.
setlocal
cd /d "%~dp0"
set "TOOLS=%~dp0.tools"
set "UV=%TOOLS%\uv\uv.exe"
set "UV_PYTHON_INSTALL_DIR=%TOOLS%\python"
set "UV_CACHE_DIR=%TOOLS%\cache"
set "UV_PYTHON_PREFERENCE=only-managed"
set "VPY=%~dp0.venv\Scripts\python.exe"

REM 1. Get uv, a single-file Python manager, into .tools\uv
if not exist "%UV%" (
  echo Downloading uv - private Python manager...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ErrorActionPreference='Stop'; $t='%TOOLS%'; New-Item -ItemType Directory -Force \"$t\uv\" | Out-Null; Invoke-WebRequest 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip' -OutFile \"$t\uv.zip\"; Expand-Archive \"$t\uv.zip\" \"$t\uv-tmp\" -Force; Get-ChildItem \"$t\uv-tmp\" -Recurse -Filter uv.exe | Select-Object -First 1 | Copy-Item -Destination \"$t\uv\uv.exe\"; Remove-Item \"$t\uv.zip\",\"$t\uv-tmp\" -Recurse -Force" || goto :err
)

REM 2. Private Python 3.12 + virtual environment in .venv
if not exist "%VPY%" (
  echo Setting up private Python 3.12 in .venv ...
  "%UV%" venv .venv --python 3.12 || goto :err
)

REM 3. Libraries (quick when they are already installed)
echo Installing libraries...
"%UV%" pip install --python "%VPY%" -r requirements.txt pyinstaller || goto :err

echo.
echo Environment ready.
exit /b 0

:err
echo.
echo Setup failed - see the messages above.
exit /b 1
