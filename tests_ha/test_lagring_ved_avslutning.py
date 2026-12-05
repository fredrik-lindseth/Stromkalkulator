"""Lagring ved unload og ved stopp, gjennom ekte HA.

Pollen lagrer bare når boken har fått noe nytt som ikke kan regnes ut igjen.
En ny prøve i en prisrute som alt har en, er ikke det, så den ligger bare i
minnet til neste lagring. Ved en ordnet avslutning skal den likevel med.
"""

from datetime import datetime

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers.storage import Store
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.stromkalkulator.const import DOMAIN

ENERGI_ATTRS = {"unit_of_measurement": "kWh", "state_class": "total_increasing"}


async def _oppsett(hass, freezer) -> MockConfigEntry:
    freezer.move_to("2026-06-15T10:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set("sensor.lagring_effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.lagring_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    # Telleren står stille, som en HAN-måler mellom to timemeldinger.
    hass.states.async_set("sensor.lagring_energi", "9000", ENERGI_ATTRS)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "har_norgespris": True,
            "power_sensor": "sensor.lagring_effekt",
            "spot_price_sensor": "sensor.lagring_pris",
            "energy_sensor": "sensor.lagring_energi",
            "spotpris_inkl_mva": False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _poll(hass, freezer, kl: str) -> None:
    tid = datetime.fromisoformat(kl)
    freezer.move_to(tid)
    async_fire_time_changed(hass, tid)
    await hass.async_block_till_done()


async def _sist_lagret(hass, entry) -> datetime:
    lagret = await Store(hass, 1, f"{DOMAIN}_{entry.entry_id}").async_load()
    return datetime.fromisoformat(lagret["last_update"])


async def test_unload_lagrer_siste_poll(hass, freezer):
    entry = await _oppsett(hass, freezer)
    # 12:01 gir ruten 12:00 sin første godkjente prøve, og den lagres.
    await _poll(hass, freezer, "2026-06-15T10:01:00+00:00")
    assert await _sist_lagret(hass, entry) == datetime.fromisoformat("2026-06-15T10:01:00+00:00")
    # 12:02 er bare en ny prøve i samme rute. Den lagres ikke av pollen.
    await _poll(hass, freezer, "2026-06-15T10:02:00+00:00")
    assert await _sist_lagret(hass, entry) == datetime.fromisoformat("2026-06-15T10:01:00+00:00")

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert await _sist_lagret(hass, entry) == datetime.fromisoformat("2026-06-15T10:02:00+00:00")


async def test_stopp_lagrer_siste_poll(hass, freezer):
    entry = await _oppsett(hass, freezer)
    await _poll(hass, freezer, "2026-06-15T10:01:00+00:00")
    await _poll(hass, freezer, "2026-06-15T10:02:00+00:00")
    assert await _sist_lagret(hass, entry) == datetime.fromisoformat("2026-06-15T10:01:00+00:00")

    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()

    assert await _sist_lagret(hass, entry) == datetime.fromisoformat("2026-06-15T10:02:00+00:00")
