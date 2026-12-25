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
