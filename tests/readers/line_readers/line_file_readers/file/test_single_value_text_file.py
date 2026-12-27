import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.line_errors import (
    LineFormatError,
    UnfinishedLastLineError,
)
from microbit_projects_tools.models.data import (
    DataError,
    DataFloat,
    DataInteger,
    DataString,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.data_configs import (
    TextFileDataInfo,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.single_value_text_file import (
    SingleValueTextFileReader,
    SingleValueTextFileReaderConfig,
)


def make_reader(path: Path) -> SingleValueTextFileReader:
    return SingleValueTextFileReader(
        SingleValueTextFileReaderConfig(
            file_path=path, data_config=TextFileDataInfo(key="test", dtype="string")
        )
    )


def test_get_returns_the_next_line_on_each_call(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\n1013.2\n")
    reader = make_reader(path)

    values = [asyncio.run(reader.get())[0].value for _ in range(2)]

    assert values == ["21.5", "1013.2"]


def test_get_does_not_change_the_file(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\n1013.2\n")

    asyncio.run(make_reader(path).get())

    assert path.read_text() == "21.5\n1013.2\n"


def test_get_raises_when_the_last_line_has_no_line_ending(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("only")

    with pytest.raises(UnfinishedLastLineError):
        asyncio.run(make_reader(path).get())


def test_get_returns_an_empty_list_for_an_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("")

    assert asyncio.run(make_reader(path).get()) == []


def test_get_raises_when_the_file_does_not_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        asyncio.run(make_reader(tmp_path / "missing.txt").get())


def test_get_returns_validated_float(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\n")
    config = SingleValueTextFileReaderConfig(
        file_path=path,
        data_config=TextFileDataInfo(key="temperature", dtype="float", units="C"),
    )

    (data,) = asyncio.run(SingleValueTextFileReader(config).get())

    assert isinstance(data, DataFloat)
    assert (data.key, data.value, data.units) == ("temperature", 21.5, "C")


def test_get_returns_validated_integer(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("55\n")
    config = SingleValueTextFileReaderConfig(
        file_path=path, data_config=TextFileDataInfo(key="humidity", dtype="integer")
    )

    (data,) = asyncio.run(SingleValueTextFileReader(config).get())

    assert isinstance(data, DataInteger)
    assert data.value == 55
    assert data.units is None


def test_get_returns_validated_string(tmp_path: Path) -> None:
    path = tmp_path / "data.txt"
    path.write_text("sunny\n")

    (data,) = asyncio.run(make_reader(path).get())

    assert isinstance(data, DataString)
    assert data.value == "sunny"


def test_get_refuses_the_file_when_a_value_is_not_valid_for_the_dtype(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.txt"
    path.write_text("21.5\nabc\n")
    config = SingleValueTextFileReaderConfig(
        file_path=path, data_config=TextFileDataInfo(key="temperature", dtype="float")
    )

    with pytest.raises(LineFormatError) as error_info:
        asyncio.run(SingleValueTextFileReader(config).get())

    assert error_info.value.line_number == 2


def test_get_gives_a_data_error_for_an_invalid_value_when_it_is_not_verified(
    tmp_path: Path,
) -> None:
    path = tmp_path / "data.txt"
    path.write_text("abc\n")
    config = SingleValueTextFileReaderConfig(
        file_path=path,
        data_config=TextFileDataInfo(key="temperature", dtype="float"),
        verify_format_before_sending=False,
    )

    (item,) = asyncio.run(SingleValueTextFileReader(config).get())

    assert isinstance(item, DataError)
    assert item.key == "temperature"


def test_invalid_dtype_rejected_at_config() -> None:
    with pytest.raises(ValidationError):
        SingleValueTextFileReaderConfig(
            file_path=Path("x"), data_config=TextFileDataInfo(key="k", dtype="flot")
        )  # type: ignore[arg-type]


def test_unknown_config_field_rejected() -> None:
    with pytest.raises(ValidationError):
        SingleValueTextFileReaderConfig(
            file_path=Path("x"),
            data_config=TextFileDataInfo(key="k", dtype="float"),
            uniit="C",
        )  # type: ignore[call-arg]


def test_config_needs_the_dtype(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        SingleValueTextFileReaderConfig(file_path=tmp_path, key="t")  # type: ignore[call-arg]
