"""Pytest configuration, shared helpers og fixtures for Strømkalkulator-tester."""

from __future__ import annotations

import asyncio
import importlib
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest

pytest_plugins = ["tests.replay.evidence_plugin"]

# Add custom_components to path so we can import without Home Assistant
sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components"))

# Mock Home Assistant modules before importing our code
sys.modules["homeassistant"] = MagicMock()
sys.modules["homeassistant.const"] = MagicMock()
sys.modules["homeassistant.core"] = MagicMock()
sys.modules["homeassistant.config_entries"] = MagicMock()
sys.modules["homeassistant.data_entry_flow"] = MagicMock()
sys.modules["homeassistant.exceptions"] = MagicMock()
sys.modules["homeassistant.helpers"] = MagicMock()
sys.modules["homeassistant.helpers.issue_registry"] = MagicMock()
sys.modules["homeassistant.helpers.storage"] = MagicMock()
sys.modules["homeassistant.helpers.update_coordinator"] = MagicMock()
sys.modules["homeassistant.helpers.entity"] = MagicMock()
# DeviceInfo som ekte dict, så device_info kan inspiseres i testene.
sys.modules["homeassistant.helpers.device_registry"] = MagicMock(DeviceInfo=dict)
sys.modules["homeassistant.helpers.selector"] = MagicMock()
sys.modules["homeassistant.components.sensor"] = MagicMock()
_ha_util_mock = MagicMock()
_dt_util_mock = MagicMock()
# Fast tidspunkt for å unngå flakiness ved midnatt/månedsskifte
_dt_util_mock.now.return_value = datetime(2026, 6, 15, 12, 0, 0)
_ha_util_mock.dt = _dt_util_mock
sys.modules["homeassistant.util"] = _ha_util_mock
sys.modules["homeassistant.util.dt"] = _dt_util_mock


# ---------------------------------------------------------------------------
# Delte HA-klasse-stubs
#
# sensor.py leser SensorDeviceClass/SensorStateClass/EntityCategory som klasse-
# attributter ved import, og NettleieBaseSensor arver CoordinatorEntity. Med rene
# MagicMock-moduler blir disse MagicMock-verdier i stedet for de streng-verdiene
# testene asserter mot (f.eks. _attr_state_class == "total"). Vi bytter dem ut med
# reelle typer FØR noen testfil importerer stromkalkulator.sensor. conftest lastes
# før alle testmoduler, så module-nivå her er tidlig nok og gjør oss uavhengige av
# import-rekkefølgen mellom testfiler.
# ---------------------------------------------------------------------------


class FakeCoordinatorEntity:
    """Minimal CoordinatorEntity-stub: lagrer bare coordinator-referansen."""

    def __class_getitem__(cls, _coordinatortype):
        return cls

    def __init__(self, coordinator):
        self.coordinator = coordinator


class FakeConfigFlow:
    """Tillat HA-flyter med domene også når sensorvalideringen testes alene."""

    def __init_subclass__(cls, *, domain: str) -> None:
        super().__init_subclass__()


def _install_ha_class_stubs() -> None:
    """Erstatt MagicMock-attributter med reelle typer på HA-mock-modulene."""
    config_entries = sys.modules["homeassistant.config_entries"]
    config_entries.ConfigFlow = FakeConfigFlow
    config_entries.OptionsFlow = type("OptionsFlow", (), {})
    sys.modules["homeassistant"].config_entries = config_entries

    sensor_mod = sys.modules["homeassistant.components.sensor"]
    sensor_mod.SensorDeviceClass = type(
        "SensorDeviceClass",
        (),
        {"MONETARY": "monetary", "POWER": "power", "ENERGY": "energy", "ENUM": "enum"},
    )
    sensor_mod.SensorEntity = type("SensorEntity", (), {})
    sensor_mod.SensorStateClass = type(
        "SensorStateClass",
        (),
        {"MEASUREMENT": "measurement", "TOTAL": "total", "TOTAL_INCREASING": "total_increasing"},
    )

    entity_category = type("EntityCategory", (), {"DIAGNOSTIC": "diagnostic", "CONFIG": "config"})
    sys.modules["homeassistant.const"].EntityCategory = entity_category
    sys.modules["homeassistant.helpers.entity"].EntityCategory = entity_category

    sys.modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = FakeCoordinatorEntity


_install_ha_class_stubs()


# ---------------------------------------------------------------------------
# Delte test-helpers (importeres av testfiler som module-level callables)
# ---------------------------------------------------------------------------


def _make_state(value, unit=None, state_class="total_increasing", last_updated=None):
    """Lag et mock HA state-objekt med .state = str(value).

    `attributes` er en ekte dict og ikke en MagicMock: inputadapteren leser
    `unit_of_measurement` og `state_class` derfra, og en MagicMock svarer med et
    objekt på alt. Default er ingen enhet, som adapteren tolker som rollens egen
    enhet, og en kumulativ `state_class`, som er det energisensoren krever.
    """
    state = MagicMock()
    state.state = str(value)
    attributter = {}
    if unit is not None:
        attributter["unit_of_measurement"] = unit
    if state_class is not None:
        attributter["state_class"] = state_class
    state.attributes = attributter
    state.last_updated = last_updated
    return state


def _make_entry(
    entry_id="test_entry",
    dso_id="bkk",
    har_norgespris=False,
    avgiftssone="standard",
    spotpris_inkl_mva=True,
    power_sensor="sensor.power",
    spot_price_sensor="sensor.spot_price",
    electricity_company_price_sensor=None,
    export_power_sensor=None,
    energy_sensor=None,
    extra_data=None,
    disabled_by=None,
):
    """Lag et mock config entry med felles defaults og valgfrie utvidelser.

    Tester som trenger andre felter, kan enten passere extra_data eller
    sette entry.data[...] direkte etter at entryet er laget.
    """
    entry = MagicMock()
    entry.entry_id = entry_id
    # Som et ekte ConfigEntry: None betyr at anlegget er påslått. Uten dette ville
    # en MagicMock stått som «deaktivert av noe», og vakter som filtrerer på
    # feltet ville sett bort fra hvert eneste testanlegg.
    entry.disabled_by = disabled_by
    # Og som et anlegg som kjører, med mindre det er slått av: et deaktivert
    # anlegg blir aldri lastet. Vakter som spør hva som er lastet, skal ikke
    # måtte gjette på en MagicMock.
    _tilstander = sys.modules["homeassistant.config_entries"].ConfigEntryState
    entry.state = _tilstander.LOADED if disabled_by is None else _tilstander.NOT_LOADED
    entry.data = {
        "tso": dso_id,
        "power_sensor": power_sensor,
        "spot_price_sensor": spot_price_sensor,
        "spotpris_inkl_mva": spotpris_inkl_mva,
        "har_norgespris": har_norgespris,
        "avgiftssone": avgiftssone,
    }
    if electricity_company_price_sensor:
        entry.data["electricity_provider_price_sensor"] = electricity_company_price_sensor
    if export_power_sensor:
        entry.data["export_power_sensor"] = export_power_sensor
    if energy_sensor:
        entry.data["energy_sensor"] = energy_sensor
    if extra_data:
        entry.data.update(extra_data)
    entry.runtime_data = None
    return entry


def _make_hass(
    power_w=5000,
    spot_price=1.20,
    electricity_company_price=None,
    export_power_w=None,
):
    """Lag en mock HA-instans som returnerer states for vanlige sensorer.

    sensor.power -> power_w
    sensor.spot_price -> spot_price
    sensor.elco_price -> electricity_company_price (kun hvis satt)
    sensor.export_power -> export_power_w (kun hvis satt)
    """
    hass = MagicMock()

    def get_state(entity_id):
        if entity_id == "sensor.power":
            return _make_state(power_w)
        if entity_id == "sensor.spot_price":
            return _make_state(spot_price)
        if entity_id == "sensor.elco_price" and electricity_company_price is not None:
            return _make_state(electricity_company_price)
        if entity_id == "sensor.export_power" and export_power_w is not None:
            return _make_state(export_power_w)
        return None

    hass.states.get = MagicMock(side_effect=get_state)
    return hass


def _run_update(coord_module, coordinator, now=None):
    """Kjør _async_update_data, eventuelt med override av dt_util.now."""
    if now is not None:
        coord_module.dt_util.now.return_value = now
    return asyncio.run(coordinator._async_update_data())


# ---------------------------------------------------------------------------
# Globale fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _patch_update_coordinator():
    """Erstatt mocked DataUpdateCoordinator med en ekte baseklasse.

    conftest mocker homeassistant.helpers.update_coordinator som MagicMock,
    men subklassing av en MagicMock påvirker ikke __init__. Tester som
    instansierer NettleieCoordinator trenger en reell base. Sikrer også at
    UpdateFailed er en ekte exception-klasse og at
    async_config_entry_first_refresh finnes (brukt av __init__.py).
    """

    class FakeDataUpdateCoordinator:
        def __init_subclass__(cls, **kwargs):
            pass

        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, logger, *, config_entry=None, name, update_interval):
            self.hass = hass
            self.config_entry = config_entry

        async def async_config_entry_first_refresh(self):
            pass

        async def async_shutdown(self):
            pass

    mod = sys.modules["homeassistant.helpers.update_coordinator"]
    original = getattr(mod, "DataUpdateCoordinator", None)
    mod.DataUpdateCoordinator = FakeDataUpdateCoordinator

    original_uf = getattr(mod, "UpdateFailed", None)
    if not isinstance(original_uf, type) or not issubclass(original_uf, BaseException):

        class UpdateFailed(Exception):
            pass

        mod.UpdateFailed = UpdateFailed
    yield
    mod.DataUpdateCoordinator = original


@pytest.fixture
def coord_module():
    """Last coordinator-modulen på nytt og patch Store + dt_util.

    dt_util.now defaulter til 2026-06-15 12:00. Tester som trenger andre
    tidspunkt kan enten sette coord_module.dt_util.now.return_value direkte
    eller bruke _run_update(now=...).
    """
    import stromkalkulator.coordinator as coord

    importlib.reload(coord)

    coord.dt_util = MagicMock()
    coord.dt_util.now.return_value = datetime(2026, 6, 15, 12, 0)
    # `as_local` regner på ekte. En MagicMock her gir et MagicMock-objekt
    # tilbake i stedet for et tidspunkt, og da er alt som formaterer en dato
    # til brukeren umulig å prøve. Europe/Oslo er sonen resten av suiten
    # regner i.
    coord.dt_util.as_local = lambda tidspunkt: (
        tidspunkt if tidspunkt.tzinfo is None else tidspunkt.astimezone(ZoneInfo("Europe/Oslo"))
    )

    def make_store(hass, version, key, **kwargs):
        store = MagicMock()
        store.async_load = AsyncMock(return_value=None)
        store.async_save = AsyncMock()
        store.async_remove = AsyncMock()
        return store

    coord.Store = MagicMock(side_effect=make_store)
    return coord


# ---------------------------------------------------------------------------
# Domene-fixtures (eksisterende)
# ---------------------------------------------------------------------------


@pytest.fixture
def bkk_kapasitetstrinn():
    """BKK kapasitetstrinn 2026."""
    return [
        (2, 155),
        (5, 250),
        (10, 415),
        (15, 600),
        (20, 770),
        (25, 940),
        (50, 1800),
        (75, 2650),
        (100, 3500),
        (float("inf"), 6900),
    ]


@pytest.fixture
def sample_spot_prices():
    """Sample spot prices for testing.

    Terskel 2026: 77 øre eks. mva * 1.25 = 96.25 øre inkl. mva = 0.9625 NOK/kWh
    """
    from tests.satser_2026 import STROMSTOTTE_LEVEL

    return {
        "low": 0.50,
        "threshold": STROMSTOTTE_LEVEL,
        "medium": 1.20,
        "high": 2.00,
        "extreme": 5.00,
    }
