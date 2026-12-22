from abc import ABC, abstractmethod

from pydantic import BaseModel, ConfigDict

from microbit_projects_tools.models.data import Data


class SenderAbstractConfig(BaseModel):
    """
    Base configuration class for every sender.

    A field whose value is a sender or reader configuration (or a list of them) is built
    by the builder and passed to the sender's constructor under the same name.
    """

    model_config = ConfigDict(extra="forbid")

    sender_type: str = "abstract"


class SenderAbstract(ABC):
    """
    Abstract base class for senders: they receive the data read in one cycle and
    process it (print it, upload it, store it...).
    """

    def __init__(
        self,
        config: SenderAbstractConfig,
    ):
        """
        Initializes the sender with the given configuration.

        Args:
            config: The configuration for the sender.
        """
        self.config = config

    @abstractmethod
    async def send(
        self,
        data: list[Data],
    ) -> None:
        """
        Processes the data read in one cycle.

        Args:
            data: The data to process, including DataError items for failed readers.
        """
