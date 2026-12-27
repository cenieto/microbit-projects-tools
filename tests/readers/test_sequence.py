import asyncio
from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from microbit_projects_tools.models.data import Data, DataError, DataFloat
from microbit_projects_tools.readers.abcs import (
    ReaderAbstract,
    ReaderAbstractConfig,
)
from microbit_projects_tools.readers.sequence import (
    ReaderConfig,
    SequenceReader,
    SequenceReaderConfig,
)
from microbit_projects_tools.readers.timestamp import (
    TimestampDataInfo,
    TimestampReaderConfig,
)


class FakeReader(ReaderAbstract):
    """Returns a fixed value after a delay, and records when it started and ended."""

    def __init__(self, key: str, delay: float, log: list[str]):
        super().__init__(ReaderAbstractConfig())
        self.key = key
        self.delay = delay
        self.log = log

    async def get(self) -> list[Data]:
        self.log.append(f"start {self.key}")
        await asyncio.sleep(self.delay)
        self.log.append(f"end {self.key}")
        return [DataFloat(key=self.key, value=1.0)]


class FailingReader(ReaderAbstract):
    def __init__(self, key: str, error: BaseException) -> None:
        super().__init__(TimestampReaderConfig(data_config=TimestampDataInfo(key=key)))
        self.error = error

    async def get(self) -> list[Data]:
        raise self.error


def sequence(
    *readers: ReaderAbstract,
) -> SequenceReader:
    config = SequenceReaderConfig(
        readers=[
            {
                "reader_type": "single_value_text_file",
                "data_config": {"key": "k", "dtype": "float"},
                "file_path": "x",
            }
        ]
    )
    return SequenceReader(config, readers=list(readers))


def test_returns_data_in_reader_order() -> None:
    log: list[str] = []
    reader = sequence(FakeReader("a", 0.02, log), FakeReader("b", 0.0, log))

    data = asyncio.run(reader.get())

    assert [d.key for d in data] == ["a", "b"]


def test_readers_run_concurrently() -> None:
    log: list[str] = []
    reader = sequence(FakeReader("a", 0.02, log), FakeReader("b", 0.02, log))

    asyncio.run(reader.get())

    assert log[:2] == ["start a", "start b"]


def test_nested_sequence_is_flattened() -> None:
    log: list[str] = []
    inner = sequence(FakeReader("b", 0.0, log), FakeReader("c", 0.0, log))
    outer = sequence(FakeReader("a", 0.0, log), inner, FakeReader("d", 0.0, log))

    data = asyncio.run(outer.get())

    assert [d.key for d in data] == ["a", "b", "c", "d"]


def test_failed_reader_returns_data_error() -> None:
    log: list[str] = []
    reader = sequence(
        FakeReader("a", 0.0, log),
        FailingReader("bad", EOFError("t.txt is empty")),
        FakeReader("c", 0.01, log),
    )

    data = asyncio.run(reader.get())

    assert [d.key for d in data] == ["a", "bad", "c"]
    error = data[1]
    assert isinstance(error, DataError)
    assert (error.value, error.error_type) == ("t.txt is empty", "EOFError")
    assert isinstance(data[2], DataFloat)


def test_failure_in_nested_sequence_returns_data_error() -> None:
    log: list[str] = []
    inner = sequence(FailingReader("bad", ValueError("boom")))
    outer = sequence(FakeReader("a", 0.0, log), inner)

    data = asyncio.run(outer.get())

    assert [(d.key, d.dtype) for d in data] == [("a", "float"), ("bad", "error")]


def test_reader_without_key_uses_reader_type() -> None:
    class NoKeyFailingReader(ReaderAbstract):
        def __init__(self) -> None:
            super().__init__(ReaderAbstractConfig(reader_type="custom"))

        async def get(self) -> list[Data]:
            raise RuntimeError("boom")

    data = asyncio.run(sequence(NoKeyFailingReader()).get())

    assert data[0].key == "custom"


def test_cancellation_is_raised() -> None:
    reader = sequence(FailingReader("bad", asyncio.CancelledError()))

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(reader.get())


def test_config_parses_nested_sequences() -> None:
    raw = {
        "reader_type": "sequence",
        "readers": [
            {
                "reader_type": "single_value_text_file",
                "data_config": {"key": "t", "dtype": "float"},
                "file_path": "t.txt",
            },
            {
                "reader_type": "sequence",
                "readers": [
                    {
                        "reader_type": "single_value_text_file",
                        "data_config": {"key": "p", "dtype": "float"},
                        "file_path": "p.txt",
                    }
                ],
            },
        ],
    }

    config = TypeAdapter(ReaderConfig).validate_python(raw)

    assert isinstance(config, SequenceReaderConfig)
    assert isinstance(config.readers[1], SequenceReaderConfig)
    assert config.readers[1].readers[0].file_path == Path("p.txt")  # type: ignore[union-attr]


def test_empty_sequence_rejected() -> None:
    with pytest.raises(ValidationError):
        SequenceReaderConfig(readers=[])
