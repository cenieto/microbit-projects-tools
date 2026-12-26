from abc import ABC, abstractmethod
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from microbit_projects_tools.models.data import Data, DataInfo


class ReaderAbstractConfig(BaseModel):
    """
    Base configuration class for every reader.

    A field whose value is a reader configuration (or a list of them) is built into a
    reader by the builder and passed to the reader's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    reader_type: str = "abstract"


def refuse_repeated_keys(data_configs: list[DataInfo]) -> list[DataInfo]:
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


class ReaderAbstract(ABC):
    """
    Abstract base class for readers.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
    ):
        """
        Initializes the reader with the given configuration.

        Args:
            config: The configuration for the reader.
        """
        self.config = config

    @abstractmethod
    async def get(
        self,
    ) -> list[Data]:
        """
        Reads from the source.

        Returns:
            The data read from the source; a value that is not valid is a DataError, see
            build_data_or_report_error.
        """
