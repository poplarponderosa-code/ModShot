@echo off
rem Build ModShot.exe with PyInstaller, then the installer with Inno Setup (if installed).
cd /d "%~dp0"
if not exist .venv (
    py -3.12 -m venv .venv || py -3 -m venv .venv || python -m venv .venv
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q tests || goto :error
.venv\Scripts\pyinstaller --noconfirm ModShot.spec || goto :error
echo.
echo Built dist\ModShot\ModShot.exe

rem Inno Setup can be in Program Files or (per-user install) in your AppData folder.
set ISCC=
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
    if not defined ISCC if exist %%P set ISCC=%%P
)
if defined ISCC (
    %ISCC% installer\ModShot.iss || goto :error
    echo Installer: installer\Output
) else (
    echo Inno Setup 6 not found - skipping the installer. Get it from jrsoftware.org/isinfo.php
    echo Or open installer\ModShot.iss in Inno Setup and choose Build, Compile.
)
goto :eof
:error
echo Build failed.
exit /b 1
