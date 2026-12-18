"""The TCP proxy for reading the server's database with DBeaver (decision 0066)."""

import asyncio
import importlib.util
from pathlib import Path
from types import ModuleType

OPS = Path(__file__).resolve().parents[3] / "ops"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("db_access_proxy", OPS / "dbaccess" / "proxy.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _echo(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    while data := await reader.read(1024):
        writer.write(data)
        await writer.drain()
    writer.close()


def _port(server: asyncio.Server) -> int:
    port: int = server.sockets[0].getsockname()[1]
    return port


def test_bytes_go_through_unchanged_both_ways() -> None:
    module = _load()

    async def go() -> bytes:
        target = await asyncio.start_server(_echo, "127.0.0.1", 0)
        proxy = module.Proxy("127.0.0.1", _port(target), max_connections=4)
        server = await module.serve(proxy, 0, host="127.0.0.1")
        reader, writer = await asyncio.open_connection("127.0.0.1", _port(server))
        writer.write(b"\x00\x00\x00\x08\x04\xd2\x16\x2f")  # a PostgreSQL SSL request
        await writer.drain()
        answer = await reader.readexactly(8)
        writer.close()
        server.close()
        target.close()
        return answer

    assert asyncio.run(go()) == b"\x00\x00\x00\x08\x04\xd2\x16\x2f"


def test_connections_beyond_the_limit_are_closed() -> None:
    module = _load()

    async def go() -> tuple[bytes, bytes]:
        target = await asyncio.start_server(_echo, "127.0.0.1", 0)
        proxy = module.Proxy("127.0.0.1", _port(target), max_connections=1)
        server = await module.serve(proxy, 0, host="127.0.0.1")
        first_reader, first = await asyncio.open_connection("127.0.0.1", _port(server))
        first.write(b"one")
        await first.drain()
        kept = await first_reader.readexactly(3)
        second_reader, second = await asyncio.open_connection("127.0.0.1", _port(server))
        refused = await asyncio.wait_for(second_reader.read(10), 2)
        for writer in (first, second):
            writer.close()
        server.close()
        target.close()
        return kept, refused

    assert asyncio.run(go()) == (b"one", b"")


def test_an_unreachable_database_closes_the_client() -> None:
    module = _load()

    async def go() -> bytes:
        closed = await asyncio.start_server(_echo, "127.0.0.1", 0)
        port = _port(closed)
        closed.close()
        await closed.wait_closed()
        proxy = module.Proxy("127.0.0.1", port, max_connections=4)
        server = await module.serve(proxy, 0, host="127.0.0.1")
        reader, writer = await asyncio.open_connection("127.0.0.1", _port(server))
        data = await asyncio.wait_for(reader.read(10), 5)
        writer.close()
        server.close()
        return data

    assert asyncio.run(go()) == b""
