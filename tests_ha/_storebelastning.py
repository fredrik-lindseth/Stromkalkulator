"""Mål produksjonens HA Store og en lik kontrollfil uten avtalegrunnlag.

Kjør med .venv-ha-current/bin/python -m tests_ha._storebelastning
Forsøket skriver flere GB til midlertidige filer og rydder opp ved avslutning.
Hver rad gjelder én periode, slik at periodene kan summeres uten dobbelttelling.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import tempfile
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from homeassistant import loader
from homeassistant.helpers import frame
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_test_home_assistant

from custom_components.stromkalkulator import const
from custom_components.stromkalkulator.coordinator import NettleieCoordinator
from tests_ha._norgespris_prosessomstart import EFFEKT, INNSTILLINGER, ROOT, Klokke, _sett_pris

START = datetime.fromisoformat("2026-07-01T00:00:00+02:00")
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


class Maaling:
    """Mål filstørrelse og tid gjennom async_save, også i kontrollen."""

    def __init__(self):
        self.fase = "start"
        self.skrivinger = defaultdict(list)
        self.siste = {}
        self.filer = {}

    async def lagre(self, store, data):
        kontroll = self.filer[store.key]
        varianter = [(store, data), (kontroll, {k: v for k, v in data.items() if k != "avtalegrunnlag"})]
        # Hvert par gir to målinger. Veksle på hvilken fil som kommer først.
        if len(self.skrivinger[self.fase]) % 4:
            varianter.reverse()
        for fil, verdi in varianter:
            start = time.perf_counter_ns()
            await self.opprinnelig(fil, verdi)
            ms = (time.perf_counter_ns() - start) / 1e6
            med = fil is store
            self.skrivinger[self.fase].append((med, Path(fil.path).stat().st_size, ms))
            self.siste[self.fase, med] = (
                sum(sum(v is not None for v in m["timer"]) for m in verdi.get("avtalegrunnlag", {}).values()),
                len(verdi["pris"]["ruter"]),
            )

    def oppsummer(self):
        print("Periode arkiv antall byte_sum byte_siste timer prisruter ms_sum ms_median ms_p95")
        for fase, alle in self.skrivinger.items():
            for med in (True, False):
                rader = [(b, ms) for arkiv, b, ms in alle if arkiv == med]
                tider = [ms for _, ms in rader]
                print(
                    fase,
                    "med" if med else "uten",
                    len(rader),
                    sum(b for b, _ in rader),
                    rader[-1][0],
                    *self.siste[fase, med],
                    round(sum(tider), 2),
                    round(statistics.median(tider), 3),
                    round(statistics.quantiles(tider, n=20)[-1], 3),
                    flush=True,
                )


async def _kjor(hass, klokke):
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
        entries.append(entry)
    maal = Maaling()
    for entry in entries:
        key = entry.runtime_data._store.key
        maal.filer[key] = Store(hass, 1, key.replace("stromkalkulator_", "uten_timearkiv__"))
    maal.opprinnelig = Store.async_save

    async def _lagre(store, data):
        if store.key in maal.filer:
            return await maal.lagre(store, data)
        return await maal.opprinnelig(store, data)

    async def _oppvarming(_self):
        pass

    # Fyll historikken med faktiske timer og kvarterpriser. Ingen IO i forberedelsen.
    timer = (62 - 1) * 24
    with patch.object(NettleieCoordinator, "_save_stored_data", _oppvarming):
        for t in range(timer):
            for kvarter in range(4):
                klokke.tidspunkt = START + timedelta(hours=t, minutes=kvarter * 15 + 2)
                _sett_pris(hass, pris[t * 4 + kvarter])
                for entry in entries:
                    await entry.runtime_data._async_update_data()
            klokke.tidspunkt = START + timedelta(hours=t + 1)
            teller += energi[t]["kwh"]
            _maalere(hass, teller)
            for entry in entries:
                await entry.runtime_data._async_update_data()
    print("Historikk opprettet", klokke.tidspunkt, flush=True)
    with patch.object(Store, "async_save", _lagre):
        maal.fase = "minutt"
        for minutt in range(1, 24 * 60):
            klokke.tidspunkt = START + timedelta(hours=timer, minutes=minutt)
            _sett_pris(hass, pris[timer * 4 + minutt // 15])
            teller += energi[timer + (minutt - 1) // 60]["kwh"] / 60
            _maalere(hass, teller)
            for entry in entries:
                await entry.runtime_data.async_refresh()
        print("Måledøgn ferdig", klokke.tidspunkt, flush=True)
        for kvarter in range(61 * 96):
            maal.fase = "1d" if kvarter < 96 else "2-7d" if kvarter < 7 * 96 else "8-61d"
            klokke.tidspunkt = START + 62 * DAG + timedelta(minutes=kvarter * 15 + 2)
            _sett_pris(hass, pris[62 * 96 + kvarter])
            for entry in entries:
                await entry.runtime_data.async_refresh()
            if kvarter in (95, 7 * 96 - 1, 61 * 96 - 1):
                print("Etter", (kvarter + 1) // 96, "døgn", flush=True)
                maal.oppsummer()
        await hass.async_block_till_done()
    assert len(maal.filer) == 2
    for entry in entries:
        path = Path(entry.runtime_data._store.path)
        faktisk = json.loads(path.read_text())["data"]
        faktisk.pop("avtalegrunnlag")
        assert faktisk == json.loads(Path(maal.filer[path.name].path).read_text())["data"]


async def _main():
    klokke = Klokke()
    klokke.tidspunkt = START
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.object(dt_util, "now", klokke.naa),
        patch("time.time", klokke.timestamp),
    ):
        (Path(temp) / "custom_components").symlink_to(ROOT / "custom_components", target_is_directory=True)
        async with async_test_home_assistant(config_dir=temp) as hass:
            hass.data.pop(loader.DATA_CUSTOM_COMPONENTS)
            if hasattr(frame, "async_setup"):
                frame.async_setup(hass)
            await hass.config.async_update(time_zone="Europe/Oslo")
            try:
                await _kjor(hass, klokke)
            finally:
                await hass.async_stop()


if __name__ == "__main__":
    asyncio.run(_main())
