"""Varsler som gjelder ett anlegg, følger anlegget i Home Assistant 2026.11 og nyere."""

from inspect import signature

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.helpers import issue_registry as ir

from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.varselanlegg import varselanlegg
from tests_ha._testpakke import MockConfigEntry

STOTTET = "config_entry_id" in signature(ir.async_create_issue).parameters


@pytest.fixture
async def anlegg(hass):
    """Area Nett er delt i tre, og det varselet reises ved hver oppstart."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            "tso": "area_nett",
            "boligtype": "bolig",
            "avgiftssone": "nord_norge",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.effekt",
            "spot_price_sensor": "sensor.pris",
        },
    )
    hass.states.async_set("sensor.effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _varsel(hass, entry):
    return ir.async_get(hass).async_get_issue(DOMAIN, f"dso_delt_{entry.entry_id}")


async def test_varselet_reises_paa_alle_versjoner(hass, anlegg):
    varsel = _varsel(hass, anlegg)
    assert varsel is not None
    assert getattr(varsel, "config_entry_id", None) == (anlegg.entry_id if STOTTET else None)


async def test_omlasting_beholder_ignorering(hass, anlegg):
    ir.async_get(hass).async_ignore(DOMAIN, f"dso_delt_{anlegg.entry_id}", True)
    assert await hass.config_entries.async_reload(anlegg.entry_id)
    await hass.async_block_till_done()
    assert _varsel(hass, anlegg).dismissed_version is not None


@pytest.mark.skipif(not STOTTET, reason="Kom i Home Assistant 2026.11")
async def test_deaktivert_anlegg_skjuler_varselet(hass, anlegg):
    await hass.config_entries.async_set_disabled_by(anlegg.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_is_hidden(_varsel(hass, anlegg))


async def test_fjernet_anlegg_fjerner_varselet(hass, anlegg):
    await hass.config_entries.async_remove(anlegg.entry_id)
    await hass.async_block_till_done()
    assert _varsel(hass, anlegg) is None


async def test_ukjent_anlegg_stopper_ikke_varselet(hass):
    """HA kaster når anlegget er ukjent, og da ville hele oppdateringen stoppet."""
    assert varselanlegg(hass, MockConfigEntry(domain=DOMAIN)) == {}
