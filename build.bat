@echo off
rem Build ModShot.exe with PyInstaller, then the installer with Inno Setup (if installed).
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv || python -m venv .venv
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m unittest discover tests || goto :error
.venv\Scripts\pyinstaller --noconfirm ModShot.spec || goto :error
echo.
echo Built dist\ModShot\ModShot.exe

set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if exist %ISCC% (
    %ISCC% installer\ModShot.iss || goto :error
    echo Installer: installer\Output
) else (
    echo Inno Setup 6 not found - skipping the installer. Get it from jrsoftware.org/isinfo.php
)
goto :eof
:error
echo Build failed.
exit /b 1
