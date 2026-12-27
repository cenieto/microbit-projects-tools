# Builds two programs in dist\, each in a single file:
#
#   estacion-thingspeak-cli.exe  the command line of cli.py (with a console)
#   estacion-thingspeak.exe      the window of gui.py (no console), which carries the
#                                command line inside: the tabs "Fichero" and "USB" run it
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
& $venvPython -m pip install --quiet .\packages\roby .\packages\microbit-tools "pyinstaller>=6.11,<7"
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

# The command line first: the window carries it inside.
& $venvPython -m PyInstaller --noconfirm --clean --onefile --console `
    --name estacion-thingspeak-cli `
    --specpath build `
    windows\estacion-thingspeak-cli.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed (command line)" }

& $venvPython -m PyInstaller --noconfirm --onefile --windowed `
    --name estacion-thingspeak `
    --specpath build `
    --add-data "$PWD\dist\estacion-thingspeak-cli.exe;." `
    windows\estacion-thingspeak.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed (window)" }

Write-Host "Built dist\estacion-thingspeak.exe and dist\estacion-thingspeak-cli.exe"
