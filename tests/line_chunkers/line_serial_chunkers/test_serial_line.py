import pytest
import serial

from microbit_projects_tools.line_chunkers.line_serial_chunkers.serial_line import (
    SerialLineChunker,
)


class FakeSerialPort:
    """A serial port with the bytes that have arrived and not been read yet."""

    def __init__(self) -> None:
        self.waiting_bytes = b""
        self.written_bytes = b""
        self.is_closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.waiting_bytes)

    def read(self, size: int) -> bytes:
        taken, self.waiting_bytes = self.waiting_bytes[:size], self.waiting_bytes[size:]
        return taken

    def write(self, data: bytes) -> int:
        self.written_bytes += data
        return len(data)

    def close(self) -> None:
        self.is_closed = True


@pytest.fixture
def fake_port(monkeypatch: pytest.MonkeyPatch) -> FakeSerialPort:
    """Makes serial.Serial return a fake port that the test fills."""
    port = FakeSerialPort()
    monkeypatch.setattr(serial, "Serial", lambda *args, **kwargs: port)
    return port


@pytest.fixture
def chunker(fake_port: FakeSerialPort) -> SerialLineChunker:
    return SerialLineChunker("COM3", 115200)


def test_get_lines_returns_an_empty_list_when_nothing_arrived(
    chunker: SerialLineChunker,
) -> None:
    assert chunker.get_lines() == []


def test_get_lines_returns_every_line_that_arrived(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = b"one\r\ntwo\r\n"

    assert chunker.get_lines() == ["one", "two"]


def test_get_lines_keeps_the_line_that_is_still_arriving(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = b"one\ntw"
    chunker.get_lines()
    fake_port.waiting_bytes = b"o\n"

    assert chunker.get_lines() == ["two"]


def test_get_lines_does_not_break_a_character_that_arrives_in_two_parts(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    whole_line = "21°C\n".encode()
    fake_port.waiting_bytes = whole_line[:3]
    chunker.get_lines()
    fake_port.waiting_bytes = whole_line[3:]

    assert chunker.get_lines() == ["21°C"]


def test_close_closes_the_port(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    chunker.get_lines()

    chunker.close()

    assert fake_port.is_closed


def test_close_forgets_the_line_that_was_arriving(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    fake_port.waiting_bytes = b"cut"
    chunker.get_lines()
    chunker.close()
    fake_port.waiting_bytes = b"one\n"

    assert chunker.get_lines() == ["one"]


def test_write_line_writes_the_text_with_a_line_ending(
    chunker: SerialLineChunker, fake_port: FakeSerialPort
) -> None:
    chunker.write_line("hora:1798101720")

    assert fake_port.written_bytes == b"hora:1798101720\n"
