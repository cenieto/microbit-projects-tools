import pytest

from microbit_projects_tools.line_errors import LineFormatError
from microbit_projects_tools.line_parsers.json_line import JsonLineParser


@pytest.fixture
def parser() -> JsonLineParser:
    return JsonLineParser()


def test_parse_line_gives_one_dictionary_per_key_without_dtype(
    parser: JsonLineParser,
) -> None:
    assert parser.parse_line('{"field2":21,"field5":3.9}') == [
        {"key": "field2", "value": 21},
        {"key": "field5", "value": 3.9},
    ]


def test_parse_line_accepts_spaces_around_the_object(parser: JsonLineParser) -> None:
    assert parser.parse_line('  {"field2":21} ') == [{"key": "field2", "value": 21}]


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
