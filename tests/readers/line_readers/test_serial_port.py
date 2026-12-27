"""Tests of the reader of the USB serial port, with a fake port."""

import asyncio
import time

import pytest
import serial

from microbit_projects_tools.models.data import DataError
from microbit_projects_tools.readers.line_readers.serial_port import (
    SECONDS_BETWEEN_CLOCK_MESSAGES,
    SERIAL_PORT_KEY,
    SerialPortReader,
    SerialPortReaderConfig,
)

LINE_20_DEGREES = b'{"temperatura":20,"presion":1013}\n'
LINE_21_DEGREES = b'{"temperatura":21,"presion":1012}\n'


class FakeSerialPort:
    """A serial port with the bytes that have arrived and not been read yet."""

    def __init__(self) -> None:
        self.waiting_bytes = b""
        self.written_bytes = b""
        self.read_calls = 0
        self.is_closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.waiting_bytes)

    def read(self, size: int) -> bytes:
        self.read_calls += 1
        taken, self.waiting_bytes = self.waiting_bytes[:size], self.waiting_bytes[size:]
        return taken

    def write(self, data: bytes) -> int:
        self.written_bytes += data
        return len(data)

    def close(self) -> None:
        self.is_closed = True


class FakeClock:
    """The two clocks of the computer; time passes only when the test says so."""

    def __init__(self) -> None:
        self.unix_timestamp_in_seconds = 1798101720.9
        self.monotonic_time_in_seconds = 5.0

    def let_time_pass(self, seconds: float) -> None:
        self.unix_timestamp_in_seconds += seconds
        self.monotonic_time_in_seconds += seconds


@pytest.fixture
def fake_port(monkeypatch: pytest.MonkeyPatch) -> FakeSerialPort:
    """Makes serial.Serial return a fake port that the test fills."""
    port = FakeSerialPort()
    monkeypatch.setattr(serial, "Serial", lambda *args, **kwargs: port)
    return port


@pytest.fixture
def reader(fake_port: FakeSerialPort) -> SerialPortReader:
    """A reader over the fake port."""
    config = SerialPortReaderConfig(port="COM3")
    return SerialPortReader(config)


@pytest.fixture
def fake_clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    """Makes the reader use a clock that the test moves."""
    clock = FakeClock()
    monkeypatch.setattr(time, "time", lambda: clock.unix_timestamp_in_seconds)
    monkeypatch.setattr(time, "monotonic", lambda: clock.monotonic_time_in_seconds)
    return clock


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

    monkeypatch.setattr(serial, "Serial", refuse_to_open)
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


def test_get_skips_a_first_line_that_arrives_cut(
    reader: SerialPortReader, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = b'atura":20}\n'

    assert asyncio.run(reader.get()) == []


def test_get_tells_the_microbit_the_time_when_the_port_is_opened(
    reader: SerialPortReader, fake_port: FakeSerialPort, fake_clock: FakeClock
) -> None:
    asyncio.run(reader.get())

    assert fake_port.written_bytes == b"hora:1798101720\n"


def test_get_does_not_repeat_the_time_before_it_is_due(
    reader: SerialPortReader, fake_port: FakeSerialPort, fake_clock: FakeClock
) -> None:
    asyncio.run(reader.get())
    fake_port.written_bytes = b""
    fake_clock.let_time_pass(SECONDS_BETWEEN_CLOCK_MESSAGES - 1)

    asyncio.run(reader.get())

    assert fake_port.written_bytes == b""


def test_get_sends_the_new_time_when_it_is_due(
    reader: SerialPortReader, fake_port: FakeSerialPort, fake_clock: FakeClock
) -> None:
    asyncio.run(reader.get())
    fake_port.written_bytes = b""
    fake_clock.let_time_pass(SECONDS_BETWEEN_CLOCK_MESSAGES)

    asyncio.run(reader.get())

    assert fake_port.written_bytes == b"hora:1798101730\n"


def test_get_sends_the_time_again_after_closing_the_port(
    reader: SerialPortReader, fake_port: FakeSerialPort, fake_clock: FakeClock
) -> None:
    asyncio.run(reader.get())
    reader.close()
    fake_port.written_bytes = b""

    asyncio.run(reader.get())

    assert fake_port.written_bytes == b"hora:1798101720\n"
