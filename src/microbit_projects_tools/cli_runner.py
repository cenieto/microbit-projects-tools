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
from pathlib import Path
from typing import IO, cast

from microbit_projects_tools.upload import COMMAND_NAME_OF_FILE_KIND, DataFileKind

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


def build_cli_program_command() -> list[str]:
    """
    Returns the command that runs the command line program.

    In the .exe it is the program carried inside; otherwise, this same Python.
    """
    is_running_as_bundled_executable = getattr(sys, "frozen", False)
    if is_running_as_bundled_executable:
        bundle_folder = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return [str(bundle_folder / CLI_EXECUTABLE_NAME)]
    return [sys.executable, "-m", "microbit_projects_tools.cli"]


def file_arguments(
    file_kind: DataFileKind, channel_id: int, file_path: Path, interval_s: float
) -> list[str]:
    """
    Returns the arguments of the order that uploads a data file: "fichero" for a
    finished file and "log" for one that is still being written.
    """
    return [
        COMMAND_NAME_OF_FILE_KIND[file_kind],
        "--canal",
        str(channel_id),
        "--fichero",
        str(file_path),
        "--intervalo",
        f"{interval_s:g}",
    ]


def usb_arguments(channel_id: int, port: str) -> list[str]:
    """
    Returns the arguments of the order "usb".
    """
    return [
        "usb",
        "--canal",
        str(channel_id),
        "--puerto",
        port,
    ]


def build_environment_of_cli_process(api_key: str) -> dict[str, str]:
    """
    Returns the environment variables of the process that runs the order: the ones of
    this process plus the write API key and the settings of its output.

    Args:
        api_key: The write API key of the channel; it travels here, not in the
            arguments, so it does not show in the list of processes.
    """
    return {
        **os.environ,
        API_KEY_ENV: api_key,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",
        # The .exe of the window starts another .exe: tell PyInstaller that the new
        # one is a program of its own, not a part of the first.
        "PYINSTALLER_RESET_ENVIRONMENT": "1",
    }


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
        environment = build_environment_of_cli_process(api_key)
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.process = subprocess.Popen(
            [*build_cli_program_command(), *arguments],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=environment,
            creationflags=creation_flags,
        )
        self.threads = [
            threading.Thread(
                target=self._put_each_line_of_stream_in_queue,
                args=(self.process.stdout, "out"),
                daemon=True,
            ),
            threading.Thread(
                target=self._put_each_line_of_stream_in_queue,
                args=(self.process.stderr, "error"),
                daemon=True,
            ),
        ]

    def start(self) -> None:
        """
        Starts passing on the lines; the queue gets ("stopped", exit code) at the end.
        """
        for thread in self.threads:
            thread.start()
        threading.Thread(
            target=self._wait_for_process_and_put_stop_in_queue, daemon=True
        ).start()

    def stop(self) -> None:
        """
        Asks the order to stop.
        """
        self.is_stopping = True
        is_windows = sys.platform == "win32"
        with contextlib.suppress(OSError):
            if is_windows:
                self._kill_process_tree_on_windows()
            else:
                self.process.terminate()

    def _kill_process_tree_on_windows(self) -> None:
        """
        Ends the process and the ones it started.

        The .exe of the command line starts a second process of its own; terminate()
        would only end the first one and leave the pipes open.
        """
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(self.process.pid)],
            check=False,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def _put_each_line_of_stream_in_queue(
        self, stream: IO[bytes] | None, kind: str
    ) -> None:
        """
        Puts each non-empty line of the stream in the queue, until the stream ends.

        Args:
            stream: The output of the process; None if it has none.
            kind: The kind of the lines: "out" or "error".
        """
        has_no_stream = stream is None
        if has_no_stream:
            return
        for raw_line in iter(cast(IO[bytes], stream).readline, b""):
            line_text = raw_line.decode("utf-8", errors="replace").rstrip()
            if line_text:
                self.lines.put((kind, line_text))

    def _wait_for_process_and_put_stop_in_queue(self) -> None:
        """
        Waits for the process to end and puts ("stopped", exit code) in the queue,
        after the last lines of its output.
        """
        self.process.wait()
        for thread in self.threads:
            thread.join(timeout=PUMP_JOIN_TIMEOUT_S)
        self.lines.put(("stopped", self.process.returncode))
