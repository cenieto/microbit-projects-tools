from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict

from microbit_projects_tools.models.data import Data


class ReaderAbstractConfig(BaseModel):
    """
    Base configuration class for every reader.

    A field whose value is a reader configuration (or a list of them) is built into a
    reader by the builder and passed to the reader's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    reader_type: str = "abstract"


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
