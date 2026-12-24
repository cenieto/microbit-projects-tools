"""
What the readers of JSON objects have in common: the error for a file that is not
valid, the way an object becomes the dictionaries of Data, and a reader that returns
the objects it was given one per call.

json_file.py and json_log.py read the file and give the objects to
JsonObjectsReaderBase; the type of each value is left to data_adapter.validate_python.
"""

import logging
from collections import deque
from typing import Any

from microbit_projects_tools.readers.abcs import DataReaderBase, ReaderAbstractConfig

log = logging.getLogger(__name__)


class JsonFileFormatError(ValueError):
    """
    The file is not valid JSON in the form the reader accepts.
    """

    def __init__(self, message: str, line_number: int | None = None):
        """
        Args:
            message: What is wrong, in English.
            line_number: The line of the file where it is wrong, starting at 1; None if
                it is not known.
        """
        super().__init__(message)
        self.line_number = line_number


class JsonObjectsReaderBase(DataReaderBase):
    """
    Reader that returns the values of one JSON object per call, from a list of objects
    that the subclass has already read from its file.

    The file is complete when the program starts: it is not followed if it grows. Each
    call to get() returns the values of the next object as Data items, one per key,
    with the key as it is written; when every object has been returned, get() returns
    an empty list. The file is not modified.
    """

    def __init__(
        self,
        config: ReaderAbstractConfig,
        json_objects: list[dict[str, Any]],
    ) -> None:
        """
        Args:
            config: The configuration of the reader.
            json_objects: The objects of the file, in order.
        """
        super().__init__(config)
        self._pending_objects: deque[dict[str, Any]] = deque(json_objects)

    async def _get_data(
        self,
    ) -> list[dict[str, Any]]:
        """
        Returns the dictionaries of the next object.

        Returns:
            One dictionary per key of the next object, see
            json_object_to_data_dictionaries. An empty list when every object has
            already been returned.
        """
        has_pending_objects = bool(self._pending_objects)
        if has_pending_objects:
            return json_object_to_data_dictionaries(self._pending_objects.popleft())
        log.debug("%s: no more objects", self.config.reader_type)
        return []


def json_object_to_data_dictionaries(
    json_object: dict[str, Any],
) -> list[dict[str, Any]]:
    """
    Turns a JSON object into one dictionary per key, to be instantiated as Data.

    Args:
        json_object: The object, e.g. {"field2": 21, "field5": 3.9}.

    Returns:
        The dictionaries, e.g. [{"key": "field2", "value": 21}, ...]. They have no
        dtype: data_adapter.validate_python decides it from the type of each value.
    """
    return [
        {"key": json_key, "value": json_value}
        for json_key, json_value in json_object.items()
    ]
