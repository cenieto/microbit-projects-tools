"""Tests of the reader of the USB serial port, with a fake port."""

import asyncio

import pytest
import serial

from microbit_projects_tools.models.data import DataError
from microbit_projects_tools.readers import serial_port
from microbit_projects_tools.readers.serial_port import (
    SERIAL_PORT_KEY,
    SerialPortReader,
    SerialPortReaderConfig,
    parse_json_object,
)

LINE_20_DEGREES = b'{"temperatura":20,"presion":1013}\n'
LINE_21_DEGREES = b'{"temperatura":21,"presion":1012}\n'


class FakeSerialPort:
    """A serial port with the bytes that have arrived and not been read yet."""

    def __init__(self) -> None:
        self.waiting_bytes = b""
        self.read_calls = 0
        self.is_closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.waiting_bytes)

    def read(self, size: int) -> bytes:
        self.read_calls += 1
        taken, self.waiting_bytes = self.waiting_bytes[:size], self.waiting_bytes[size:]
        return taken

    def close(self) -> None:
        self.is_closed = True


@pytest.fixture
def fake_port(monkeypatch: pytest.MonkeyPatch) -> FakeSerialPort:
    """Makes serial.Serial return a fake port that the test fills."""
    port = FakeSerialPort()
    monkeypatch.setattr(serial_port.serial, "Serial", lambda *args, **kwargs: port)
    return port


@pytest.fixture
def reader(fake_port: FakeSerialPort) -> SerialPortReader:
    """A reader over the fake port."""
    config = SerialPortReaderConfig(port="COM3")
    return SerialPortReader(config)


LINE = '{"field1":1798101720,"field2":21,"field3":1013,"field4":50,"field5":3.9}'


def test_get_returns_nothing_when_no_line_has_arrived(
    reader: SerialPortReader,
) -> None:
    assert asyncio.run(reader.get()) == []


def test_get_returns_the_measurements_of_the_line_that_arrived(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = LINE_20_DEGREES

    data = asyncio.run(reader.get())

    assert [(item.key, item.value) for item in data] == [
        ("temperatura", 20),
        ("presion", 1013),
    ]


def test_get_uses_only_the_last_of_several_lines(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = LINE_20_DEGREES + LINE_21_DEGREES

    data = asyncio.run(reader.get())

    assert (data[0].key, data[0].value) == ("temperatura", 21.0)


def test_get_takes_the_whole_buffer_of_the_port(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = LINE_20_DEGREES + LINE_21_DEGREES

    asyncio.run(reader.get())

    assert fake_port.in_waiting == 0


def test_get_returns_nothing_the_second_time_if_no_new_line_arrived(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = LINE_20_DEGREES
    asyncio.run(reader.get())

    assert asyncio.run(reader.get()) == []


def test_get_waits_for_the_end_of_a_line_that_is_still_arriving(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = b'{"temperatura":2'
    assert asyncio.run(reader.get()) == []

    fake_port.waiting_bytes = b'2,"presion":1000}\n'
    data = asyncio.run(reader.get())

    assert (data[0].key, data[0].value) == ("temperatura", 22.0)


def test_get_skips_a_last_line_without_json_and_uses_the_one_before(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = LINE_20_DEGREES + b"hola\n"

    data = asyncio.run(reader.get())

    assert (data[0].key, data[0].value) == ("temperatura", 20.0)


def test_get_returns_an_error_item_when_the_port_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse_to_open(*args: object, **kwargs: object) -> None:
        raise serial.SerialException("could not open port")

    monkeypatch.setattr(serial_port.serial, "Serial", refuse_to_open)
    config = SerialPortReaderConfig(port="COM9")

    data = asyncio.run(SerialPortReader(config).get())

    assert len(data) == 1
    assert isinstance(data[0], DataError)
    assert data[0].key == SERIAL_PORT_KEY


def test_close_closes_the_port(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    asyncio.run(reader.get())

    reader.close()

    assert fake_port.is_closed


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            LINE,
            {
                "field1": 1798101720,
                "field2": 21,
                "field3": 1013,
                "field4": 50,
                "field5": 3.9,
            },
            id="clean",
        ),
        pytest.param(
            " " + '{"field2":21}' + "\r\n", {"field2": 21}, id="spaces around"
        ),
        pytest.param("12.3 " + '{"field2":21}', None, id="text before"),
        pytest.param('"{""field2"":21}"', None, id="csv quotes"),
        pytest.param("T=21,P=1013", None, id="old format"),
        pytest.param("[1, 2]", None, id="not an object"),
    ],
)
def test_parse_json_object_returns_the_object_or_none_when_the_text_is_not_one(
    text: str, expected: dict[str, object] | None
) -> None:
    assert parse_json_object(text) == expected
