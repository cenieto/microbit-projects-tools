import pytest

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.json_line import (
    DefaultDataInfoByKey,
    JsonLineParser,
)
from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInfo,
    DataInteger,
    DataString,
)
from microbit_projects_tools.readers.abcs import SingleDataReaderAbstractConfig


@pytest.fixture
def parser() -> JsonLineParser:
    return JsonLineParser()


@pytest.fixture
def parser_with_configurations() -> JsonLineParser:
    """A parser that expects field2, a float in °C, and field4, of any type."""
    return JsonLineParser(
        [
            SingleDataReaderAbstractConfig(key="field2", dtype="float", units="C"),
            SingleDataReaderAbstractConfig(key="field4", units="%"),
        ]
    )


def describe_data(data: list[Data]) -> list[tuple[type, str, object, str | None]]:
    """Returns what matters of each Data; the id is different every time."""
    return [(type(item), item.key, item.value, item.units) for item in data]


def test_parse_line_without_configurations_gives_one_data_per_key(
    parser: JsonLineParser,
) -> None:
    data = parser.parse_line('{"field2":21,"field5":3.9,"note":"x"}')

    assert describe_data(data) == [
        (DataInteger, "field2", 21, None),
        (DataFloat, "field5", 3.9, None),
        (DataString, "note", "x", None),
    ]


def test_parse_line_gives_a_data_error_only_for_the_value_that_is_not_valid(
    parser: JsonLineParser,
) -> None:
    data = parser.parse_line('{"field2":null,"field5":3.9}')

    assert [type(item) for item in data] == [DataError, DataFloat]


def test_parse_line_uses_the_configuration_of_each_key(
    parser_with_configurations: JsonLineParser,
) -> None:
    data = parser_with_configurations.parse_line('{"field4":50,"field2":21}')

    assert describe_data(data) == [
        (DataInteger, "field4", 50, "%"),
        (DataFloat, "field2", 21.0, "C"),
    ]


@pytest.mark.parametrize(
    ("line_text", "expected_message"),
    [
        pytest.param('{"field2":21}', r"missing \['field4'\]", id="missing key"),
        pytest.param(
            '{"field2":21,"field4":50,"field5":3.9}',
            r"not expected \['field5'\]",
            id="extra key",
        ),
        pytest.param("{}", r"missing \['field2', 'field4'\]", id="empty object"),
    ],
)
def test_parse_line_refuses_an_object_with_other_keys_than_the_configurations(
    parser_with_configurations: JsonLineParser, line_text: str, expected_message: str
) -> None:
    with pytest.raises(LineFormatError, match=expected_message):
        parser_with_configurations.parse_line(line_text)


def test_parse_line_accepts_spaces_around_the_object(parser: JsonLineParser) -> None:
    assert len(parser.parse_line('  {"field2":21} ')) == 1


@pytest.mark.parametrize(
    "line_text",
    [
        pytest.param("hola", id="text"),
        pytest.param('{"field2": roto}', id="broken object"),
        pytest.param('12.3 {"field2":21}', id="text before the object"),
        pytest.param('{"field2":21} x', id="text after the object"),
        pytest.param('{""field2"":21}', id="doubled quotes"),
        pytest.param('{"field2":21},', id="comma after the object"),
        pytest.param('{"field2":21}{"field2":22}', id="two objects"),
        pytest.param('{"field2":2', id="cut object"),
        pytest.param('[{"field2":21}]', id="list"),
        pytest.param("[", id="bracket of a list"),
        pytest.param("21", id="number"),
    ],
)
def test_parse_line_refuses_what_is_not_one_whole_object(
    parser: JsonLineParser, line_text: str
) -> None:
    with pytest.raises(LineFormatError):
        parser.parse_line(line_text)


def test_default_data_info_by_key_gives_a_data_info_with_the_key() -> None:
    assert DefaultDataInfoByKey()["field2"] == DataInfo(key="field2")


def test_default_data_info_by_key_does_not_store_what_it_returns() -> None:
    data_info_by_key = DefaultDataInfoByKey()

    data_info_by_key["field2"]

    assert len(data_info_by_key) == 0
