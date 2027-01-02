"""Coordinator wiring: cloud-session identity (#15), reachability, monitor (#14).

The pure helpers are covered in ``test_eletta_session`` and ``test_monitor``;
what matters here is that the coordinator actually *uses* them - the original
bug was precisely a correct-looking session that carried the wrong identity.
Home Assistant is not installed in this suite, so the handful of symbols the
coordinator imports from it are stubbed with the minimum surface these tests
exercise. This is the only module that loads ``coordinator.py``, which is why
new coordinator cases belong here: a second module installing its own stubs
would race this one for the cached ``sys.modules`` entries.
"""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import importlib.util
import json as jsonlib
import logging
import sys
import time
import types
from pathlib import Path

import pytest

if importlib.util.find_spec("homeassistant") is not None:  # pragma: no cover
    # A real Home Assistant is installed (CI with pytest-homeassistant-custom-
    # component): the stubs below would shadow it for every later import, so this
    # module steps aside - port these cases to the HA fixtures instead.
    pytest.skip(
        "real Home Assistant present; stub-based coordinator tests skipped",
        allow_module_level=True,
    )

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "delonghi_coffeelink"


# --- minimal Home Assistant stubs ------------------------------------------

class _StubStore:
    """helpers.storage.Store: in-memory, records delayed saves."""

    def __init__(self, hass=None, version=None, key=None) -> None:
        self.data: dict | None = None
        self.saves = 0

    async def async_load(self) -> dict | None:
        return self.data

    def async_delay_save(self, data_func, delay: float = 0) -> None:
        self.saves += 1
        self.data = data_func()


class _StubCoordinator:
    """helpers.update_coordinator.DataUpdateCoordinator."""

    def __init__(self, hass, logger, name=None, update_interval=None) -> None:
        self.hass = hass
        self.logger = logger
        self.name = name
        self.update_interval = update_interval
        self.data: dict | None = None
        # What CoordinatorEntity.available reads; a failed poll clears it.
        self.last_update_success = True

    def __class_getitem__(cls, item):  # DataUpdateCoordinator[dict[str, Any]]
        return cls

    async def async_shutdown(self) -> None:
        return None

    async def async_request_refresh(self) -> None:
        return None


class _StubHomeAssistantError(Exception):
    """exceptions.HomeAssistantError, with the translation kwargs HA accepts."""

    def __init__(self, *args, translation_domain=None, translation_key=None,
                 translation_placeholders=None) -> None:
        super().__init__(*args)
        self.translation_domain = translation_domain
        self.translation_key = translation_key
        self.translation_placeholders = translation_placeholders


class _StubCoordinatorEntity:
    """helpers.update_coordinator.CoordinatorEntity.

    Only the part under test is reproduced: HA's own class ties `available` to
    the coordinator's last poll, which is exactly what button.py overrides.
    """

    def __init__(self, coordinator, context=None) -> None:
        self.coordinator = coordinator

    def __class_getitem__(cls, item):  # CoordinatorEntity[DelonghiCoordinator]
        return cls

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success


class _StubButtonEntity:
    """components.button.ButtonEntity - a bare base; the _attr_* are plain."""

    _attr_has_entity_name = False
    name = None  # Entity.name, read by the press-time log line


def _install_stubs() -> None:
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = object
    exceptions = types.ModuleType("homeassistant.exceptions")
    exceptions.HomeAssistantError = _StubHomeAssistantError
    exceptions.ConfigEntryAuthFailed = type("ConfigEntryAuthFailed", (Exception,), {})
    storage = types.ModuleType("homeassistant.helpers.storage")
    storage.Store = _StubStore
    upd = types.ModuleType("homeassistant.helpers.update_coordinator")
    upd.DataUpdateCoordinator = _StubCoordinator
    upd.CoordinatorEntity = _StubCoordinatorEntity
    upd.UpdateFailed = type("UpdateFailed", (Exception,), {})
    # The entity platforms: button.py is loaded here too, so its imports resolve.
    button_mod = types.ModuleType("homeassistant.components.button")
    button_mod.ButtonEntity = _StubButtonEntity
    config_entries = types.ModuleType("homeassistant.config_entries")
    config_entries.ConfigEntry = object
    ha_const = types.ModuleType("homeassistant.const")
    ha_const.EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic", CONFIG="config")
    device_registry = types.ModuleType("homeassistant.helpers.device_registry")
    device_registry.DeviceInfo = dict
    entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
    entity_platform.AddEntitiesCallback = object
    for name, mod in (
        ("homeassistant", types.ModuleType("homeassistant")),
        ("homeassistant.components", types.ModuleType("homeassistant.components")),
        ("homeassistant.components.button", button_mod),
        ("homeassistant.config_entries", config_entries),
        ("homeassistant.const", ha_const),
        ("homeassistant.core", core),
        ("homeassistant.exceptions", exceptions),
        ("homeassistant.helpers", types.ModuleType("homeassistant.helpers")),
        ("homeassistant.helpers.device_registry", device_registry),
        ("homeassistant.helpers.entity_platform", entity_platform),
        ("homeassistant.helpers.storage", storage),
        ("homeassistant.helpers.update_coordinator", upd),
    ):
        sys.modules[name] = mod


def _load(modname: str, filename: str):
    full = f"delonghi_coffeelink.{modname}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, PKG_DIR / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


if "delonghi_coffeelink" not in sys.modules:
    _pkg = types.ModuleType("delonghi_coffeelink")
    _pkg.__path__ = [str(PKG_DIR)]
    sys.modules["delonghi_coffeelink"] = _pkg

_install_stubs()
const = _load("const", "const.py")
cb = _load("command_builder", "command_builder.py")
ac = _load("ayla_client", "ayla_client.py")
coordinator = _load("coordinator", "coordinator.py")
button = _load("button", "button.py")

COFFEE_FRAME = "DQ+D8AIDAQBuAgMnAQa/qWp4qtoAxYYh"
COFFEE_SIGNATURE = bytes.fromhex("00c58621")
COFFEE_APP_ID = 12944929
DEFAULT_APP_ID = ac.normalize_signed_app_id(const.INTEGRATION_CLOUD_APP_ID)
SOUL_HOT_WATER = "DQ2D8BABDwD6GwEGgSRqILPb"


class _RecordingClient:
    """The slice of DelonghiAylaClient the send paths touch."""

    def __init__(self) -> None:
        self.writes: list[tuple[str, str, str]] = []

    async def async_set_property_value(self, dsn: str, prop: str, value: str) -> dict:
        self.writes.append((dsn, prop, value))
        return {}


class _PollingClient(_RecordingClient):
    """Also answers a full poll, so _async_update_data can really run."""

    def __init__(self, connection_status: str = "Online", props: dict | None = None) -> None:
        super().__init__()
        self.connection_status = connection_status
        self.connected_at = "2026-08-12T04:01:46Z"
        self.props = props if props is not None else {}

    async def async_get_properties(self, dsn: str) -> dict:
        return self.props

    async def async_get_devices(self) -> list:
        return [
            ac.AylaDevice(
                dsn="AC000W046513715",
                name="Coffee Maker",
                oem_model="DL-millcore",
                model="ECAM450.65.S",
                sw_version="1.0",
                lan_ip="192.168.1.10",
                connection_status=self.connection_status,
                connected_at=self.connected_at,
            )
        ]


def _coord(oem_model: str, connection_status: str = "Online", client=None):
    device = ac.AylaDevice(
        dsn="AC000W046513715",
        name="Coffee Maker",
        oem_model=oem_model,
        model="ECAM450.65.S",
        sw_version="1.0",
        lan_ip="192.168.1.10",
        connection_status=connection_status,
        connected_at="2026-08-12T04:01:46Z",
    )
    coord = coordinator.DelonghiCoordinator(object(), client, device)
    coord.command_property = "data_request"
    return coord


def _decoded(frame: str) -> dict:
    decoded = cb.decode_command(frame)
    decoded["origin"] = "app"
    return decoded


# --- Eletta -----------------------------------------------------------------

def test_eletta_starts_on_the_fallback_constant():
    coord = _coord("DL-striker-cb")
    assert coord.own_cloud_app_id == DEFAULT_APP_ID
    assert coord.uses_device_cloud_app_id is False


def test_learning_a_frame_switches_the_session_to_the_machine_id():
    coord = _coord("DL-striker-cb")
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    assert coord.learned_start_frames == {0x02: COFFEE_FRAME}
    assert coord.own_cloud_app_id == COFFEE_APP_ID
    assert coord.uses_device_cloud_app_id is True
    # the id actually used for the session POST follows
    assert coord._integration_app_id == COFFEE_APP_ID
    # and a session confirmed under the old id must be re-established
    assert coord._session_confirmed is False
    assert coord._last_connect_at == 0


def test_restart_restores_the_machine_id_before_any_new_capture():
    coord = _coord("DL-striker-cb")
    coord._store.data = cb.serialize_learned_frames({0x02: COFFEE_FRAME}, {}, None)
    asyncio.run(coord.async_load_learned())
    assert coord.learned_start_frames == {0x02: COFFEE_FRAME}
    assert coord.own_cloud_app_id == COFFEE_APP_ID
    assert coord._integration_app_id == COFFEE_APP_ID


def test_adopted_foreign_session_is_not_rebound_by_a_new_capture():
    """A foreign session must keep riding the app's id until it is released."""
    coord = _coord("DL-striker-cb")
    coord._integration_app_id = 777
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    assert coord.own_cloud_app_id == COFFEE_APP_ID
    assert coord._integration_app_id == 777
    # once the machine reports a free slot, we revert to the derived id
    coord._update_session_from_props({const.APP_ID_PROPERTY: {"value": 0}})
    assert coord._integration_app_id == COFFEE_APP_ID


def test_session_holder_is_ours_once_the_machine_id_is_known():
    coord = _coord("DL-striker-cb")
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    coord._update_session_from_props(
        {const.APP_ID_PROPERTY: {"value": str(COFFEE_APP_ID)}}
    )
    assert coord._session_confirmed is True


def test_wake_and_standby_carry_the_machine_signature():
    coord = _coord("DL-striker-cb")
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    for value in (coord._wake_command_value(), coord._standby_command_value()):
        assert base64.b64decode(value)[-4:] == COFFEE_SIGNATURE


def test_unlearnable_frame_leaves_the_session_id_alone():
    coord = _coord("DL-striker-cb")
    raw = bytearray(base64.b64decode(COFFEE_FRAME))
    raw[8] ^= 0xFF  # corrupt the bytes the CRC covers
    coord._maybe_learn_frame(_decoded(base64.b64encode(bytes(raw)).decode()))
    assert coord.learned_start_frames == {}
    assert coord.own_cloud_app_id == DEFAULT_APP_ID


def _capture(coord, frame: str, prop: str = "app_data_request") -> None:
    """Drive a frame through the sniffer the way a poll would."""
    coord.command_property = prop
    coord._capture_channel(
        {prop: {"value": "AA==", "data_updated_at": "t0"}}, prop, channel="command"
    )
    coord._capture_channel(
        {prop: {"value": frame, "data_updated_at": "t1"}}, prop, channel="command"
    )


def test_sniffer_learns_the_coffee_frame_end_to_end():
    """Issue #15 bug 2, through the real capture path: Coffee used to be dropped."""
    coord = _coord("DL-striker-cb")
    _capture(coord, COFFEE_FRAME)
    assert coord.learned_start_frames == {0x02: COFFEE_FRAME}
    assert coord.own_cloud_app_id == COFFEE_APP_ID


def test_replayed_learned_frame_keeps_crc_and_signature():
    coord = _coord("DL-striker-cb")
    _capture(coord, COFFEE_FRAME)
    replayed = coord.profile.beverage_value(
        0x02, const.ACTION_START, coord.learned_start_frames[0x02]
    )
    decoded = cb.decode_command(replayed)
    assert decoded["crc_valid"] is True
    assert decoded["recipe"] == "01 00 6e 02 03 27 01 06"
    assert base64.b64decode(replayed)[-4:] == COFFEE_SIGNATURE
    assert replayed != COFFEE_FRAME  # only the timestamp moved


def test_sniffer_ignores_our_own_echoed_command():
    coord = _coord("DL-striker-cb")
    coord._record_sent(COFFEE_FRAME)
    _capture(coord, COFFEE_FRAME)
    assert coord.learned_start_frames == {}


def test_sniffer_does_not_learn_our_own_fallback_frame():
    """A Soul-shaped fallback seen on the wire is ours, not something to learn."""
    coord = _coord("DL-striker-cb")
    _capture(coord, SOUL_HOT_WATER)
    assert coord.last_captured_command["matches_integration"] is True
    assert coord.learned_start_frames == {}
    assert coord.own_cloud_app_id == DEFAULT_APP_ID


# --- Soul (reference machine) ----------------------------------------------

def test_soul_never_learns_and_keeps_the_default_id():
    coord = _coord("DL-millcore")
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    coord._maybe_learn_frame(_decoded(SOUL_HOT_WATER))
    assert coord.learned_start_frames == {}
    assert coord.learned_stop_frames == {}
    assert coord.own_cloud_app_id == DEFAULT_APP_ID
    assert coord.uses_device_cloud_app_id is False


def test_soul_command_bytes_are_unchanged():
    """The Soul path synthesizes its frame and never touches the session id."""
    coord = _coord("DL-millcore")
    assert coord.profile.uses_cloud_session is False
    built = coord.profile.beverage_value(0x10, const.ACTION_START, None)
    assert base64.b64decode(built)[:12].hex(" ") == "0d 0d 83 f0 10 01 0f 00 fa 1b 01 06"


# --- reachability preflight -------------------------------------------------
#
# An offline machine still gets HTTP 200/201 from Ayla for every datapoint
# write, so nothing anywhere reports a failure: the reference Soul sat off the
# network for ten days while Home Assistant kept "sending" wakes. These cases
# pin the guard AND its narrowness - only an explicit Offline may block.

SEND_CALLS = (
    ("wake", lambda coord: coord.async_send_wake()),
    ("standby", lambda coord: coord.async_send_standby()),
    ("beverage start", lambda coord: coord.async_send_beverage(0x01, const.ACTION_START)),
    ("beverage stop", lambda coord: coord.async_send_beverage(0x10, const.ACTION_STOP)),
    ("profile", lambda coord: coord.async_send_profile(1)),
)
# Both families: the Soul synthesizes its frames, the Eletta replays learned ones
# behind a cloud session. Neither may reach the cloud while the machine is gone.
GUARDED_MODELS = ("DL-millcore", "DL-striker-cb")


@pytest.mark.parametrize("model", GUARDED_MODELS)
@pytest.mark.parametrize("label,call", SEND_CALLS, ids=[case[0] for case in SEND_CALLS])
def test_offline_machine_refuses_to_send(label, call, model):
    client = _RecordingClient()
    coord = _coord(model, connection_status="Offline", client=client)

    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(call(coord))

    assert err.value.translation_key == "machine_offline"
    assert err.value.translation_domain == const.DOMAIN
    assert err.value.translation_placeholders == {"name": "Coffee Maker"}
    assert client.writes == [], f"{label} on {model} reached the cloud despite Offline"


def test_the_raw_channel_is_never_refused():
    """`send_raw_command` is the field-instrumentation escape hatch.

    Refusing it would remove the only way to poke a machine when what is wrong
    is the integration's own idea of its state - the instrumentation this repo
    diagnoses with must survive its own guards.
    """
    client = _RecordingClient()
    coord = _coord("DL-millcore", connection_status="Offline", client=client)

    asyncio.run(coord.async_send_raw("DQeEDwIBVRJqiYFO"))

    assert [value for _dsn, _prop, value in client.writes] == ["DQeEDwIBVRJqiYFO"]


def test_online_machine_still_sends():
    client = _RecordingClient()
    coord = _coord("DL-millcore", connection_status="Online", client=client)

    asyncio.run(coord.async_send_wake())

    assert len(client.writes) == 1
    dsn, prop, value = client.writes[0]
    assert (dsn, prop) == (coord.device.dsn, "data_request")
    assert base64.b64decode(value)[:6].hex(" ") == "0d 07 84 0f 02 01"


def test_deep_standby_machine_is_never_blocked():
    """A machine in standby is Online, and must stay wakeable (#1).

    Issue #1 is an Eletta (DL-striker-cb), the profile where standby actually
    changes the send sequence: the guard reads connection_status, never the
    monitor, so a standby machine is not blocked - it gets the deep-standby
    nudge and then the wake.
    """
    client = _RecordingClient()
    coord = _coord("DL-striker-cb", connection_status="Online", client=client)
    coord.monitor = {"status": 0, "status_name": "standby"}

    asyncio.run(coord.async_send_wake())

    assert coord.machine_is_offline is False
    families = [
        base64.b64decode(value)[2:4].hex(" ") for _dsn, _prop, value in client.writes
    ]
    assert families == ["84 0f", "84 0f"]  # session refresh, then wake
    params = [
        base64.b64decode(value)[4:6].hex(" ") for _dsn, _prop, value in client.writes
    ]
    assert params == ["03 02", "02 01"]


def test_an_awake_machine_gets_no_standby_nudge():
    """Pins the other side of the monitor gate: no nudge unless status is 0.

    Resolving the monitor datapoint (issue #14) revives this branch on machines
    where self.monitor used to stay empty forever, so both sides need a test.
    """
    client = _RecordingClient()
    coord = _coord("DL-striker-cb", connection_status="Online", client=client)
    coord.monitor = {"status": 7, "status_name": "ready"}

    asyncio.run(coord.async_send_wake())

    assert len(client.writes) == 1
    assert base64.b64decode(client.writes[0][2])[4:6].hex(" ") == "02 01"


def test_a_stale_offline_status_fails_open():
    """A frozen status must not keep blaming the machine.

    connection_status only moves on a successful poll. If the cloud (or the poll
    loop) breaks while it last said Offline, refusing forever would turn a cloud
    outage into a permanently dead integration - so past REACHABILITY_MAX_AGE
    the preflight steps aside.
    """
    client = _RecordingClient()
    coord = _coord("DL-millcore", connection_status="Offline", client=client)
    coord._device_seen_at = time.time() - const.REACHABILITY_MAX_AGE - 1

    assert coord.reachability_is_current is False
    asyncio.run(coord.async_send_wake())
    assert len(client.writes) == 1


def test_a_fresh_offline_status_still_blocks():
    coord = _coord("DL-millcore", connection_status="Offline", client=_RecordingClient())

    assert coord.reachability_is_current is True
    with pytest.raises(_StubHomeAssistantError):
        asyncio.run(coord.async_send_wake())


@pytest.mark.parametrize("status", ["Unknown", "", "Weird New Value", None])
def test_only_an_explicit_offline_blocks(status):
    client = _RecordingClient()
    coord = _coord("DL-millcore", connection_status=status, client=client)

    assert coord.machine_is_offline is False
    asyncio.run(coord.async_send_wake())
    assert len(client.writes) == 1


def test_offline_detection_is_case_insensitive():
    assert _coord("DL-millcore", connection_status="offline").machine_is_offline
    assert _coord("DL-millcore", connection_status="OFFLINE").machine_is_offline


def test_a_poll_refreshes_the_status_the_guard_reads():
    """End-to-end: the machine comes back and the next poll unblocks commands.

    The whole guard rests on _async_update_data re-listing the device, so that
    is what this drives - not a hand-assigned coord.device, which would pass
    even if the poll never refreshed anything.
    """
    client = _PollingClient(connection_status="Offline")
    coord = _coord("DL-millcore", connection_status="Offline", client=client)
    with pytest.raises(_StubHomeAssistantError):
        asyncio.run(coord.async_send_wake())

    client.connection_status = "Online"
    client.connected_at = "2026-08-22T09:15:00Z"
    asyncio.run(coord._async_update_data())

    assert coord.device.connection_status == "Online"
    assert coord.device.connected_at == "2026-08-22T09:15:00Z"
    asyncio.run(coord.async_send_wake())
    assert len(client.writes) == 1


def test_a_poll_that_never_succeeds_leaves_the_status_stale():
    """The mirror case: no refresh means the guard must eventually fail open."""
    coord = _coord("DL-millcore", connection_status="Offline", client=_RecordingClient())
    coord._device_seen_at = time.time() - const.REACHABILITY_MAX_AGE - 1

    assert coord.machine_is_offline is True
    assert coord.reachability_is_current is False


# --- monitor datapoint resolution (issue #14) -------------------------------
#
# SOUL_MONITOR_BLOB is a real d302_monitor value read from the reference
# PrimaDonna Soul (ECAM 612.55.SB, dsn AC000W019023280) on 2026-08-22: this
# machine publishes d302_monitor, while MONITOR_PROPERTY used to be hard-wired
# to d302_monitor_machine - which is why Machine Status stayed unknown forever
# on that family. The blob itself decodes fine with the existing parser.

SOUL_MONITOR_BLOB = "0BJ1DwRAAgUAAAJkAAAAAACSz2p8UbM="


def _monitor_props(**candidates):
    return {name: {"value": value} for name, value in candidates.items()}


def _build_monitor_blob(contents: bytes) -> str:
    """A valid MonitorV2 packet around a contents block (same envelope as the real ones).

    Mirrors the builder in test_monitor.py: <0x0d> <length> <data> <crc16> <ts>,
    data = [0x75, subid, *contents], CRC over raw[0:length-1].
    """
    data = bytes([0x75, 0x00]) + contents
    body = bytes([0x0D, len(data) + 3]) + data
    raw = body + cb.crc16_aug_ccitt(body).to_bytes(2, "big") + b"\x00\x00\x00\x00"
    return base64.b64encode(raw).decode()


# Synthetic, not a field capture: no real Eletta d302_monitor_machine value has
# been contributed. Built through the same envelope the machine uses so it
# exercises the real decode path - ready, 42% through, switches 0x0201.
ELETTA_MONITOR_BLOB = _build_monitor_blob(
    bytes([0x01, 0x01, 0x02, 0x00, 0x00, 0x07, 0x00, 42, 0x00, 0x00, 0x00, 0x00, 0x00])
)


def test_monitor_resolves_the_datapoint_this_model_publishes():
    coord = _coord("DL-millcore")

    coord._update_monitor(_monitor_props(d302_monitor=SOUL_MONITOR_BLOB))

    assert coord.monitor_property == "d302_monitor"
    assert coord.monitor["status_name"] == "standby"
    assert coord.monitor["progress"] == 100


def test_a_present_but_empty_candidate_does_not_win():
    """Exposing a datapoint proves nothing - the Soul carries an always-null one."""
    coord = _coord("DL-millcore")

    coord._update_monitor(
        {
            "d302_monitor_machine": {"value": None},
            "d302_monitor": {"value": SOUL_MONITOR_BLOB},
        }
    )

    assert coord.monitor_property == "d302_monitor"
    assert coord.monitor["status_name"] == "standby"


def test_candidate_priority_is_respected_when_both_carry_values():
    coord = _coord("DL-striker-cb")

    coord._update_monitor(
        _monitor_props(
            d302_monitor_machine=SOUL_MONITOR_BLOB, d302_monitor=SOUL_MONITOR_BLOB
        )
    )

    assert coord.monitor_property == "d302_monitor_machine"


def test_resolution_is_retried_until_a_value_shows_up():
    coord = _coord("DL-millcore")

    coord._update_monitor(_monitor_props(d302_monitor="   "))
    assert coord.monitor_property is None
    assert coord.monitor == {}

    coord._update_monitor(_monitor_props(d302_monitor=SOUL_MONITOR_BLOB))
    assert coord.monitor_property == "d302_monitor"


def test_the_resolved_name_is_remembered_when_a_poll_brings_nothing():
    coord = _coord("DL-millcore")
    coord._update_monitor(_monitor_props(d302_monitor=SOUL_MONITOR_BLOB))

    coord._update_monitor(_monitor_props(d302_monitor=""))

    assert coord.monitor_property == "d302_monitor"
    assert coord.monitor == {}


def test_a_candidate_that_carries_junk_never_wins_over_one_that_decodes():
    """Carrying bytes proves no more than being listed does.

    A stale or truncated blob on the priority candidate would otherwise lock the
    poll onto a datapoint that can never yield a status - Machine Status stuck
    on unknown, which is the very symptom of issue #14.
    """
    coord = _coord("DL-millcore")

    coord._update_monitor(
        _monitor_props(
            d302_monitor_machine="bm90IGEgbW9uaXRvciBibG9i",  # decodes, isn't MonitorV2
            d302_monitor=SOUL_MONITOR_BLOB,
        )
    )

    assert coord.monitor_property == "d302_monitor"
    assert coord.monitor["status_name"] == "standby"


def test_the_datapoint_moving_after_a_firmware_update_is_followed():
    coord = _coord("DL-striker-cb")
    coord._update_monitor(_monitor_props(d302_monitor_machine=ELETTA_MONITOR_BLOB))
    assert coord.monitor_property == "d302_monitor_machine"

    coord._update_monitor(
        _monitor_props(d302_monitor_machine=None, d302_monitor=SOUL_MONITOR_BLOB)
    )

    assert coord.monitor_property == "d302_monitor"
    assert coord.monitor["status_name"] == "standby"


def test_an_eletta_blob_on_its_own_datapoint_decodes_as_before():
    """Non-regression for the family that already had a working Machine Status."""
    coord = _coord("DL-striker-cb")

    coord._update_monitor(_monitor_props(d302_monitor_machine=ELETTA_MONITOR_BLOB))

    assert coord.monitor_property == "d302_monitor_machine"
    assert coord.monitor["status_name"] == "ready"
    assert coord.monitor["progress"] == 42
    assert coord.monitor["switches"] == 0x0201


def test_no_monitor_datapoint_at_all_is_harmless():
    coord = _coord("DL-millcore")

    coord._update_monitor({"software_version": {"value": "Millcore_demo 2.0.0"}})

    assert coord.monitor_property is None
    assert coord.monitor == {}


def test_a_corrupt_blob_never_breaks_the_poll():
    coord = _coord("DL-millcore")

    coord._update_monitor(_monitor_props(d302_monitor="not base64 at all !!"))

    assert "error" in coord.monitor


# --- the cloud's own view of the machine (Last Connected) -------------------


class _FakeResponse:
    def __init__(self, payload, status: int = 200, content_type: str = "application/json") -> None:
        self._payload = payload
        self.status = status
        self.content_type = content_type

    async def json(self):
        return self._payload

    async def text(self):
        if isinstance(self._payload, str):
            return self._payload
        return jsonlib.dumps(self._payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc) -> bool:
        return False


class _FakeSession:
    """aiohttp.ClientSession, enough for the client's read paths.

    ``timeout`` is accepted and recorded rather than ignored: every Ayla call is
    supposed to carry one, and a stub that silently swallowed the argument would
    let that guarantee rot.
    """

    def __init__(self, payload, responses: list | None = None) -> None:
        self._payload = payload
        self.timeouts: list = []
        self._responses = list(responses or [])
        self.calls: list[tuple[str, str]] = []

    def request(self, method, url, headers=None, json=None, data=None,
                timeout=None):
        """Every Ayla read goes through ``_request_json`` -> ``request()``.

        A canned list of responses lets a test replay a gateway error followed
        by a good answer; ``timeout`` is recorded here too, since this is now
        the call site that carries it for the polling paths.
        """
        self.timeouts.append(timeout)
        self.calls.append((method, url))
        if self._responses:
            return self._responses.pop(0)
        return _FakeResponse(self._payload)

    def get(self, url, headers=None, timeout=None):
        self.timeouts.append(timeout)
        return _FakeResponse(self._payload)

    def post(self, url, timeout=None, **kwargs):
        self.timeouts.append(timeout)
        return _FakeResponse(self._payload)


def _authenticated_client(payload):
    client = ac.DelonghiAylaClient(_FakeSession(payload), "user@example.com", "secret")
    client._access_token = "token"
    client._expires_at = time.time() + 3600
    return client


def test_device_carries_the_cloud_connected_at():
    """AylaDevice must transport connected_at: it is the only honest last-seen.

    The device_connected datapoint the sensor used to read was two months stale
    on the reference machine while the cloud knew the real answer.
    """
    client = _authenticated_client(
        [
            {
                "device": {
                    "dsn": "AC000W019023280",
                    "product_name": "AC000W019023280",
                    "oem_model": "DL-millcore",
                    "model": "AY008ESP1",
                    "sw_version": "ADA 1.5.3",
                    "lan_ip": "192.168.130.63",
                    "connection_status": "Offline",
                    "connected_at": "2026-08-12T04:01:46Z",
                }
            }
        ]
    )

    devices = asyncio.run(client.async_get_devices())

    assert devices[0].connected_at == "2026-08-12T04:01:46Z"
    assert devices[0].connection_status == "Offline"


def test_a_device_record_without_connected_at_yields_empty_not_junk():
    client = _authenticated_client(
        [{"device": {"dsn": "X", "connection_status": "Online"}}]
    )

    assert asyncio.run(client.async_get_devices())[0].connected_at == ""


def test_last_connected_is_no_longer_wired_to_a_datapoint():
    """Guard against the row coming back: it is what made the sensor lie."""
    keys = {key for _candidates, key, _friendly, _icon in const.INFO_SENSORS}
    assert "last_connected" not in keys
    named = [name for candidates, *_rest in const.INFO_SENSORS for name in candidates]
    assert "device_connected" not in named
    assert "app_device_connected" not in named


# --- fan-out across the machines of one config entry ------------------------
#
# A service call reaches every machine of the entry. The failure that started
# this story was silent, but the ones that come back from Ayla are not: a 5xx or
# an expired token raises CloudError/AuthError, plain Exception subclasses. One
# machine failing - for any reason - must not cost the others their command.


def _failing_coord(exc: Exception):
    coord = _coord("DL-millcore")

    async def _boom(_self=None) -> None:
        raise exc

    coord.async_send_wake = _boom  # type: ignore[method-assign]
    return coord


def test_every_machine_is_attempted_before_the_error_surfaces():
    ok_a, ok_b = _coord("DL-millcore", client=_RecordingClient()), _coord(
        "DL-millcore", client=_RecordingClient()
    )
    boom = _failing_coord(ac.CloudError("Ayla 502"))

    with pytest.raises(ac.CloudError):
        asyncio.run(
            coordinator.async_send_to_each(
                [boom, ok_a, ok_b], lambda coord: coord.async_send_wake()
            )
        )

    assert len(ok_a.client.writes) == 1
    assert len(ok_b.client.writes) == 1


def test_a_cloud_error_is_not_swallowed():
    """The first error must reach the caller, whatever its class."""
    boom = _failing_coord(ac.AuthError("token expired"))

    with pytest.raises(ac.AuthError):
        asyncio.run(
            coordinator.async_send_to_each([boom], lambda coord: coord.async_send_wake())
        )


def test_the_offline_refusal_still_surfaces_through_the_fan_out():
    offline = _coord("DL-millcore", connection_status="Offline", client=_RecordingClient())
    online = _coord("DL-millcore", client=_RecordingClient())

    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(
            coordinator.async_send_to_each(
                [offline, online], lambda coord: coord.async_send_wake()
            )
        )

    assert err.value.translation_key == "machine_offline"
    assert len(online.client.writes) == 1
    assert offline.client.writes == []


def test_nothing_is_raised_when_every_machine_takes_it():
    coords = [_coord("DL-millcore", client=_RecordingClient()) for _ in range(3)]

    asyncio.run(
        coordinator.async_send_to_each(coords, lambda coord: coord.async_send_wake())
    )

    assert [len(coord.client.writes) for coord in coords] == [1, 1, 1]


def test_the_last_connected_sensor_is_registered_on_every_machine():
    """The const guard above only proves the datapoint row is gone.

    This pins the other half - that a sensor reading the cloud record replaced
    it - without needing a Home Assistant install to build the entity.
    """
    source = (PKG_DIR / "sensor.py").read_text(encoding="utf-8")

    assert "entities.append(DelonghiLastConnectedSensor(coord))" in source
    assert 'super().__init__(coord, "last_connected", "mdi:clock-outline")' in source
    assert "self.coordinator.device.connected_at" in source


# --- machine beverage catalogue (catalog.py, wired into the poll) ------------

catalog = _load("catalog", "catalog.py")


def _blob(family: bytes, payload: bytes) -> str:
    """A well-formed machine blob: d0 <len> <family> <payload> <crc16>."""
    body = family + payload
    frame = bytes([const.CMD_RESPONSE_PREFIX, len(body) + 3]) + body
    frame += cb.crc16_aug_ccitt(frame).to_bytes(2, "big")
    return base64.b64encode(frame).decode("ascii")


#: A machine declaring one custom slot (0xe6) with a per-profile recipe for it.
SLOT_PROPS = {
    "d028_rec_custom_1": {
        "value": _blob(
            catalog.FAMILY_DESCRIPTOR,
            bytes([0xE6, catalog.TAG_COFFEE_ML, 0, 20, 0, 80, 0, 120]),
        )
    },
    "d200_1_cstm_recipe_01": {
        "value": _blob(
            catalog.FAMILY_PROFILE_RECIPE,
            bytes([1, 0xE6, catalog.TAG_COFFEE_ML, 0x00, 0x50, catalog.TAG_INTENSITY, 3]),
        )
    },
}


def _slot_frame(bev_id: int = 0xE6) -> str:
    """A frame the *app* would send for a saved recipe: its own recipe bytes.

    Not ``build_beverage_command`` defaults - those are bytes this integration
    could have produced itself, which the sniffer refuses to learn on purpose
    (it would replace the "teach me from the app" prompt with a frame the
    machine ignores).
    """
    return cb.encode_command(
        cb.build_eletta_beverage_command(bev_id, 0x03, bytes.fromhex("01 00 50 02 03"))
    )


def test_a_poll_builds_the_catalogue_from_the_properties_it_already_has():
    """No extra request: discovery is a pure function of the poll's own result."""
    client = _PollingClient(props=dict(SLOT_PROPS))
    coord = _coord("DL-millcore", client=client)
    assert coord.catalog is None

    asyncio.run(coord._async_update_data())

    assert coord.catalog is not None
    assert 0xE6 in coord.catalog["beverages"]
    assert coord.catalog["beverages"][0xE6]["defined"] is True
    assert client.writes == [], "reading the catalogue must never write to the machine"


def test_an_unchanged_poll_does_not_rebuild_the_catalogue():
    """The fingerprint is what keeps the parse off the polls where nothing moved."""
    client = _PollingClient(props=dict(SLOT_PROPS))
    coord = _coord("DL-millcore", client=client)
    asyncio.run(coord._async_update_data())
    first = coord.catalog

    asyncio.run(coord._async_update_data())
    assert coord.catalog is first, "same bytes must not re-parse"

    # A recipe edited on the machine must be picked up, though - a cache that
    # cannot see a change is the failure mode this project keeps being bitten by.
    client.props = dict(SLOT_PROPS)
    client.props["d200_1_cstm_recipe_01"] = {
        "value": _blob(
            catalog.FAMILY_PROFILE_RECIPE,
            bytes([1, 0xE6, catalog.TAG_COFFEE_ML, 0x00, 0x64, catalog.TAG_INTENSITY, 3]),
        )
    }
    asyncio.run(coord._async_update_data())
    assert coord.catalog is not first
    assert coord.catalog["beverages"][0xE6]["profiles"][1][catalog.TAG_COFFEE_ML] == 0x64


def test_a_poll_with_no_readable_blobs_keeps_the_catalogue_it_had():
    """A blank poll must never look like a machine that lost its recipes."""
    client = _PollingClient(props=dict(SLOT_PROPS))
    coord = _coord("DL-millcore", client=client)
    asyncio.run(coord._async_update_data())
    known = coord.catalog

    client.props = {"software_version": {"value": "Millcore_demo 2.0.0"}}
    asyncio.run(coord._async_update_data())
    assert coord.catalog is known


def test_a_broken_catalogue_never_breaks_the_poll(monkeypatch):
    """Diagnostic-grade, like the monitor decode: the poll must still return."""
    client = _PollingClient(props=dict(SLOT_PROPS))
    coord = _coord("DL-millcore", client=client)
    monkeypatch.setattr(
        coordinator, "build_catalog", lambda props: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    props = asyncio.run(coord._async_update_data())
    assert props == SLOT_PROPS
    assert coord.catalog is None


def test_a_saved_recipe_frame_is_learned_because_the_machine_declares_it():
    """The bug: pressing "Perso 1" in the official app had its frame discarded.

    0xe6 is not in the hardcoded beverage list, so the only bytes that could
    ever reproduce that drink were dropped in silence. The catalogue built from
    the same poll is what makes the frame learnable.
    """
    frame = _slot_frame()
    coord = _coord("DL-striker-cb")
    _capture(coord, frame)
    assert coord.learned_start_frames == {}, "without a catalogue, still dropped"

    coord = _coord("DL-striker-cb")
    coord.catalog = catalog.build_catalog(SLOT_PROPS)
    _capture(coord, frame)
    assert coord.learned_start_frames == {0xE6: frame}
    assert coord._store.saves == 1, "and it is persisted, so it survives a restart"


def test_the_catalogue_is_built_before_the_frame_is_sniffed():
    """Ordering matters: a slot brewed on this very poll must be learnable now.

    If _update_catalog ran after _sniff_app_traffic, the first press of a saved
    recipe would always be lost and only the second would stick.
    """
    frame = _slot_frame()
    # Poll 1: the channel is seen for the first time (never a capture, by
    # design) and the machine has not published the slot yet.
    client = _PollingClient(
        props={"app_data_request": {"value": "AA==", "data_updated_at": "t0"}}
    )
    coord = _coord("DL-striker-cb", client=client)
    coord.command_property = "app_data_request"
    asyncio.run(coord._async_update_data())
    assert coord.catalog is None

    # Poll 2 brings the slot declaration and the frame together. Build the
    # catalogue after sniffing and this first press is lost.
    client.props = dict(SLOT_PROPS)
    client.props["app_data_request"] = {"value": frame, "data_updated_at": "t1"}
    asyncio.run(coord._async_update_data())
    assert coord.learned_start_frames == {0xE6: frame}


def test_an_id_no_one_declares_is_still_refused():
    """Widening the gate must not turn it into no gate at all."""
    frame = _slot_frame(bev_id=0x7F)
    coord = _coord("DL-striker-cb")
    coord.catalog = catalog.build_catalog(SLOT_PROPS)
    _capture(coord, frame)
    assert coord.learned_start_frames == {}

# --- Soul monitor-session keepalive (#14) -----------------------------------
#
# The field failure these pin down: on a PrimaDonna Soul (ECAM610.55,
# DL-millcore, ADA 1.5.3) `d302_monitor` had not moved in five days while the
# machine was in daily use, so Machine Status read `standby` throughout. Every
# poll succeeded and `connection_status` stayed `Online` - the stale value was in
# the cloud. The Soul publishes its monitor blob only when an app session is
# written to `device_connected`, and that happened once, at setup. Counters kept
# flowing the whole time, which is exactly what made it invisible.

def _soul_poll_props():
    props = _monitor_props(d302_monitor=SOUL_MONITOR_BLOB)
    props["device_connected"] = {"value": "1788209091"}
    return props


def _keepalives(client):
    return [w for w in client.writes if w[1] == "device_connected"]


def test_a_soul_poll_refreshes_the_monitor_session():
    """Without this write the machine simply stops publishing its status."""
    client = _PollingClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    asyncio.run(coord._async_update_data())

    assert coord.connected_property == "device_connected"
    assert len(_keepalives(client)) == 1
    # A plain unix timestamp - NOT the base64(ts + app_id) blob that ECAM's
    # app_device_connected takes (ayla_client.async_post_cloud_session). The two
    # payloads are not interchangeable.
    value = _keepalives(client)[0][2]
    assert isinstance(value, int)
    assert abs(value - int(time.time())) < 5


def test_the_keepalive_is_rate_limited():
    """Two polls inside one interval must still cost exactly one write."""
    client = _PollingClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    asyncio.run(coord._async_update_data())
    asyncio.run(coord._async_update_data())

    assert len(_keepalives(client)) == 1


def test_the_keepalive_comes_round_again_once_the_interval_lapses():
    client = _PollingClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)
    asyncio.run(coord._async_update_data())

    coord._last_monitor_session_at -= const.MONITOR_KEEPALIVE_INTERVAL + 1
    asyncio.run(coord._async_update_data())

    assert len(_keepalives(client)) == 2


def test_the_keepalive_interval_leaves_room_for_the_poll_that_carries_it():
    """The guard must not be able to reject the very poll it rides on.

    Equal to DEFAULT_SCAN_INTERVAL, `now - last < INTERVAL` is a coin flip: the
    keepalive is stamped a few hundred ms into a poll, so the *next* scheduled
    poll lands a hair under one interval later and is skipped.
    """
    assert const.MONITOR_KEEPALIVE_INTERVAL < const.DEFAULT_SCAN_INTERVAL


def test_a_poll_one_scan_interval_later_still_writes_the_keepalive():
    """The regression itself: successive writes were +61/+30/+31/+60 s, not +30.

    The gap here is a hair UNDER one scan interval, which is what a real polling
    loop produces - and is exactly what the old `< DEFAULT_SCAN_INTERVAL` guard
    rejected, deferring the write a whole cycle and halving the status
    resolution.
    """
    client = _PollingClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)
    asyncio.run(coord._async_update_data())
    assert len(_keepalives(client)) == 1

    coord._last_monitor_session_at -= const.DEFAULT_SCAN_INTERVAL - 0.05
    asyncio.run(coord._async_update_data())

    assert len(_keepalives(client)) == 2, (
        "a poll one scan interval later must carry a keepalive; "
        "it was being skipped every other cycle"
    )


def test_eletta_polls_do_not_get_the_soul_keepalive():
    """Eletta takes its session per command through app_device_connected; a
    periodic timestamp write there would fight the official app for it."""
    props = _monitor_props(d302_monitor_machine=ELETTA_MONITOR_BLOB)
    props["device_connected"] = {"value": "1788209091"}
    client = _PollingClient(props=props)
    coord = _coord("DL-striker-cb", client=client)

    asyncio.run(coord._async_update_data())

    assert _keepalives(client) == []


def test_a_failed_keepalive_never_fails_the_poll():
    """A missed keepalive costs one stale poll. If it propagated, a single cloud
    hiccup would blank every entity instead."""

    class _RefusingClient(_PollingClient):
        async def async_set_property_value(self, dsn, prop, value):
            raise RuntimeError("cloud refused the datapoint write")

    coord = _coord("DL-millcore", client=_RefusingClient(props=_soul_poll_props()))

    props = asyncio.run(coord._async_update_data())

    assert props
    assert coord.monitor["status_name"] == "standby"


# --- keepalive health: the failure must not be quiet ------------------------
#
# A keepalive that fails every time rebuilds the exact blind spot it exists to
# close: polls green, machine Online, counters moving, Machine Status frozen.
# The write is a plain POST that never enters the transient-retry helper, so
# nothing else in the stack would report it either.


class _RefusingKeepaliveClient(_PollingClient):
    """Fails the connected-property write, answers every poll normally."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.refuse = True

    async def async_set_property_value(self, dsn, prop, value):
        if prop == "device_connected" and self.refuse:
            raise RuntimeError("cloud refused the datapoint write")
        return await super().async_set_property_value(dsn, prop, value)


def test_the_first_keepalive_failure_warns_and_the_repeats_do_not(caplog):
    """Loud once, then quiet: a warning per poll would be its own kind of noise."""
    client = _RefusingKeepaliveClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    with caplog.at_level(logging.WARNING, logger=coordinator.__name__):
        asyncio.run(coord._async_update_data())
        first = [r for r in caplog.records if "keepalive failed" in r.message]
        assert len(first) == 1, "the first failure must be visible"
        assert "Machine Status will freeze" in first[0].message

        caplog.clear()
        coord._last_monitor_session_at -= const.MONITOR_KEEPALIVE_INTERVAL + 1
        asyncio.run(coord._async_update_data())
        assert [r for r in caplog.records if "keepalive failed" in r.message] == []
    assert coord._keepalive_failures == 2


def test_a_failure_is_retried_on_the_next_poll_not_deferred(caplog):
    """The rate-limit stamp must only advance on a write that landed.

    Stamping it before the attempt would turn every failure into a full interval
    of guaranteed silence, which is the opposite of what a keepalive is for.
    """
    client = _RefusingKeepaliveClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    asyncio.run(coord._async_update_data())
    assert coord._last_monitor_session_at == 0, "a failed write leaves the clock alone"

    client.refuse = False
    asyncio.run(coord._async_update_data())
    assert len(_keepalives(client)) == 1, "the very next poll retries, no waiting"
    assert coord._last_monitor_session_at > 0


def test_recovery_is_announced(caplog):
    """Coming back matters as much as breaking: the log has to close the loop."""
    client = _RefusingKeepaliveClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    with caplog.at_level(logging.WARNING, logger=coordinator.__name__):
        asyncio.run(coord._async_update_data())
        client.refuse = False
        caplog.clear()
        asyncio.run(coord._async_update_data())

    recovered = [r for r in caplog.records if "recovered" in r.message]
    assert len(recovered) == 1
    assert coord._keepalive_failures == 0


def test_arming_the_keepalive_is_announced_once(caplog):
    """The integration starts writing to the machine every 15 s; say so.

    Once, at INFO, naming the property and the cadence - so a user reading their
    log can tell this traffic is ours and deliberate.
    """
    client = _PollingClient(props=_soul_poll_props())
    coord = _coord("DL-millcore", client=client)

    with caplog.at_level(logging.INFO, logger=coordinator.__name__):
        asyncio.run(coord._async_update_data())
        coord._last_monitor_session_at -= const.MONITOR_KEEPALIVE_INTERVAL + 1
        asyncio.run(coord._async_update_data())

    armed = [r for r in caplog.records if "Keeping the monitor session alive" in r.message]
    assert len(armed) == 1, "announced on arming, not on every write"
    assert "device_connected" in armed[0].message


def test_an_unknown_soul_like_machine_is_never_written_to(caplog):
    """The keepalive payload is confirmed on DL-millcore and nowhere else.

    An unrecognised machine on the data_request channel keeps the Soul command
    dialect, which does generalise, and loses only the periodic write - which
    would otherwise put a bare timestamp into the property the official app uses
    to register its own session, 2880 times a day, on hardware nobody has tested.
    """
    props = _soul_poll_props()
    props["data_request"] = {"value": "AA==", "data_updated_at": "t0"}
    client = _PollingClient(props=props)
    coord = _coord("DL-future-xyz", client=client)
    coord.command_property = None  # let the poll detect the channel, as it does live

    asyncio.run(coord._async_update_data())

    assert coord.profile.key == "soul-generic", "the channel says Soul-like"
    assert _keepalives(client) == []
    assert coord._keepalive_armed is False


class _StallingSession:
    """A session whose request never answers, the way a wedged gateway behaves."""

    def request(self, *args, **kwargs):
        raise TimeoutError("total timeout expired")


def test_a_timeout_surfaces_as_a_cloud_error_not_a_raw_timeout():
    """`TimeoutError` is not an `aiohttp.ClientError`, and every caller here
    was built to expect `CloudError`.

    `ServerTimeoutError` is a ClientError, which makes this easy to get wrong:
    it covers the connect phase only, so a *total* timeout on a socket that
    connected and then went quiet is a plain builtin. Catching only
    `aiohttp.ClientError` would let it past the retry loop and past
    `_fetch_app_id_live`, which degrades a CloudError cleanly and would simply
    propagate this one.
    """
    client = ac.DelonghiAylaClient(_StallingSession(), "user@example.com", "secret")
    client._access_token = "token"
    client._expires_at = time.time() + 3600

    with pytest.raises(ac.CloudError):
        asyncio.run(client.async_get_property_resilient("DSN", "app_id"))


def test_every_ayla_read_is_bounded_by_a_timeout():
    """The session comes from Home Assistant and carries no total timeout.

    Without an explicit one, a request the far end accepts and never answers
    hangs as long as it likes. That was survivable while writes only happened on
    a user action; the monitor keepalive now writes every 15 seconds.
    """
    session = _FakeSession([])
    client = ac.DelonghiAylaClient(session, "user@example.com", "secret")
    client._access_token = "token"
    client._expires_at = time.time() + 3600

    asyncio.run(client.async_get_devices())
    assert session.timeouts, "the call must pass a timeout"

    # The auth chain too, and it is the one that matters most: it runs before
    # every read and every write, so an unbounded login stalls all of them. It
    # was also the one call site the first pass at this missed.
    session.timeouts.clear()
    client._access_token = None
    session._payload = {"sessionInfo": {"cookieValue": "x"}, "id_token": "y", "access_token": "z"}
    try:
        asyncio.run(client.async_authenticate())
    except Exception:
        pass  # the stub cannot complete the chain; what matters is what it recorded
    assert session.timeouts, "the auth chain must pass a timeout too"

    assert all(t is not None and t.total == const.CLOUD_HTTP_TIMEOUT for t in session.timeouts)


def test_no_call_site_is_left_without_a_timeout():
    """Belt to the braces: a new call added without one fails here.

    The per-call kwarg is easy to forget - the first pass at this covered seven
    of eight sites - so the source is checked directly rather than relying on a
    test happening to exercise every path.

    Counted rather than pinned to a number: routing the polling reads through
    ``_request_json`` legitimately removed two direct call sites, and a test
    that fails when a call site is *deleted* only trains people to bump the
    constant. What must hold is that every site left carries the timeout.
    """
    import re

    source = (PKG_DIR / "ayla_client.py").read_text(encoding="utf-8")
    calls = re.findall(r"self\._session\.(?:get|post|request)\((.*?)\) as resp", source, re.S)
    assert calls, "the call-site regex matched nothing - it has drifted from the source"
    for args in calls:
        assert "timeout=_TIMEOUT" in args, f"unbounded Ayla call: {args[:80]}"


# --- Ayla region (issue #60) -------------------------------------------------


class _RecordingSession(_FakeSession):
    """Also records what the SSO sign-in posts, which _FakeSession drops."""

    def __init__(self, payload) -> None:
        super().__init__(payload)
        self.posts: list[tuple[str, dict]] = []

    def post(self, url, timeout=None, data=None, **kwargs):
        self.posts.append((url, data))
        return super().post(url, timeout=timeout, **kwargs)


@pytest.mark.parametrize("region", sorted(const.AYLA_REGIONS))
def test_every_ayla_call_goes_to_the_selected_region(region):
    """A North American account signs in on the EU cloud and lists no machine.

    That was issue #60: Gigya is global, so the login itself succeeds - the
    region has to reach BOTH the SSO credentials and every ADS read, or the
    account still lands on the wrong cloud half the time.
    """
    cfg = const.AYLA_REGIONS[region]
    session = _RecordingSession({"access_token": "z", "expires_in": 3600})
    client = ac.DelonghiAylaClient(session, "user@example.com", "secret", region)

    asyncio.run(client._ayla_sso_sign_in("jwt"))
    url, data = session.posts[0]
    assert url.startswith(cfg["user_url"] + "/")
    assert (data["app_id"], data["app_secret"]) == (cfg["app_id"], cfg["app_secret"])

    session._payload = []
    asyncio.run(client.async_get_devices())
    asyncio.run(client.async_get_properties("DSN"))
    assert session.calls
    for _, called in session.calls:
        assert called.startswith(cfg["ads_url"] + "/"), called
    assert client.ads_url == cfg["ads_url"]


def test_an_entry_without_a_region_stays_on_the_eu_cloud():
    """Entries created before the region field existed must not move."""
    client = ac.DelonghiAylaClient(_FakeSession([]), "user@example.com", "secret")
    assert client.ads_url == const.AYLA_REGIONS[const.REGION_EU]["ads_url"]
    assert const.DEFAULT_REGION == const.REGION_EU


def test_regions_are_distinct_clouds():
    """Copy-pasting one region's block into another would pass every other test."""
    eu, us = (const.AYLA_REGIONS[r] for r in (const.REGION_EU, const.REGION_US))
    for key in ("app_id", "app_secret", "user_url", "ads_url"):
        assert eu[key] != us[key], key


def test_an_unknown_region_is_refused():
    with pytest.raises(ValueError):
        ac.DelonghiAylaClient(_FakeSession([]), "user@example.com", "secret", "mars")


# --- buttons: availability (logbook "Pressed" storm) ------------------------

def _buttons(coord):
    """One instance of every button class the platform registers."""
    bev_id, key, friendly, icon = const.BEVERAGES[0]
    return [
        button.DelonghiStartBeverageButton(coord, bev_id, key, friendly, icon),
        button.DelonghiWakeButton(coord),
        button.DelonghiStandbyButton(coord),
        button.DelonghiStopButton(coord),
        button.DelonghiDumpRecipesButton(coord),
    ]


def test_the_stub_still_ties_availability_to_the_poll():
    """Control group: without the override, a failed poll takes an entity out.

    Everything below asserts that buttons do NOT follow the coordinator, which
    would pass just as well against a stub that never made anything unavailable.
    """

    class _Plain(_StubCoordinatorEntity):
        pass

    coord = _coord("DL-millcore")
    entity = _Plain(coord)
    assert entity.available is True
    coord.last_update_success = False
    assert entity.available is False


def test_buttons_stay_available_across_a_failed_poll():
    """The logbook renders every button state change as "Pressed".

    A single Ayla 504 took the whole platform unavailable, and the return trip
    to `unknown` 30 s later was drawn as every button being pressed in the same
    second - and fires any `state` trigger watching them. Nothing was sent to
    the machine; the logbook simply has no other word for a button. Keeping the
    entities available removes the state change that is being mislabelled.
    """
    coord = _coord("DL-millcore")
    coord.last_update_success = False
    for entity in _buttons(coord):
        assert entity.available is True, f"{type(entity).__name__} went unavailable"


def test_an_available_button_still_refuses_an_offline_machine():
    """Availability is not the guard - the coordinator preflight is.

    This is what makes the constant `available` safe: pressability says nothing
    about whether the command will be sent, and an Offline machine still gets
    the refusal (with a user-visible error) rather than a write Ayla accepts and
    never delivers.
    """
    coord = _coord("DL-millcore", connection_status="Offline", client=_RecordingClient())
    coord.last_update_success = False
    entity = _buttons(coord)[0]
    assert entity.available is True
    with pytest.raises(_StubHomeAssistantError):
        asyncio.run(entity.async_press())
    assert coord.client.writes == []


# --- transient cloud failures must not flap every entity --------------------
#
# Ayla answers 504/503 with a text/plain body often enough to matter (ten blips
# in seven days on the reference machine, each exactly one poll long). The cost
# is out of all proportion to the fault: CoordinatorEntity.available is just
# coordinator.last_update_success, so one UpdateFailed takes every entity of the
# device unavailable and the next poll brings them all back - and the logbook
# renders both edges of a `button` as "Pressed", inventing a full sweep of
# beverage presses on a machine nobody touched.

class _FlakyClient(_PollingClient):
    """A polling client whose next N property reads blow up."""

    def __init__(self, failures: int = 0, **kw) -> None:
        super().__init__(**kw)
        self.failures = failures
        self.calls = 0

    async def async_get_properties(self, dsn: str) -> dict:
        self.calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("504, message='Attempt to decode JSON with "
                               "unexpected mimetype: text/plain'")
        return self.props


def _primed(client):
    """A coordinator that has already completed one successful poll."""
    coord = _coord("DL-millcore", client=client)
    coord.data = asyncio.run(coord._async_update_data())
    assert coord.data is not None
    return coord
def test_a_single_transient_failure_keeps_the_last_good_data():
    """The measured case: one 504, recovered on the next poll."""
    client = _FlakyClient(props={"d700_tot_bev_b": {"value": 4638}})
    coord = _primed(client)
    good = coord.data

    client.failures = 1
    assert asyncio.run(coord._async_update_data()) is good  # same object, not a refetch
    assert coord._consecutive_failures == 1

    coord.data = asyncio.run(coord._async_update_data())
    assert coord._consecutive_failures == 0


def test_a_sustained_outage_is_still_reported():
    """Tolerance must not become a mute button: the 4th failure gives up."""
    client = _FlakyClient(props={"d700_tot_bev_b": {"value": 4638}})
    coord = _primed(client)

    client.failures = 99
    for _ in range(const.TRANSIENT_FAILURE_TOLERANCE):
        asyncio.run(coord._async_update_data())
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())


def test_the_tolerance_budget_resets_after_a_success():
    """Two blips, a good poll, then three more must not trip the limit."""
    client = _FlakyClient(props={"d700_tot_bev_b": {"value": 4638}})
    coord = _primed(client)

    client.failures = 2
    asyncio.run(coord._async_update_data())
    asyncio.run(coord._async_update_data())
    coord.data = asyncio.run(coord._async_update_data())   # recovery
    assert coord._consecutive_failures == 0

    client.failures = const.TRANSIENT_FAILURE_TOLERANCE
    for _ in range(const.TRANSIENT_FAILURE_TOLERANCE):
        asyncio.run(coord._async_update_data())            # no raise


def test_the_very_first_poll_is_never_tolerated():
    """With no previous snapshot there is nothing to serve - setup must fail."""
    client = _FlakyClient(failures=1, props={})
    coord = _coord("DL-millcore", client=client)
    assert coord.data is None
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())


def test_a_gateway_error_with_a_text_body_is_retried_not_raised():
    """The exact shape that used to escape as an unretryable ContentTypeError.

    Ayla answers 504 with a ``text/plain`` body. The old async_get_devices /
    async_get_properties called ``resp.json()`` directly with no status check, so
    aiohttp raised ContentTypeError and the retry loop - which existed, and was
    correct - never saw it because those paths bypassed it entirely.
    """
    good = [{"device": {"dsn": "AC000W019023280", "product_name": "x",
                        "oem_model": "DL-millcore", "model": "AY008ESP1",
                        "sw_version": "ADA 1.5.3", "lan_ip": "10.0.0.1",
                        "connection_status": "Online",
                        "connected_at": "2026-08-12T04:01:46Z"}}]
    session = _FakeSession(good, responses=[
        _FakeResponse("504 Gateway Time-out", status=504, content_type="text/plain"),
        _FakeResponse(good),
    ])
    client = ac.DelonghiAylaClient(session, "user@example.com", "secret")
    client._access_token = "token"
    client._expires_at = time.time() + 3600

    devices = asyncio.run(client.async_get_devices())

    assert [d.dsn for d in devices] == ["AC000W019023280"]
    assert len(session.calls) == 2, "the 504 must have been retried, not surfaced"


# --- sign-in failures while polling ------------------------------------------
#
# Every sign-in is a full Gigya password login, and Gigya locks an account after
# repeated failures (403120). So a refused password must stop polling (HA starts
# the reauth flow on ConfigEntryAuthFailed), and a temporary failure must not be
# retried every 30 seconds. The tolerance above serves old data for a blip; it
# must not swallow the longer wait, so the wait is set on the poll interval.

class _SignInClient(_PollingClient):
    """A polling client whose sign-in (inside the property read) can fail."""

    def __init__(self, **kw) -> None:
        super().__init__(**kw)
        self.error: Exception | None = None

    async def async_get_properties(self, dsn: str) -> dict:
        if self.error is not None:
            raise self.error
        return self.props


def _signed_in():
    client = _SignInClient(props={"d700_tot_bev_b": {"value": 4638}})
    return client, _primed(client)


def _seconds(coord) -> float:
    return coord.update_interval.total_seconds()


def test_a_refused_password_stops_polling_and_asks_for_it():
    client, coord = _signed_in()
    client.error = ac.AuthError("Gigya login failed (code 403042)", code=403042)
    with pytest.raises(coordinator.ConfigEntryAuthFailed):
        asyncio.run(coord._async_update_data())


def test_temporary_sign_in_failures_back_off_and_reset_after_success():
    client, coord = _signed_in()
    good = coord.data
    client.error = ac.AuthError("Gigya 500001", transient=True)

    # One blip is ridden out on the last data, but the next try waits a minute.
    assert asyncio.run(coord._async_update_data()) is good
    assert _seconds(coord) == 60
    # Still failing: no longer hidden, and the wait doubles.
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())
    assert _seconds(coord) == 120
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())
    assert _seconds(coord) == 240

    client.error = None
    coord.data = asyncio.run(coord._async_update_data())
    assert _seconds(coord) == const.DEFAULT_SCAN_INTERVAL
    assert coord._auth_failures == 0


def test_an_internet_outage_during_a_sign_in_keeps_the_normal_poll():
    """Nobody judged the password, and the machine must be back with the internet."""
    client, coord = _signed_in()
    good = coord.data
    client.error = ac.AuthError(
        "no route to host", transient=True, kind=ac.SIGN_IN_UNREACHABLE
    )
    for _ in range(const.TRANSIENT_FAILURE_TOLERANCE):
        assert asyncio.run(coord._async_update_data()) is good
        assert _seconds(coord) == const.DEFAULT_SCAN_INTERVAL
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())
    assert _seconds(coord) == const.DEFAULT_SCAN_INTERVAL
    assert coord._auth_failures == 0


def test_the_back_off_stops_at_fifteen_minutes():
    client, coord = _signed_in()
    client.error = ac.AuthError("Gigya 500001", transient=True)
    for _ in range(10):
        try:
            asyncio.run(coord._async_update_data())
        except coordinator.UpdateFailed:
            pass
    assert _seconds(coord) == 900


def test_an_ayla_refusal_waits_half_an_hour_without_asking_for_the_password():
    """Gigya accepted the password; asking for it again cannot help."""
    client, coord = _signed_in()
    client.error = ac.AuthError(
        "Ayla SSO failed (HTTP 403)", kind=ac.AYLA_SSO_REFUSED
    )
    with pytest.raises(coordinator.UpdateFailed):
        asyncio.run(coord._async_update_data())  # not served from old data
    assert _seconds(coord) == 1800


def test_a_cloud_error_after_a_sign_in_failure_uses_the_normal_interval():
    """The wait belongs to the sign-in, not to whatever fails next."""
    client, coord = _signed_in()
    client.error = ac.AuthError("Gigya 500001", transient=True)
    asyncio.run(coord._async_update_data())
    assert _seconds(coord) == 60
    client.error = ac.CloudError("get_properties failed (HTTP 504)")
    asyncio.run(coord._async_update_data())
    assert _seconds(coord) == const.DEFAULT_SCAN_INTERVAL


# --- monitor staleness ------------------------------------------------------
#
# The failure this catches, observed on the reference PrimaDonna Soul: the
# machine's cloud link wedged, and for 44 hours Home Assistant reported a
# confident `standby`. Everything looked healthy - `connection_status: Online`,
# every entity available, every poll succeeding - because polling proves the
# INTEGRATION is alive, never that the DATA is. Of 311 datapoints the only two
# written in that window were the two the integration writes itself. The
# automations keyed on Machine Status simply never fired, and nothing said why.
#
# Ayla timestamps every datapoint; the integration received `data_updated_at` on
# every poll and discarded it.

def _aged_monitor_props(age_seconds: float | None, blob: str = SOUL_MONITOR_BLOB):
    props = _monitor_props(d302_monitor=blob)
    if age_seconds is not None:
        published = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age_seconds)
        props["d302_monitor"]["data_updated_at"] = (
            published.strftime("%Y-%m-%dT%H:%M:%SZ")
        )
    return props


def _polled(props):
    client = _PollingClient(props=props)
    coord = _coord("DL-millcore", client=client)
    asyncio.run(coord._async_update_data())
    return coord


def test_the_publish_time_of_the_monitor_datapoint_is_captured():
    coord = _polled(_aged_monitor_props(5))
    assert coord.monitor_updated_at is not None
    assert coord.monitor_age < 60


def test_a_freshly_published_monitor_is_not_stale():
    coord = _polled(_aged_monitor_props(5))
    assert coord.monitor_is_stale is False


def test_a_monitor_older_than_the_limit_is_stale():
    coord = _polled(_aged_monitor_props(const.MONITOR_MAX_AGE + 60))
    assert coord.monitor_is_stale is True


def test_a_44_hour_old_monitor_is_stale():
    """The real observed case, not a synthetic edge."""
    coord = _polled(_aged_monitor_props(44 * 3600))
    assert coord.monitor_is_stale is True
    assert coord.monitor_age > 44 * 3600 - 60


def test_staleness_fails_open_when_the_cloud_sends_no_timestamp():
    """No evidence of silence is not evidence of silence."""
    coord = _polled(_aged_monitor_props(None))
    assert coord.monitor_updated_at is None
    assert coord.monitor_age is None
    assert coord.monitor_is_stale is False


def test_an_unparseable_timestamp_is_not_treated_as_stale():
    props = _monitor_props(d302_monitor=SOUL_MONITOR_BLOB)
    props["d302_monitor"]["data_updated_at"] = "not a date"
    coord = _polled(props)
    assert coord.monitor_is_stale is False


def test_a_stale_datapoint_still_decodes_and_does_not_fail_the_poll():
    """Staleness is a judgement about age, not a parse failure.

    The blob is still good - the machine simply stopped sending new ones - so the
    decode must succeed and the poll must not raise. Only the reporting changes.
    """
    coord = _polled(_aged_monitor_props(44 * 3600))
    assert coord.monitor.get("status_name") == "standby"
    assert coord.monitor_is_stale is True


# --- holding the last status on the Eletta (#79) -------------------------------
#
# The Eletta is not prompted for its status: it publishes on events (one reporter
# saw gaps of 4-5 min while awake, another ~29 min) and not at all in standby,
# for ~6 h. Treating that as "unknown" made the sensor flap and then sit on
# unknown. The Soul keeps the old rule: there, silence IS the wedged-link signal.

def _held_poll(
    blob, age_seconds, oem="DL-striker-cb", status="Online", connected_age=None
):
    published = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age_seconds)
    props = {
        "app_data_request": {"value": ""},
        "d302_monitor_machine": {
            "value": blob,
            "data_updated_at": published.strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
    }
    client = _PollingClient(connection_status=status, props=props)
    if connected_age is not None:
        connected = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=connected_age)
        client.connected_at = connected.strftime("%Y-%m-%dT%H:%M:%SZ")
    coord = _coord(oem, connection_status=status, client=client)
    coord.command_property = None
    asyncio.run(coord._async_update_data())
    return coord


def test_eletta_standby_is_held_for_hours_while_the_cloud_says_online():
    coord = _held_poll(SOUL_MONITOR_BLOB, 6 * 3600)
    assert coord.monitor["status_name"] == "standby"
    assert coord.monitor_is_stale is True  # still reported honestly
    assert coord.monitor_status_is_current is True


def test_eletta_active_status_is_held_across_a_normal_report_gap():
    coord = _held_poll(ELETTA_MONITOR_BLOB, const.MONITOR_MAX_AGE + 120)
    assert coord.monitor["status_name"] == "ready"
    assert coord.monitor_is_stale is True
    assert coord.monitor_status_is_current is True


def test_eletta_active_status_expires_past_the_longer_window():
    coord = _held_poll(ELETTA_MONITOR_BLOB, const.ELETTA_ACTIVE_MAX_AGE + 60)
    assert coord.monitor_status_is_current is False


def test_eletta_hold_needs_the_cloud_to_say_online():
    coord = _held_poll(SOUL_MONITOR_BLOB, 6 * 3600, status="Offline")
    assert coord.monitor_status_is_current is False


def test_eletta_hold_stops_when_the_poll_loop_is_not_alive():
    coord = _held_poll(SOUL_MONITOR_BLOB, 6 * 3600)
    coord._device_seen_at -= const.REACHABILITY_MAX_AGE + 60
    assert coord.monitor_status_is_current is False


def test_eletta_active_status_is_not_held_across_a_new_connection():
    """Unplugged while ready, plugged in again 10 min ago: it is not `ready`."""
    coord = _held_poll(ELETTA_MONITOR_BLOB, 3600, connected_age=600)
    assert coord.monitor["status_name"] == "ready"
    assert coord.monitor_status_is_current is False
    # Connected before that report, nothing happened in between: held.
    coord = _held_poll(ELETTA_MONITOR_BLOB, 3600, connected_age=7200)
    assert coord.monitor_status_is_current is True


def test_eletta_standby_is_held_across_a_new_connection():
    """A Wi-Fi drop at night must not bring `unknown` back until the morning."""
    coord = _held_poll(SOUL_MONITOR_BLOB, 6 * 3600, connected_age=600)
    assert coord.monitor["status_name"] == "standby"
    assert coord.monitor_status_is_current is True


@pytest.mark.parametrize("connected_at", ["", "not a date", "2026-08-12T04:01:46"])
def test_eletta_hold_does_not_depend_on_a_readable_connection_time(connected_at):
    coord = _held_poll(ELETTA_MONITOR_BLOB, 3600)
    coord.device.connected_at = connected_at
    assert coord.monitor_status_is_current is True


def test_the_soul_never_holds_a_stale_status():
    """The 44 h wedged-cloud case that the staleness rule exists for."""
    published = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=44)
    props = _monitor_props(d302_monitor=SOUL_MONITOR_BLOB)
    props["d302_monitor"]["data_updated_at"] = published.strftime("%Y-%m-%dT%H:%M:%SZ")
    props["device_connected"] = {"value": "1788209091"}
    coord = _coord("DL-millcore", client=_PollingClient(props=props))
    asyncio.run(coord._async_update_data())
    assert coord.monitor_is_stale is True
    assert coord.monitor_status_is_current is False


def test_a_fresh_report_is_always_current():
    coord = _held_poll(ELETTA_MONITOR_BLOB, 5)
    assert coord.monitor_is_stale is False
    assert coord.monitor_status_is_current is True


# --- user profile: sending the switch (one button per profile) ---------------
#
# The official app switches the machine's active profile with one a9f0 frame;
# fixtures/soul_properties.json caught one such write:
#   data_request  = 0d 06 a9 f0 01 d7 c0 69 e8 c5 ee   (app -> machine, slot 1)
# What comes back is deliberately not tracked: a profile changed on the
# machine's own panel produces no cloud traffic at all (proven on the reference
# PrimaDonna Soul, 2026-09-09), so nothing here may claim to know which profile
# is active. Hence buttons that only send, and no select.

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "soul_properties.json"


def _fixture_props() -> dict:
    return jsonlib.loads(FIXTURE.read_text(encoding="utf-8"))


def _soul_with_catalog(client=None, connection_status: str = "Online"):
    coord = _coord("DL-millcore", connection_status=connection_status, client=client)
    coord.catalog = catalog.build_catalog(_fixture_props())
    coord.response_property = "data_response"
    return coord


def _soul_with_names(client=None):
    """Three named profiles, five witnessed slots - the reference machine."""
    coord = _soul_with_catalog(client)
    coord.catalog["names"]["profiles"] = {1: "Anna", 2: "Bertil", 3: "Guest"}
    coord.catalog["profile_slots"] = [1, 2, 3]
    return coord


def test_soul_sends_the_app_frame_for_the_chosen_slot():
    """Byte parity with the app: only the profile byte and the CRC move."""
    client = _RecordingClient()
    coord = _soul_with_catalog(client)

    asyncio.run(coord.async_send_profile(3))

    assert len(client.writes) == 1
    dsn, prop, value = client.writes[0]
    assert (dsn, prop) == (coord.device.dsn, "data_request")
    assert base64.b64decode(value)[:7].hex(" ") == "0d 06 a9 f0 03 f7 82"
    assert value in coord._sent_values  # the echo must not read as app traffic


@pytest.mark.parametrize("slot", [1, 2, 3, 4, 5])
def test_every_fixture_slot_has_the_pinned_crc(slot):
    crcs = {1: "d7 c0", 2: "e7 a3", 3: "f7 82", 4: "87 65", 5: "97 44"}
    client = _RecordingClient()
    coord = _soul_with_catalog(client)
    asyncio.run(coord.async_send_profile(slot))
    assert base64.b64decode(client.writes[0][2])[5:7].hex(" ") == crcs[slot]


def test_a_slot_the_machine_never_declared_is_refused_before_any_write():
    client = _RecordingClient()
    coord = _soul_with_catalog(client)

    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(coord.async_send_profile(9))

    assert err.value.translation_key == "unknown_profile"
    assert err.value.translation_domain == const.DOMAIN
    assert err.value.translation_placeholders == {
        "name": "Coffee Maker", "profile": "9", "known": "1, 2, 3, 4, 5",
    }
    assert client.writes == []


def test_without_a_catalogue_the_machine_decides():
    """No slot list means no gate - refusing would make the buttons unusable on
    a machine whose recipe blobs were simply unreadable."""
    client = _RecordingClient()
    coord = _coord("DL-millcore", client=client)
    assert coord.user_profile_slots() == []

    asyncio.run(coord.async_send_profile(9))

    assert base64.b64decode(client.writes[0][2])[4] == 9


def test_a_profile_byte_the_wire_cannot_carry_is_refused_the_same_way():
    client = _RecordingClient()
    coord = _coord("DL-millcore", client=client)
    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(coord.async_send_profile(300))
    assert err.value.translation_key == "unknown_profile"
    assert client.writes == []


def test_a_switch_to_a_slot_the_display_does_not_offer_is_refused():
    """Slot 4 is witnessed (recipes, priority list) but unnamed, so the machine
    does not offer it and no button exists for it either."""
    client = _RecordingClient()
    coord = _soul_with_names(client)
    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(coord.async_send_profile(4))
    assert err.value.translation_placeholders["known"] == "1, 2, 3"
    assert client.writes == []


def test_the_unknown_profile_error_never_lists_nothing():
    coord = _coord("DL-millcore")
    err = coord.unknown_profile_error(300, [])
    assert err.translation_placeholders["known"] == "none declared"


def test_eletta_profile_frame_carries_the_machine_signature():
    """Built like standby: the learned device signature rides in the tail."""
    coord = _coord("DL-striker-cb")
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    value = coord._profile_command_value(2, 0x69E8C5EE)
    raw = base64.b64decode(value)
    assert raw[:7].hex(" ") == "0d 06 a9 f0 02 e7 a3"
    assert raw[7:11] == (0x69E8C5EE).to_bytes(4, "big")
    assert raw[-4:] == COFFEE_SIGNATURE
    assert len(raw) == 15


def test_eletta_online_switch_goes_through_the_command_channel():
    client = _RecordingClient()
    coord = _coord("DL-striker-cb", client=client)
    coord._maybe_learn_frame(_decoded(COFFEE_FRAME))
    coord.command_property = "app_data_request"
    coord._last_connect_at = time.time()  # a fresh session: no cold connect needed

    asyncio.run(coord.async_send_profile(2))

    profile_writes = [w for w in client.writes if w[1] == "app_data_request"]
    assert len(profile_writes) == 1
    raw = base64.b64decode(profile_writes[0][2])
    assert raw[:5].hex(" ") == "0d 06 a9 f0 02"
    assert raw[-4:] == COFFEE_SIGNATURE


def test_an_app_profile_frame_is_captured_but_never_learned_as_a_beverage():
    coord = _coord("DL-striker-cb")
    frame = cb.build_profile_encoded(3, timestamp=0x69E8C5EE, signature=COFFEE_SIGNATURE)
    _capture(coord, frame)
    assert coord.last_captured_command["type"] == "profile"
    assert coord.last_captured_command["profile"] == 3
    assert coord.last_captured_command["origin"] == "app"
    assert coord.last_captured_command["matches_integration"] is True
    assert coord.learned_start_frames == {}
    assert coord.learned_stop_frames == {}
    assert coord.learned_wake_frame is None


# --- profile buttons ---------------------------------------------------------

def _profile_buttons(coord) -> list:
    entry = types.SimpleNamespace(entry_id="entry-1")
    hass = types.SimpleNamespace(data={const.DOMAIN: {entry.entry_id: [coord]}})
    added: list = []
    asyncio.run(button.async_setup_entry(hass, entry, added.extend))
    return [e for e in added if isinstance(e, button.DelonghiSetProfileButton)]


def test_setup_adds_one_button_per_offered_profile():
    coord = _soul_with_catalog()
    buttons = _profile_buttons(coord)

    assert [b._slot for b in buttons] == [1, 2, 3, 4, 5]
    assert [b._attr_translation_placeholders for b in buttons] == [
        {"profile": str(slot)} for slot in (1, 2, 3, 4, 5)
    ]
    assert [b._attr_unique_id for b in buttons] == [
        f"{coord.device.dsn}_set_profile_{slot}" for slot in (1, 2, 3, 4, 5)
    ]
    assert {b._attr_translation_key for b in buttons} == {"set_profile"}
    assert {b._attr_entity_category for b in buttons} == {"config"}


def test_only_the_profiles_the_display_offers_get_a_button():
    """Five slots are witnessed, three are named: the machine offers three."""
    coord = _soul_with_names()
    buttons = _profile_buttons(coord)
    assert [b._slot for b in buttons] == [1, 2, 3]
    assert [b._attr_translation_placeholders["profile"] for b in buttons] == [
        "Anna", "Bertil", "Guest",
    ]


def test_a_machine_that_declares_no_profiles_gets_no_profile_buttons():
    coord = _coord("DL-millcore")
    assert coord.user_profile_slots() == []
    assert _profile_buttons(coord) == []


def test_pressing_a_profile_button_sends_that_slot():
    client = _RecordingClient()
    coord = _soul_with_catalog(client)
    entity = button.DelonghiSetProfileButton(coord, 3, "Profile 3")

    asyncio.run(entity.async_press())

    assert len(client.writes) == 1
    assert base64.b64decode(client.writes[0][2])[:7].hex(" ") == "0d 06 a9 f0 03 f7 82"


def test_a_profile_button_is_pressable_across_a_failed_poll():
    """A button claims to know nothing, so a cloud hiccup cannot make it lie -
    the only refusal is the coordinator's own reachability preflight."""
    coord = _soul_with_catalog(_RecordingClient())
    coord.last_update_success = False
    entity = button.DelonghiSetProfileButton(coord, 2, "Profile 2")

    asyncio.run(entity.async_press())

    assert len(coord.client.writes) == 1


def test_pressing_a_profile_button_refuses_an_offline_machine():
    coord = _soul_with_catalog(_RecordingClient(), connection_status="Offline")
    entity = button.DelonghiSetProfileButton(coord, 2, "Profile 2")
    with pytest.raises(_StubHomeAssistantError) as err:
        asyncio.run(entity.async_press())
    assert err.value.translation_key == "machine_offline"
    assert coord.client.writes == []


# --- non-coffee appliances on the account ------------------------------------

def test_missing_command_channel_marks_the_device_unsupported():
    """A DL-pac air conditioner has no data_request / app_data_request."""
    coord = _coord("DL-pac")
    with pytest.raises(ac.UnsupportedDeviceError):
        coord._detect_property(
            {"device_connected": {}}, const.COMMAND_PROPERTY_CANDIDATES, "command"
        )
    # Still a CloudError, so every existing `except CloudError` keeps working.
    assert issubclass(ac.UnsupportedDeviceError, ac.CloudError)


def test_a_missing_optional_channel_is_not_an_unsupported_device():
    coord = _coord("DL-millcore")
    assert (
        coord._detect_property(
            {}, const.RESPONSE_PROPERTY_CANDIDATES, "response", required=False
        )
        is None
    )


@pytest.mark.parametrize(
    ("oem_model", "props", "skipped"),
    [
        # Nothing coffee about it, whether or not it publishes anything.
        ("DL-pac", {"ac_mode": {"value": 1}}, True),
        ("DL-pac", {}, True),
        # A machine we know: the cloud's answer is incomplete, not the machine.
        ("DL-millcore", {}, False),
        ("DL-millcore", {"d700_tot_bev_b": {"value": 1}}, False),
        ("DL-striker-cb", {}, False),
        ("DL-striker-cb-us", {}, False),
    ],
)
def test_only_an_unknown_model_is_skipped_for_a_missing_command_channel(
    oem_model, props, skipped
):
    """Skipping lasts until a reload, so one bad cloud answer must not cause it."""
    coord = _coord(oem_model, client=_PollingClient(props=props))
    coord.command_property = None
    with pytest.raises(coordinator.UpdateFailed) as err:
        asyncio.run(coord._async_update_data())
    assert isinstance(err.value.__cause__, ac.CloudError)
    assert isinstance(err.value.__cause__, ac.UnsupportedDeviceError) is skipped
