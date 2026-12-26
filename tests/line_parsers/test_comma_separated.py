import pytest

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.comma_separated import (
    CommaSeparatedLineParser,
)
from microbit_projects_tools.models.data import DataError, DataInfo


@pytest.fixture
def weather_parser() -> CommaSeparatedLineParser:
    return CommaSeparatedLineParser(
        [
            DataInfo(key="temperature", dtype="float", units="C"),
            DataInfo(key="humidity", dtype="integer", units="%"),
        ]
    )


def test_parse_line_gives_each_value_the_data_config_of_its_position(
    weather_parser: CommaSeparatedLineParser,
) -> None:
    parsed_data = weather_parser.parse_line("21.5,50")

    assert [(data.key, data.dtype, data.value, data.units) for data in parsed_data] == [
        ("temperature", "float", 21.5, "C"),
        ("humidity", "integer", 50, "%"),
    ]


def test_parse_line_ignores_the_spaces_around_a_value() -> None:
    parser = CommaSeparatedLineParser(
        [DataInfo(key="a", dtype="string"), DataInfo(key="b", dtype="string")]
    )

    assert [data.value for data in parser.parse_line(" sol , nubes ")] == [
        "sol",
        "nubes",
    ]


@pytest.mark.parametrize(
    "line_text",
    [
        pytest.param("21.5", id="one value less"),
        pytest.param("21.5,50,3.9", id="one value more"),
        pytest.param("21.5,50,", id="comma at the end"),
    ],
)
def test_parse_line_refuses_a_different_number_of_values(
    weather_parser: CommaSeparatedLineParser, line_text: str
) -> None:
    with pytest.raises(LineFormatError, match="data_configs has 2"):
        weather_parser.parse_line(line_text)


@pytest.mark.parametrize("wrong_value", ["abc", ""])
def test_parse_line_keeps_the_other_values_when_one_is_not_valid(
    weather_parser: CommaSeparatedLineParser, wrong_value: str
) -> None:
    temperature, humidity = weather_parser.parse_line(f"{wrong_value},50")

    assert isinstance(temperature, DataError)
    assert (temperature.key, humidity.value) == ("temperature", 50)
