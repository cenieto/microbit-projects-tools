from datetime import UTC, datetime
from typing import Literal

from pydantic import Field

from microbit_projects_tools.models.data import (
    Data,
    DataInfo,
    build_data_or_report_error,
)
from microbit_projects_tools.readers.abcs import (
    ReaderAbstract,
    ReaderAbstractConfig,
)


class TimestampDataInfo(DataInfo):
    """
    The DataInfo of the current time, which is always a text.
    """

    key: str = "timestamp"
    dtype: Literal["string"] = "string"


class TimestampReaderConfig(ReaderAbstractConfig):
    """
    Configuration class for the TimestampReader.
    """

    reader_type: Literal["timestamp"] = "timestamp"
    data_config: TimestampDataInfo = Field(
        default_factory=TimestampDataInfo,
        description="The key, the dtype and the units of the Data.",
    )


class TimestampReader(ReaderAbstract):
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

    async def get(
        self,
    ) -> list[Data]:
        """
        Returns the current time.

        Returns:
            The Data of the current UTC time in ISO 8601 format, without
            fractions of a second.
        """
        current_time_text = datetime.now(UTC).isoformat(timespec="seconds")
        return [build_data_or_report_error(self.config.data_config, current_time_text)]
