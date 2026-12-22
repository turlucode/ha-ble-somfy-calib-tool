"""End-to-end client tests against a fake transport — no Bluetooth adapter required.

These exercise the *sequencing* the reference implements: the write-with-response
fallback, the four-step config-file read, the write-then-poll flow, and the honest
handling of an authentication that the motor never acknowledges.
"""

from __future__ import annotations

import asyncio

import pytest

from somfy_calib.ble.client import ConnectionState, LogEntry, LogLevel, SomfyClient
from somfy_calib.ble.transport import BleError, NotConnectedError
from somfy_calib.protocol import Direction, Limit, RangeMode, Rotation
from somfy_calib.protocol import commands as cmd_module
from somfy_calib.protocol.config_files import STATUS_POLL_ATTEMPTS, encode_field_write
from somfy_calib.protocol.scanning import ScanResult
from somfy_calib.protocol.uuids import (
    CHAR_AUTH,
    CHAR_DEVICE_NAME,
    CHAR_FILE_STATUS,
    CHAR_IDENTIFY,
    CHAR_LEAVE_NETWORK,
    CHAR_MOVE_UP,
    CHAR_SET_LIMIT,
    CHAR_STOP,
    CHAR_WRITEDATA,
    CHAR_ZIGBEE_EUI64,
)

from .conftest import FakeTransport, find_entries

pytestmark = pytest.mark.asyncio


# ─── Connection state machine ────────────────────────────────────────────────


async def test_connect_advances_to_connected(client: SomfyClient, transport: FakeTransport) -> None:
    await client.connect("fake-address")
    assert client.state is ConnectionState.CONNECTED
    assert transport.is_connected
    assert client.address == "fake-address"


async def test_failed_connect_returns_to_disconnected(client: SomfyClient, transport: FakeTransport) -> None:
    transport.fail_connect = True
    with pytest.raises(BleError):
        await client.connect("fake-address")
    assert client.state is ConnectionState.DISCONNECTED


async def test_disconnect_resets_state(authed: SomfyClient) -> None:
    await authed.disconnect()
    assert authed.state is ConnectionState.DISCONNECTED
    assert not authed.auth_confirmed


async def test_unsolicited_disconnect_is_reflected(authed: SomfyClient, transport: FakeTransport) -> None:
    transport.connected = False
    assert authed.state is ConnectionState.DISCONNECTED


# ─── Authentication ──────────────────────────────────────────────────────────


async def test_authenticate_writes_the_pin(connected: SomfyClient, transport: FakeTransport) -> None:
    await connected.authenticate("123456")
    assert transport.last(CHAR_AUTH) == bytes((0x40, 0xE2, 0x01))
    assert connected.state is ConnectionState.AUTHENTICATED


async def test_authenticate_does_not_claim_the_pin_was_correct(connected: SomfyClient, log: list[LogEntry]) -> None:
    """The motor returns nothing, so the client must not report success it cannot know."""
    await connected.authenticate("123456")
    assert not connected.auth_confirmed
    entries = find_entries(log, "never replies to a PIN")
    assert entries and entries[0].level is not LogLevel.OK


async def test_identify_is_the_confirmation_path(authed: SomfyClient, transport: FakeTransport) -> None:
    await authed.identify()
    assert transport.last(CHAR_IDENTIFY) == b"\x01"
    assert not authed.auth_confirmed
    authed.confirm_authentication()
    assert authed.auth_confirmed


async def test_authenticate_requires_a_connection(client: SomfyClient) -> None:
    with pytest.raises(NotConnectedError):
        await client.authenticate("123456")


async def test_a_bad_pin_is_rejected_before_it_reaches_the_radio(
    connected: SomfyClient, transport: FakeTransport
) -> None:
    with pytest.raises(ValueError):
        await connected.authenticate("not-a-pin")
    assert transport.payloads(CHAR_AUTH) == []


# ─── Authorisation gating ────────────────────────────────────────────────────


async def test_commands_are_refused_before_authentication(connected: SomfyClient) -> None:
    with pytest.raises(NotConnectedError, match="authenticate"):
        await connected.move(Direction.UP, 100)


async def test_stop_works_without_authentication(connected: SomfyClient, transport: FakeTransport) -> None:
    """Stop must be reachable whenever the motor might be moving; refusing to send is worse."""
    await connected.stop()
    assert transport.last(CHAR_STOP) == b"\x01"


# ─── Write fallback ──────────────────────────────────────────────────────────


async def test_write_falls_back_to_no_response(
    authed: SomfyClient, transport: FakeTransport, log: list[LogEntry]
) -> None:
    """Reference bleWriteFlexible lines 223-253: some endpoints error on write-with-response."""
    transport.fail_writes_with_response.add(CHAR_MOVE_UP)
    await authed.move(Direction.UP, 100)
    writes = [w for w in transport.writes if w.uuid == CHAR_MOVE_UP]
    assert len(writes) == 1
    assert writes[0].response is False
    assert find_entries(log, "retrying without response")


async def test_write_uses_response_when_it_works(authed: SomfyClient, transport: FakeTransport) -> None:
    await authed.move(Direction.UP, 100)
    assert transport.writes[-1].response is True


async def test_a_write_failing_both_ways_propagates(authed: SomfyClient, transport: FakeTransport) -> None:
    transport.fail_all_writes.add(CHAR_MOVE_UP)
    with pytest.raises(BleError):
        await authed.move(Direction.UP, 100)


# ─── Movement and calibration ────────────────────────────────────────────────


async def test_the_full_calibration_sequence(authed: SomfyClient, transport: FakeTransport) -> None:
    """The documented recovery workflow: range start, jog down, lower, jog up, upper, direction."""
    await authed.configure_range(RangeMode.START)
    await authed.move(Direction.DOWN, 100)
    await authed.set_limit(Limit.LOWER)
    await authed.move(Direction.UP, 100)
    await authed.set_limit(Limit.UPPER)
    await authed.set_direction(Rotation.CW)

    limits = transport.payloads(CHAR_SET_LIMIT)
    assert limits == [b"\x01", b"\x00"]  # lower then upper


async def test_tilt_jog_alternate_release(authed: SomfyClient, transport: FakeTransport) -> None:
    await authed.move_tilt(Direction.UP, 50, release=2)
    assert transport.last(CHAR_MOVE_UP) == bytes((0x32, 0x00, 0x02, 0x01, 0x02))


# ─── Device info ─────────────────────────────────────────────────────────────


async def test_read_device_info_tolerates_missing_characteristics(
    authed: SomfyClient, transport: FakeTransport
) -> None:
    transport.queue_read(CHAR_DEVICE_NAME, b"Sonesse2 40 Zigbee")
    transport.queue_read(CHAR_ZIGBEE_EUI64, bytes((0xCC, 0xBB, 0xAA, 0xFE, 0xFF, 0x06, 0xC2, 0x4C)))
    transport.fail_reads.add(CHAR_FILE_STATUS)

    info = await authed.read_device_info()
    assert info.device_name == "Sonesse2 40 Zigbee"
    assert info.derived_ble_mac == "4C:C2:06:AA:BB:CC"


async def test_a_failing_read_does_not_abort_the_whole_sweep(authed: SomfyClient, transport: FakeTransport) -> None:
    transport.fail_reads.add(CHAR_DEVICE_NAME)
    transport.queue_read(CHAR_ZIGBEE_EUI64, bytes(8))
    info = await authed.read_device_info()
    assert info.device_name is None
    assert info.errors  # the failure is reported, not swallowed


# ─── Config files ────────────────────────────────────────────────────────────


async def test_config_read_sends_the_reference_sequence(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """Reference configFileReadAsync lines 818-825, confirmed by README lines 120-124."""
    import cbor2

    payload = cbor2.dumps({"Application": ["Roller", {"w": True}]})
    transport.queue_read(CHAR_WRITEDATA, payload)

    contents = await authed.read_config_file("motor")

    assert transport.payloads(CHAR_WRITEDATA) == [
        bytes((0x00, 0xC4, 0x00, 0x00)),  # OPEN for read
        bytes((0x03, 0xC4, 0x00)),  # READ with file ID
        bytes((0x04, 0xC4, 0x00)),  # CLOSE with file ID
    ]
    entry = contents.get("Application")
    assert entry is not None and entry.value == "Roller"


async def test_config_write_sends_the_reference_sequence_and_polls(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """Reference configFileWriteAsync + CFG_WRITE_* states, lines 692-728."""
    cbor_payload = encode_field_write("Application", "Venetian")
    transport.queue_read(CHAR_FILE_STATUS, b"\x05\x00")

    confirmed = await authed.write_config_field("motor", "Application", cbor_payload)

    assert confirmed
    assert transport.payloads(CHAR_WRITEDATA) == [
        bytes((0x00, 0xC4, 0x00, 0x01)),  # OPEN for write
        b"\x02" + cbor_payload,  # WRITE, no file ID
        b"\x04",  # CLOSE, no file ID — the asymmetry is deliberate
    ]


async def test_config_write_reports_an_unconfirmed_status_without_claiming_failure(
    authed: SomfyClient, transport: FakeTransport, no_delay: None, log: list[LogEntry]
) -> None:
    """The reference treats a non-confirming status as 'may still have worked'."""
    transport.queue_read(CHAR_FILE_STATUS, b"\x06\x99")
    confirmed = await authed.write_config_field("motor", "Application", encode_field_write("Application", "Roller"))
    assert not confirmed
    assert find_entries(log, "may still have worked")
    assert transport.read_counts[CHAR_FILE_STATUS] == STATUS_POLL_ATTEMPTS


async def test_config_write_refuses_a_read_only_file(authed: SomfyClient, no_delay: None) -> None:
    with pytest.raises(ValueError, match="read-only"):
        await authed.write_config_field("type", "Motor", encode_field_write("Motor", "x"))


async def test_an_unknown_config_file_is_rejected(authed: SomfyClient, no_delay: None) -> None:
    with pytest.raises(ValueError, match="unknown config file"):
        await authed.read_config_file("nope")


async def test_config_read_survives_a_failed_fetch(
    authed: SomfyClient, transport: FakeTransport, no_delay: None, log: list[LogEntry]
) -> None:
    """A read failure must still send CLOSE, or the motor is left with an open file handle."""
    transport.fail_reads.add(CHAR_WRITEDATA)
    contents = await authed.read_config_file("motor")
    assert contents.decode_error is not None
    assert transport.payloads(CHAR_WRITEDATA)[-1] == bytes((0x04, 0xC4, 0x00))
    assert find_entries(log, "Fetch failed")


# ─── Danger zone ─────────────────────────────────────────────────────────────


async def test_leave_network(authed: SomfyClient, transport: FakeTransport, log: list[LogEntry]) -> None:
    await authed.leave_network()
    assert transport.last(CHAR_LEAVE_NETWORK) == b"\x01"
    assert find_entries(log, "permit-join")


async def test_factory_reset_explains_the_recovery_window(
    authed: SomfyClient, transport: FakeTransport, log: list[LogEntry]
) -> None:
    await authed.factory_reset()
    assert find_entries(log, "3 minutes")


async def test_delivery_mode_warns_about_the_physical_button(authed: SomfyClient, log: list[LogEntry]) -> None:
    await authed.delivery_mode()
    assert find_entries(log, "physical button")


# ─── Raw access ──────────────────────────────────────────────────────────────


async def test_raw_read_expands_a_prefix(authed: SomfyClient, transport: FakeTransport) -> None:
    transport.queue_read("00000007-cad9-46c6-a2ea-2ca16d57b4a5", b"\x01")
    assert await authed.raw_read("00000007") == b"\x01"


async def test_raw_access_works_without_authentication(connected: SomfyClient, transport: FakeTransport) -> None:
    """The escape hatch is not gated — the user is explicitly off the map here."""
    await connected.raw_write("00000001", b"\x01")
    assert transport.writes


# ─── Scanning ────────────────────────────────────────────────────────────────


async def test_scan_applies_the_filter(client: SomfyClient, transport: FakeTransport) -> None:
    transport.scan_results = [
        ScanResult("uuid-1", "Sonesse2 40 Zigbee", -50),
        ScanResult("uuid-2", "AirPods", -40),
    ]
    filtered = await client.scan(1.0, somfy_only=True)
    assert [r.name for r in filtered] == ["Sonesse2 40 Zigbee"]


# ─── Logging ─────────────────────────────────────────────────────────────────


async def test_experimental_commands_are_marked_in_the_log(authed: SomfyClient, log: list[LogEntry]) -> None:
    """Confidence travels with the command, so the log and the button cannot disagree."""
    await authed.move_tilt(Direction.UP, 50)
    assert find_entries(log, "EXPERIMENTAL")


async def test_verified_commands_are_not_marked_experimental(authed: SomfyClient, log: list[LogEntry]) -> None:
    log.clear()
    await authed.move(Direction.UP, 100)
    assert not find_entries(log, "EXPERIMENTAL")


async def test_every_write_is_logged_as_tx(authed: SomfyClient, log: list[LogEntry]) -> None:
    log.clear()
    await authed.stop()
    assert any(e.level is LogLevel.TX for e in log)


# ─── Regressions found in review ─────────────────────────────────────────────


async def test_config_read_still_closes_when_open_fails(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """A failed OPEN must not abandon the sequence — the motor would keep the file open.

    The reference gets this for free: cmdQueueTick (lines 761-801) runs each queued
    command independently, so the trailing ``04 C4 00`` is sent regardless.
    """
    transport.fail_all_writes.add(CHAR_WRITEDATA)
    with pytest.raises(BleError):
        await authed.read_config_file("motor")
    # Every write was rejected, but CLOSE was still *attempted* rather than skipped.
    assert transport.close_attempts, "CLOSE was never attempted after OPEN failed"
    assert transport.close_attempts[0] == bytes((0x04, 0xC4, 0x00))


async def test_config_write_closes_when_the_data_write_fails(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """The reference routes a failed WRITE to CFG_CLOSE (lines 698-700). So must we."""
    payload = encode_field_write("Application", "Venetian")

    original_write = transport.write
    seen: list[bytes] = []

    async def failing_write(uuid: str, data: bytes, response: bool) -> None:
        if uuid == CHAR_WRITEDATA and data[:1] == b"\x02":
            raise BleError("write rejected")
        seen.append(bytes(data))
        await original_write(uuid, data, response)

    transport.write = failing_write  # type: ignore[method-assign]
    with pytest.raises(BleError):
        await authed.write_config_field("motor", "Application", payload)
    assert b"\x04" in seen, "CLOSE was not sent after the data write failed"


async def test_every_writedata_step_including_open_falls_back_without_response(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """The fallback applies to OPEN too.

    An earlier revision refused it on OPEN, fearing a doubled OPEN would wedge the motor.
    That is inverted: a rejected write-with-response means the OPEN did not take effect, so
    there is nothing to double — and the reference warns that this exact characteristic may
    *require* write-without-response ("the BLE response read eats the queued config data",
    lines 255-257). Refusing the fallback there would make config reads impossible.
    """
    import cbor2

    transport.fail_writes_with_response.add(CHAR_WRITEDATA)
    transport.queue_read(CHAR_WRITEDATA, cbor2.dumps({"A": [1, {"w": True}]}))

    await authed.read_config_file("motor")

    unacked = [w for w in transport.writes if w.uuid == CHAR_WRITEDATA and not w.response]
    assert [w for w in unacked if w.data[:1] == b"\x00"], "OPEN never retried without response"
    assert [w for w in unacked if w.data[:1] == b"\x03"], "READ never retried without response"


async def test_config_write_still_polls_status_when_close_fails(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """A CLOSE failure must not abort before the status poll.

    By that point the WRITE may well have landed, and whether it did is the single thing
    the user needs to know. The reference discards its close result (line 711) and polls
    regardless.
    """
    original_write = transport.write

    async def fail_close(uuid: str, data: bytes, response: bool) -> None:
        if uuid == CHAR_WRITEDATA and data[:1] == b"\x04":
            raise BleError("close rejected")
        await original_write(uuid, data, response)

    transport.write = fail_close  # type: ignore[method-assign]
    transport.queue_read(CHAR_FILE_STATUS, b"\x05\x00")

    confirmed = await authed.write_config_field("motor", "Application", encode_field_write("Application", "Roller"))
    assert confirmed, "status was never polled after the CLOSE failed"


async def test_config_write_closes_when_cancelled_mid_sequence(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    """CancelledError derives from BaseException, so `except BleError` does not catch it.

    Shutdown cancels in-flight tasks; without a `finally` that would abandon the write with
    the motor still holding the file open.
    """
    import asyncio

    original_write = transport.write

    async def cancel_on_data(uuid: str, data: bytes, response: bool) -> None:
        await original_write(uuid, data, response)
        if uuid == CHAR_WRITEDATA and data[:1] == b"\x02":
            raise asyncio.CancelledError

    transport.write = cancel_on_data  # type: ignore[method-assign]
    transport.close_attempts.clear()

    with pytest.raises(asyncio.CancelledError):
        await authed.write_config_field("motor", "Application", encode_field_write("Application", "Roller"))
    assert transport.close_attempts, "CLOSE was not sent when the write was cancelled"


async def test_config_read_closes_when_cancelled_mid_sequence(
    authed: SomfyClient, transport: FakeTransport, no_delay: None
) -> None:
    import asyncio

    original_write = transport.write

    async def cancel_on_read_op(uuid: str, data: bytes, response: bool) -> None:
        await original_write(uuid, data, response)
        if uuid == CHAR_WRITEDATA and data[:1] == b"\x03":
            raise asyncio.CancelledError

    transport.write = cancel_on_read_op  # type: ignore[method-assign]
    transport.close_attempts.clear()

    with pytest.raises(asyncio.CancelledError):
        await authed.read_config_file("motor")
    assert transport.close_attempts, "CLOSE was not sent when the read was cancelled"


async def test_an_unacknowledged_command_is_not_reported_as_confirmed(
    authed: SomfyClient, transport: FakeTransport, log: list[LogEntry]
) -> None:
    """Write-without-response is fire-and-forget on CoreBluetooth — it cannot be an OK."""
    transport.fail_writes_with_response.add(CHAR_MOVE_UP)
    log.clear()
    await authed.move(Direction.UP, 100)
    assert find_entries(log, "sent unacknowledged")
    assert not [e for e in log if e.level is LogLevel.OK]


async def test_a_write_with_no_connection_is_not_retried(
    connected: SomfyClient, transport: FakeTransport, log: list[LogEntry]
) -> None:
    """NotConnectedError subclasses BleError; retrying it without response is pointless."""
    await connected.authenticate("123456")
    transport.connected = False
    log.clear()
    with pytest.raises(NotConnectedError):
        await connected.send(cmd_module.stop(), require_auth=False)
    assert not find_entries(log, "retrying without response")


async def test_the_pin_never_reaches_the_log(connected: SomfyClient, log: list[LogEntry]) -> None:
    """People paste this log into bug reports, and the auth payload is the PIN."""
    await connected.authenticate("123456")
    await connected.raw_write("0000000b", bytes.fromhex("40E201"))
    text = " ".join(f"{entry.message} {entry.detail}" for entry in log)
    assert "40 E2 01" not in text
    assert "123456" not in text
    assert "(PIN hidden)" in text


async def test_an_unanswered_write_times_out_and_is_not_sent_twice(monkeypatch: pytest.MonkeyPatch) -> None:
    from somfy_calib.ble import transport as module

    class SilentMotor:
        is_connected = True
        writes = 0

        async def write_gatt_char(self, *_args: object, **_kwargs: object) -> None:
            self.writes += 1
            await asyncio.Event().wait()

        async def read_gatt_char(self, _uuid: str) -> bytes:
            await asyncio.Event().wait()
            return b""

    monkeypatch.setattr(module, "GATT_TIMEOUT_SECONDS", 0.01)
    motor = SilentMotor()
    bleak = module.BleakTransport()
    bleak._client = motor
    client = SomfyClient(bleak)
    with pytest.raises(NotConnectedError, match="no answer"):
        await client.stop()
    assert motor.writes == 1
    with pytest.raises(BleError, match="no answer"):
        await client.read("00002a19-0000-1000-8000-00805f9b34fb")


@pytest.mark.parametrize(("platform", "reuses_scan"), [("darwin", True), ("linux", False)])
async def test_linux_looks_the_motor_up_again_instead_of_reusing_the_scan(
    monkeypatch: pytest.MonkeyPatch, platform: str, reuses_scan: bool
) -> None:
    """BlueZ forgets a scanned device after 30 seconds, so a remembered one cannot be connected to."""
    import bleak
    from bleak.backends.device import BLEDevice

    from somfy_calib.ble import transport as module

    targets: list[object] = []

    class FakeClient:
        mtu_size = 247

        def __init__(self, target: object, **_kwargs: object) -> None:
            targets.append(target)

        async def connect(self) -> None: ...

    monkeypatch.setattr(bleak, "BleakClient", FakeClient)
    monkeypatch.setattr("sys.platform", platform)
    address = "4C:C2:06:AA:BB:CC"
    device = BLEDevice(address, "Sonesse2", None)
    motor = module.BleakTransport()
    motor._known_devices = {address: device}
    await motor.connect(address)
    assert targets == [device if reuses_scan else address]
    assert motor.mtu == (247 if reuses_scan else None)
