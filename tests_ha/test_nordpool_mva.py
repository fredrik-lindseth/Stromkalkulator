"""Kontroller mva.-valget mot HA-registeret, også for kilder med samme navn."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant import config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stromkalkulator.config_flow import CONF_NORGESPRIS_STARTVALG
from custom_components.stromkalkulator.const import (
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    DOMAIN,
)
from custom_components.stromkalkulator.nordpool_mva import async_nordpool_mva_konflikt
from tests_ha.test_konfig import (
    POWER_SENSOR,
    SPOT_SENSOR,
    _basisdata,
    _frontend_forhaandsutfylling,
    _last,
    _sett_states,
)

SENSORER = {
    CONF_POWER_SENSOR: POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
    CONF_SPOTPRIS_INKL_MVA: True,
}


def _priskilde(hass: HomeAssistant, plattform: str = "nordpool", pris: str = "current_price") -> None:
    kilde = MockConfigEntry(domain=plattform)
    kilde.add_to_hass(hass)
    sensor = er.async_get(hass).async_get_or_create(
        "sensor",
        plattform,
        f"no5-{pris}",
        config_entry=kilde,
        suggested_object_id=SPOT_SENSOR.split(".")[1],
        translation_key=pris,
    )
    assert sensor.entity_id == SPOT_SENSOR
    _sett_states(hass)


async def _nytt_anlegg(hass: HomeAssistant, dso: str) -> dict:
    _priskilde(hass)
    flow = hass.config_entries.flow
    resultat = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    resultat = await flow.async_configure(
        resultat["flow_id"],
        user_input={CONF_DSO: dso, CONF_BOLIGTYPE: "bolig", CONF_NORGESPRIS_STARTVALG: "av"},
    )
    assert resultat["step_id"] == "sensors"
    return await flow.async_configure(resultat["flow_id"], user_input=dict(SENSORER))


async def test_stopp_kun_naar_innebygd_nordpool_har_feil_mva(hass: HomeAssistant) -> None:
    resultat = await _nytt_anlegg(hass, "bkk")
    assert resultat["errors"] == {CONF_SPOTPRIS_INKL_MVA: "nordpool_mva"}
    assert not hass.config_entries.async_entries(DOMAIN)
    resultat = await hass.config_entries.flow.async_configure(
        resultat["flow_id"], user_input={**SENSORER, CONF_SPOTPRIS_INKL_MVA: False}
    )
    assert resultat["type"] == "create_entry"
    assert resultat["data"][CONF_SPOTPRIS_INKL_MVA] is False
    await hass.async_block_till_done()


async def test_fritak_i_katalogen(hass: HomeAssistant) -> None:
    resultat = await _nytt_anlegg(hass, "arva")
    assert resultat["type"] == "create_entry"
    assert resultat["data"][CONF_SPOTPRIS_INKL_MVA] is True
    await hass.async_block_till_done()


@pytest.mark.parametrize("sone", ["standard", "nord_norge", "tiltakssone"])
async def test_egendefinert_nettselskap_venter_paa_sonevalg(hass: HomeAssistant, sone: str) -> None:
    resultat = await _nytt_anlegg(hass, "custom")
    assert resultat["step_id"] == "pricing"
    assert CONF_SPOTPRIS_INKL_MVA not in resultat["data_schema"].schema
    priser = {CONF_AVGIFTSSONE: sone, CONF_ENERGILEDD_DAG: 0.24, CONF_ENERGILEDD_NATT: 0.08}
    flow = hass.config_entries.flow
    resultat = await flow.async_configure(resultat["flow_id"], user_input=priser)
    if sone == "standard":
        assert resultat["errors"] == {CONF_SPOTPRIS_INKL_MVA: "nordpool_mva"}
        resultat = await flow.async_configure(
            resultat["flow_id"], user_input={**priser, CONF_SPOTPRIS_INKL_MVA: False}
        )
    assert resultat["type"] == "create_entry"
    assert resultat["data"][CONF_SPOTPRIS_INKL_MVA] is (sone != "standard")
    await hass.async_block_till_done()


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
async def test_varsle_eksisterende_uten_aa_endre_og_rydd_ved_retting(
    hass: HomeAssistant, inngang: str
) -> None:
    _priskilde(hass)
    data = _basisdata(spotpris_inkl_mva=True, tariffmodus="catalog")
    entry = MockConfigEntry(domain=DOMAIN, title="Stua", version=6, data=data)
    await _last(hass, entry)
    register = ir.async_get(hass)
    issue_id = f"nordpool_mva_{entry.entry_id}"
    issue = register.async_get_issue(DOMAIN, issue_id)
    assert issue.translation_placeholders == {"anlegg": "Stua"}
    assert entry.data == data
    if inngang == "reconfigure":
        manager = hass.config_entries.flow
        resultat = await entry.start_reconfigure_flow(hass)
    else:
        manager = hass.config_entries.options
        resultat = await manager.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    resultat = await manager.async_configure(resultat["flow_id"], user_input=dict(utfylt))
    assert resultat["errors"] == {CONF_SPOTPRIS_INKL_MVA: "nordpool_mva"}
    assert entry.data == data
    await manager.async_configure(resultat["flow_id"], user_input={**utfylt, CONF_SPOTPRIS_INKL_MVA: False})
    await hass.async_block_till_done()
    assert entry.data[CONF_SPOTPRIS_INKL_MVA] is False
    assert register.async_get_issue(DOMAIN, issue_id) is None


@pytest.mark.parametrize(
    ("plattform", "pris"),
    [("template", "current_price"), ("nordpool", "exchange_rate"), ("nordpool", "ukjent")],
)
async def test_ukjent_kilde_gir_ikke_konflikt(hass: HomeAssistant, plattform: str, pris: str) -> None:
    assert not await async_nordpool_mva_konflikt(hass, SENSORER)
    _priskilde(hass, plattform, pris)
    assert not await async_nordpool_mva_konflikt(hass, SENSORER)


async def test_egendefinert_nordpool_med_samme_domene(hass: HomeAssistant) -> None:
    _priskilde(hass)
    with patch.object(loader, "async_get_integration", return_value=SimpleNamespace(is_built_in=False)):
        assert not await async_nordpool_mva_konflikt(hass, SENSORER)
    with patch.object(loader, "async_get_integration", side_effect=loader.IntegrationNotFound("nordpool")):
        assert not await async_nordpool_mva_konflikt(hass, SENSORER)
