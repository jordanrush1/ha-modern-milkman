"""Tests for ModernMilkmanClient and HA platform entities using lightweight stubs."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
import importlib
import json
from pathlib import Path
import sys
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent


def _install_stubs() -> None:
    # aiohttp stub
    aio = types.ModuleType("aiohttp")
    aio.ClientError = type("ClientError", (Exception,), {})
    aio.ClientTimeout = lambda total=None: types.SimpleNamespace(total=total)
    aio.CookieJar = lambda: object()
    aio.ClientSession = object
    sys.modules["aiohttp"] = aio

    def _make(name: str) -> types.ModuleType:
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        return mod

    class _Base:
        def __class_getitem__(cls, _item):
            return cls

    _make("homeassistant")
    _make("homeassistant.components")
    const = _make("homeassistant.const")
    const.Platform = types.SimpleNamespace(
        SENSOR="sensor",
        BINARY_SENSOR="binary_sensor",
        CALENDAR="calendar",
        BUTTON="button",
    )
    const.STATE_UNAVAILABLE = "unavailable"
    const.EVENT_HOMEASSISTANT_STARTED = "homeassistant_started"

    core = _make("homeassistant.core")
    core.HomeAssistant = object
    core.Event = object
    core.ServiceCall = object
    core.callback = lambda fn: fn

    exc = _make("homeassistant.exceptions")
    exc.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    exc.ConfigEntryAuthFailed = type("ConfigEntryAuthFailed", (Exception,), {})
    exc.ServiceValidationError = type("ServiceValidationError", (Exception,), {})

    ce = _make("homeassistant.config_entries")
    ce.ConfigEntry = _Base
    ce.ConfigFlow = _Base
    ce.OptionsFlow = object
    ce.ConfigFlowResult = dict

    _make("homeassistant.helpers")
    cv = _make("homeassistant.helpers.config_validation")
    cv.config_entry_only_config_schema = lambda _d: {}
    dr = _make("homeassistant.helpers.device_registry")
    dr.DeviceInfo = dict
    ep = _make("homeassistant.helpers.entity_platform")
    ep.AddEntitiesCallback = object
    ev = _make("homeassistant.helpers.event")
    ev.async_track_state_change_event = lambda *_a, **_kw: (lambda: None)
    _make("homeassistant.helpers.typing").ConfigType = dict
    _make("homeassistant.helpers.entity_registry").async_get = lambda _h: types.SimpleNamespace(entities={})

    sel = _make("homeassistant.helpers.selector")
    for name in ("SelectOptionDict", "SelectSelector", "SelectSelectorConfig", "SelectSelectorMode", "TextSelector", "TextSelectorConfig", "TextSelectorType"):
        setattr(sel, name, type(name, (), {"__init__": lambda self, *_a, **_kw: None}))
    sel.SelectSelectorMode.DROPDOWN = "dropdown"
    sel.TextSelectorType.EMAIL = "email"
    sel.TextSelectorType.PASSWORD = "password"

    uc = _make("homeassistant.helpers.update_coordinator")

    class _CoordinatorEntity(_Base):
        def __init__(self, coordinator):
            self.coordinator = coordinator

        @property
        def available(self):
            return bool(self.coordinator.last_update_success)

    class _DataUpdateCoordinator(_Base):
        def __init__(self, hass, logger, name, update_interval):
            self.hass = hass
            self.name = name
            self.update_interval = update_interval
            self.data = None
            self.last_update_success = True

    uc.CoordinatorEntity = _CoordinatorEntity
    uc.DataUpdateCoordinator = _DataUpdateCoordinator
    uc.UpdateFailed = type("UpdateFailed", (Exception,), {})

    from dataclasses import dataclass

    sensor = _make("homeassistant.components.sensor")
    sensor.SensorEntity = object

    @dataclass(frozen=True, kw_only=True)
    class _SensorEntityDescription:
        key: str = ""
        translation_key: str | None = None
        device_class: str | None = None
        native_unit_of_measurement: str | None = None
        state_class: str | None = None
        icon: str | None = None

    sensor.SensorEntityDescription = _SensorEntityDescription
    sensor.SensorDeviceClass = types.SimpleNamespace(DATE="date", MONETARY="monetary")
    sensor.SensorStateClass = types.SimpleNamespace(
        TOTAL_INCREASING="total_increasing",
        TOTAL="total",
    )

    bs = _make("homeassistant.components.binary_sensor")
    bs.BinarySensorEntity = object

    @dataclass(frozen=True, kw_only=True)
    class _BinarySensorEntityDescription:
        key: str = ""
        translation_key: str | None = None
        icon: str | None = None

    bs.BinarySensorEntityDescription = _BinarySensorEntityDescription

    cal = _make("homeassistant.components.calendar")
    cal.CalendarEntity = object
    cal.CalendarEntityFeature = types.SimpleNamespace(CREATE_EVENT=1)

    class _CalEvent:
        def __init__(self, start, end, summary, description=""):
            self.start = start
            self.end = end
            self.summary = summary
            self.description = description

    cal.CalendarEvent = _CalEvent

    btn = _make("homeassistant.components.button")
    btn.ButtonEntity = object

    fe = _make("homeassistant.components.frontend")
    fe.add_extra_js_url = lambda *_a, **_kw: None

    http = _make("homeassistant.components.http")
    http.StaticPathConfig = lambda **kw: kw

    ws = _make("homeassistant.components.websocket_api")
    ws.ActiveConnection = object
    ws.websocket_command = lambda _schema: (lambda fn: fn)
    ws.async_response = lambda fn: fn
    ws.async_register_command = lambda *_a, **_kw: None

    vol = _make("voluptuous")
    vol.Required = lambda k, default=None: k
    vol.Optional = lambda k, default=None: k
    vol.Any = lambda *a: a
    vol.All = lambda *a: a
    vol.Coerce = lambda t: t
    vol.Range = lambda **_kw: None
    vol.Schema = lambda s: s


class _FakeResp:
    def __init__(self, status: int, body: object = None):
        self.status = status
        self._text = "" if body is None else json.dumps(body)

    async def text(self) -> str:
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _FakeSession:
    def __init__(self, responses: list[_FakeResp]):
        self._responses = list(responses)
        self.calls: list[tuple[str, str, dict]] = []
        self.closed = False

    def request(self, method: str, url: str, **kwargs):
        self.calls.append((method, url, kwargs))
        return self._responses.pop(0)

    async def close(self) -> None:
        self.closed = True


class ApiAndIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _install_stubs()
        sys.path.insert(0, str(REPO_ROOT))
        cls.integration = importlib.import_module("custom_components.modern_milkman")
        cls.api = importlib.import_module("custom_components.modern_milkman.api")
        cls.calendar = importlib.import_module("custom_components.modern_milkman.calendar")
        cls.sensor = importlib.import_module("custom_components.modern_milkman.sensor")
        cls.binary_sensor = importlib.import_module("custom_components.modern_milkman.binary_sensor")
        cls.button = importlib.import_module("custom_components.modern_milkman.button")

    def test_client_login_refresh_on_401_and_skip_payload(self) -> None:
        session = _FakeSession(
            [
                _FakeResp(200, {"ok": True}),  # initial login
                _FakeResp(401, {"error": "expired"}),  # skip fails 401
                _FakeResp(200, {}),  # auth/refresh succeeds
                _FakeResp(200, {"skipped": True}),  # retried skip succeeds
            ]
        )
        client = self.api.ModernMilkmanClient("user@example.com", "secret", session=session)
        res = asyncio.run(client.async_skip_items("2026-12-30", [9001], donate=True))
        self.assertEqual(res["endpoint"], "subscriptions/skip/donate")
        self.assertEqual(
            res["payload"],
            {"skipDate": "2026-12-30", "pauseReasonId": 5, "subscriptionItemIds": [9001]},
        )
        self.assertEqual(session.calls[0][1], "https://themodernmilkman.co.uk/api/auth/login")
        self.assertEqual(session.calls[2][1], "https://themodernmilkman.co.uk/api/auth/refresh")
        self.assertEqual(session.calls[3][1], "https://themodernmilkman.co.uk/api/subscriptions/skip/donate")

    def test_client_pause_and_resume_payloads(self) -> None:
        session = _FakeSession(
            [
                _FakeResp(200, {}),  # login
                _FakeResp(200, {"ok": True}),  # pause
                _FakeResp(200, {"ok": True}),  # resume day
                _FakeResp(200, {"ok": True}),  # resume items
            ]
        )
        client = self.api.ModernMilkmanClient("u", "p", session=session)
        pause = asyncio.run(client.async_pause_items("2027-01-01", "2027-01-07", [11, 22], donate=False))
        self.assertEqual(pause["endpoint"], "subscriptions/pause")
        self.assertEqual(
            pause["payload"],
            {
                "pauseItems": [
                    {"subscriptionItemId": 11, "fromDate": "2027-01-01", "toDate": "2027-01-07", "pauseReasonId": 10},
                    {"subscriptionItemId": 22, "fromDate": "2027-01-01", "toDate": "2027-01-07", "pauseReasonId": 10},
                ]
            },
        )
        r_day = asyncio.run(client.async_resume_day("2027-01-04"))
        self.assertEqual(r_day["payload"], {"resumeDate": "2027-01-04"})
        r_items = asyncio.run(client.async_resume_items("2027-01-04", [11]))
        self.assertEqual(r_items["payload"], {"resumeDate": "2027-01-04", "subscriptionItemIds": [11]})

    def test_calendar_entity_updates_live_and_uses_exclusive_end(self) -> None:
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        next_week = (date.today() + timedelta(days=7)).isoformat()
        coord = types.SimpleNamespace(
            entry=types.SimpleNamespace(entry_id="e1", title="Modern Milkman"),
            last_update_success=True,
            data={
                "calendar_events": [
                    {"start_date": tomorrow, "status": "scheduled", "summary": "Milkround", "description": "1x Milk"},
                ]
            },
        )
        cal_ent = self.calendar.ModernMilkmanCalendarEntity(coord)
        ev1 = cal_ent.event
        self.assertIsNotNone(ev1)
        self.assertEqual(ev1.start.isoformat(), tomorrow)
        self.assertEqual(ev1.end, ev1.start + timedelta(days=1))

        # Mutate coordinator data directly (no reload!) and confirm live update
        coord.data["calendar_events"] = [
            {"start_date": tomorrow, "status": "paused", "summary": "Milkround (Paused)", "description": "Paused"},
            {"start_date": next_week, "status": "scheduled", "summary": "Milkround", "description": "2x Milk"},
        ]
        ev2 = cal_ent.event
        self.assertEqual(ev2.start.isoformat(), next_week)

        in_range = asyncio.run(
            cal_ent.async_get_events(
                None,
                datetime.now(),
                datetime.now() + timedelta(days=10),
            )
        )
        self.assertEqual(len(in_range), 2)

    def test_dynamic_product_sensor_and_skip_button(self) -> None:
        coord = types.SimpleNamespace(
            entry=types.SimpleNamespace(entry_id="e1", title="Modern Milkman"),
            last_update_success=True,
            data={"next_items": [{"productName": "Milk", "subscriptionItemId": 77, "quantity": 2}]},
        )
        s1 = self.sensor.ModernMilkmanProductSensor(coord, 1)
        s2 = self.sensor.ModernMilkmanProductSensor(coord, 2)
        b1 = self.button.ModernMilkmanSkipProductButton(coord, 1)
        self.assertTrue(s1.available)
        self.assertEqual(s1.native_value, "Milk")
        self.assertFalse(s2.available)
        self.assertTrue(b1.available)
        coord.data["next_items"] = []
        self.assertFalse(s1.available)
        self.assertFalse(b1.available)

    def test_lovelace_resource_sync_create_update_noop(self) -> None:
        class _FakeResources:
            def __init__(self) -> None:
                self.loaded = False
                self.items: list[dict[str, str]] = []
                self.load_calls = 0
                self.created: list[dict[str, str]] = []
                self.updated: list[tuple[str, dict[str, str]]] = []

            async def async_load(self) -> None:
                self.loaded = True
                self.load_calls += 1

            def async_items(self) -> list[dict[str, str]]:
                return list(self.items)

            async def async_create_item(self, data: dict[str, str]) -> dict[str, str]:
                item = {"id": "res-1", "url": data["url"], "type": data["res_type"]}
                self.items.append(item)
                self.created.append(data)
                return item

            async def async_update_item(self, item_id: str, data: dict[str, str]) -> dict[str, str]:
                self.updated.append((item_id, data))
                for item in self.items:
                    if item["id"] == item_id:
                        item["url"] = data["url"]
                        item["type"] = data["res_type"]
                        return item
                raise KeyError(item_id)

        resources = _FakeResources()
        hass = types.SimpleNamespace(data={"lovelace": types.SimpleNamespace(resources=resources)})
        url_v1 = "/modern_milkman/frontend/modern-milkman-card.js?v=1.1.1-abcd1234"
        url_v2 = "/modern_milkman/frontend/modern-milkman-card.js?v=1.1.2-9999eeee"

        # 1. Empty -> loads and creates
        asyncio.run(self.integration._async_sync_lovelace_resource(hass, url_v1))
        self.assertEqual(resources.load_calls, 1)
        self.assertEqual(resources.created, [{"res_type": "module", "url": url_v1}])
        self.assertEqual(resources.updated, [])

        # 2. Same URL -> no-op
        asyncio.run(self.integration._async_sync_lovelace_resource(hass, url_v1))
        self.assertEqual(len(resources.created), 1)
        self.assertEqual(len(resources.updated), 0)

        # 3. Newer hash -> updates existing without duplicating
        asyncio.run(self.integration._async_sync_lovelace_resource(hass, url_v2))
        self.assertEqual(len(resources.created), 1)
        self.assertEqual(resources.updated, [("res-1", {"res_type": "module", "url": url_v2})])
        self.assertEqual(len(resources.items), 1)

        # 4. No lovelace (YAML mode) -> silent no-op
        empty_hass = types.SimpleNamespace(data={})
        asyncio.run(self.integration._async_sync_lovelace_resource(empty_hass, url_v2))


if __name__ == "__main__":
    unittest.main()
