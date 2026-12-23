"""Entry point that PyInstaller turns into estacion-thingspeak-cli.exe: the command line.

The window (estacion-thingspeak.exe) carries this program inside and runs it for the
"Fichero" and "USB" tabs.
"""

import sys

from microbit_projects_tools.cli import main

sys.exit(main())
