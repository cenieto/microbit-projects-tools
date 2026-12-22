# Builds dist\estacion-thingspeak.exe, the window of gui.py in a single file.
#
# Run it on Windows, from the root of the repository, with Python 3.12 or newer
# (with tkinter, which the python.org installer includes):
#
#     powershell -ExecutionPolicy Bypass -File windows\build.ps1
#
# Set $env:PYTHON to choose the interpreter (default: py -3).
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$python = if ($env:PYTHON) { $env:PYTHON } else { "py" }
$pythonArgs = if ($env:PYTHON) { @() } else { @("-3") }

& $python @pythonArgs -m venv .venv-windows
if ($LASTEXITCODE -ne 0) { throw "venv failed" }
$venvPython = ".venv-windows\Scripts\python.exe"

& $venvPython -m pip install --quiet --upgrade pip
& $venvPython -m pip install --quiet . "pyinstaller>=6.11,<7"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

& $venvPython -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name estacion-thingspeak `
    --specpath build `
    windows\estacion-thingspeak.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

Write-Host "Built dist\estacion-thingspeak.exe"
