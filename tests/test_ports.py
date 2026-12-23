"""Tests of the search of the serial port of the micro:bit."""

import pytest
from serial.tools.list_ports_common import ListPortInfo

from microbit_projects_tools import ports
from microbit_projects_tools.ports import (
    SerialPortInfo,
    device_name_of,
    find_microbit_ports,
    list_serial_ports,
)

MICROBIT_PORT = SerialPortInfo("COM3", "mbed Serial Port", 0x0D28, 0x0204)
OTHER_PORT = SerialPortInfo("COM1", "Puerto de comunicaciones", None, None)


def test_is_microbit_is_true_for_the_usb_identifiers_of_the_microbit() -> None:
    assert MICROBIT_PORT.is_microbit


def test_is_microbit_is_false_for_a_port_with_other_identifiers() -> None:
    assert not SerialPortInfo("COM4", "Otro", 0x0D28, 0x0001).is_microbit


def test_is_microbit_is_false_for_a_port_without_identifiers() -> None:
    assert not OTHER_PORT.is_microbit


def test_label_says_micro_bit_for_a_microbit() -> None:
    assert MICROBIT_PORT.label == "COM3 (micro:bit)"


def test_label_gives_the_description_of_another_port() -> None:
    assert OTHER_PORT.label == "COM1 (Puerto de comunicaciones)"


def test_find_microbit_ports_keeps_only_the_microbits() -> None:
    assert find_microbit_ports([OTHER_PORT, MICROBIT_PORT]) == [MICROBIT_PORT]


def test_list_serial_ports_puts_the_microbit_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    system_ports = [ListPortInfo("COM1", skip_link_detection=True)]
    microbit = ListPortInfo("COM3", skip_link_detection=True)
    microbit.vid, microbit.pid = 0x0D28, 0x0204
    system_ports.append(microbit)
    monkeypatch.setattr(ports.serial.tools.list_ports, "comports", lambda: system_ports)

    assert [port.device for port in list_serial_ports()] == ["COM3", "COM1"]


@pytest.mark.parametrize(
    ("text", "device"),
    [("COM3 (micro:bit)", "COM3"), ("  COM12 ", "COM12"), ("COM3", "COM3"), ("", "")],
)
def test_device_name_of_takes_the_name_before_the_label(text: str, device: str) -> None:
    assert device_name_of(text) == device
