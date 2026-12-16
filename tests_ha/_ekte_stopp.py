"""Lagre siste poll gjennom HAs virkelige sluttfase og les fra disk i ny prosess."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant import loader
from homeassistant.core import CoreState
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import frame
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_test_home_assistant

from custom_components.stromkalkulator import _stopp_satsvakt
from custom_components.stromkalkulator.const import DOMAIN
from tests_ha._norgespris_prosessomstart import (
    EFFEKT,
    INNSTILLINGER,
    Klokke,
    _poll,
    _sett_pris,
    _sett_teller,
)

START = datetime(2026, 6, 15, 10, tzinfo=UTC)
MAALT = START + timedelta(minutes=1)
SISTE_POLL = START + timedelta(minutes=2)


def _les(mappe, siste):
    (fil,) = (mappe / ".storage").glob("stromkalkulator_*")
    data = json.loads(fil.read_text())["data"]
    assert datetime.fromisoformat(data["last_update"]) == siste
    assert datetime.fromisoformat(data["pris"]["ruter"][-1]["polltid"]) == siste
    assert datetime.fromisoformat(data["sist_observert"]["observed_at"]) == MAALT
    assert data["sist_observert"]["value_kwh"] == 1001.25
    assert data["monthly_consumption"] == {"dag": 1.25, "natt": 0.0}


def _forbruk(hass, entry):
    sensor = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_maanedlig_forbruk_total"
    )
    return float(hass.states.get(sensor).state)


async def test_prosessfase():
    mappe = Path(os.environ["STROMKALKULATOR_TEST_PROSESSMAPPE"])
    omstart = os.environ["STROMKALKULATOR_TEST_PROSESSFASE"] == "omstart"
    klokke = Klokke()
    klokke.tidspunkt = SISTE_POLL if omstart else START
    with patch.object(dt_util, "now", klokke.naa), patch("time.time", klokke.timestamp):
        async with async_test_home_assistant(config_dir=str(mappe)) as hass:
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS)
            if hasattr(frame, "async_setup"):
                frame.async_setup(hass)
            await hass.config.async_update(time_zone="Europe/Oslo")
            hass.states.async_set(EFFEKT, "1000", {"unit_of_measurement": "W"})
            _sett_pris(hass, 0.8)
            _sett_teller(hass, 1001.25 if omstart else 1000.0)
            if omstart:
                await hass.config_entries.async_initialize()
                (entry,) = hass.config_entries.async_entries(DOMAIN)
                assert await hass.config_entries.async_setup(entry.entry_id)
                await hass.async_block_till_done()
                assert _forbruk(hass, entry) == 1.25
                klokke.tidspunkt += timedelta(minutes=1)
                _sett_teller(hass, 1001.75)
                await _poll(hass, entry)
                assert _forbruk(hass, entry) == 1.75
            else:
                entry = MockConfigEntry(
                    domain=DOMAIN, version=6, data={**INNSTILLINGER, "tariffmodus": "catalog"}
                )
                await hass.config_entries.async_add(entry)
                await hass.async_block_till_done()
                klokke.tidspunkt = MAALT
                _sett_teller(hass, 1001.25)
                await _poll(hass, entry)
                assert _forbruk(hass, entry) == 1.25
                # Lik pris og ingen ny målerstand. Bare stopplytteren kan
                # få med polltidspunktet fra denne siste avlesningen.
                klokke.tidspunkt = SISTE_POLL
                await _poll(hass, entry)
                _les(mappe, MAALT)
            assert hass.state is CoreState.running
            await hass.async_stop()
            assert hass.state is CoreState.stopped

            if not omstart:
                _les(mappe, SISTE_POLL)
            # HA laster ikke ut entryet ved stopp. Rydd testløkkas gjenstående
            # timere uten å utløse integrasjonens ekstra lagring ved unload.
            _stopp_satsvakt(hass)
            await DataUpdateCoordinator.async_shutdown(entry.runtime_data)
