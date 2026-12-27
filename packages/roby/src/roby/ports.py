"""
Finds the USB serial port where the micro:bit is connected.

A micro:bit appears to the computer as a serial port (COM3, COM4... on Windows). Its USB
chip has the identifiers 0D28:0204, which tell it apart from other ports of the
computer, so the user does not have to look for it in the device manager.
"""

from dataclasses import dataclass

import serial.tools.list_ports

MICROBIT_VENDOR_ID = 0x0D28
MICROBIT_PRODUCT_ID = 0x0204
"""The USB identifiers of the micro:bit (V1 and V2)."""

MICROBIT_LABEL = "micro:bit"
"""Written after the name of the port that is a micro:bit."""


@dataclass(frozen=True)
class SerialPortInfo:
    """
    A serial port of the computer.
    """

    device: str
    """The name to open it with, e.g. COM3."""
    description: str
    """What the system says it is, e.g. "mbed Serial Port"."""
    vendor_id: int | None = None
    product_id: int | None = None

    @property
    def is_microbit(self) -> bool:
        """
        Tells whether the USB identifiers are those of a micro:bit.
        """
        has_microbit_vendor = self.vendor_id == MICROBIT_VENDOR_ID
        has_microbit_product = self.product_id == MICROBIT_PRODUCT_ID
        return has_microbit_vendor and has_microbit_product

    @property
    def label(self) -> str:
        """
        The text to show the user: the name of the port and, if it is a micro:bit, so.
        """
        if self.is_microbit:
            return f"{self.device} ({MICROBIT_LABEL})"
        return f"{self.device} ({self.description})"


def list_serial_ports() -> list[SerialPortInfo]:
    """
    Returns the serial ports of the computer, the micro:bits first.
    """
    ports = [
        SerialPortInfo(
            device=port.device,
            description=port.description,
            vendor_id=port.vid,
            product_id=port.pid,
        )
        for port in serial.tools.list_ports.comports()
    ]
    return sorted(ports, key=lambda port: (not port.is_microbit, port.device))


def find_microbit_ports(ports: list[SerialPortInfo]) -> list[SerialPortInfo]:
    """
    Returns the ports that are a micro:bit.
    """
    return [port for port in ports if port.is_microbit]


def device_name_of(text: str) -> str:
    """
    Returns the name of the port in a text written by the user or shown by the window,
    e.g. "COM3" for "COM3 (micro:bit)".
    """
    stripped = text.strip()
    return stripped.split(" ", 1)[0] if stripped else ""
