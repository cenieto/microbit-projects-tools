import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
import serial

from microbit_projects_tools import cli
from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.ports import SerialPortInfo
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReader,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReader,
)
from microbit_projects_tools.readers.line_readers.serial_port import SERIAL_PORT_KEY
from microbit_projects_tools.senders.thingspeak import SendReport
from microbit_projects_tools.traffic import TrafficMeter
from microbit_projects_tools.upload import build_data_file_reader


class FakeThingSpeak:
    """Records the forms posted and answers with increasing entry numbers."""

    def __init__(self) -> None:
        self.forms: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        parsed = parse_qs(request.content.decode())
        self.forms.append({name: values[0] for name, values in parsed.items()})
        return httpx.Response(200, text=str(len(self.forms)))


def make_reporter(
    meter: TrafficMeter | None = None,
) -> tuple[cli.ConsoleReporter, list[str], list[str]]:
    """A reporter that collects its normal lines and its problems."""
    lines: list[str] = []
    problems: list[str] = []
    reporter = cli.ConsoleReporter(
        meter=meter or TrafficMeter(),
        seconds_between_messages=20,
        write=lines.append,
        write_problem=problems.append,
    )
    return reporter, lines, problems


def test_file_pipeline_posts_one_line_per_cycle(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(
        '{"field1":100,"field2":21,"field3":1013,"field4":50,"field5":3.9}\n'
        '{"field1":120,"field2":22,"field3":1012,"field4":51,"field5":3.9}\n'
    )
    server = FakeThingSpeak()
    reporter, _, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="WRITEKEY",
        file_reader=build_data_file_reader(path, "json_file"),
        reporter=reporter,
        stops_at_end_of_file=True,
        transport=httpx.MockTransport(server),
    )

    for _ in range(3):
        asyncio.run(pipeline.run_cycle())

    assert len(server.forms) == 2
    first = server.forms[0]
    assert first == {
        "api_key": "WRITEKEY",
        "field1": "100",
        "field2": "21",
        "field3": "1013",
        "field4": "50",
        "field5": "3.9",
    }
    assert server.forms[1]["field2"] == "22"


def test_file_pipeline_tells_each_entry_with_the_answer_of_the_server(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    reporter, lines, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_file"),
        reporter=reporter,
        stops_at_end_of_file=True,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    asyncio.run(pipeline.run_cycle())

    assert lines[0].startswith("Entrada 1 subida: field2=21 (HTTPS 200")


def test_file_pipeline_tells_the_use_of_data_when_the_file_is_used_up(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    meter = TrafficMeter(sent_bytes=2000, received_bytes=3000, request_count=1)
    reporter, lines, _ = make_reporter(meter)
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_file"),
        reporter=reporter,
        stops_at_end_of_file=True,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    asyncio.run(pipeline.run_cycle())
    asyncio.run(pipeline.run_cycle())

    text = "\n".join(lines)
    assert "No quedan líneas por enviar." in text
    assert "Consumo total" in text
    assert "Consumo medio por mensaje" in text
    assert "Consumo al día" in text


def test_the_use_of_data_is_told_only_once_when_the_file_stays_used_up(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    reporter, lines, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_file"),
        reporter=reporter,
        stops_at_end_of_file=True,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    for _ in range(4):
        asyncio.run(pipeline.run_cycle())

    assert lines.count("No quedan líneas por enviar.") == 1


def test_reporter_tells_a_problem_only_once_while_it_lasts() -> None:
    reporter, _, problems = make_reporter()
    failure: list[Data] = [
        DataError(key=SERIAL_PORT_KEY, value="x", error_type="SerialException")
    ]

    reporter.on_data(failure)
    reporter.on_data(failure)

    assert len(problems) == 1


def test_reporter_measures_the_seconds_between_messages_when_they_are_not_fixed() -> (
    None
):
    ticks = iter([100.0, 130.0, 160.0])
    reporter = cli.ConsoleReporter(
        meter=TrafficMeter(sent_bytes=1, request_count=1),
        clock=lambda: next(ticks),
        write=lambda text: None,
    )
    report = SendReport(
        entry="1", fields={"field2": "1"}, status_code=200, scheme="https"
    )

    for _ in range(3):
        reporter.on_report(report)

    assert reporter.seconds_between_messages == 30


def test_serial_pipeline_posts_only_when_a_line_arrived(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakePort:
        in_waiting = 0
        waiting = b""

        def write(self, data: bytes) -> int:
            return len(data)

        def read(self, size: int) -> bytes:
            taken, self.waiting = self.waiting, b""
            self.in_waiting = 0
            return taken

        def close(self) -> None:
            pass

    port = FakePort()
    monkeypatch.setattr(serial, "Serial", lambda *a, **k: port)
    server = FakeThingSpeak()
    reporter, lines, _ = make_reporter()
    pipeline = cli.build_serial_pipeline(
        channel_id=7,
        api_key="K",
        port="COM3",
        reporter=reporter,
        transport=httpx.MockTransport(server),
    )

    asyncio.run(pipeline.run_cycle())
    port.waiting = b'{"field2":19}\n{"field2":23}\n'
    port.in_waiting = len(port.waiting)
    asyncio.run(pipeline.run_cycle())

    assert [form["field2"] for form in server.forms] == ["23"]
    assert lines[0].startswith("Entrada 1 subida: field2=23")


def test_missing_key_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv(cli.API_KEY_ENV, raising=False)
    path = tmp_path / "datos.txt"
    path.write_text("")

    with pytest.raises(SystemExit) as exit_info:
        cli.main(["fichero", "--canal", "7", "--fichero", str(path)])

    assert exit_info.value.code == 2
    assert "falta la clave" in capsys.readouterr().err


def test_missing_file_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        cli.main(
            [
                "fichero",
                "--canal",
                "7",
                "--clave",
                "K",
                "--fichero",
                str(tmp_path / "x"),
            ]
        )

    assert "no encuentro el fichero" in capsys.readouterr().err


def test_interval_below_thingspeak_limit_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text("")

    with pytest.raises(SystemExit):
        cli.main(
            ["fichero", "--canal", "7", "--clave", "K", "--fichero", str(path)]
            + ["--intervalo", "5"]
        )

    assert "15 o más" in capsys.readouterr().err


def test_main_runs_until_ctrl_c(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text("")
    built: dict[str, object] = {}

    class InterruptedPipeline:
        async def run(self) -> None:
            raise KeyboardInterrupt

    def fake_build(**arguments: object) -> InterruptedPipeline:
        built.update(arguments)
        return InterruptedPipeline()

    monkeypatch.setenv(cli.API_KEY_ENV, "ENVKEY")
    monkeypatch.setattr(cli, "build_file_pipeline", fake_build)
    monkeypatch.setattr(cli, "tell_file_verification", lambda *args: True)

    status = cli.main(["fichero", "--canal", "7", "--fichero", str(path)])

    assert status == 0
    assert built["channel_id"] == 7
    assert built["api_key"] == "ENVKEY"
    assert isinstance(built["file_reader"], JsonFileReader)
    assert built["stops_at_end_of_file"] is True
    assert built["interval_s"] == 20.0
    assert capsys.readouterr().out.endswith("Parado.\n")


def test_usb_with_a_port_that_cannot_be_opened_fails_with_a_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "port_can_be_opened", lambda port: False)

    status = cli.main(["usb", "--canal", "7", "--clave", "K", "--puerto", "COM9"])

    assert status == 1
    assert "No puedo abrir el puerto COM9" in capsys.readouterr().err


def test_file_command_tells_that_the_file_is_fine(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "datos.json"
    path.write_text('{"field1":5,"field2":20,"field3":1,"field4":2,"field5":3}\n')
    reader = build_data_file_reader(path, "json_file")

    cli.tell_file_verification(reader, "json_file")

    assert "El fichero está bien: 1 líneas con datos." in capsys.readouterr().out


def test_file_command_warns_about_a_broken_line_on_the_error_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "datos.json"
    path.write_text('{"field2":20}\n{temperatura:20}\n')
    reader = build_data_file_reader(path, "json_file")

    cli.tell_file_verification(reader, "json_file")

    assert "Error: La línea 2" in capsys.readouterr().err


def make_port(
    device: str, vendor_id: int | None, product_id: int | None
) -> SerialPortInfo:
    """A serial port with the given USB identifiers."""
    return SerialPortInfo(
        device=device,
        description="Puerto serie",
        vendor_id=vendor_id,
        product_id=product_id,
    )


def test_puertos_tells_which_port_is_the_microbit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    ports = [make_port("COM1", None, None), make_port("COM3", 0x0D28, 0x0204)]
    monkeypatch.setattr(cli, "list_serial_ports", lambda: ports)

    status = cli.main(["puertos"])

    output = capsys.readouterr().out
    assert status == 0
    assert "COM3 (micro:bit)" in output
    assert "La micro:bit está en COM3." in output


def test_puertos_says_so_when_no_port_is_a_microbit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "list_serial_ports", lambda: [make_port("COM1", 1, 2)])

    status = cli.main(["puertos"])

    assert status == 1
    assert "Ninguno de esos puertos parece una micro:bit" in capsys.readouterr().out


def test_puertos_says_so_when_there_are_no_ports(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "list_serial_ports", list)

    status = cli.main(["puertos"])

    assert status == 1
    assert "No veo ningún puerto USB" in capsys.readouterr().out


def test_run_until_stopped_or_end_of_file_ends_when_the_file_is_used_up(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    reporter, lines, _ = make_reporter(TrafficMeter())
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_file"),
        reporter=reporter,
        stops_at_end_of_file=True,
        interval_s=0.01,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    asyncio.run(
        asyncio.wait_for(
            cli.run_until_stopped_or_end_of_file(
                pipeline, reporter, stops_at_end_of_file=True
            ),
            timeout=10,
        )
    )

    assert "No quedan líneas por enviar." in lines


def test_main_refuses_a_file_that_is_not_valid_json_and_builds_no_pipeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{""field2"":21}\n')
    monkeypatch.setenv(cli.API_KEY_ENV, "ENVKEY")
    monkeypatch.setattr(cli, "build_file_pipeline", pytest.fail)

    status = cli.main(["log", "--canal", "7", "--fichero", str(path)])

    assert status == 1
    assert "Error: La línea 1 no está bien escrita" in capsys.readouterr().err


def test_log_command_builds_the_pipeline_for_a_json_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    built: dict[str, object] = {}

    class InterruptedPipeline:
        async def run(self) -> None:
            raise KeyboardInterrupt

    def fake_build(**arguments: object) -> InterruptedPipeline:
        built.update(arguments)
        return InterruptedPipeline()

    monkeypatch.setenv(cli.API_KEY_ENV, "ENVKEY")
    monkeypatch.setattr(cli, "build_file_pipeline", fake_build)

    status = cli.main(["log", "--canal", "7", "--fichero", str(path)])

    assert status == 0
    assert isinstance(built["file_reader"], JsonLogReader)
    assert built["stops_at_end_of_file"] is False


def test_log_pipeline_does_not_tell_that_there_are_no_lines_left(
    tmp_path: Path,
) -> None:
    path = tmp_path / "registro.txt"
    path.write_text("")
    reporter, lines, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_log"),
        reporter=reporter,
        stops_at_end_of_file=False,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    asyncio.run(pipeline.run_cycle())

    assert lines == []


def test_log_pipeline_posts_a_line_that_is_added_after_the_end(tmp_path: Path) -> None:
    path = tmp_path / "registro.txt"
    path.write_text('{"field2":21}\n')
    server = FakeThingSpeak()
    reporter, _, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_log"),
        reporter=reporter,
        stops_at_end_of_file=False,
        transport=httpx.MockTransport(server),
    )
    asyncio.run(pipeline.run_cycle())
    asyncio.run(pipeline.run_cycle())
    with path.open("a") as log_file:
        log_file.write('{"field2":22}\n')

    asyncio.run(pipeline.run_cycle())

    assert [form["field2"] for form in server.forms] == ["21", "22"]


def test_run_pipeline_until_ctrl_c_tells_a_wrong_line_and_ends_with_status_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "registro.txt"
    path.write_text("roto\n")
    reporter, _, _ = make_reporter()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="K",
        file_reader=build_data_file_reader(path, "json_log"),
        reporter=reporter,
        stops_at_end_of_file=False,
        transport=httpx.MockTransport(FakeThingSpeak()),
    )

    status = cli.run_pipeline_until_ctrl_c(
        pipeline, reporter, stops_at_end_of_file=False
    )

    assert status == 1
    assert "Error: La línea 1 no está bien escrita" in capsys.readouterr().err


def test_log_command_refuses_a_missing_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        cli.main(
            ["log", "--canal", "7", "--clave", "K", "--fichero", str(tmp_path / "x")]
        )

    assert "no encuentro el fichero" in capsys.readouterr().err
