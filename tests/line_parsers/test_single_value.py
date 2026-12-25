import pytest

from microbit_projects_tools.line_parsers.single_value import SingleValueLineParser
from microbit_projects_tools.models.data import DataError, DataFloat, DataString
from microbit_projects_tools.readers.abcs import SingleDataReaderAbstractConfig


@pytest.fixture
def temperature_parser() -> SingleValueLineParser:
    return SingleValueLineParser(
        SingleDataReaderAbstractConfig(key="temperature", dtype="float", units="C")
    )


def test_parse_line_gives_the_data_of_the_value_with_the_configuration(
    temperature_parser: SingleValueLineParser,
) -> None:
    (data,) = temperature_parser.parse_line("21.5")

    assert isinstance(data, DataFloat)
    assert (data.key, data.value, data.units) == ("temperature", 21.5, "C")


def test_parse_line_gives_a_data_error_when_the_text_is_not_valid_for_the_dtype(
    temperature_parser: SingleValueLineParser,
) -> None:
    (data,) = temperature_parser.parse_line("abc")

    assert isinstance(data, DataError)


def test_parse_line_gives_a_text_when_there_is_no_dtype() -> None:
    parser = SingleValueLineParser(SingleDataReaderAbstractConfig(key="note"))

    (data,) = parser.parse_line("21.5")

    assert isinstance(data, DataString)
