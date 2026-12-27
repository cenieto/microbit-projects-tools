import pytest

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.array_line import ArrayLineParser
from microbit_projects_tools.models.data import (
    DataError,
    DataFloat,
    DataInfo,
    DataInteger,
    DataString,
)


@pytest.fixture
def three_value_parser() -> ArrayLineParser:
    """Parser of lines with a float, an integer and a text, in that order."""
    return ArrayLineParser(
        [
            DataInfo(key="temperature", dtype="float", units="C"),
            DataInfo(key="pressure", dtype="integer", units="hPa"),
            DataInfo(key="station", dtype="string"),
        ]
    )


def test_parse_line_returns_one_data_per_value(
    three_value_parser: ArrayLineParser,
) -> None:
    data_list = three_value_parser.parse_line("21.5,1013,norte")

    assert [data.key for data in data_list] == ["temperature", "pressure", "station"]


def test_parse_line_returns_validated_float(
    three_value_parser: ArrayLineParser,
) -> None:
    (temperature_data, _, _) = three_value_parser.parse_line("21.5,1013,norte")

    assert isinstance(temperature_data, DataFloat)
    assert temperature_data.value == 21.5


def test_parse_line_returns_validated_integer(
    three_value_parser: ArrayLineParser,
) -> None:
    (_, pressure_data, _) = three_value_parser.parse_line("21.5,1013,norte")

    assert isinstance(pressure_data, DataInteger)
    assert pressure_data.value == 1013


def test_parse_line_returns_text_value(three_value_parser: ArrayLineParser) -> None:
    (_, _, station_data) = three_value_parser.parse_line("21.5,1013,norte")

    assert isinstance(station_data, DataString)
    assert station_data.value == "norte"


def test_parse_line_removes_spaces_around_each_value(
    three_value_parser: ArrayLineParser,
) -> None:
    (temperature_data, _, station_data) = three_value_parser.parse_line(
        " 21.5 , 1013 , norte "
    )

    assert isinstance(temperature_data, DataFloat)
    assert isinstance(station_data, DataString)
    assert station_data.value == "norte"


def test_parse_line_raises_when_there_are_fewer_values_than_configurations(
    three_value_parser: ArrayLineParser,
) -> None:
    with pytest.raises(LineFormatError, match="expected 3 values"):
        three_value_parser.parse_line("21.5,1013")


def test_parse_line_raises_when_there_are_more_values_than_configurations(
    three_value_parser: ArrayLineParser,
) -> None:
    with pytest.raises(LineFormatError, match="found 4"):
        three_value_parser.parse_line("21.5,1013,norte,extra")


def test_parse_line_gives_data_error_for_a_value_that_is_not_valid(
    three_value_parser: ArrayLineParser,
) -> None:
    (temperature_data, _, _) = three_value_parser.parse_line("cold,1013,norte")

    assert isinstance(temperature_data, DataError)
    assert temperature_data.key == "temperature"


def test_parse_line_keeps_the_other_values_when_one_is_not_valid(
    three_value_parser: ArrayLineParser,
) -> None:
    (_, pressure_data, station_data) = three_value_parser.parse_line("cold,1013,norte")

    assert isinstance(pressure_data, DataInteger)
    assert isinstance(station_data, DataString)
