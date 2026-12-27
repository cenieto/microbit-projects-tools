import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from microbit_projects_tools.builder import build_reader
from microbit_projects_tools.pipeline import DataPipelineConfig
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.single_value_text_file import (
    SingleValueTextFileReader,
    SingleValueTextFileReaderConfig,
)
from microbit_projects_tools.senders.screen import ScreenSenderConfig
from microbit_projects_tools.senders.thingspeak import ThingSpeakSenderConfig
from microbit_projects_tools.settings import SETTINGS_FILE_ENV, Settings
from microbit_projects_tools.transformers.identity import IdentityTransformerConfig

SENDERS = "senders:\n  - {sender_type: screen}\n"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keeps MICROBIT_TOOLS_ variables from the container environment out of the tests."""
    monkeypatch.delenv("MICROBIT_TOOLS_READERS", raising=False)
    monkeypatch.delenv("MICROBIT_TOOLS_SENDERS", raising=False)
    monkeypatch.delenv("MICROBIT_TOOLS_TRANSFORMERS", raising=False)
    monkeypatch.delenv(SETTINGS_FILE_ENV, raising=False)


def use_settings_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: str
) -> Path:
    path = tmp_path / "settings.yaml"
    path.write_text(content)
    monkeypatch.setenv(SETTINGS_FILE_ENV, str(path))
    return path


def test_loads_readers_from_yaml(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        """
readers:
  - reader_type: single_value_text_file
    data_config: {key: temperature, dtype: float, units: C}
    file_path: data/temperature.txt
  - reader_type: single_value_text_file
    data_config: {key: humidity, dtype: integer}
    file_path: data/humidity.txt
"""
        + SENDERS,
    )

    settings = Settings()

    assert len(settings.readers) == 2
    first, second = settings.readers
    assert isinstance(first, SingleValueTextFileReaderConfig)
    assert first.data_config == TextFileDataInfo(
        key="temperature", dtype="float", units="C"
    )
    assert first.file_path == Path("data/temperature.txt")
    assert isinstance(second, SingleValueTextFileReaderConfig)
    assert second.data_config == TextFileDataInfo(key="humidity", dtype="integer")


def test_default_file_is_config_yaml_in_working_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "config.yaml").write_text(
        "readers:\n  - {reader_type: single_value_text_file, data_config: {key: t, dtype: float}, file_path: t.txt}\n"
        + SENDERS
    )
    monkeypatch.chdir(tmp_path)

    reader = Settings().readers[0]
    assert isinstance(reader, SingleValueTextFileReaderConfig)
    assert reader.data_config.key == "t"


def test_env_overrides_yaml(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        "readers:\n  - {reader_type: single_value_text_file, data_config: {key: yaml, dtype: float}, file_path: t.txt}\n"
        + SENDERS,
    )
    readers = [
        {
            "reader_type": "single_value_text_file",
            "data_config": {"key": "env", "dtype": "float"},
            "file_path": "e.txt",
        }
    ]
    monkeypatch.setenv("MICROBIT_TOOLS_READERS", json.dumps(readers))

    reader = Settings().readers[0]
    assert isinstance(reader, SingleValueTextFileReaderConfig)
    assert reader.data_config.key == "env"


def test_settings_build_readers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        "readers:\n  - {reader_type: single_value_text_file, data_config: {key: t, dtype: float}, file_path: t.txt}\n"
        + SENDERS,
    )

    readers = [build_reader(config) for config in Settings().readers]

    assert isinstance(readers[0], SingleValueTextFileReader)


def test_settings_are_frozen(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(monkeypatch, tmp_path, "readers: []\n" + SENDERS)
    settings = Settings()

    with pytest.raises(ValidationError, match="frozen"):
        settings.readers = []  # type: ignore[misc]


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("", id="empty file"),
        pytest.param(
            "readers:\n  - {reader_type: ftp, data_config: {key: t, dtype: float}}\n"
            + SENDERS,
            id="unknown reader_type",
        ),
        pytest.param(
            "readers:\n  - {data_config: {key: t, dtype: float}, file_path: t.txt}\n"
            + SENDERS,
            id="missing reader_type",
        ),
        pytest.param(
            "readers:\n  - {reader_type: single_value_text_file, data_config: {key: t, dtype: float}}\n"
            + SENDERS,
            id="missing file_path",
        ),
        pytest.param("readers: []\nextra: 1\n" + SENDERS, id="unknown top-level key"),
        pytest.param("readers: []\n", id="missing senders"),
        pytest.param(
            "readers: []\ntransformers:\n  - {transformer_type: scale, key: t}\n"
            + SENDERS,
            id="unknown transformer_type",
        ),
        pytest.param(
            "readers: []\ntransformers:\n  - {transformer_type: identity}\n" + SENDERS,
            id="transformer without key",
        ),
        pytest.param("readers: []\nsenders: []\n", id="empty senders"),
        pytest.param(
            "readers: []\nsenders:\n  - {sender_type: ftp}\n", id="unknown sender_type"
        ),
    ],
)
def test_invalid_settings_raise(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: str
) -> None:
    use_settings_file(monkeypatch, tmp_path, content)

    with pytest.raises(ValidationError):
        Settings()


def test_invalid_yaml_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(monkeypatch, tmp_path, "readers: [\n")

    with pytest.raises(yaml.YAMLError):
        Settings()


def test_missing_file_reports_missing_readers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(SETTINGS_FILE_ENV, str(tmp_path / "missing.yaml"))

    with pytest.raises(ValidationError, match="readers"):
        Settings()


def test_loads_senders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(monkeypatch, tmp_path, "readers: []\n" + SENDERS)

    (sender,) = Settings().senders

    assert isinstance(sender, ScreenSenderConfig)


def test_pipeline_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(monkeypatch, tmp_path, "readers: []\n" + SENDERS)

    assert Settings().pipeline == DataPipelineConfig(interval_s=1.0)


def test_pipeline_from_yaml(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        "readers: []\n" + SENDERS + "pipeline:\n  interval_s: 20\n",
    )

    assert Settings().pipeline.interval_s == 20


def test_pipeline_rejects_unknown_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_settings_file(
        monkeypatch, tmp_path, "readers: []\n" + SENDERS + "pipeline:\n  interval: 20\n"
    )

    with pytest.raises(ValidationError):
        Settings()


@pytest.mark.parametrize(
    "transformers",
    [
        pytest.param("", id="missing"),
        pytest.param("transformers:\n", id="empty value"),
        pytest.param("transformers:\n  \n", id="blank line"),
        pytest.param("transformers: []\n", id="empty list"),
    ],
)
def test_transformers_default_to_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, transformers: str
) -> None:
    use_settings_file(monkeypatch, tmp_path, "readers: []\n" + transformers + SENDERS)

    assert Settings().transformers == []


def test_loads_transformers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        "readers: []\n"
        "transformers:\n"
        "  - {transformer_type: identity, key: t}\n"
        "  - {transformer_type: identity, key: p}\n" + SENDERS,
    )

    transformers = Settings().transformers

    assert transformers == [
        IdentityTransformerConfig(key="t"),
        IdentityTransformerConfig(key="p"),
    ]


def test_loads_thingspeak_sender(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    use_settings_file(
        monkeypatch,
        tmp_path,
        """
readers: []
senders:
  - sender_type: thingspeak
    channel_id: 3624856
""",
    )

    (sender,) = Settings().senders

    assert isinstance(sender, ThingSpeakSenderConfig)
    assert sender.channel_id == 3624856
    assert sender.api_key is None
