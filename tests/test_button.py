"""Tester for FakturaRapportButton i button.py."""

from __future__ import annotations

import asyncio
import importlib
import sys
from unittest.mock import MagicMock, patch

# Conftest mocker HA-moduler som MagicMock, men subklassing av to MagicMock-
# baser gir metaclass-konflikt. Bytt ut med minimal-klasser før import.
_button_mod = sys.modules.setdefault("homeassistant.components.button", MagicMock())
_button_mod.ButtonEntity = type("ButtonEntity", (), {})
sys.modules.setdefault("homeassistant.components.persistent_notification", MagicMock())


class _FakeCoordinatorEntity:
    def __init__(self, coordinator):
        self.coordinator = coordinator


sys.modules["homeassistant.helpers.update_coordinator"].CoordinatorEntity = _FakeCoordinatorEntity
_dev = sys.modules.setdefault("homeassistant.helpers.device_registry", MagicMock())
_dev.DeviceInfo = lambda **kw: kw

import stromkalkulator.button as button_mod  # noqa: E402

importlib.reload(button_mod)
from stromkalkulator.button import FakturaRapportButton  # noqa: E402
from stromkalkulator.fakturarapport import lag_fakturarapport  # noqa: E402


def _make_entry(
    entry_id="entry-abc", dso_id="bkk", har_norgespris=False, avgiftssone="standard", spotpris_inkl_mva=False
):
    entry = MagicMock()
    entry.entry_id = entry_id
    entry.data = {
        "tso": dso_id,
        "har_norgespris": har_norgespris,
        "avgiftssone": avgiftssone,
        "spotpris_inkl_mva": spotpris_inkl_mva,
    }
    return entry


def _make_coord(data=None):
    coord = MagicMock()
    coord.data = data
    return coord


_FULL = {
    "previous_month_name": "april 2026",
    "previous_month_consumption_dag_kwh": 612.456,
    "previous_month_consumption_natt_kwh": 388.123,
    "previous_month_consumption_total_kwh": 1000.579,
    "previous_month_kapasitetsledd": 415,
    "previous_month_kapasitetstrinn": "5-10 kW",
    "previous_month_avg_top_3_kw": 7.42,
    "previous_month_norgespris_diff_kr": 312.55,
    "previous_month_norgespris_compensation_kr": 98.20,
    "previous_month_energiledd_dag": 0.4613,
    "previous_month_energiledd_natt": 0.2328,
}


class TestInitOgDeviceInfo:
    def test_unique_id(self):
        btn = FakturaRapportButton(_make_coord(_FULL), _make_entry(entry_id="abc"))
        assert btn._attr_unique_id == "abc_lag_fakturarapport"

    def test_device_info(self):
        btn = FakturaRapportButton(_make_coord(_FULL), _make_entry(entry_id="xyz"))
        info = btn.device_info
        assert ("stromkalkulator", "xyz_forrige_maaned") in info["identifiers"]
        assert info["name"] == "Forrige måned"


def _trykk(coord_data, **entry_kw):
    """Trykk knappen og returner argumentene varselet fikk."""
    entry = _make_entry(**entry_kw)
    btn = FakturaRapportButton(_make_coord(coord_data), entry)
    btn.hass = MagicMock()
    with patch.object(button_mod, "async_create") as create:
        asyncio.run(btn.async_press())
    assert create.call_count == 1
    return btn, entry, create.call_args


class TestAsyncPress:
    def test_varselet_er_rapporten_fra_rapportmodulen(self):
        btn, entry, (args, kwargs) = _trykk(_FULL, entry_id="press-1", har_norgespris=True)
        assert args[0] is btn.hass
        assert args[1] == lag_fakturarapport(_FULL, entry.data, button_mod._MANIFEST_VERSION)
        assert args[1].startswith("**Fakturaverifisering for april 2026**")
        assert "~~~markdown" in args[1]
        assert kwargs["title"] == "Fakturaverifiserings-rapport"
        assert kwargs["notification_id"] == "stromkalkulator_fakturarapport_press-1"

    def test_notification_id_unik_per_entry(self):
        _, _, (_, kwargs) = _trykk(_FULL, entry_id="annet-id")
        assert "annet-id" in kwargs["notification_id"]

    def test_uten_data_gir_rapport_uten_none(self):
        _, _, (args, _) = _trykk(None)
        assert "(forrige måned ikke tilgjengelig)" in args[1]
        assert "None" not in args[1]

    def test_varselteksten_har_ingen_identifikator(self):
        """Bare notification_id bærer entry_id. Teksten som deles, gjør det ikke."""
        data = dict(_FULL, avregning_kilde="sensor.ams_hytta_energi", dso="BKK")
        entry = _make_entry(entry_id="01JQZ7HEMMELIG")
        entry.title = "Hytta på Voss"
        entry.data["power_sensor"] = "sensor.hytta_effekt"
        btn = FakturaRapportButton(_make_coord(data), entry)
        btn.hass = MagicMock()
        with patch.object(button_mod, "async_create") as create:
            asyncio.run(btn.async_press())
        tekst = create.call_args.args[1]
        for identifikator in ("01JQZ7HEMMELIG", "Hytta på Voss", "sensor.", "ams_hytta"):
            assert identifikator not in tekst, identifikator
        assert "01JQZ7HEMMELIG" in create.call_args.kwargs["notification_id"]


class TestManifestVersionOgSetup:
    def test_version_er_string(self):
        assert isinstance(button_mod._MANIFEST_VERSION, str)
        assert button_mod._MANIFEST_VERSION != ""

    def test_version_med_i_rapport(self):
        _, _, (args, _) = _trykk(_FULL)
        assert f"- **Integrasjonsversjon:** {button_mod._MANIFEST_VERSION}" in args[1]

    def test_les_manifest_ukjent_ved_feil(self, tmp_path, monkeypatch):
        monkeypatch.setattr(button_mod, "__file__", str(tmp_path / "x" / "button.py"))
        assert button_mod._read_manifest_version() == "ukjent"

    def test_setup_entry_legger_til_knappen(self):
        entry = _make_entry()
        entry.runtime_data = _make_coord(_FULL)
        add = MagicMock()
        asyncio.run(button_mod.async_setup_entry(MagicMock(), entry, add))
        entities = add.call_args[0][0]
        assert len(entities) == 1
        assert isinstance(entities[0], FakturaRapportButton)
