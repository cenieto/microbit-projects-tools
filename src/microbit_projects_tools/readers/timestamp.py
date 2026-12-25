from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import Field

from microbit_projects_tools.models.data import build_data_dictionary
from microbit_projects_tools.readers.abcs import (
    DataReaderBase,
    SingleDataReaderAbstractConfig,
)


class TimestampReaderConfig(SingleDataReaderAbstractConfig):
    """
    Configuration class for the TimestampReader.
    """

    reader_type: Literal["timestamp"] = "timestamp"
    key: str = Field("timestamp", description="Key of the timestamp data.")
    dtype: Literal["string"] = "string"


class TimestampReader(DataReaderBase):
    """
    Data reader that returns the current time, in UTC, as an ISO 8601 string with
    seconds precision, e.g. "2026-12-20T13:05:02+00:00".
    """

    def __init__(
        self,
        config: TimestampReaderConfig,
    ):
        """
        Initializes the TimestampReader with the given configuration.

        Args:
            config: The configuration for the TimestampReader.
        """
        super().__init__(config)
        self.config: TimestampReaderConfig = config

    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Returns the current time.

        Returns:
            The dictionary of the current UTC time in ISO 8601 format, without
            fractions of a second.
        """
        current_time_text = datetime.now(UTC).isoformat(timespec="seconds")
        return [build_data_dictionary(self.config, current_time_text)]
