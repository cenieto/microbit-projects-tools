import asyncio
from typing import Any

import pytest

from microbit_projects_tools.models.data import (
    Data,
    DataError,
    DataFloat,
    DataInteger,
    DataString,
)
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.json_objects import (
    JsonFileFormatError,
    JsonObjectsReaderBase,
    json_object_to_data_dictionaries,
)

MEASUREMENT: dict[str, Any] = {
    "field1": 1798101720,
    "field2": 21,
    "field3": 1013,
    "field4": 50,
    "field5": 3.9,
}


def read_next_object(reader: JsonObjectsReaderBase) -> list[Data]:
    return asyncio.run(reader.get())


def build_reader(json_objects: list[dict[str, Any]]) -> JsonObjectsReaderBase:
    return JsonObjectsReaderBase(ReaderAbstractConfig(), json_objects)


@pytest.fixture
def reader_with_one_measurement() -> JsonObjectsReaderBase:
    return build_reader([MEASUREMENT])


def test_json_object_to_data_dictionaries_gives_one_dictionary_per_key_without_dtype() -> (
    None
):
    dictionaries = json_object_to_data_dictionaries({"field2": 21, "field5": 3.9})

    assert dictionaries == [
        {"key": "field2", "value": 21},
        {"key": "field5", "value": 3.9},
    ]


def test_get_returns_one_data_per_key_of_the_object(
    reader_with_one_measurement: JsonObjectsReaderBase,
) -> None:
    data = read_next_object(reader_with_one_measurement)

    assert [(item.key, item.value) for item in data] == list(MEASUREMENT.items())


def test_get_whole_numbers_are_data_integer_and_the_others_data_float(
    reader_with_one_measurement: JsonObjectsReaderBase,
) -> None:
    data = read_next_object(reader_with_one_measurement)

    assert [type(item) for item in data] == [DataInteger] * 4 + [DataFloat]


def test_get_keys_are_returned_as_they_are_written_with_any_name() -> None:
    reader = build_reader([{"viento": 3, "field4": 40.5}])

    data = read_next_object(reader)

    assert [item.key for item in data] == ["viento", "field4"]


def test_get_a_text_value_is_data_string() -> None:
    reader = build_reader([{"field2": "calor"}])

    (item,) = read_next_object(reader)

    assert isinstance(item, DataString)


@pytest.mark.parametrize("invalid_value", [True, None, [1], float("nan"), float("inf")])
def test_get_a_value_that_is_not_valid_data_becomes_a_data_error_with_its_key(
    invalid_value: object,
) -> None:
    reader = build_reader([{"field2": invalid_value, "field3": 5}])

    error_item, valid_item = read_next_object(reader)

    assert isinstance(error_item, DataError)
    assert error_item.key == "field2"
    assert isinstance(valid_item, DataInteger)


def test_get_returns_one_object_per_call() -> None:
    reader = build_reader([{"field2": 21}, {"field2": 22}])

    first_value = read_next_object(reader)[0].value
    second_value = read_next_object(reader)[0].value

    assert (first_value, second_value) == (21, 22)


def test_get_returns_an_empty_list_when_every_object_has_been_returned(
    reader_with_one_measurement: JsonObjectsReaderBase,
) -> None:
    read_next_object(reader_with_one_measurement)

    assert read_next_object(reader_with_one_measurement) == []


def test_get_data_returns_the_dictionaries_that_validate_python_instantiates() -> None:
    reader = build_reader([{"field2": 21}])

    dictionaries = asyncio.run(reader._get_data())

    assert dictionaries == [{"key": "field2", "value": 21}]


def test_json_file_format_error_has_no_line_number_by_default() -> None:
    error = JsonFileFormatError("something is wrong")

    assert error.line_number is None
