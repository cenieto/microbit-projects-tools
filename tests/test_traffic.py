"""Tests of the counting of bytes, handshake included."""

import asyncio
import shutil
import ssl
import subprocess
from pathlib import Path

import httpx
import pytest

from microbit_projects_tools.traffic import (
    CountingTransport,
    TrafficMeter,
)

HTTP_ANSWER = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n42"


async def answer_one_request(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    """Reads a request and answers it, as a tiny HTTP server."""
    await reader.readuntil(b"\r\n\r\n")
    writer.write(HTTP_ANSWER)
    await writer.drain()
    writer.close()


@pytest.fixture
def self_signed_certificate(tmp_path: Path) -> tuple[Path, Path]:
    """A certificate for localhost and its key, made with openssl."""
    if shutil.which("openssl") is None:
        pytest.skip("openssl is needed to make a test certificate")
    certificate_path = tmp_path / "certificate.pem"
    key_path = tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key_path),
            "-out",
            str(certificate_path),
            "-days",
            "2",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost",
        ],
        check=True,
        capture_output=True,
    )
    return certificate_path, key_path


@pytest.fixture
def client_context_for_self_signed(
    self_signed_certificate: tuple[Path, Path],
) -> ssl.SSLContext:
    """A client context that trusts the self-signed certificate."""
    return ssl.create_default_context(cafile=self_signed_certificate[0])


def test_total_bytes_adds_sent_and_received() -> None:
    meter = TrafficMeter(sent_bytes=100, received_bytes=50)

    assert meter.total_bytes == 150


def test_average_bytes_per_request_is_zero_without_requests() -> None:
    assert TrafficMeter(sent_bytes=100).average_bytes_per_request == 0


def test_average_bytes_per_request_divides_the_total_by_the_requests() -> None:
    meter = TrafficMeter(sent_bytes=300, received_bytes=100, request_count=2)

    assert meter.average_bytes_per_request == 200


def test_take_bytes_since_last_report_returns_only_the_new_bytes() -> None:
    meter = TrafficMeter(sent_bytes=100)
    meter.take_bytes_since_last_report()
    meter.received_bytes += 40

    assert meter.take_bytes_since_last_report() == 40


def test_estimate_daily_bytes_multiplies_the_average_by_the_requests_per_day() -> None:
    meter = TrafficMeter(sent_bytes=1000, request_count=1)

    assert meter.estimate_daily_bytes(seconds_between_requests=60) == 1000 * 1440


def test_estimate_daily_bytes_refuses_zero_seconds() -> None:
    with pytest.raises(ValueError):
        TrafficMeter().estimate_daily_bytes(seconds_between_requests=0)


async def post_requests_to_local_server(
    meter: TrafficMeter,
    request_count: int,
    server_context: ssl.SSLContext | None = None,
    client_context: ssl.SSLContext | None = None,
) -> list[int]:
    """
    Starts a local server, posts to it and returns the bytes used by each request.

    Args:
        meter: Counts the bytes.
        request_count: How many requests to post, each on its own client.
        server_context: If given, the server speaks HTTPS with it.
        client_context: How the client checks the certificate of the server.
    """
    server = await asyncio.start_server(
        answer_one_request, "127.0.0.1", 0, ssl=server_context
    )
    port = server.sockets[0].getsockname()[1]
    scheme = "https" if server_context else "http"
    transport = CountingTransport(meter, client_context)
    bytes_per_request: list[int] = []
    try:
        for _ in range(request_count):
            async with httpx.AsyncClient(transport=transport) as client:
                response = await client.post(
                    f"{scheme}://localhost:{port}/update",
                    data={"api_key": "K", "field1": "1"},
                )
            assert response.text == "42"
            bytes_per_request.append(meter.take_bytes_since_last_report())
    finally:
        server.close()
        await server.wait_closed()
    return bytes_per_request


@pytest.fixture
def server_context_with_certificate(
    self_signed_certificate: tuple[Path, Path],
) -> ssl.SSLContext:
    """A server context with the self-signed certificate."""
    certificate_path, key_path = self_signed_certificate
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate_path, key_path)
    return context


def test_counting_transport_counts_the_bytes_of_a_plain_request() -> None:
    meter = TrafficMeter()

    asyncio.run(post_requests_to_local_server(meter, request_count=1))

    assert meter.request_count == 1
    assert meter.received_bytes == len(HTTP_ANSWER)
    assert meter.sent_bytes > len("api_key=K&field1=1")


def test_counting_transport_counts_the_tls_handshake(
    server_context_with_certificate: ssl.SSLContext,
    client_context_for_self_signed: ssl.SSLContext,
) -> None:
    meter = TrafficMeter()

    asyncio.run(
        post_requests_to_local_server(
            meter,
            request_count=1,
            server_context=server_context_with_certificate,
            client_context=client_context_for_self_signed,
        )
    )

    handshake_is_counted = meter.total_bytes > 10 * len(HTTP_ANSWER)
    assert handshake_is_counted


def test_counting_transport_counts_the_handshake_of_every_new_connection(
    server_context_with_certificate: ssl.SSLContext,
    client_context_for_self_signed: ssl.SSLContext,
) -> None:
    meter = TrafficMeter()

    bytes_per_request = asyncio.run(
        post_requests_to_local_server(
            meter,
            request_count=2,
            server_context=server_context_with_certificate,
            client_context=client_context_for_self_signed,
        )
    )

    assert meter.request_count == 2
    assert bytes_per_request[1] == pytest.approx(bytes_per_request[0], rel=0.1)
