import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import (
    DataError,
    DataFloat,
    DataInteger,
    DataString,
)
from microbit_projects_tools.readers.text_file import (
    TextFileReader,
    TextFileReaderConfig,
)


def string_dictionary(value: str) -> list[dict[str, object]]:
    return [{"dtype": "string", "key": "test", "unit": None, "value": value}]


def make_reader(path: Path) -> TextFileReader:
    return TextFileReader(
        TextFileReaderConfig(file_path=path, key="test", dtype="string")
    )


def test_returns_first_line_and_removes_it_in_place(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\n1013.2\n55\n")
    inode = path.stat().st_ino
    reader = make_reader(path)

    assert asyncio.run(reader._get_data()) == string_dictionary("21.5")
    assert path.read_text() == "1013.2\n55\n"
    assert path.stat().st_ino == inode

    assert asyncio.run(reader._get_data()) == string_dictionary("1013.2")
    assert asyncio.run(reader._get_data()) == string_dictionary("55")
    assert path.read_text() == ""


def test_last_line_without_newline(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("only")

    assert asyncio.run(make_reader(path)._get_data()) == string_dictionary("only")
    assert path.read_text() == ""


def test_crlf_line_endings(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_bytes(b"first\r\nsecond\r\n")

    assert asyncio.run(make_reader(path)._get_data()) == string_dictionary("first")
    assert path.read_bytes() == b"second\r\n"


def test_empty_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("")

    with pytest.raises(EOFError):
        asyncio.run(make_reader(path)._get_data())


def test_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        asyncio.run(make_reader(tmp_path / "missing.txt")._get_data())


def test_get_returns_validated_float(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\n")
    config = TextFileReaderConfig(
        file_path=path, key="temperature", dtype="float", unit="C"
    )

    (data,) = asyncio.run(TextFileReader(config).get())

    assert isinstance(data, DataFloat)
    assert (data.key, data.value, data.unit) == ("temperature", 21.5, "C")


def test_get_returns_validated_integer(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("55\n")
    config = TextFileReaderConfig(file_path=path, key="humidity", dtype="integer")

    (data,) = asyncio.run(TextFileReader(config).get())

    assert isinstance(data, DataInteger)
    assert data.value == 55
    assert data.unit is None


def test_get_returns_validated_string(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("sunny\n")

    (data,) = asyncio.run(make_reader(path).get())

    assert isinstance(data, DataString)
    assert data.value == "sunny"


def test_get_invalid_value_gives_a_data_error_with_the_key(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("abc\n")
    config = TextFileReaderConfig(file_path=path, key="temperature", dtype="float")

    (item,) = asyncio.run(TextFileReader(config).get())

    assert isinstance(item, DataError)
    assert item.key == "temperature"


def test_invalid_dtype_rejected_at_config() -> None:
    with pytest.raises(ValidationError):
        TextFileReaderConfig(file_path=Path("x"), key="k", dtype="flot")  # type: ignore[arg-type]


def test_unknown_config_field_rejected() -> None:
    with pytest.raises(ValidationError):
        TextFileReaderConfig(file_path=Path("x"), key="k", dtype="float", uniit="C")  # type: ignore[call-arg]
