import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import TypeAdapter, ValidationError

from microbit_projects_tools.models.data import DataString
from microbit_projects_tools.readers.sequence import ReaderConfig
from microbit_projects_tools.readers.timestamp import (
    TimestampDataInfo,
    TimestampReader,
    TimestampReaderConfig,
)


def test_returns_current_utc_time_as_iso_string() -> None:
    before = datetime.now(UTC).replace(microsecond=0)

    (data,) = asyncio.run(TimestampReader(TimestampReaderConfig()).get())

    after = datetime.now(UTC)
    assert isinstance(data, DataString)
    assert data.key == "timestamp"
    stamp = datetime.fromisoformat(data.value)
    assert stamp.tzinfo is not None
    assert stamp.utcoffset() == timedelta(0)
    assert stamp.microsecond == 0
    assert before <= stamp <= after
    assert data.value.endswith("+00:00")


def test_custom_key() -> None:
    reader = TimestampReader(
        TimestampReaderConfig(data_configs=TimestampDataInfo(key="measured_at"))
    )

    (data,) = asyncio.run(reader.get())

    assert data.key == "measured_at"


def test_parsed_from_reader_config_union() -> None:
    config = TypeAdapter(ReaderConfig).validate_python({"reader_type": "timestamp"})

    assert isinstance(config, TimestampReaderConfig)


def test_dtype_cannot_be_changed() -> None:
    with pytest.raises(ValidationError):
        TimestampDataInfo(dtype="float")  # type: ignore[arg-type]
