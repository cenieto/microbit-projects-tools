from typing import Literal, cast

from microbit_projects_tools.models.data import Data, DataError
from microbit_projects_tools.senders.abcs import SenderAbstract, SenderAbstractConfig


class ScreenSenderConfig(SenderAbstractConfig):
    """
    Configuration class for the ScreenSender.
    """

    sender_type: Literal["screen"] = "screen"


class ScreenSender(SenderAbstract):
    """
    Sender that prints each Data on its own line on standard output.
    """

    def __init__(
        self,
        config: ScreenSenderConfig,
    ):
        """
        Initializes the ScreenSender with the given configuration.

        Args:
            config: The configuration for the ScreenSender.
        """
        super().__init__(config)
        self.config: ScreenSenderConfig = config

    async def send(
        self,
        data: list[Data],
    ) -> None:
        """
        Prints the data, one line per item.

        Args:
            data: The data to print.
        """
        for item in data:
            print(format_data(item))


def format_data(data: Data) -> str:
    """
    Returns one line of text describing the data.
    """
    is_error = isinstance(data, DataError)
    if is_error:
        data = cast(DataError, data)
        return f"{data.key}: ERROR {data.error_type}: {data.value}"
    units_text = f" {data.units}" if data.units else ""
    return f"{data.key}: {data.value!r}{units_text}"
