"""Publiser ikke en komplett historisk regning uten det historiske fastleddet."""

from datetime import datetime

from homeassistant.const import STATE_UNKNOWN
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.dso import DSO_LIST, TARIFFELT


async def test_manglende_historisk_aarsgrunnlag_gir_unknown_nettleie(hass):
    hass.states.async_set("sensor.arkiv_power", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.arkiv_spot", "1", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "fjellnett",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.arkiv_power",
            "spot_price_sensor": "sensor.arkiv_spot",
            "spotpris_inkl_mva": False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    nettleie = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_forrige_maaned_nettleie")
    coordinator = entry.runtime_data
    data = {
        **coordinator.data,
        "previous_month_name": "juni 2026",
        "previous_month_bokforte_kroner": True,
        "previous_month_energiledd_dag_kr": 130,
        "previous_month_kapasitetsledd": 415,
        "previous_month_fastledd_grunnlag_bekreftet": True,
    }
    coordinator.async_set_updated_data(data)
    await hass.async_block_till_done()
    assert hass.states.get(nettleie).state != STATE_UNKNOWN
    coordinator.async_set_updated_data({**data, "previous_month_fastledd_grunnlag_bekreftet": False})
    await hass.async_block_till_done()
    state = hass.states.get(nettleie)
    assert state.state == STATE_UNKNOWN
    assert state.attributes["fastledd_grunnlag_bekreftet"] is False
    assert "kapasitetsledd_kr" not in state.attributes


async def test_fastledd_med_ore_publiseres_uten_helkroneavrunding(hass):
    hass.states.async_set("sensor.ore_power", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.ore_spot", "1", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "custom",
            "tariffmodus": "manual",
            "power_sensor": "sensor.ore_power",
            "spot_price_sensor": "sensor.ore_spot",
            "spotpris_inkl_mva": False,
            "egendefinert_kapasitetstrinn": "5:623,70,50:2062.50",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    kapasitet = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_kapasitetstrinn")
    coordinator = entry.runtime_data
    assert coordinator.data["kapasitetsledd"] == 623.70
    assert float(hass.states.get(kapasitet).state) == 623.70
    nettleie = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_forrige_maaned_nettleie")
    coordinator.async_set_updated_data(
        {
            **coordinator.data,
            "previous_month_name": "juni 2026",
            "previous_month_bokforte_kroner": True,
            "previous_month_energiledd_dag_kr": 130,
            "previous_month_energiledd_natt_kr": 0,
            "previous_month_avgifter_kr": 0,
            "previous_month_kapasitetsledd": 2062.50,
            "previous_month_fastledd_grunnlag_bekreftet": True,
        }
    )
    await hass.async_block_till_done()
    state = hass.states.get(nettleie)
    assert float(state.state) == 2192.50
    assert state.attributes["kapasitetsledd_kr"] == 2062.50


async def test_ny_tariff_fra_den_forste_gjelder_bare_den_nye_maaneden(hass, freezer, monkeypatch):
    """November lukkes med novembers tariff, desember regnes med versjonen fra 1. desember.

    BKK får en oppdiktet versjon fra 1. desember 2026 med andre trinnpriser.
    Tallene er valgt for prøven og sier ingenting om hva BKK tar. Versjonen
    ligger i katalogen hele tiden, som når en oppdatering er installert før den
    gjelder.
    """
    bkk = DSO_LIST["bkk"]
    versjon = {
        **{felt: verdi for felt, verdi in bkk.items() if felt in TARIFFELT},
        "gyldig_fra": "2026-12-01",
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-12-01",
        "kapasitetstrinn": [(2, 1550), (5, 2500), (10, 4150), (float("inf"), 9999)],
    }
    monkeypatch.setitem(DSO_LIST, "bkk", {**bkk, "tariffversjoner": [versjon]})

    freezer.move_to("2026-11-30T22:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    energi = {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
    hass.states.async_set("sensor.skifte_effekt", "3000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.skifte_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    hass.states.async_set("sensor.skifte_energi", "1000", energi)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "har_norgespris": False,
            "power_sensor": "sensor.skifte_effekt",
            "spot_price_sensor": "sensor.skifte_pris",
            "energy_sensor": "sensor.skifte_energi",
            "spotpris_inkl_mva": False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.data["kapasitetsledd"] == 155
    assert coordinator.data["neste_tariff"]["gyldig_fra"] == "2026-12-01"

    # Tre kWh i timen 23 gir trinnet 2-5 kW: 250 i novembers tariff.
    for kl, stand in (("2026-11-30T22:30:00+00:00", "1001.5"), ("2026-11-30T23:00:00+00:00", "1003")):
        freezer.move_to(kl)
        hass.states.async_set("sensor.skifte_energi", stand, energi)
        async_fire_time_changed(hass, datetime.fromisoformat(kl))
        await hass.async_block_till_done()
    desember = datetime.fromisoformat("2026-11-30T23:01:00+00:00")
    freezer.move_to(desember)
    async_fire_time_changed(hass, desember)
    await hass.async_block_till_done()

    data = coordinator.data
    assert data["previous_month_name"] == "november 2026"
    assert data["previous_month_kapasitetsledd"] == 250
    assert data["previous_month_kapasitetstrinn"] == "2-5 kW"
    assert data["kapasitetsledd"] == 1550
    segmenter = coordinator._previous_month_fastledd_snapshot["segmenter"]
    assert [(s["fra"], s["til"]) for s in segmenter] == [("2026-11-01", "2026-12-01")]
    assert segmenter[0]["trinn"][1] == [5, 250]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data["previous_month_kapasitetsledd"] == 250
    assert entry.runtime_data.data["kapasitetsledd"] == 1550
    assert await hass.config_entries.async_unload(entry.entry_id)
