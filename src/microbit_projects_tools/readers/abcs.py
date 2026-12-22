from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict

from microbit_projects_tools.models.data import Data, Dtype, data_adapter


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


class DataReaderBase(DataReaderAbstract):
    """
    Base class for data readers: subclasses implement _get_data, which returns the raw
    value, and get() turns it into a validated Data.
    """

    def __init__(
        self,
        config: DataReaderAbstractConfig,
    ):
        """
        Initializes the data reader with the given configuration.

        Args:
            config: The configuration for the data reader.
        """
        super().__init__(config)
        self.config: DataReaderAbstractConfig = config

    @abstractmethod
    async def _get_data(
        self,
    ) -> str | float | int:
        """
        Reads the raw value from the source.

        Returns:
            The raw value read from the source.
        """

    async def get(
        self,
    ) -> list[Data]:
        """
        Reads a value from the source and returns it as validated Data.

        Returns:
            The data read from the source.
        """
        return [
            data_adapter.validate_python(
                {
                    "dtype": self.config.dtype,
                    "value": await self._get_data(),
                    "key": self.config.key,
                    "unit": self.config.unit,
                }
            )
        ]
