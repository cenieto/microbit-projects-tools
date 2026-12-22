import asyncio
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from microbit_projects_tools import cli


class FakeThingSpeak:
    """Records the forms posted and answers with increasing entry numbers."""

    def __init__(self) -> None:
        self.forms: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        parsed = parse_qs(request.content.decode())
        self.forms.append({name: values[0] for name, values in parsed.items()})
        return httpx.Response(200, text=str(len(self.forms)))


def test_pipeline_posts_one_line_per_cycle(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text(
        '{"temperatura":21,"presion":1013,"humedad":50,"bateria":3.9}\n'
        "basura\n"
        '{"temperatura":22,"presion":1012,"humedad":51,"bateria":3.9}\n'
    )
    server = FakeThingSpeak()
    pipeline = cli.build_file_pipeline(
        channel_id=7,
        api_key="WRITEKEY",
        file_path=path,
        transport=httpx.MockTransport(server),
    )

    for _ in range(3):
        asyncio.run(pipeline.run_cycle())

    assert len(server.forms) == 2
    first = server.forms[0]
    assert first.pop("field1").endswith("+00:00")
    assert first == {
        "api_key": "WRITEKEY",
        "field2": "21.0",
        "field3": "1013.0",
        "field4": "50.0",
        "field5": "3.9",
    }
    assert server.forms[1]["field2"] == "22.0"
    assert capsys.readouterr().out == "Entrada 1 subida\nEntrada 2 subida\n"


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

    status = cli.main(["fichero", "--canal", "7", "--fichero", str(path)])

    assert status == 0
    assert built == {
        "channel_id": 7,
        "api_key": "ENVKEY",
        "file_path": path,
        "interval_s": 20.0,
    }
    assert capsys.readouterr().out.endswith("Parado.\n")
