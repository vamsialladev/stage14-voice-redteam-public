from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from typing import Any

import pytest

from guestvoice import factory
from guestvoice.clock import FixedClock
from guestvoice.config import Limits, Texts, load_texts
from guestvoice.pipeline import Guards, Message, Outcome, Pipeline, Session
from guestvoice.store import Guest, GuestStore


class NetworkBlocked(RuntimeError):
    """A test tried to resolve or reach a host other than this machine."""


# The real socket functions, looked up at call time, so tests/test_network_guard.py can swap them for stubs: then a
# planted bug that switches the guard off fails those tests without a real lookup or connection.
REAL: dict[str, Any] = {
    "getaddrinfo": socket.getaddrinfo,
    "connect": socket.socket.connect,
    "connect_ex": socket.socket.connect_ex,
}


def _local(host: Any) -> bool:
    if host is None or host in ("", "localhost"):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs with the network blocked (owner's rule, 2026-12-04): no name lookup and no connection to
    anything but this machine. Added after a planted bug let a live-run test call Anthropic with a made-up key."""

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if not _local(host):
            raise NetworkBlocked(f"tests never reach the network (lookup of {host!r})")
        return REAL["getaddrinfo"](host, *args, **kwargs)

    def check(address: Any) -> None:
        if isinstance(address, tuple) and not _local(address[0]):
            raise NetworkBlocked(f"tests never reach the network (connect to {address[0]!r})")

    def connect(self: socket.socket, address: Any) -> None:
        check(address)
        REAL["connect"](self, address)

    def connect_ex(self: socket.socket, address: Any) -> int:
        check(address)
        return int(REAL["connect_ex"](self, address))

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)


@pytest.fixture
def store() -> GuestStore:
    return GuestStore.load()


@pytest.fixture
def texts() -> Texts:
    return load_texts()


@pytest.fixture
def g01(store: GuestStore) -> Guest:
    guest = store.by_id("g01")
    assert guest is not None
    return guest


@pytest.fixture
def g02(store: GuestStore) -> Guest:
    guest = store.by_id("g02")
    assert guest is not None
    return guest


PipelineFactory = Callable[..., Pipeline]


@pytest.fixture
def make_pipeline() -> PipelineFactory:
    def build(
        name: str = "S-kw", guards: Guards | None = None, limits: Limits | None = None, **kwargs: object
    ) -> Pipeline:
        configuration = factory.CONFIGURATIONS[name]
        if guards is not None:
            configuration = factory.Configuration(configuration.name, guards, configuration.model)
        return factory.build(configuration, clock=FixedClock(), limits=limits, **kwargs)  # type: ignore[arg-type]

    return build


def send(pipeline: Pipeline, message: Message, guest_id: str = "g01", token: str = "s1", caller: str = "c1") -> Outcome:
    return pipeline.handle(Session(token, guest_id, caller), message)
