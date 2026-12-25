from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict, Field, field_validator

from microbit_projects_tools.models.data import Data, DataInfo


class ReaderAbstractConfig(BaseModel):
    """
    Base configuration class for every reader.

    A field whose value is a reader configuration (or a list of them) is built into a
    reader by the builder and passed to the reader's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    reader_type: str = "abstract"


class SingleDataReaderAbstractConfig(ReaderAbstractConfig):
    """
    Base configuration class for readers that produce a single Data.

    A subclass can narrow data_configs to a subclass of DataInfo, to give default values
    or to accept only some dtypes.
    """

    data_configs: DataInfo = Field(
        ..., description="The key, the dtype and the units of the Data."
    )


class DictDataReaderAbstractConfig(ReaderAbstractConfig):
    """
    Base configuration class for readers that produce one Data per key of a dictionary.
    """

    data_configs: list[DataInfo] | None = Field(
        None,
        min_length=1,
        description="The key, the dtype and the units of each Data. The dictionary "
        "must have exactly these keys. None to accept any key and take the dtype from "
        "each value.",
    )

    @field_validator("data_configs")
    @classmethod
    def _refuse_repeated_keys(
        cls, data_configs: list[DataInfo] | None
    ) -> list[DataInfo] | None:
        """
        Refuses two configurations for the same key.
        """
        keys = [data_config.key for data_config in data_configs or []]
        has_repeated_keys = len(set(keys)) < len(keys)
        if has_repeated_keys:
            raise ValueError("two data_configs have the same key")
        return data_configs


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
