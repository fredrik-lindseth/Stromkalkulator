"""Avgiftene i varselet om egendefinert energiledd følger året uten omstart.

HAs egen planlegger kjører den daglige vakten fem over midnatt i HAs tidssone.
Satsen velges etter norsk dato. Med HA i en annen tidssone kommer teksten
derfor først ved vakten etter norsk midnatt, og aldri før.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from homeassistant.helpers import issue_registry as ir

from custom_components.stromkalkulator.const import DOMAIN, EGENDEFINERT_ISSUE_PREFIX
from tests_ha._testpakke import MockConfigEntry, async_fire_time_changed

OSLO = ZoneInfo("Europe/Oslo")
MIDNATT = datetime(2027, 1, 1, tzinfo=OSLO)


@pytest.mark.parametrize("ignorert", [False, True])
@pytest.mark.parametrize("sone", ["Europe/Oslo", "UTC", "America/Los_Angeles", "Pacific/Auckland"])
async def test_varselteksten_bytter_avgift_ved_norsk_nyttaar(hass, freezer, sone, ignorert):
    freezer.move_to(MIDNATT - timedelta(hours=13))
    await hass.config.async_update(time_zone=sone)
    hass.states.async_set("sensor.effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            "tso": "custom",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "manual",
            "energiledd_dag": 0.30,
            "energiledd_natt": 0.15,
            "power_sensor": "sensor.effekt",
            "spot_price_sensor": "sensor.pris",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    issue_id = f"{EGENDEFINERT_ISSUE_PREFIX}{entry.entry_id}"
    registeret = ir.async_get(hass)

    def avgifter():
        return registeret.async_get_issue(DOMAIN, issue_id).translation_placeholders["avgifter"]

    async def tikk(tid):
        freezer.move_to(tid)
        async_fire_time_changed(hass, tid)
        await hass.async_block_till_done()

    assert avgifter() == "8,13"
    if ignorert:
        registeret.async_ignore(DOMAIN, issue_id, True)

    vakt = datetime(2027, 1, 1, 0, 5, tzinfo=ZoneInfo(sone))
    if vakt < MIDNATT:
        await tikk(vakt)
    await tikk(MIDNATT - timedelta(seconds=30))
    assert avgifter() == "8,13"

    while vakt < MIDNATT:
        vakt += timedelta(days=1)
    await tikk(vakt)
    assert avgifter() == "8,32"
    assert entry.runtime_data is coordinator
    assert (registeret.async_get_issue(DOMAIN, issue_id).dismissed_version is not None) is ignorert
    assert await hass.config_entries.async_unload(entry.entry_id)
