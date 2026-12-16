"""Kjør en målerserie på disk og avbryt en egen prosess under døgnskifte."""

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_test_home_assistant

from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.coordinator import NettleieCoordinator
from tests_ha._norgespris_prosessomstart import EFFEKT, ENERGI, INNSTILLINGER, Klokke, _sett_pris

START = datetime(2026, 6, 1, 21, tzinfo=UTC)  # 23.00 i Oslo
MIDNATT = START + timedelta(days=1, hours=1)
ANLEGG = "arkivtest"
HOVEDFIL = f"{DOMAIN}_{ANLEGG}"
AVBRUTT = 77


@asynccontextmanager
async def lab(mappe):
    klokke = Klokke()
    klokke.tidspunkt = START
    with patch.object(dt_util, "now", klokke.naa), patch("time.time", klokke.timestamp):
        async with async_test_home_assistant(config_dir=str(mappe)) as hass:
            await hass.config.async_update(time_zone="Europe/Oslo")
            hass.states.async_set(EFFEKT, "1000", {"unit_of_measurement": "W"})
            _sett_pris(hass, 1.20)
            try:
                yield hass, klokke
            finally:
                await hass.async_stop()


def ny(hass, anlegg=ANLEGG, *, norgespris=True):
    entry = MockConfigEntry(
        entry_id=anlegg,
        domain=DOMAIN,
        version=6,
        data={**INNSTILLINGER, "tariffmodus": "catalog", "har_norgespris": norgespris},
    )
    return NettleieCoordinator(hass, entry)


async def maal(coord, klokke, tid, stand):
    klokke.tidspunkt = tid
    coord.hass.states.async_set(
        ENERGI,
        str(stand),
        {"unit_of_measurement": "kWh", "state_class": "total_increasing"},
        force_update=True,
    )
    return await coord._async_update_data()


async def foer_bytte(coord, klokke):
    """1 kWh før første midnatt. Neste kWh kommer først ved andre midnatt."""
    for dag, stand in enumerate((100, 101)):
        start = START + timedelta(days=dag)
        await maal(coord, klokke, start, stand)
        for minutt in (2, 17, 32, 47):
            klokke.tidspunkt = start + timedelta(minutes=minutt)
            await coord._async_update_data()
        if dag == 0:
            await maal(coord, klokke, start + timedelta(hours=1), 101)


async def _avbryt(mappe, fase):
    async with lab(mappe) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        lagre = Store.async_save

        async def skriv(store, data):
            if not store.key.startswith(HOVEDFIL):
                return await lagre(store, data)
            navn = "hovedfil" if store.key == HOVEDFIL else "arkiv"
            if fase == f"foer_{navn}":
                os._exit(AVBRUTT)
            await lagre(store, data)
            if fase == f"etter_{navn}":
                os._exit(AVBRUTT)

        with patch.object(Store, "async_save", skriv):
            await maal(coord, klokke, MIDNATT, 102)
        raise AssertionError(f"Kom aldri til {fase}")


if __name__ == "__main__":
    asyncio.run(_avbryt(*sys.argv[1:]))
