import asyncio
from collections.abc import Callable

import pytest

from microbit_projects_tools.readers.line_readers.abcs import LineReaderBase


@pytest.fixture
def read_values() -> Callable[[LineReaderBase], list[object]]:
    """Gives a function that calls get() once and returns the values of the line."""

    def read_values_of_next_line(reader: LineReaderBase) -> list[object]:
        return [item.value for item in asyncio.run(reader.get())]

    return read_values_of_next_line
