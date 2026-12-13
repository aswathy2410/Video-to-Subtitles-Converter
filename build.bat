@echo off
REM Builds TextIT into:
REM   dist\TextIT-Setup.exe   installer with desktop shortcut - share this one
REM   dist\TextIT-win64.zip   portable version, no install needed
REM Runs setup.bat first, so it also works on a fresh copy of this folder.
REM
REM Usage:  build.bat            (bundles both speech models - works offline)
REM         build.bat none       (no models; downloaded on first use instead)
setlocal
cd /d "%~dp0"
set "BUNDLE=base.en small.en"
if /i "%~1"=="none" set "BUNDLE="

set "VPY=%~dp0.venv\Scripts\python.exe"
set "ISCC=%~dp0.tools\innosetup\ISCC.exe"

REM 1-3. Private Python environment (setup.bat does nothing slow if it already exists)
call "%~dp0setup.bat" || goto :err

REM 4. Build the app
"%VPY%" -m PyInstaller --noconfirm --clean --windowed --name "TextIT" ^
  --icon textit.ico --add-data "textit.ico;." ^
  --collect-all faster_whisper --collect-all ctranslate2 ^
  --collect-all onnxruntime --collect-all av ^
  --collect-all customtkinter --collect-all tkinterdnd2 ^
  textit.py || goto :err

REM 5. Bundle the speech models so users need no internet
for %%M in (%BUNDLE%) do (
  echo Bundling the %%M model...
  "%VPY%" -c "from faster_whisper import download_model; download_model('%%M', output_dir=r'dist\TextIT\models\%%M')" || goto :err
)

REM 6. Portable zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\TextIT' -DestinationPath 'dist\TextIT-win64.zip' -Force" || goto :err

REM 7. Installer with desktop shortcut
if not exist "%ISCC%" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0get-innosetup.ps1" || goto :err
)
echo Building the installer - this takes a few minutes...
"%ISCC%" /Q installer.iss || goto :err

echo.
echo Done!
echo   Installer : dist\TextIT-Setup.exe   - share this one
echo   Portable  : dist\TextIT-win64.zip
exit /b 0

:err
echo.
echo Build failed - see the messages above.
exit /b 1
