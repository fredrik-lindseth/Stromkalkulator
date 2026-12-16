"""Eldre fakturaer med og uten et historisk bytte av avtale."""

import pytest
from homeassistant.helpers.storage import Store

from custom_components.stromkalkulator import panel
from custom_components.stromkalkulator.const import DOMAIN
from tests_ha.test_panel import med_frontend as med_frontend
from tests_ha.test_panel_faktura import START, registrer
from tests_ha.test_to_entries import _last


@pytest.mark.parametrize("bytte", [False, True])
async def test_eldre_faktura_krever_samsvar_med_hele_forbruket(hass, freezer, med_frontend, bytte):
    """1.20.0 førte 1 kWh per time til 0,75 kr med Norgespris fra 1. eller 16. juni."""
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100720)
    await registrer(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.move_to("2026-07-01T00:01:00+02:00")
    # Utdrag fra de to lagringsfilene. Bare disse tre beløpene var ulike.
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    await store.async_save(
        {
            "skjema_versjon": 3,
            "current_month": "2026-07",
            "current_date": "2026-07-01",
            "previous_month_name": "juni 2026",
            "previous_month_consumption": {"dag": 352, "natt": 368},
            "previous_month_cost": 853.058 if bytte else 763.058,
            "previous_month_norgespris_diff": 0 if bytte else 180,
            "previous_month_norgespris_compensation": -90 if bytte else -180,
            "previous_month_kapasitetsledd": 155,
            "previous_month_energiledd_dag_kr": 126.588,
            "previous_month_energiledd_natt_kr": 48.30,
            "previous_month_avgifter_kr": 73.17,
            "previous_month_stromstotte_kr": 0,
            "previous_month_bokforte_kroner": True,
            "previous_month_fastledd_grunnlag_bekreftet": True,
            "previous_month_datakvalitet": {
                "timer_i_maaneden": 720,
                "bokforte_intervaller": 720,
                "kwh_uten_pris": 0,
                "kwh_delvis_pris": 0,
                "avvist_kwh": 0,
                "avregning_ufullstendig": False,
            },
        }
    )
    for _ in range(2):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        d = panel._anlegg(entry)
        assert d["previous_month_consumption_total_kwh"] == 720
        assert d["forrige_kompensasjon"] == (None if bytte else -180)
        assert d["forrige_kompensasjon_status"] != "komplett"
        assert await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
