import asyncio
from pathlib import Path

import pytest

from microbit_projects_tools.builder import (
    build_from_settings,
    build_pipeline,
    build_reader,
    build_sender,
    build_senders,
    build_transformer,
)
from microbit_projects_tools.pipeline import DataPipeline
from microbit_projects_tools.readers.abcs import ReaderAbstract, ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.comma_separated_text_file import (
    CommaSeparatedTextFileReader,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReader,
    JsonFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.single_value_text_file import (
    SingleValueTextFileReader,
    SingleValueTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.comma_separated_log_file import (
    CommaSeparatedLogFileReader,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReader,
    JsonLogReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.single_value_log_file import (
    SingleValueLogFileReader,
)
from microbit_projects_tools.readers.sequence import (
    SequenceReader,
    SequenceReaderConfig,
)
from microbit_projects_tools.readers.simulated import (
    SimulatedHumidityReaderConfig,
    SimulatedReader,
)
from microbit_projects_tools.readers.timestamp import (
    TimestampReader,
    TimestampReaderConfig,
)
from microbit_projects_tools.senders.abcs import SenderAbstractConfig
from microbit_projects_tools.senders.screen import ScreenSender, ScreenSenderConfig
from microbit_projects_tools.senders.thingspeak import (
    ThingSpeakSender,
    ThingSpeakSenderConfig,
)
from microbit_projects_tools.settings import SETTINGS_FILE_ENV, Settings
from microbit_projects_tools.transformers.identity import (
    IdentityTransformer,
    IdentityTransformerConfig,
)

TEMPERATURE = {"key": "temperature", "dtype": "float"}


def test_builds_single_value_text_file_reader() -> None:
    config = SingleValueTextFileReaderConfig(
        file_path=Path("data.txt"),
        data_config=TextFileDataInfo(key="t", dtype="float"),
    )

    reader = build_reader(config)

    assert isinstance(reader, SingleValueTextFileReader)
    assert reader.config is config


def test_unregistered_config_raises() -> None:
    class UnknownConfig(ReaderAbstractConfig):
        pass

    with pytest.raises(ValueError, match="Nothing registered for UnknownConfig"):
        build_reader(UnknownConfig())


def text_file(key: str, path: Path) -> dict[str, object]:
    return {
        "reader_type": "single_value_text_file",
        "data_config": {"key": key, "dtype": "float"},
        "file_path": str(path),
    }


def test_builds_nested_sequence_downstream_first(tmp_path: Path) -> None:
    config = SequenceReaderConfig.model_validate(
        {
            "readers": [
                text_file("t", tmp_path / "t.txt"),
                {
                    "reader_type": "sequence",
                    "readers": [text_file("p", tmp_path / "p.txt")],
                },
            ]
        }
    )

    reader = build_reader(config)

    assert isinstance(reader, SequenceReader)
    first, second = reader.readers
    assert isinstance(first, SingleValueTextFileReader)
    assert isinstance(second, SequenceReader)
    assert isinstance(second.readers[0], SingleValueTextFileReader)
    assert second.readers[0].config is config.readers[1].readers[0]  # type: ignore[union-attr]


def test_unregistered_nested_config_raises() -> None:
    class UnknownConfig(ReaderAbstractConfig):
        pass

    config = SequenceReaderConfig.model_construct(
        readers=[UnknownConfig()]  # type: ignore[list-item]
    )

    with pytest.raises(ValueError, match="Nothing registered for UnknownConfig"):
        build_reader(config)


def test_build_from_settings_reads_all(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "t.txt").write_text("21.5\n")
    (tmp_path / "p.txt").write_text("1013.2\n")
    settings_path = tmp_path / "settings.yaml"
    settings_path.write_text(
        f"""
readers:
  - {{reader_type: single_value_text_file, data_config: {{key: t, dtype: float, units: C}}, file_path: {tmp_path / "t.txt"}}}
  - reader_type: sequence
    readers:
      - {{reader_type: single_value_text_file, data_config: {{key: p, dtype: float}}, file_path: {tmp_path / "p.txt"}}}
transformers:
  - {{transformer_type: identity, key: t}}
senders:
  - sender_type: screen
"""
    )
    monkeypatch.delenv("MICROBIT_TOOLS_READERS", raising=False)
    monkeypatch.setenv(SETTINGS_FILE_ENV, str(settings_path))

    settings = Settings()
    data = asyncio.run(build_from_settings(settings).get())
    (sender,) = build_senders(settings)

    assert isinstance(sender, ScreenSender)

    pipeline = build_pipeline(settings)
    assert isinstance(pipeline, DataPipeline)
    assert pipeline.config is settings.pipeline
    assert isinstance(pipeline.reader, SequenceReader)
    assert isinstance(pipeline.senders[0], ScreenSender)
    (transformer,) = pipeline.transformers
    assert isinstance(transformer, IdentityTransformer)

    assert [(d.key, d.value) for d in data] == [("t", 21.5), ("p", 1013.2)]


def test_builds_screen_sender() -> None:
    config = ScreenSenderConfig()

    sender = build_sender(config)

    assert isinstance(sender, ScreenSender)
    assert sender.config is config


def test_unregistered_sender_config_raises() -> None:
    class UnknownSenderConfig(SenderAbstractConfig):
        pass

    with pytest.raises(ValueError, match="Nothing registered for UnknownSenderConfig"):
        build_sender(UnknownSenderConfig())


def test_builds_identity_transformer() -> None:
    config = IdentityTransformerConfig(key="t")

    transformer = build_transformer(config)

    assert isinstance(transformer, IdentityTransformer)
    assert transformer.config is config


def test_builds_thingspeak_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("THINGSPEAK_API_KEY", "WRITEKEY")
    config = ThingSpeakSenderConfig(channel_id=1)

    sender = build_sender(config)

    assert isinstance(sender, ThingSpeakSender)
    assert sender.config is config


def test_builds_timestamp_reader() -> None:
    config = TimestampReaderConfig()

    reader = build_reader(config)

    assert isinstance(reader, TimestampReader)
    assert reader.config is config


def test_builds_simulated_reader() -> None:
    config = SimulatedHumidityReaderConfig()

    reader = build_reader(config)

    assert isinstance(reader, SimulatedReader)
    assert reader.config is config


def test_build_reader_builds_a_json_file_reader(tmp_path: Path) -> None:
    path = tmp_path / "datos.json"
    path.write_text('{"field2":21}\n')

    reader = build_reader(JsonFileReaderConfig(file_path=path))

    assert isinstance(reader, JsonFileReader)


def test_build_reader_builds_a_json_log_reader(tmp_path: Path) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')

    reader = build_reader(JsonLogReaderConfig(file_path=path))

    assert isinstance(reader, JsonLogReader)


def test_build_reader_gives_the_data_configs_to_the_parser(
    tmp_path: Path,
) -> None:
    path = tmp_path / "datos.txt"
    path.write_text('{"field2":21}\n')
    config = JsonFileReaderConfig.model_validate(
        {
            "file_path": path,
            "data_configs": [{"key": "field2", "dtype": "float", "units": "C"}],
        }
    )

    (data,) = asyncio.run(build_reader(config).get())

    assert (data.dtype, data.value, data.units) == ("float", 21.0, "C")


@pytest.mark.parametrize(
    ("raw_config", "reader_class"),
    [
        (
            {"reader_type": "single_value_log_file", "data_config": TEMPERATURE},
            SingleValueLogFileReader,
        ),
        (
            {"reader_type": "comma_separated_text_file", "data_configs": [TEMPERATURE]},
            CommaSeparatedTextFileReader,
        ),
        (
            {"reader_type": "comma_separated_log_file", "data_configs": [TEMPERATURE]},
            CommaSeparatedLogFileReader,
        ),
    ],
)
def test_build_reader_builds_the_reader_of_its_reader_type(
    raw_config: dict[str, object], reader_class: type[ReaderAbstract]
) -> None:
    config = SequenceReaderConfig.model_validate(
        {"readers": [{**raw_config, "file_path": "datos.txt"}]}
    )

    assert type(build_reader(config.readers[0])) is reader_class
