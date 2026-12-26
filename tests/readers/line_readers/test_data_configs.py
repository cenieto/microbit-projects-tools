from pathlib import Path

import pytest
from pydantic import TypeAdapter, ValidationError

from microbit_projects_tools.models.data import DataInfo
from microbit_projects_tools.readers.abcs import ReaderAbstractConfig
from microbit_projects_tools.readers.line_readers.data_configs import DataInfoList
from microbit_projects_tools.readers.line_readers.line_file_readers.file.json_file import (
    JsonFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.json_log import (
    JsonLogReaderConfig,
)
from microbit_projects_tools.readers.line_readers.serial_port import (
    SerialPortReaderConfig,
)


@pytest.fixture
def data_info_list_adapter() -> TypeAdapter[list[DataInfo]]:
    return TypeAdapter(DataInfoList)


def test_data_info_list_accepts_different_keys(
    data_info_list_adapter: TypeAdapter[list[DataInfo]],
) -> None:
    data_configs = data_info_list_adapter.validate_python(
        [{"key": "field2"}, {"key": "field4", "units": "%"}]
    )

    assert data_configs == [DataInfo(key="field2"), DataInfo(key="field4", units="%")]


def test_data_info_list_refuses_two_with_the_same_key(
    data_info_list_adapter: TypeAdapter[list[DataInfo]],
) -> None:
    with pytest.raises(ValidationError, match="the same key"):
        data_info_list_adapter.validate_python([{"key": "field2"}, {"key": "field2"}])


def test_data_info_list_refuses_an_empty_list(
    data_info_list_adapter: TypeAdapter[list[DataInfo]],
) -> None:
    with pytest.raises(ValidationError):
        data_info_list_adapter.validate_python([])


@pytest.mark.parametrize(
    "wrong_field",
    [
        pytest.param({"unit": "C"}, id="unknown field"),
        pytest.param({"dtype": "error"}, id="dtype of a DataError"),
    ],
)
def test_data_info_list_refuses_a_wrong_field(
    data_info_list_adapter: TypeAdapter[list[DataInfo]], wrong_field: dict[str, str]
) -> None:
    with pytest.raises(ValidationError):
        data_info_list_adapter.validate_python([{"key": "field2", **wrong_field}])


CONFIGS_OF_JSON_READERS = [
    pytest.param(JsonFileReaderConfig, {"file_path": Path("x")}, id="json_file"),
    pytest.param(JsonLogReaderConfig, {"file_path": Path("x")}, id="json_log"),
    pytest.param(SerialPortReaderConfig, {"port": "COM3"}, id="serial_port"),
]


@pytest.mark.parametrize(("config_class", "required_fields"), CONFIGS_OF_JSON_READERS)
def test_json_readers_have_no_data_configs_by_default(
    config_class: type[ReaderAbstractConfig], required_fields: dict[str, object]
) -> None:
    config = config_class.model_validate(required_fields)

    assert config.model_dump()["data_configs"] is None


@pytest.mark.parametrize(("config_class", "required_fields"), CONFIGS_OF_JSON_READERS)
def test_json_readers_refuse_repeated_keys_in_data_configs(
    config_class: type[ReaderAbstractConfig], required_fields: dict[str, object]
) -> None:
    repeated = [{"key": "field2"}, {"key": "field2"}]

    with pytest.raises(ValidationError, match="the same key"):
        config_class.model_validate({**required_fields, "data_configs": repeated})
