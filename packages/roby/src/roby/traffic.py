"""
Measures the data an upload uses, handshake included.

The data plan of the SIM card counts every byte that goes through the network, not only
the body of the requests: opening an HTTPS connection costs several kilobytes of TLS
handshake before the first byte of data. So the bytes are counted on the TCP socket,
below TLS, with CountingTransport.

What is counted is what the program writes to and reads from the socket: the TLS
handshake and records, and the HTTP headers and body. The TCP/IP headers of each packet
(about 40 bytes) are added by the operating system and are not counted.
"""

import ssl
import typing
from collections.abc import Callable, Iterable
from dataclasses import dataclass

import anyio
import anyio.abc
import httpcore
import httpx

SECONDS_PER_DAY = 24 * 60 * 60
BYTES_PER_KILOBYTE = 1_000
BYTES_PER_MEGABYTE = 1_000_000
"""Decimal units, as the data plans of the operators count them."""


@dataclass
class TrafficMeter:
    """
    Counts the bytes that go through the network and the requests that use them.
    """

    sent_bytes: int = 0
    received_bytes: int = 0
    request_count: int = 0
    reported_bytes: int = 0
    """Total at the last call to take_bytes_since_last_report."""

    @property
    def total_bytes(self) -> int:
        """
        Returns the bytes sent plus the bytes received.
        """
        return self.sent_bytes + self.received_bytes

    @property
    def average_bytes_per_request(self) -> float:
        """
        Returns the bytes used by each request on average, or 0 if there are none.
        """
        has_no_requests = self.request_count == 0
        if has_no_requests:
            return 0.0
        return self.total_bytes / self.request_count

    def take_bytes_since_last_report(self) -> int:
        """
        Returns the bytes used since the last call, e.g. by the last message.
        """
        bytes_used_since_last_report = self.total_bytes - self.reported_bytes
        self.reported_bytes = self.total_bytes
        return bytes_used_since_last_report

    def estimate_daily_bytes(self, seconds_between_requests: float) -> float:
        """
        Returns the bytes per day if a request were made every given seconds, at the
        average cost per request measured so far.

        Raises:
            ValueError: If the seconds are not positive.
        """
        is_interval_not_positive = seconds_between_requests <= 0
        if is_interval_not_positive:
            raise ValueError("seconds_between_requests must be positive")
        requests_per_day = SECONDS_PER_DAY / seconds_between_requests
        return self.average_bytes_per_request * requests_per_day


class CountingByteStream(anyio.abc.ByteStream):
    """
    Byte stream that counts what goes through another one.
    """

    def __init__(self, inner: anyio.abc.ByteStream, meter: TrafficMeter):
        """
        Args:
            inner: The stream to wrap, usually the TCP socket.
            meter: Where the bytes are added up.
        """
        self.inner = inner
        self.meter = meter

    async def receive(self, max_bytes: int = 65536) -> bytes:
        """
        Receives from the inner stream and counts the bytes.
        """
        received = await self.inner.receive(max_bytes)
        self.meter.received_bytes += len(received)
        return received

    async def send(self, item: bytes) -> None:
        """
        Sends to the inner stream and counts the bytes.
        """
        await self.inner.send(item)
        self.meter.sent_bytes += len(item)

    async def send_eof(self) -> None:
        """
        Closes the sending side of the inner stream.
        """
        await self.inner.send_eof()

    async def aclose(self) -> None:
        """
        Closes the inner stream.
        """
        await self.inner.aclose()

    @property
    def extra_attributes(self) -> typing.Mapping[typing.Any, Callable[[], typing.Any]]:
        """
        Gives the attributes of the inner stream (addresses, socket...).
        """
        return self.inner.extra_attributes


class CountingBackend(httpcore.AsyncNetworkBackend):
    """
    Network backend of httpcore whose TCP connections are counted by a TrafficMeter.

    TLS is started on the counted stream, so the handshake is counted too.
    """

    def __init__(self, meter: TrafficMeter):
        """
        Args:
            meter: Where the bytes are added up.
        """
        self.meter = meter
        self.backend = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[typing.Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        """
        Opens the connection and wraps its socket so that its bytes are counted.
        """
        stream = await self.backend.connect_tcp(
            host,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )
        # AnyIOStream keeps the anyio socket in _stream, and start_tls wraps that
        # attribute in the TLS stream: replacing it counts the bytes below TLS.
        inner: anyio.abc.ByteStream = stream._stream  # type: ignore[attr-defined]
        stream._stream = CountingByteStream(inner, self.meter)  # type: ignore[attr-defined]
        return stream

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Iterable[typing.Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        """
        Not used: ThingSpeak is reached over TCP.
        """
        raise NotImplementedError("Unix sockets are not counted")

    async def sleep(self, seconds: float) -> None:
        """
        Sleeps, as the default backend does.
        """
        await self.backend.sleep(seconds)


class CountingTransport(httpx.AsyncHTTPTransport):
    """
    HTTP transport that counts the bytes of its connections, handshakes included.
    """

    def __init__(self, meter: TrafficMeter, ssl_context: ssl.SSLContext | None = None):
        """
        Args:
            meter: Where the bytes and requests are added up.
            ssl_context: How to check the certificate of the server; the default is
                the one of httpx. Tests pass a context that trusts their own server.
        """
        super().__init__()
        self.meter = meter
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context or httpx.create_ssl_context(),
            network_backend=CountingBackend(meter),
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        """
        Counts the request and sends it.
        """
        self.meter.request_count += 1
        return await super().handle_async_request(request)
