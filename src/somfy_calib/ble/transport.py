"""Thin async transport abstraction over Bleak.

The point of this module is that :mod:`somfy_calib.ble.client` never imports Bleak. That
lets the whole motor client — including the multi-step config-file sequences — be tested
against an in-memory fake with no Bluetooth adapter present.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass
from typing import Callable, Protocol, runtime_checkable

from ..protocol.scanning import ScanResult, parse_label_mac

log = logging.getLogger(__name__)

DisconnectCallback = Callable[[], None]


@dataclass(frozen=True)
class CharacteristicRecord:
    """One discovered characteristic and what the peripheral says it supports.

    ``properties`` is the diagnostic that matters most on first contact: it settles whether
    a write we are about to send is even a legal operation on that characteristic, rather
    than leaving us to infer it from the motor's silence.
    """

    uuid: str
    properties: tuple[str, ...]

    @property
    def supports_write_with_response(self) -> bool:
        return "write" in self.properties

    @property
    def supports_write_without_response(self) -> bool:
        return "write-without-response" in self.properties


#: Upper bound on a CoreBluetooth teardown. Bleak's backend awaits a future that resolves
#: only when ``didDisconnectPeripheral`` fires, with no timeout of its own — so a callback
#: that never arrives would hang the calling task forever, holding the worker's
#: single-in-flight slot and blocking everything after it. A teardown that has not finished
#: in five seconds is not going to.
DISCONNECT_TIMEOUT_SECONDS = 5.0


#: Upper bound on one read or write. Without it a reply that never comes holds the worker's
#: only slot, and every later action, Disconnect included, is refused as busy.
GATT_TIMEOUT_SECONDS = 15.0


class BleError(RuntimeError):
    """Any BLE-layer failure, normalised so the GUI has one exception type to catch."""


class NotConnectedError(BleError):
    """Raised when an operation needs a live connection and there isn't one."""


@runtime_checkable
class Transport(Protocol):
    """The minimal surface the motor client needs from a BLE stack."""

    @property
    def is_connected(self) -> bool: ...

    @property
    def address(self) -> str | None: ...

    async def scan(self, duration: float) -> list[ScanResult]: ...

    async def connect(self, address: str, timeout: float) -> None: ...

    async def disconnect(self) -> None: ...

    async def read(self, uuid: str) -> bytes: ...

    async def write(self, uuid: str, data: bytes, response: bool) -> None: ...

    async def services(self) -> dict[str, list[CharacteristicRecord]]:
        """Map of service UUID to its characteristics."""
        ...


class BleakTransport:
    """:class:`Transport` backed by Bleak (CoreBluetooth on macOS, BlueZ on Linux).

    Bleak is imported lazily inside the methods that need it so that importing this
    module — and therefore the GUI — does not fail on a machine without a Bluetooth stack,
    and so the test suite never touches it.
    """

    def __init__(self, on_disconnect: DisconnectCallback | None = None) -> None:
        self._client: object | None = None
        self._address: str | None = None
        self._on_disconnect = on_disconnect
        self._closing = False
        # Devices from the most recent scan, keyed by address. Passing the BLEDevice object
        # to BleakClient avoids the implicit rescan that connecting by address string
        # triggers on CoreBluetooth — see connect().
        self._known_devices: dict[str, object] = {}
        self._mtu: int | None = None

    @property
    def is_connected(self) -> bool:
        client = self._client
        return bool(client is not None and getattr(client, "is_connected", False))

    @property
    def address(self) -> str | None:
        return self._address

    async def scan(self, duration: float) -> list[ScanResult]:
        from bleak import BleakScanner

        # return_adv gives us the advertisement data, which is the only way to see the
        # advertised service UUIDs used by the "likely Somfy" filter.
        discovered = await BleakScanner.discover(timeout=duration, return_adv=True)
        results: list[ScanResult] = []
        self._known_devices = {}
        for device, adv in discovered.values():
            address = str(device.address)
            self._known_devices[address] = device
            results.append(
                ScanResult(
                    address=address,
                    name=adv.local_name or device.name,
                    rssi=adv.rssi,
                    service_uuids=tuple(str(u).lower() for u in (adv.service_uuids or ())),
                    label_mac=parse_label_mac(adv.manufacturer_data or {}),
                )
            )
        return results

    async def connect(self, address: str, timeout: float = 20.0) -> None:
        from bleak import BleakClient
        from bleak.backends.device import BLEDevice

        await self.disconnect()

        # Bleak's CoreBluetooth backend resolves a bare address string by running a fresh
        # discovery on every connect, so connect latency includes a full scan and fails
        # outright if the motor happens not to be advertising in that window. Handing it
        # the BLEDevice from our own scan skips that entirely. Manual identifier entry
        # still falls back to the string. BlueZ is the opposite: it forgets a scanned device
        # after about 30 seconds, and the address string makes Bleak look it up again.
        remembered = None if sys.platform == "linux" else self._known_devices.get(address)
        target: BLEDevice | str = remembered if isinstance(remembered, BLEDevice) else address

        def _handle_disconnect(fired_for: object) -> None:
            # CoreBluetooth invokes this for *requested* disconnects too, not only link
            # loss, so an intentional disconnect would otherwise be reported to the user
            # as "BLE connection lost". The _closing flag suppresses that.
            #
            # The identity guard matters independently: a late callback belonging to a
            # previous connection must not null out the client we have just established.
            if fired_for is not self._client:
                return
            self._client = None
            self._mtu = None
            self._address = None
            if not self._closing and self._on_disconnect is not None:
                self._on_disconnect()

        client = BleakClient(target, disconnected_callback=_handle_disconnect, timeout=timeout)
        # Published *before* awaiting connect(): the identity guard above compares against
        # self._client, so leaving it None during the handshake means a disconnect that
        # happens mid-connect is silently discarded and the user never hears about it.
        self._client = client
        # Suppressed for the duration of the attempt: a drop during connect() already
        # surfaces as the connect failure itself, and reporting it twice — once as
        # "BLE connection lost", once as "Connect failed" — reads as two faults.
        self._closing = True
        try:
            await client.connect()
        except Exception as exc:  # noqa: BLE001 - normalise every stack-specific error
            # A failed connect() does not necessarily mean no link. Bleak's CoreBluetooth
            # backend cleans up on timeout, but service discovery runs *after* the
            # connection is established — if that raises, the peripheral is connected and
            # nothing cancels it. Dropping our only reference here would strand a live
            # link, and BLE links are 1:1: the motor would stay occupied and every
            # subsequent connect would fail until the OS reclaimed it. For this tool that
            # is the worst failure mode there is, so tear down explicitly.
            await self._abandon_failed_connect(client)
            raise BleError(f"could not connect to {address}: {exc}") from exc
        finally:
            self._closing = False

        # connect() can return successfully after the link has already dropped — the
        # disconnect handler clears _client during service discovery. Without this check we
        # would log "Connected" and an MTU for a transport that is already down.
        if self._client is not client:
            raise BleError(f"could not connect to {address}: link dropped during service discovery")

        self._address = address
        self._mtu = self._read_mtu(client)

    async def _abandon_failed_connect(self, client: object) -> None:
        """Best-effort teardown of a connection attempt that raised.

        The caller holds ``_closing`` for the whole attempt, so this does not surface as an
        unsolicited "connection lost" on top of the connect failure being reported.
        """
        try:
            await asyncio.wait_for(client.disconnect(), DISCONNECT_TIMEOUT_SECONDS)  # type: ignore[attr-defined]
        except Exception as cleanup_error:  # noqa: BLE001 - never mask the original failure
            log.debug("cleanup after failed connect: %s", cleanup_error)
        finally:
            self._client = None
            self._mtu = None

    @staticmethod
    def _read_mtu(client: object) -> int | None:
        """Negotiated ATT MTU, if the backend reports one.

        macOS negotiates the MTU itself and offers no way to request a larger one, but it
        does expose the result — and that number is the first thing worth knowing when a
        config-file read comes back short. On Linux, Bleak returns a placeholder of 23 unless
        a private method is called first, so nothing is reported there.
        """
        if sys.platform == "linux":
            return None
        try:
            value = getattr(client, "mtu_size", None)
            return int(value) if value else None
        except Exception:  # noqa: BLE001 - purely diagnostic; never fail a connect over it
            return None

    @property
    def mtu(self) -> int | None:
        return self._mtu

    async def disconnect(self) -> None:
        client = self._client
        if client is None:
            return
        self._closing = True
        try:
            await asyncio.wait_for(client.disconnect(), DISCONNECT_TIMEOUT_SECONDS)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 - a failed teardown must not mask the reason
            log.debug("error while disconnecting: %s", exc)
        finally:
            self._closing = False
            self._client = None
            self._mtu = None
            self._address = None

    def _require_client(self) -> object:
        client = self._client
        if client is None or not getattr(client, "is_connected", False):
            raise NotConnectedError("not connected to a motor")
        return client

    async def read(self, uuid: str) -> bytes:
        client = self._require_client()
        try:
            value = await asyncio.wait_for(
                client.read_gatt_char(uuid), GATT_TIMEOUT_SECONDS  # type: ignore[attr-defined]
            )
        except TimeoutError as exc:
            raise BleError(f"read of {uuid} failed: no answer from the motor") from exc
        except Exception as exc:  # noqa: BLE001
            raise BleError(f"read of {uuid} failed: {exc}") from exc
        return bytes(value)

    async def write(self, uuid: str, data: bytes, response: bool = True) -> None:
        client = self._require_client()
        try:
            await asyncio.wait_for(
                client.write_gatt_char(uuid, data, response=response),  # type: ignore[attr-defined]
                GATT_TIMEOUT_SECONDS,
            )
        except TimeoutError as exc:
            # Not a plain BleError: the client answers that by sending again, and a command
            # that did arrive (a jog, a reset) would then run twice.
            raise NotConnectedError(f"write to {uuid} failed: no answer from the motor") from exc
        except Exception as exc:  # noqa: BLE001
            raise BleError(f"write to {uuid} failed: {exc}") from exc

    async def services(self) -> dict[str, list[CharacteristicRecord]]:
        client = self._require_client()
        try:
            collection = getattr(client, "services", None)
            if collection is None:
                return {}
            return {
                str(service.uuid).lower(): [
                    CharacteristicRecord(str(c.uuid).lower(), tuple(str(p) for p in (c.properties or ())))
                    for c in service.characteristics
                ]
                for service in collection
            }
        except Exception as exc:  # noqa: BLE001 - Bleak raises if discovery has not run yet
            raise BleError(f"service discovery unavailable: {exc}") from exc
