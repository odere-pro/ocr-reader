"""The edge container: forwards bytes from the published ports to the servers, and does nothing else.

The servers sit on networks without a route out, where Docker cannot publish a port. This process has the published
ports, reads no document, keeps no state and has no volume. Standard library only.

``LOOPBACK`` is the edge's own health check. ``IDLE_S`` is longer than any parse is silent. The probe address
192.0.2.1 is TEST-NET-1, so no such host exists. When the other side goes away or says nothing, the connection
closes. When the server is down, the client sees a closed connection.
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import socket

from adapters.container.health import INSPECTOR_PORT, PORTS

FORWARDS = {**PORTS, "inspector": INSPECTOR_PORT}
LOOPBACK = "127.0.0.1"
CHUNK = 64 * 1024
MAX_CONNECTIONS = 64
CONNECT_TIMEOUT_S = 5.0
IDLE_S = 900.0


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with contextlib.suppress(OSError, TimeoutError):
        while data := await asyncio.wait_for(reader.read(CHUNK), IDLE_S):
            writer.write(data)
            await writer.drain()
        writer.write_eof()


def published_address() -> str:
    """This container's address on its one network with a route out. The servers' networks have none, and a server
    must not reach another one through us. Connecting a datagram socket sends nothing: it only picks the route."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


class Edge:
    def __init__(self, host: str, port: int) -> None:
        self.host, self.port = host, port
        self.open = 0

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.open >= MAX_CONNECTIONS:
            writer.close()
            return
        self.open += 1
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT_S):
                up_reader, up_writer = await asyncio.open_connection(self.host, self.port)
            try:
                await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
            finally:
                up_writer.close()
        except (OSError, TimeoutError):
            pass
        finally:
            self.open -= 1
            writer.close()


async def serve(ports: dict[str, int] = FORWARDS) -> None:
    """Forward each port to the server of that name until SIGTERM."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    binds = sorted({LOOPBACK, published_address()})
    servers = [await asyncio.start_server(Edge(name, port).handle, binds, port) for name, port in ports.items()]
    await stop.wait()
    for server in servers:
        server.close()


def main() -> None:
    asyncio.run(serve())
