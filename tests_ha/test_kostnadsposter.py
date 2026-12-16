"""Kostnadspostene følger avregningen ved prishull, avtaleendring og omstart."""

from datetime import timedelta

import pytest
from homeassistant.helpers.storage import Store

from custom_components.stromkalkulator import panel
from custom_components.stromkalkulator.const import DOMAIN
from tests_ha.test_panel import med_frontend as med_frontend
from tests_ha.test_panel_faktura import START, registrer
from tests_ha.test_to_entries import _energi, _last


@pytest.mark.parametrize("norgespris", [False, True])
async def test_prishull_og_gjenoppretting(hass, med_frontend, freezer, norgespris):
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    if norgespris:
        await registrer(hass, entry)
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.tick(timedelta(minutes=5))
    _energi(hass, "bolig", 104)
    await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    for p in d["kostnadsposter"].values():
        assert p["kwh_uten_pris"] == 4 and p["aapen_time"]
        assert p["nettleie_foer_stotte_kr"] > 0
        assert not p["forbehold"]["nettleie"]
        assert "aapen_time" in p["forbehold"]["norgespris"]
        if norgespris:
            assert not p["forbehold"]["kraft"]
            assert p["kraft_kr"] == 2
            assert p["total_kr"] == pytest.approx(2 + p["nettleie_foer_stotte_kr"], abs=0.005)
        else:
            assert p["kraft_kr"] is p["total_kr"] is None
    hass.states.async_set("sensor.bolig_spot", "1.20", {"unit_of_measurement": "NOK/kWh"})
    for minutt in (7, 17, 32, 47):
        freezer.move_to(START + timedelta(minutes=minutt))
        await entry.runtime_data.async_refresh()
        if minutt == 17:
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert panel._anlegg(entry)["kostnadsposter"]["dag"]["kwh_delvis_pris"] == 4
    d = panel._anlegg(entry)
    assert d["komplett"] and d["dagens_komplett"]
    assert d["foerste_maaling"] == "2026-06-01T00:00:00+02:00"
    for p in d["kostnadsposter"].values():
        assert p["kwh_uten_pris"] == p["kwh_delvis_pris"] == p["kwh_estimert"] == 0
        assert p["stromstotte_kr"] == pytest.approx(0 if norgespris else 1.935)
        assert p["kraft_kr"] == pytest.approx(2 if norgespris else 4.065)
        assert p["total_kr"] == pytest.approx(
            p["kraft_kr"] + p["energiledd_kr"] + p["fastledd_kr"], abs=0.005
        )
        assert not any(p["forbehold"].values())
    if not norgespris:
        await registrer(hass, entry)
        for p in panel._anlegg(entry)["kostnadsposter"].values():
            assert p["stromstotte_kr"] == 0
            assert p["kraft_kr"] == 2


async def test_dagskostnad_uten_gamle_prishull(hass, med_frontend, freezer):
    freezer.move_to(START + timedelta(hours=23))
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.move_to(START + timedelta(days=1))
    _energi(hass, "bolig", 101)
    await entry.runtime_data.async_refresh()
    hass.states.async_set("sensor.bolig_spot", "1.20", {"unit_of_measurement": "NOK/kWh"})
    for minutt in (2, 17, 32, 47):
        freezer.move_to(START + timedelta(days=1, minutes=minutt))
        await entry.runtime_data.async_refresh()
    freezer.move_to(START + timedelta(days=1, hours=1))
    _energi(hass, "bolig", 103)
    await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    assert d["dagens_komplett"] and not d["komplett"]
    dag = d["kostnadsposter"]["dag"]
    maaned = d["kostnadsposter"]["maaned"]
    assert dag["kwh"] == 2 and maaned["kwh"] == 3
    assert dag["kwh_uten_pris"] == 0 and maaned["kwh_uten_pris"] == 1
    assert "mangler_pris" in maaned["forbehold"]["kraft"]
    assert "mangler_pris" not in maaned["forbehold"]["nettleie"]
    assert not any(dag["forbehold"].values())

    # En eldre lagringsfil har dagens sum, men mangler postene.
    assert await hass.config_entries.async_unload(entry.entry_id)
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    lagret = await store.async_load()
    del lagret["dagsposter"]
    await store.async_save(lagret)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    eldre = panel._anlegg(entry)["kostnadsposter"]["dag"]
    assert eldre["total_kr"] == dag["total_kr"]
    assert eldre["kraft_kr"] is eldre["energiledd_kr"] is eldre["kwh_estimert"] is None
    assert "ukjent" in eldre["forbehold"]["kraft"]


async def test_effektberegning_med_forkastet_vindu_og_omstart(hass, med_frontend, freezer):
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "energy_sensor": None})
    await hass.async_block_till_done()
    for minutt in (2, 7, 12, 17, 22, 32, 37, 42, 47, 52, 57, 60):
        freezer.move_to(START + timedelta(minutes=minutt))
        await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    assert not d["komplett"] and not d["dagens_komplett"]
    for p in d["kostnadsposter"].values():
        assert p["kwh_estimert"] == pytest.approx(1.25)
        assert p["kwh"] == pytest.approx(1.25)
        for felt in ("kraft", "nettleie", "stromstotte", "norgespris"):
            assert set(p["forbehold"][felt]) == {"estimert", "maalehull"}
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert panel._anlegg(entry)["kostnadsposter"] == d["kostnadsposter"]
    freezer.move_to(START + timedelta(days=30))
    await entry.runtime_data.async_refresh()
    juli = panel._anlegg(entry)
    assert juli["forrige_dekning"]["kwh_estimert"] == pytest.approx(1.25)
    assert juli["kostnadsposter"]["maaned"]["kwh_estimert"] == 0
    assert juli["kostnadsposter"]["dag"]["kwh_estimert"] == 0


async def test_forsinket_dagsmaaling_og_aapen_time_uten_pris(hass, med_frontend, freezer):
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    for minutt in (2, 17, 32, 47, 60):
        freezer.move_to(START + timedelta(minutes=minutt))
        await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    assert not d["dagens_komplett"]
    assert "maalehull" in d["kostnadsposter"]["dag"]["forbehold"]["nettleie"]

    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.move_to(START + timedelta(minutes=65))
    _energi(hass, "bolig", 106.5)
    await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    assert not d["dagens_komplett"] and not d["komplett"]
    for p in d["kostnadsposter"].values():
        assert p["total_kr"] > 0
        assert p["kwh_uten_pris"] == pytest.approx(0.5)
        assert p["forbehold"]["kraft"] == ["aapen_time"]
        assert not p["forbehold"]["nettleie"]

    hass.states.async_set("sensor.bolig_spot", "1.20", {"unit_of_measurement": "NOK/kWh"})
    freezer.tick(timedelta(minutes=1))
    await entry.runtime_data.async_refresh()
    d = panel._anlegg(entry)
    assert d["dagens_komplett"] and d["komplett"]
    for p in d["kostnadsposter"].values():
        assert p["kwh_uten_pris"] == 0
        assert p["kwh_delvis_pris"] == pytest.approx(0.5)
        assert p["forbehold"]["kraft"] == ["aapen_time"]

    c = entry.runtime_data
    c.async_set_updated_data({**c.data, "fastledd_ukjent": True})
    for p in panel._anlegg(entry)["kostnadsposter"].values():
        assert p["kraft_kr"] > 0
        assert p["total_kr"] is p["fastledd_kr"] is None
        assert p["forbehold"]["nettleie"] == ["mangler_fastledd"]
