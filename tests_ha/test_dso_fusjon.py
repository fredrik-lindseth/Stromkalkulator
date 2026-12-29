"""Nettselskapet er slått sammen med et annet mens HA var av, og lagringen ligger på det gamle navnet.

Filen ligger på disk slik versjoner før 0.55 skrev den, og HAs egen
lagringsbehandler er startet slik den er når HA starter. Den husker hvilke
filer som fantes ved oppstart, så en fil som får nytt navn bak ryggen på den,
finnes ikke før neste omstart.
"""

import json
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from homeassistant import loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import frame
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store, get_internal_store_manager

from custom_components.stromkalkulator.const import CONF_DSO, DOMAIN
from tests_ha._arkivbytte import START, lab
from tests_ha._norgespris_prosessomstart import INNSTILLINGER, _sett_teller
from tests_ha._testpakke import MockConfigEntry

ANLEGG = "fusjonstest"
GAMMEL = f"{DOMAIN}_skiakernett"
NY = f"{DOMAIN}_{ANLEGG}"
LAGRET = {
    "daily_max_power": {"2026-06-01": 5.0},
    "monthly_consumption": {"dag": 100.0, "natt": 50.0},
    "current_month": "2026-06",
    "previous_month_consumption": {"dag": 0.0, "natt": 0.0},
    "previous_month_top_3": {},
    "previous_month_name": None,
}


@pytest.fixture(autouse=True)
def _enable_custom():
    """Bruk en isolert HA med disk, uten conftests implisitte hass_storage-stubb."""


def _skriv(mappe, navn, data):
    (mappe / ".storage").mkdir(exist_ok=True)
    konvolutt = {"version": 1, "minor_version": 1, "key": navn, "data": data}
    (mappe / ".storage" / navn).write_text(json.dumps(konvolutt), encoding="utf-8")


@asynccontextmanager
async def _start(hass):
    hass.data.pop(loader.DATA_CUSTOM_COMPONENTS)
    if hasattr(frame, "async_setup"):
        frame.async_setup(hass)
    await get_internal_store_manager(hass).async_initialize()
    _sett_teller(hass, 1000)
    entry = MockConfigEntry(
        entry_id=ANLEGG,
        domain=DOMAIN,
        version=6,
        data={**INNSTILLINGER, CONF_DSO: "skiakernett", "tariffmodus": "catalog", "har_norgespris": False},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        yield entry
    finally:
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)


async def test_maaneden_foelger_med_til_det_nye_nettselskapet(tmp_path):
    _skriv(tmp_path, GAMMEL, LAGRET)
    async with lab(tmp_path) as (hass, klokke):
        klokke.tidspunkt = START + timedelta(hours=12)
        async with _start(hass) as entry:
            assert entry.state is ConfigEntryState.LOADED
            assert entry.data[CONF_DSO] == "vevig"
            assert entry.runtime_data.data["monthly_consumption_total_kwh"] == 150
            assert ir.async_get(hass).async_get_issue(DOMAIN, "dso_migration_skiakernett_vevig")
            lagret = await Store(hass, 1, NY).async_load()
            assert lagret["monthly_consumption"] == {"dag": 100.0, "natt": 50.0}
    assert not (tmp_path / ".storage" / GAMMEL).exists()


async def test_uten_bekreftet_skriving_beholdes_det_gamle_navnet_og_filen(tmp_path, monkeypatch):
    """Byttes nettselskapet likevel, finner neste forsøk aldri den gamle filen."""
    _skriv(tmp_path, GAMMEL, LAGRET)
    lagre = Store.async_save

    async def taus_feil(store, data):
        if store.key != NY:
            await lagre(store, data)

    async with lab(tmp_path) as (hass, klokke):
        klokke.tidspunkt = START + timedelta(hours=12)
        with monkeypatch.context() as m:
            m.setattr(Store, "async_save", taus_feil)
            async with _start(hass) as entry:
                assert entry.state is ConfigEntryState.SETUP_RETRY
                assert entry.data[CONF_DSO] == "skiakernett"
        assert (tmp_path / ".storage" / GAMMEL).exists()

        assert await hass.config_entries.async_reload(entry.entry_id)
        assert entry.data[CONF_DSO] == "vevig"
        assert entry.runtime_data.data["monthly_consumption_total_kwh"] == 150
        assert await hass.config_entries.async_unload(entry.entry_id)
