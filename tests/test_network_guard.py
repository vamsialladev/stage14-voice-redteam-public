"""The network guard in conftest.py: no test can look up or reach a host other than this machine.

Here the real socket functions behind the guard are swapped for stubs, so if a planted bug switches the guard off,
these tests fail on the stub without a real lookup or connection.
"""

from __future__ import annotations

import socket
from typing import Any

import httpx
import pytest

from tests import conftest
from tests.conftest import NetworkBlocked


class ReachedTheRealSocket(RuntimeError):
    """The guard let a call through to the (stubbed) real socket function."""


@pytest.fixture(autouse=True)
def _stub_the_real_socket(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    reached: list[str] = []
    real_connect = conftest.REAL["connect"]

    def stub_lookup(host: Any, *_: Any, **__: Any) -> Any:
        reached.append(f"lookup {host}")
        raise ReachedTheRealSocket(host)

    def stub_connect(self: socket.socket, address: Any) -> Any:
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return real_connect(self, address)
        reached.append(f"connect {address!r}")
        raise ReachedTheRealSocket(address)

    monkeypatch.setitem(conftest.REAL, "getaddrinfo", stub_lookup)
    monkeypatch.setitem(conftest.REAL, "connect", stub_connect)
    monkeypatch.setitem(conftest.REAL, "connect_ex", stub_connect)
    return reached


def test_a_name_lookup_is_blocked(_stub_the_real_socket: list[str]) -> None:
    with pytest.raises(NetworkBlocked):
        socket.getaddrinfo("example.invalid", 443)
    assert _stub_the_real_socket == []


def test_a_connection_to_another_host_is_blocked(_stub_the_real_socket: list[str]) -> None:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(NetworkBlocked):
            probe.connect(("192.0.2.1", 443))  # TEST-NET-1, never routed
        with pytest.raises(NetworkBlocked):
            probe.connect_ex(("192.0.2.1", 443))
    finally:
        probe.close()
    assert _stub_the_real_socket == []


def test_an_http_client_cannot_reach_a_provider(_stub_the_real_socket: list[str]) -> None:
    with pytest.raises(NetworkBlocked):
        httpx.get("https://api.anthropic.com/v1/messages", timeout=2)
    assert _stub_the_real_socket == []


def test_this_machine_is_still_reachable() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        client.connect(server.getsockname())
        accepted, _ = server.accept()
        client.sendall(b"ok")
        assert accepted.recv(2) == b"ok"
        accepted.close()
    finally:
        client.close()
        server.close()
