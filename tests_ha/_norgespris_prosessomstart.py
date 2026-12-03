"""Norgespris etter ny HA-prosess med ekte disklagring."""

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import pytest
from homeassistant import loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import frame
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_test_home_assistant,
)

from custom_components.stromkalkulator import const
from custom_components.stromkalkulator.config_flow import CONF_NORGESPRIS_STARTVALG
from custom_components.stromkalkulator.sensor import AkkumulertKostnadSensor

ROOT = Path(__file__).resolve().parents[1]
ENERGI = "sensor.prosess_energi"
EFFEKT = "sensor.prosess_effekt"
SPOT = "sensor.prosess_spotpris"
INNSTILLINGER = {
    "tso": "bkk",
    "boligtype": "bolig",
    "avgiftssone": "standard",
    "power_sensor": EFFEKT,
    "spot_price_sensor": SPOT,
    "energy_sensor": ENERGI,
    "spotpris_inkl_mva": False,
}
START = datetime(2026, 12, 31, 23, tzinfo=UTC)
BEKREFTELSE = START + timedelta(days=5)
TELLERSTART = 10000.0
FASTPRIS = 0.60
TERSKEL = 0.77


@dataclass(frozen=True)
class MaltTime:
    kwh: float
    kvarter: tuple[float, ...]


def _timer():
    fixturer = ROOT / "tests/fixtures"
    elhub = json.loads((fixturer / "elhub_juni_2026.json").read_text())["hours"]
    priser = json.loads((fixturer / "final_pris_juni_2026.json").read_text())["hours"]
    # Fra 6. juni kl. 16. De to første timene ligger på hver sin side av støtteterskelen.
    start = 5 * 24 + 16
    timer = []
    for energi, pris in zip(elhub[start : start + 3], priser[start : start + 3], strict=True):
        assert energi["start_local"] == pris["start_local"]
        assert len(pris["kvarter"]) == 4
        timer.append(MaltTime(energi["kwh"], tuple(pris["kvarter"])))
    assert len(timer) == 3
    assert mean(timer[0].kvarter) < TERSKEL < mean(timer[1].kvarter)
    return timer


def _sett_teller(hass, teller):
    hass.states.async_set(
        ENERGI, str(teller), {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
    )


def _sett_pris(hass, pris):
    hass.states.async_set(SPOT, str(pris), {"unit_of_measurement": "NOK/kWh"})


async def _poll(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def _spill_time(hass, entry, klokke, start, teller, rad):
    for kvarter, pris in enumerate(rad.kvarter):
        tidspunkt = start + timedelta(minutes=kvarter * 15 + 2)
        klokke.tidspunkt = tidspunkt
        _sett_pris(hass, pris)
        await _poll(hass, entry)

        tidspunkt = start + timedelta(minutes=(kvarter + 1) * 15)
        klokke.tidspunkt = tidspunkt
        teller += rad.kwh / 4
        _sett_teller(hass, teller)
        await _poll(hass, entry)
    return teller


def _sjekk_belop(hass, entry, timer, *, aktiv):
    def sensor(suffiks):
        entity_id = er.async_get(hass).async_get_entity_id(
            "sensor", const.DOMAIN, f"{entry.entry_id}_{suffiks}"
        )
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        return state

    kwh = sum(rad.kwh for rad in timer)
    spotkostnad = sum(rad.kwh * mean(rad.kvarter) for rad in timer) * 1.25
    stotte = sum(rad.kwh * max(0.0, mean(rad.kvarter) - TERSKEL) for rad in timer) * 0.90 * 1.25
    fastkostnad = kwh * FASTPRIS * 1.25

    assert float(sensor("maanedlig_forbruk_total").state) == pytest.approx(kwh, abs=0.001)
    assert sensor("akkumulert_kostnad").attributes["strompris_kr"] == pytest.approx(
        fastkostnad if aktiv else spotkostnad - stotte, abs=0.01
    )
    assert sensor("maanedlig_total").attributes["stromstotte_kr"] == pytest.approx(
        0.0 if aktiv else stotte, abs=0.01
    )
    assert float(sensor("maanedlig_norgespris_kompensasjon").state) == pytest.approx(
        fastkostnad - spotkostnad, abs=0.01
    )


async def _bekreft(hass, entry):
    manager = hass.config_entries.options
    skjema = await manager.async_init(entry.entry_id)
    resultat = await manager.async_configure(
        skjema["flow_id"], user_input={**INNSTILLINGER, CONF_NORGESPRIS_STARTVALG: "fra_nyttaar"}
    )
    assert resultat["type"] == "create_entry"
    await hass.async_block_till_done()


async def _kjor_prosess(fase, mappe, klokke):
    const._NORGESPRIS_EKS_MVA_PER_AAR[2027] = FASTPRIS
    const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR[2027] = TERSKEL
    AkkumulertKostnadSensor._attr_entity_registry_enabled_default = True
    timer = _timer()
    oppstart, avspilte = {
        "bokfor": (START, []),
        "bekreft": (BEKREFTELSE, timer[:2]),
        "kontroller": (BEKREFTELSE + timedelta(hours=1), timer),
    }[fase]
    klokke.tidspunkt = oppstart

    # Standalone bruker produksjonens Store. Pytest-fixturen hass_storage lastes aldri.
    async with async_test_home_assistant(config_dir=str(mappe)) as hass:
        hass.data.pop(loader.DATA_CUSTOM_COMPONENTS)
        if hasattr(frame, "async_setup"):
            frame.async_setup(hass)
        await hass.config.async_update(time_zone="Europe/Oslo")
        teller = TELLERSTART + sum(rad.kwh for rad in avspilte)
        _sett_teller(hass, teller)
        _sett_pris(hass, timer[0].kvarter[0])
        hass.states.async_set(EFFEKT, "1000", {"unit_of_measurement": "W"})
        try:
            if fase == "bokfor":
                entry = MockConfigEntry(
                    domain=const.DOMAIN, version=5, data={**INNSTILLINGER, "har_norgespris": True}
                )
                await hass.config_entries.async_add(entry)
                await hass.async_block_till_done()
                for indeks, rad in enumerate(timer[:2]):
                    teller = await _spill_time(
                        hass, entry, klokke, START + timedelta(hours=indeks), teller, rad
                    )
                _sjekk_belop(hass, entry, timer[:2], aktiv=False)
            else:
                await hass.config_entries.async_initialize()
                (entry,) = hass.config_entries.async_entries(const.DOMAIN)
                assert await hass.config_entries.async_setup(entry.entry_id)
                await hass.async_block_till_done()
                if fase == "bekreft":
                    _sjekk_belop(hass, entry, timer[:2], aktiv=False)
                    await _bekreft(hass, entry)
                    _sjekk_belop(hass, entry, timer[:2], aktiv=True)
                    await _spill_time(hass, entry, klokke, BEKREFTELSE, teller, timer[2])
                _sjekk_belop(hass, entry, timer, aktiv=True)
        finally:
            for entry in hass.config_entries.async_entries(const.DOMAIN):
                if entry.state is ConfigEntryState.LOADED:
                    await hass.config_entries.async_unload(entry.entry_id)
            await hass.async_stop(force=True)


class Klokke:
    tidspunkt = START

    def naa(self, tidssone=None):
        return self.tidspunkt.astimezone(tidssone or dt_util.get_default_time_zone())

    def timestamp(self):
        return self.tidspunkt.timestamp()


async def test_prosessfase():
    fase = os.environ["STROMKALKULATOR_TEST_PROSESSFASE"]
    mappe = Path(os.environ["STROMKALKULATOR_TEST_PROSESSMAPPE"])
    klokke = Klokke()
    # Styr veggklokken for state timestamps, oppgjørsdato og options-flow.
    # Løkka og HA Store beholder sin monotone systemklokke.
    with patch.object(dt_util, "now", klokke.naa), patch("time.time", klokke.timestamp):
        await _kjor_prosess(fase, mappe, klokke)
