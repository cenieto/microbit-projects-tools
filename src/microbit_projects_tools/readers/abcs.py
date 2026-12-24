from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from microbit_projects_tools.models.data import Data, DataError, Dtype, data_adapter


class ReaderAbstractConfig(BaseModel):
    """
    Base configuration class for every reader.

    A field whose value is a reader configuration (or a list of them) is built into a
    reader by the builder and passed to the reader's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    reader_type: str = "abstract"


class DataReaderAbstractConfig(ReaderAbstractConfig):
    """
    Base configuration class for readers that produce a single Data.
    """

    dtype: Dtype
    key: str
    unit: str | None = None


class ReaderAbstract[T](ABC):
    """
    Abstract base class for readers; T is what get() returns.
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
    ) -> list[T]:
        """
        Reads from the source.

        Returns:
            The data read from the source.
        """


class DataReaderAbstract(ReaderAbstract[Data]):
    """
    Abstract base class for readers that produce a single Data.
    """


def build_data_dictionary(
    config: DataReaderAbstractConfig, value: str | float
) -> dict[str, Any]:
    """
    Builds the dictionary of a Data from the configuration of a reader that produces a
    single value.

    Args:
        config: The configuration, which says the dtype, the key and the unit.
        value: The value that was read.

    Returns:
        A dictionary that data_adapter.validate_python turns into Data.
    """
    return {
        "dtype": config.dtype,
        "key": config.key,
        "unit": config.unit,
        "value": value,
    }


class DataReaderBase(DataReaderAbstract):
    """
    Base class for data readers: subclasses implement _get_data, which returns one
    dictionary per Data, and get() instantiates them with data_adapter.validate_python.

    A dictionary has the "key" and the "value", and may have the "unit". If it also has
    a "dtype" that is the kind of Data; if not, the kind comes from the type of the
    value. A dictionary that is not valid Data becomes a DataError with its key, so the
    other data of the same read are not lost.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
    ):
        """
        Initializes the data reader with the given configuration.

        Args:
            config: The configuration for the data reader.
        """
        super().__init__(config)

    @abstractmethod
    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Reads the source.

        Returns:
            One dictionary per Data read, with what is needed to instantiate it.
        """

    async def get(
        self,
    ) -> list[Data]:
        """
        Reads the source and returns what it has read as validated Data.

        Returns:
            The data read from the source.
        """
        data_dictionaries = await self._get_data()
        return [
            validate_data_dictionary_or_report_error(data_dictionary)
            for data_dictionary in data_dictionaries
        ]


def validate_data_dictionary_or_report_error(data_dictionary: dict[str, Any]) -> Data:
    """
    Turns a dictionary into Data with data_adapter.validate_python.

    Args:
        data_dictionary: The dictionary, see DataReaderBase.

    Returns:
        The Data, or a DataError with the key of the dictionary if it is not valid.
    """
    try:
        return data_adapter.validate_python(data_dictionary)
    except ValidationError as error:
        first_problem = error.errors()[0]["msg"]
        return DataError(
            key=str(data_dictionary.get("key", "")),
            value=first_problem,
            error_type=type(error).__name__,
        )
