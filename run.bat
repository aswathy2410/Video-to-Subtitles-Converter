@echo off
REM Runs TextIT! straight from the code, without building it.
REM Example: run.bat                                  -> opens the window
REM          run.bat --cli "C:\Videos" --speed quick  -> runs in this terminal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call "%~dp0setup.bat" || exit /b 1
)
".venv\Scripts\python.exe" textit.py %*
