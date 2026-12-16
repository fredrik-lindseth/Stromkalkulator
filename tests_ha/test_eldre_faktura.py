"""Fakturaer med og uten et bekreftet avtalegrunnlag."""

from datetime import timedelta

import pytest
from homeassistant.helpers.storage import Store

from custom_components.stromkalkulator import panel
from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.fakturarapport import lag_fakturarapport, sum_nettleie
from tests_ha.test_panel import med_frontend as med_frontend
from tests_ha.test_panel_faktura import START, registrer
from tests_ha.test_to_entries import _energi, _last


async def test_nettleie_foer_stotte_beholdes_uten_avtalegrunnlag(hass, freezer, med_frontend):
    """Tap av avtalehistorikk ved omstart påvirker bare avtaleavhengige beløp."""
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    for minutt in (2, 17, 32, 47, 60):
        freezer.move_to(START + timedelta(minutes=minutt))
        if minutt == 60:
            _energi(hass, "bolig", 104)
        await entry.runtime_data.async_refresh()
    freezer.move_to(START + timedelta(days=30))
    await entry.runtime_data.async_refresh()
    foer = panel._anlegg(entry)
    brutto = sum_nettleie(entry.runtime_data.data)
    assert brutto is not None
    assert foer["forrige_ledd"]["stromstotte_kr"] > 0
    assert await hass.config_entries.async_unload(entry.entry_id)
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    lagret = await store.async_load()
    del lagret["avtalegrunnlag"]["2026-06"]
    await store.async_save(lagret)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        data = entry.runtime_data.data
        etter = panel._anlegg(entry)
        assert sum_nettleie(data) == etter["forrige_nettleie_for_stotte"] == brutto
        for felt in ("energiledd_dag_kr", "energiledd_natt_kr", "avgifter_kr", "kapasitetsledd_kr"):
            assert etter["forrige_ledd"][felt] == foer["forrige_ledd"][felt]
        assert etter["forrige_ledd"]["stromstotte_kr"] is None
        assert etter["forrige_nettleie"] is None
        assert data["previous_month_cost_kr"] is None
        rapport = lag_fakturarapport(data, entry.data, "1.2.3")
        assert "uten bokførte kroner" not in rapport
        assert "| Strømstøtte | ukjent" in rapport
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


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
