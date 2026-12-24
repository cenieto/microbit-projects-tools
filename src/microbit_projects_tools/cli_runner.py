"""
Runs the command line (cli.py) in another process, for the window.

The window does not upload anything itself: it builds the arguments of the order, runs
it and passes on every line the order writes. This module has no window, so it can be
tested.
"""

import contextlib
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Mapping
from pathlib import Path
from typing import IO

CLI_EXECUTABLE_NAME = "estacion-thingspeak-cli.exe"
"""The command line program that the .exe of the window carries inside."""

API_KEY_ENV = "THINGSPEAK_API_KEY"
"""The key goes to the order by the environment, not in its arguments, which other
programs of the computer can see."""

PUMP_JOIN_TIMEOUT_S = 2.0
"""How long to wait for the last lines once the order has ended. A process left behind
by the order could keep the pipes open for ever, and the window would never be freed."""

Line = tuple[str, str | int | None]
"""(kind, value) put in the queue: "out" and "error" with a line of text, and "stopped"
with the exit code of the order."""


def cli_program() -> list[str]:
    """
    Returns the command that runs the command line program.

    In the .exe it is the program carried inside; otherwise, this same Python.
    """
    if getattr(sys, "frozen", False):
        bundle_folder = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return [str(bundle_folder / CLI_EXECUTABLE_NAME)]
    return [sys.executable, "-m", "microbit_projects_tools.cli"]


def field_arguments(fields: Mapping[int, str] | None) -> list[str]:
    """
    Returns the --campo arguments for the mapping of fields to keys of the line; none if
    there is no mapping, so that the command line uses the fields of the station.
    """
    arguments: list[str] = []
    for number, name in sorted((fields or {}).items()):
        arguments += ["--campo", f"{number}={name}"]
    return arguments


def file_arguments(
    channel_id: int,
    file_path: Path,
    interval_s: float,
    fields: Mapping[int, str] | None = None,
) -> list[str]:
    """
    Returns the arguments of the order "fichero".
    """
    return [
        "fichero",
        "--canal",
        str(channel_id),
        *field_arguments(fields),
        "--fichero",
        str(file_path),
        "--intervalo",
        f"{interval_s:g}",
    ]


def usb_arguments(
    channel_id: int, port: str, fields: Mapping[int, str] | None = None
) -> list[str]:
    """
    Returns the arguments of the order "usb".
    """
    return [
        "usb",
        "--canal",
        str(channel_id),
        *field_arguments(fields),
        "--puerto",
        port,
    ]


class CliRun:
    """
    An order of the command line running in its own process.
    """

    def __init__(self, arguments: list[str], api_key: str, lines: "queue.Queue[Line]"):
        """
        Args:
            arguments: The order and its arguments, e.g. from file_arguments.
            api_key: The write API key of the channel.
            lines: Where every line the order writes is put; see Line.
        """
        self.lines = lines
        self.is_stopping = False
        environment = {
            **os.environ,
            API_KEY_ENV: api_key,
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
            # The .exe of the window starts another .exe: tell PyInstaller that the new
            # one is a program of its own, not a part of the first.
            "PYINSTALLER_RESET_ENVIRONMENT": "1",
        }
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.process = subprocess.Popen(
            [*cli_program(), *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment,
            creationflags=creation_flags,
        )
        self.threads = [
            threading.Thread(
                target=self._pump, args=(self.process.stdout, "out"), daemon=True
            ),
            threading.Thread(
                target=self._pump, args=(self.process.stderr, "error"), daemon=True
            ),
        ]

    def start(self) -> None:
        """
        Starts passing on the lines; the queue gets ("stopped", exit code) at the end.
        """
        for thread in self.threads:
            thread.start()
        threading.Thread(target=self._wait, daemon=True).start()

    def stop(self) -> None:
        """
        Asks the order to stop.
        """
        self.is_stopping = True
        with contextlib.suppress(OSError):
            if sys.platform == "win32":
                # The .exe of the command line starts a second process of its own;
                # terminate() would only end the first one and leave the pipes open.
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
                    check=False,
                    capture_output=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                self.process.terminate()

    def _pump(self, stream: IO[bytes] | None, kind: str) -> None:
        if stream is None:
            return
        for raw_line in iter(stream.readline, b""):
            text = raw_line.decode("utf-8", errors="replace").rstrip()
            if text:
                self.lines.put((kind, text))

    def _wait(self) -> None:
        self.process.wait()
        for thread in self.threads:
            thread.join(timeout=PUMP_JOIN_TIMEOUT_S)
        self.lines.put(("stopped", self.process.returncode))
