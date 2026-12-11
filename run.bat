@echo off
rem Run ModShot from source. First time: creates a virtual environment and installs packages.
cd /d "%~dp0"
if not exist .venv (
    echo Setting up for the first time...
    py -3.12 -m venv .venv || py -3 -m venv .venv || python -m venv .venv
    .venv\Scripts\python -m pip install --upgrade pip
    .venv\Scripts\python -m pip install -r requirements.txt
)
.venv\Scripts\python -m modshot
