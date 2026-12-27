from pathlib import Path

import pytest
from pydantic import ValidationError

from microbit_projects_tools.readers.line_readers.line_file_readers.abcs import (
    LineFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.file.comma_separated_text_file import (
    CommaSeparatedTextFileReaderConfig,
)
from microbit_projects_tools.readers.line_readers.line_file_readers.log.comma_separated_log_file import (
    CommaSeparatedLogFileReaderConfig,
)

TEMPERATURE = {"key": "temperature", "dtype": "float"}


@pytest.fixture(
    params=[CommaSeparatedTextFileReaderConfig, CommaSeparatedLogFileReaderConfig]
)
def comma_separated_config_class(
    request: pytest.FixtureRequest,
) -> type[LineFileReaderConfig]:
    config_class: type[LineFileReaderConfig] = request.param
    return config_class


def test_comma_separated_config_needs_data_configs(
    comma_separated_config_class: type[LineFileReaderConfig],
) -> None:
    with pytest.raises(ValidationError, match="data_configs"):
        comma_separated_config_class.model_validate({"file_path": Path("x")})


@pytest.mark.parametrize(
    "wrong_data_configs",
    [
        pytest.param([], id="empty list"),
        pytest.param([TEMPERATURE, TEMPERATURE], id="repeated key"),
        pytest.param([{"key": "temperature"}], id="without dtype"),
    ],
)
def test_comma_separated_config_refuses_wrong_data_configs(
    comma_separated_config_class: type[LineFileReaderConfig],
    wrong_data_configs: list[dict[str, str]],
) -> None:
    with pytest.raises(ValidationError):
        comma_separated_config_class.model_validate(
            {"file_path": Path("x"), "data_configs": wrong_data_configs}
        )
