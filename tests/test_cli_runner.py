"""Tests of the runner that the window uses to run the command line."""

import queue
import sys
from pathlib import Path

import pytest

from microbit_projects_tools import cli_runner
from microbit_projects_tools.cli_runner import CliRun, Line


def test_file_arguments_build_the_order_fichero() -> None:
    arguments = cli_runner.file_arguments(
        file_kind="json_file",
        channel_id=7,
        file_path=Path("datos.json"),
        interval_s=20.0,
    )

    assert arguments == [
        "fichero",
        "--canal",
        "7",
        "--fichero",
        "datos.json",
        "--intervalo",
        "20",
    ]


def test_file_arguments_build_the_order_log_for_a_json_log() -> None:
    arguments = cli_runner.file_arguments(
        file_kind="json_log",
        channel_id=7,
        file_path=Path("datos.txt"),
        interval_s=20.0,
    )

    assert arguments == [
        "log",
        "--canal",
        "7",
        "--fichero",
        "datos.txt",
        "--intervalo",
        "20",
    ]


def test_usb_arguments_build_the_order_usb() -> None:
    arguments = cli_runner.usb_arguments(channel_id=7, port="COM3")

    assert arguments == [
        "usb",
        "--canal",
        "7",
        "--puerto",
        "COM3",
    ]


def test_build_cli_program_command_runs_this_python_when_not_packaged() -> None:
    assert cli_runner.build_cli_program_command() == [
        sys.executable,
        "-m",
        "microbit_projects_tools.cli",
    ]


def test_build_cli_program_command_runs_the_executable_inside_the_package_when_frozen(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert cli_runner.build_cli_program_command() == [
        str(tmp_path / cli_runner.CLI_EXECUTABLE_NAME)
    ]


def collect_lines_until_stopped(lines: "queue.Queue[Line]") -> list[Line]:
    """Waits for the "stopped" line and returns everything the order wrote."""
    collected: list[Line] = []
    while True:
        line = lines.get(timeout=20)
        collected.append(line)
        if line[0] == "stopped":
            return collected


def test_run_passes_on_the_lines_of_the_order_and_its_exit_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program = [
        sys.executable,
        "-c",
        "import sys; print('hola'); print('mal', file=sys.stderr); sys.exit(3)",
    ]
    monkeypatch.setattr(cli_runner, "build_cli_program_command", lambda: program)
    lines: queue.Queue[Line] = queue.Queue()

    CliRun([], "K", lines).start()
    collected = collect_lines_until_stopped(lines)

    assert ("out", "hola") in collected
    assert ("error", "mal") in collected
    assert collected[-1] == ("stopped", 3)


def test_run_gives_the_key_by_the_environment_not_by_the_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program = [
        sys.executable,
        "-c",
        "import os; print(os.environ['THINGSPEAK_API_KEY'])",
    ]
    monkeypatch.setattr(cli_runner, "build_cli_program_command", lambda: program)
    lines: queue.Queue[Line] = queue.Queue()

    run = CliRun([], "SECRETKEY", lines)
    run.start()
    collected = collect_lines_until_stopped(lines)

    assert ("out", "SECRETKEY") in collected
    assert "SECRETKEY" not in str(run.process.args)


def test_stop_ends_an_order_that_never_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    program = [
        sys.executable,
        "-c",
        "import time; print('vivo', flush=True); time.sleep(60)",
    ]
    monkeypatch.setattr(cli_runner, "build_cli_program_command", lambda: program)
    lines: queue.Queue[Line] = queue.Queue()
    run = CliRun([], "K", lines)
    run.start()
    assert lines.get(timeout=20) == ("out", "vivo")

    run.stop()
    collected = collect_lines_until_stopped(lines)

    assert collected[-1][0] == "stopped"
    assert run.is_stopping


def test_run_reports_stopped_even_if_a_process_left_behind_keeps_the_pipes_open(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    code_leaving_a_process_behind = (
        "import subprocess, sys; "
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(6)']); "
        "print('hecho')"
    )
    monkeypatch.setattr(
        cli_runner, "build_cli_program_command", lambda: [sys.executable, "-c"]
    )
    monkeypatch.setattr(cli_runner, "PUMP_JOIN_TIMEOUT_S", 0.3)
    lines: queue.Queue[Line] = queue.Queue()

    CliRun([code_leaving_a_process_behind], "K", lines).start()
    collected = collect_lines_until_stopped(lines)

    assert collected[-1] == ("stopped", 0)
