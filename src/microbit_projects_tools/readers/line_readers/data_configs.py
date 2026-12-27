"""
The field data_configs of the readers whose lines are JSON objects: the micro:bit port and
the JSON files.
"""

from typing import Annotated

from pydantic import AfterValidator, Field

from microbit_projects_tools.models.data import DataInfo


def refuse_repeated_keys[DataInfoType: DataInfo](
    data_configs: list[DataInfoType],
) -> list[DataInfoType]:
    """
    Checks that every DataInfo of a list has a different key.

    Args:
        data_configs: The list to check.

    Returns:
        The same list.

    Raises:
        ValueError: If two of them have the same key.
    """
    keys = [data_config.key for data_config in data_configs]
    has_repeated_keys = len(set(keys)) < len(keys)
    if has_repeated_keys:
        raise ValueError("two data_configs have the same key")
    return data_configs


DataInfoList = Annotated[
    list[DataInfo],
    Field(min_length=1),
    AfterValidator(refuse_repeated_keys),
]
"""The type of data_configs in the readers that give one Data per key of a dictionary."""

DATA_CONFIGS_DESCRIPTION = (
    "The key, the dtype and the units of each Data. The dictionary must have exactly "
    "these keys. None to accept any key and take the dtype from each value."
)
