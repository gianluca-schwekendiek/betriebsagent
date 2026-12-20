"""TCP proxy for reading the server's database with DBeaver (decision 0066).

postgres sits only in the internal network backend, which Docker keeps unreachable from outside.
This proxy sits in backend and in its own network; Compose publishes its port only on the server's
127.0.0.1, so it is reached only through an SSH tunnel. It forwards bytes unchanged: PostgreSQL
checks the role and its password (reader, decision 0066). It logs counts, never data.

Settings: DB_ACCESS_TARGET_HOST (postgres), DB_ACCESS_TARGET_PORT (5432), DB_ACCESS_PORT (5432),
DB_ACCESS_MAX_CONNECTIONS (4).
"""

import asyncio
import contextlib
import logging
import os
import sys

log = logging.getLogger("db-access")

CHUNK = 65536
CONNECT_TIMEOUT_SECONDS = 5.0


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy until one side ends, then close the other."""
    try:
        while data := await reader.read(CHUNK):
            writer.write(data)
            await writer.drain()
    except ConnectionError, OSError:
        pass
    finally:
        writer.close()
        with contextlib.suppress(ConnectionError, OSError):
            await writer.wait_closed()


class Proxy:
    def __init__(self, target_host: str, target_port: int, *, max_connections: int) -> None:
        self._target = (target_host, target_port)
        self._max = max_connections
        self.active = 0

    async def handle(self, client: asyncio.StreamReader, client_out: asyncio.StreamWriter) -> None:
        if self.active >= self._max:
            log.warning("connection refused: %d connections are open", self.active)
            client_out.close()
            return
        self.active += 1
        try:
            try:
                upstream, upstream_out = await asyncio.wait_for(
                    asyncio.open_connection(*self._target), CONNECT_TIMEOUT_SECONDS
                )
            except (OSError, TimeoutError) as exc:
                log.warning("database not reachable: %s", type(exc).__name__)
                client_out.close()
                return
            log.info("connection opened, %d open", self.active)
            await asyncio.gather(_pipe(client, upstream_out), _pipe(upstream, client_out))
        finally:
            self.active -= 1
            log.info("connection closed, %d open", self.active)


async def serve(proxy: Proxy, port: int, host: str = "0.0.0.0") -> asyncio.Server:  # noqa: S104
    # In its container; Compose publishes the port only on the host's 127.0.0.1.
    return await asyncio.start_server(proxy.handle, host, port)


async def _main() -> None:
    proxy = Proxy(
        os.environ.get("DB_ACCESS_TARGET_HOST", "postgres"),
        int(os.environ.get("DB_ACCESS_TARGET_PORT", "5432")),
        max_connections=int(os.environ.get("DB_ACCESS_MAX_CONNECTIONS", "4")),
    )
    server = await serve(proxy, int(os.environ.get("DB_ACCESS_PORT", "5432")))
    log.info("listening")
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(name)s %(message)s")
    asyncio.run(_main())
