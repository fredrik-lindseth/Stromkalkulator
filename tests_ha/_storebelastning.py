"""Mål hele lagringsvolumet på disk for to anlegg, én serie per periode.

Kjør med .venv-ha-current/bin/python -m tests_ha._storebelastning
Velg én serie med -k august, -k januar eller -k februar. Sammenlign antall
hovedlagringer og kontrollsummen for alle gjenleste hovedfiler mellom versjoner.
Forsøket skriver flere GB til midlertidige filer og rydder opp ved avslutning.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import orjson
import pytest
from homeassistant import loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import frame
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_test_home_assistant

from custom_components.stromkalkulator import const
from custom_components.stromkalkulator.coordinator import NettleieCoordinator
from tests_ha._norgespris_prosessomstart import EFFEKT, INNSTILLINGER, ROOT, Klokke, _sett_pris

DAG = timedelta(days=1)


def _serie(navn, maaneder):
    return [
        time
        for maaned in maaneder.split()
        for time in json.loads((ROOT / "tests/fixtures" / f"{navn}_{maaned}_2026.json").read_text())["hours"]
    ]


def _maalere(hass, teller):
    for i in range(2):
        hass.states.async_set(
            f"sensor.maaler_{i}",
            str(teller + i * 10000),
            {"unit_of_measurement": "kWh", "state_class": "total_increasing"},
        )


def _les(fil):
    return orjson.loads(Path(fil).read_bytes())["data"]


def _tid(tider, andel):
    if not tider:
        return 0
    sortert = sorted(tider)
    return round(sortert[int(andel * (len(tider) - 1))], 3)


class Maaling:
    """Tell alle Store-skrivinger. Gjenlesing fra disk skjer utenfor tidtakingen."""

    def __init__(self, entries):
        self.fase = "minutt"
        self.skrivinger = defaultdict(list)
        self.kontroll = defaultdict(hashlib.sha256)
        self.hoved = {e.runtime_data._store.key: e for e in entries}
        self.arkiv = {f"{key}_avtale_{plass}" for key in self.hoved for plass in ("a", "b")}
        self.opprinnelig = Store.async_save

    async def lagre(self, store, data):
        hoved = store.key in self.hoved
        start = time.perf_counter_ns()
        await self.opprinnelig(store, data)
        ms = (time.perf_counter_ns() - start) / 1e6
        if not hoved and store.key not in self.arkiv:
            assert not store.key.startswith(f"{const.DOMAIN}_"), store.key
            return
        self.skrivinger[self.fase].append((hoved, Path(store.path).stat().st_size, ms))
        if hoved:
            lest = _les(store.path)
            assert lest == orjson.loads(orjson.dumps(data))
            if "timearkiv" in lest:
                from custom_components.stromkalkulator.timearkiv import samle

                plass = lest["timearkiv"]["plass"]
                arkiv = _les(f"{store.path}_avtale_{plass}")
                lest = samle(lest, arkiv, self.hoved[store.key].entry_id)
            self.kontroll[self.fase].update(orjson.dumps(lest, option=orjson.OPT_SORT_KEYS))

    def oppsummer(self):
        for fase, alle in self.skrivinger.items():
            byte = sum(b for _, b, _ in alle)
            print(f"{fase} {byte} byte {self.kontroll[fase].hexdigest()}", flush=True)
            for hoved, navn in ((True, "hoved"), (False, "arkiv")):
                rader = [(b, ms) for h, b, ms in alle if h == hoved]
                tider = [ms for _, ms in rader]
                print(
                    fase,
                    navn,
                    len(rader),
                    sum(b for b, _ in rader),
                    round(sum(tider), 3),
                    round(statistics.median(tider), 3) if tider else 0,
                    _tid(tider, 0.95),
                    _tid(tider, 1),
                    flush=True,
                )


async def _kjor(hass, klokke, dager, uten_maaler):
    # Bruk samme reelle målinger og priser på ulike kalenderdatoer for å
    # måle den ekstra januarhistorikken separat fra sommerserien.
    start = klokke.tidspunkt
    energi = _serie("elhub", "juli august")
    pris = [
        p for time in _serie("final_pris", "juli august september oktober november") for p in time["kvarter"]
    ]
    teller = 10000.0
    _maalere(hass, teller)
    _sett_pris(hass, pris[0])
    hass.states.async_set(EFFEKT, "1000", {"unit_of_measurement": "W"})
    entries = []
    for i in range(2):
        data = {**INNSTILLINGER, "energy_sensor": f"sensor.maaler_{i}", "tariffmodus": "catalog"}
        entry = MockConfigEntry(domain=const.DOMAIN, version=6, data=data)
        await hass.config_entries.async_add(entry)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.LOADED
        entries.append(entry)
    maal = Maaling(entries)

    async def _lagre(store, data):
        await maal.lagre(store, data)

    async def _oppvarming(_self):
        pass

    # Fyll historikken uten filskrivinger. Første arkiv må telle i måledøgnet.
    timer = (dager - 1) * 24
    with patch.object(NettleieCoordinator, "_save_stored_data", _oppvarming):
        for t in range(timer):
            for kvarter in range(4):
                klokke.tidspunkt = start + timedelta(hours=t, minutes=kvarter * 15 + 2)
                _sett_pris(hass, pris[t * 4 + kvarter])
                for entry in entries:
                    await entry.runtime_data._async_update_data()
            klokke.tidspunkt = start + timedelta(hours=t + 1)
            teller += energi[t]["kwh"]
            _maalere(hass, teller)
            for entry in entries:
                await entry.runtime_data._async_update_data()
    print("Historikk opprettet", klokke.tidspunkt, flush=True)
    with patch.object(Store, "async_save", _lagre):
        for minutt in range(1, 24 * 60):
            klokke.tidspunkt = start + timedelta(hours=timer, minutes=minutt)
            _sett_pris(hass, pris[timer * 4 + minutt // 15])
            teller += energi[timer + (minutt - 1) // 60]["kwh"] / 60
            _maalere(hass, teller)
            for entry in entries:
                await entry.runtime_data.async_refresh()
        print("Måledøgn ferdig", klokke.tidspunkt, flush=True)
        for kvarter in range(uten_maaler * 96):
            maal.fase = "1d" if kvarter < 96 else "2-7d" if kvarter < 7 * 96 else "8-61d"
            klokke.tidspunkt = start + dager * DAG + timedelta(minutes=kvarter * 15 + 2)
            _sett_pris(hass, pris[dager * 96 + kvarter])
            for entry in entries:
                await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
    print("Periode fil antall byte_sum ms_sum ms_median ms_p95 ms_maks")
    maal.oppsummer()
    assert sum(h for h, _, _ in maal.skrivinger["minutt"]) == 2 * (24 * 60 - 1)


@pytest.fixture(autouse=True)
def _uten_debuglogging():
    """Unngå at målingen skriver hele historikken en ekstra gang til testloggen."""
    tidligere = logging.root.manager.disable
    logging.disable(logging.INFO)
    try:
        yield
    finally:
        logging.disable(tidligere)


@pytest.mark.parametrize(
    ("start", "dager", "uten_maaler"),
    [
        pytest.param("2026-07-01T00:00:00+02:00", 62, 61, id="august"),
        pytest.param("2026-12-01T00:00:00+01:00", 62, 0, id="januar"),
        pytest.param("2027-01-01T00:00:00+01:00", 59, 0, id="februar"),
    ],
)
async def test_skrivevolum(tmp_path, start, dager, uten_maaler):
    klokke = Klokke()
    klokke.tidspunkt = datetime.fromisoformat(start)
    with patch.object(dt_util, "now", klokke.naa), patch("time.time", klokke.timestamp):
        (tmp_path / "custom_components").symlink_to(ROOT / "custom_components", target_is_directory=True)
        async with async_test_home_assistant(config_dir=str(tmp_path)) as hass:
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS)
            if hasattr(frame, "async_setup"):
                frame.async_setup(hass)
            await hass.config.async_update(time_zone="Europe/Oslo")
            try:
                await _kjor(hass, klokke, dager, uten_maaler)
            finally:
                for entry in hass.config_entries.async_entries(const.DOMAIN):
                    if entry.state is ConfigEntryState.LOADED:
                        await hass.config_entries.async_unload(entry.entry_id)
                await hass.async_stop(force=True)


if __name__ == "__main__":
    # Bruk pytest som i de øvrige prosesstestene. Standard hass-fixture
    # simulerer lagringen og kan ikke brukes i en måling av faktiske filer.
    args = ["--noconftest", "-o", "asyncio_mode=auto", "-s", __file__, *sys.argv[1:]]
    os.execv(sys.executable, [sys.executable, "-m", "pytest", *args])
