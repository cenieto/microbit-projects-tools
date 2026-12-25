import uuid

import pytest
from pydantic import ValidationError

from microbit_projects_tools.models.data import (
    DataError,
    DataFloat,
    DataInfo,
    DataInteger,
    DataString,
    build_data_or_report_error,
    data_adapter,
)
from microbit_projects_tools.readers.abcs import SingleDataReaderAbstractConfig


def test_id_is_generated_for_each_instance() -> None:
    first = DataFloat(key="temperature", value=21.5)
    second = DataFloat(key="temperature", value=21.5)

    assert isinstance(first.id, uuid.UUID)
    assert first.id != second.id


def test_id_is_generated_through_adapter() -> None:
    raw = {"dtype": "float", "key": "temperature", "value": 21.5}

    assert data_adapter.validate_python(raw).id != data_adapter.validate_python(raw).id


def test_id_cannot_be_given() -> None:
    with pytest.raises(ValidationError, match="id is generated automatically"):
        DataFloat(id=uuid.uuid4(), key="temperature", value=21.5)


def test_id_cannot_be_given_through_adapter() -> None:
    raw = {"id": str(uuid.uuid4()), "dtype": "float", "key": "temperature", "value": 1}

    with pytest.raises(ValidationError, match="id is generated automatically"):
        data_adapter.validate_python(raw)


@pytest.mark.parametrize(
    ("field", "new_value"),
    [("id", uuid.uuid4()), ("key", "pressure"), ("units", "K"), ("value", 0.0)],
)
def test_attributes_cannot_be_changed(field: str, new_value: object) -> None:
    data = DataFloat(key="temperature", value=21.5, units="C")

    with pytest.raises(ValidationError, match="frozen"):
        setattr(data, field, new_value)


def test_data_error_from_exception() -> None:
    error = DataError.from_exception("temperature", EOFError("t.txt is empty"))

    assert (error.key, error.dtype, error.units) == ("temperature", "error", None)
    assert (error.value, error.error_type) == ("t.txt is empty", "EOFError")


def test_data_error_through_adapter() -> None:
    raw = {"dtype": "error", "key": "t", "value": "boom", "error_type": "ValueError"}

    assert isinstance(data_adapter.validate_python(raw), DataError)


def test_reader_config_cannot_ask_for_error_dtype() -> None:
    with pytest.raises(ValidationError):
        SingleDataReaderAbstractConfig(key="t", dtype="error")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "expected_class"),
    [
        pytest.param(21, DataInteger, id="whole number"),
        pytest.param(3.9, DataFloat, id="decimal number"),
        pytest.param("calor", DataString, id="text"),
    ],
)
def test_validate_python_decides_the_kind_of_data_from_the_value_without_dtype(
    value: object, expected_class: type
) -> None:
    data = data_adapter.validate_python({"key": "field2", "value": value})

    assert type(data) is expected_class
    assert data.value == value


@pytest.mark.parametrize("value", [True, None, [1], float("nan"), float("inf")])
def test_validate_python_refuses_a_value_that_is_not_text_or_a_finite_number(
    value: object,
) -> None:
    with pytest.raises(ValidationError):
        data_adapter.validate_python({"key": "field2", "value": value})


def test_validate_python_uses_the_dtype_when_it_is_given() -> None:
    data = data_adapter.validate_python(
        {"dtype": "float", "key": "field2", "value": "21.5"}
    )

    assert isinstance(data, DataFloat)
    assert data.value == 21.5


@pytest.mark.parametrize("dtype", ["float", "integer"])
@pytest.mark.parametrize("value", [True, False])
def test_validate_python_refuses_a_bool_as_a_number(dtype: str, value: bool) -> None:
    with pytest.raises(ValidationError, match="a bool is not a number"):
        data_adapter.validate_python({"dtype": dtype, "key": "field2", "value": value})


def test_data_info_only_needs_the_key() -> None:
    data_info = DataInfo(key="field2")

    assert (data_info.dtype, data_info.units) == (None, None)


def test_build_data_or_report_error_uses_the_dtype_and_the_units() -> None:
    data_info = DataInfo(key="field2", dtype="float", units="C")

    data = build_data_or_report_error(data_info, 21)

    assert isinstance(data, DataFloat)
    assert (data.key, data.value, data.units) == ("field2", 21.0, "C")


def test_build_data_or_report_error_takes_the_dtype_from_the_value() -> None:
    data = build_data_or_report_error(DataInfo(key="field2"), 21)

    assert isinstance(data, DataInteger)


def test_build_data_or_report_error_gives_a_data_error_with_the_key() -> None:
    data = build_data_or_report_error(DataInfo(key="field2", dtype="integer"), 21.5)

    assert isinstance(data, DataError)
    assert data.key == "field2"
