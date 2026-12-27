"""
The fields data_config and data_configs of the readers of plain text: files and logs whose
lines are one value, or several values separated by commas.
"""

from typing import Annotated

from pydantic import AfterValidator, Field

from microbit_projects_tools.models.data import DataInfo, Dtype
from microbit_projects_tools.readers.line_readers.data_configs import (
    refuse_repeated_keys,
)


class TextFileDataInfo(DataInfo):
    """
    The DataInfo of the values of a text file: the dtype is required, because a line
    does not tell whether "21" is a number or a text.
    """

    dtype: Dtype = Field(..., description="The type of the values of the file.")


TextFileDataInfoList = Annotated[
    list[TextFileDataInfo],
    Field(min_length=1),
    AfterValidator(refuse_repeated_keys),
]
"""The type of data_configs in the readers of values separated by commas."""

COMMA_SEPARATED_DATA_CONFIGS_DESCRIPTION = (
    "The key, the dtype and the units of each value, in the order of the line. Every "
    "line must have exactly as many values as this list."
)
