import pytest
from pydantic import ValidationError

from microbit_projects_tools.readers.abcs import DictDataReaderAbstractConfig


def test_dict_config_has_no_data_configs_by_default() -> None:
    assert DictDataReaderAbstractConfig().data_configs is None


def test_dict_config_refuses_two_configurations_with_the_same_key() -> None:
    with pytest.raises(ValidationError, match="the same key"):
        DictDataReaderAbstractConfig.model_validate(
            {"data_configs": [{"key": "field2"}, {"key": "field2"}]}
        )


def test_dict_config_refuses_an_empty_list() -> None:
    with pytest.raises(ValidationError):
        DictDataReaderAbstractConfig(data_configs=[])


@pytest.mark.parametrize(
    "wrong_field",
    [
        pytest.param({"unit": "C"}, id="unknown field"),
        pytest.param({"dtype": "error"}, id="dtype of a DataError"),
    ],
)
def test_dict_config_refuses_a_wrong_field_in_a_data_config(
    wrong_field: dict[str, str],
) -> None:
    with pytest.raises(ValidationError):
        DictDataReaderAbstractConfig.model_validate(
            {"data_configs": [{"key": "field2", **wrong_field}]}
        )
