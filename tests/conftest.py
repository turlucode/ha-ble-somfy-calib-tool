"""Shared fixtures: a fake BLE transport so the client is testable without hardware."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from somfy_calib.ble import client as client_module
from somfy_calib.ble.client import LogEntry, SomfyClient
from somfy_calib.ble.transport import BleError, CharacteristicRecord, NotConnectedError
from somfy_calib.protocol.scanning import ScanResult


@dataclass
class Write:
    """One recorded write."""

    uuid: str
    data: bytes
    response: bool

    @property
    def hex(self) -> str:
        return self.data.hex(" ").upper()


@dataclass
class FakeTransport:
    """In-memory :class:`~somfy_calib.ble.transport.Transport`.

    Records every write in order so multi-step sequences can be asserted end to end, and
    lets a test make specific UUIDs fail so error paths are exercised.
    """

    connected: bool = False
    current_address: str | None = None
    reads: dict[str, list[bytes]] = field(default_factory=dict)
    writes: list[Write] = field(default_factory=list)
    scan_results: list[ScanResult] = field(default_factory=list)
    fail_reads: set[str] = field(default_factory=set)
    fail_writes_with_response: set[str] = field(default_factory=set)
    fail_all_writes: set[str] = field(default_factory=set)
    fail_connect: bool = False
    service_map: dict[str, list[CharacteristicRecord]] = field(default_factory=dict)
    #: How many times each UUID was read, including reads that then failed. Lets tests
    #: assert the *shape* of a poll loop, not just its outcome.
    read_counts: dict[str, int] = field(default_factory=dict)
    #: Every CLOSE payload the client tried to send, whether or not the write succeeded.
    #: A CLOSE that was attempted and rejected is still correct behaviour; one that was
    #: never attempted is the bug.
    close_attempts: list[bytes] = field(default_factory=list)

    @property
    def is_connected(self) -> bool:
        return self.connected

    @property
    def address(self) -> str | None:
        return self.current_address

    def queue_read(self, uuid: str, *values: bytes) -> None:
        """Queue one or more responses for a UUID. The last one repeats once exhausted."""
        self.reads.setdefault(uuid, []).extend(values)

    async def scan(self, duration: float) -> list[ScanResult]:
        return list(self.scan_results)

    async def connect(self, address: str, timeout: float) -> None:
        if self.fail_connect:
            raise BleError(f"could not connect to {address}: fake failure")
        self.connected = True
        self.current_address = address

    async def disconnect(self) -> None:
        self.connected = False

    async def read(self, uuid: str) -> bytes:
        self.read_counts[uuid] = self.read_counts.get(uuid, 0) + 1
        if not self.connected:
            raise NotConnectedError("not connected to a motor")
        if uuid in self.fail_reads:
            raise BleError(f"read of {uuid} failed: fake failure")
        queue = self.reads.get(uuid)
        if not queue:
            return b""
        return queue.pop(0) if len(queue) > 1 else queue[0]

    async def write(self, uuid: str, data: bytes, response: bool) -> None:
        if data[:1] == b"\x04":
            self.close_attempts.append(bytes(data))
        if not self.connected:
            raise NotConnectedError("not connected to a motor")
        if uuid in self.fail_all_writes:
            raise BleError(f"write to {uuid} failed: fake failure")
        if response and uuid in self.fail_writes_with_response:
            raise BleError(f"write to {uuid} failed: fake with-response failure")
        self.writes.append(Write(uuid, bytes(data), response))

    async def services(self) -> dict[str, list[CharacteristicRecord]]:
        return dict(self.service_map)

    # ─── Assertions helpers ─────────────────────────────────────────────────

    def payloads(self, uuid: str) -> list[bytes]:
        return [w.data for w in self.writes if w.uuid == uuid]

    def last(self, uuid: str) -> bytes:
        return self.payloads(uuid)[-1]


@pytest.fixture
def transport() -> FakeTransport:
    return FakeTransport()


@pytest.fixture
def log() -> list[LogEntry]:
    return []


@pytest.fixture
def client(transport: FakeTransport, log: list[LogEntry]) -> SomfyClient:
    return SomfyClient(transport, log_sink=log.append)


@pytest.fixture
def no_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neutralise the mandatory inter-step sleeps so config-file tests run instantly.

    The 1.8 s spacing is a real motor requirement (see docs/PROTOCOL.md) and is asserted
    separately as a constant; there is no value in a test suite that waits it out.
    """

    async def instant(_self: object = None) -> None:
        return None

    # Patch the client's own _pause, not asyncio.sleep. The old form resolved to the
    # asyncio *module*, neutralising every sleep in the process for the test's duration.
    monkeypatch.setattr(client_module.SomfyClient, "_pause", instant)


@pytest.fixture
async def connected(client: SomfyClient, transport: FakeTransport) -> SomfyClient:
    await client.connect("fake-address")
    return client


@pytest.fixture
async def authed(connected: SomfyClient) -> SomfyClient:
    await connected.authenticate("123456")
    return connected


def find_entries(log: list[LogEntry], text: str) -> list[LogEntry]:
    """Log entries whose message or detail contains ``text``."""
    return [e for e in log if text.lower() in (e.message + " " + e.detail).lower()]


__all__: list[Any] = ["FakeTransport", "Write", "find_entries"]
