from microbit_projects_tools.line_parsers.single_value import SingleValueLineParser
from microbit_projects_tools.readers.abcs import DataReaderAbstractConfig


def test_parse_line_gives_the_dictionary_of_the_value_with_the_configuration() -> None:
    config = DataReaderAbstractConfig(dtype="float", key="temperature", unit="C")

    assert SingleValueLineParser(config).parse_line("21.5") == [
        {"dtype": "float", "key": "temperature", "unit": "C", "value": "21.5"}
    ]
