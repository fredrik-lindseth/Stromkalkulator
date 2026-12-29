"""Daterte tariffversjoner gjennom ekte Home Assistant.

Katalogen får en oppdiktet versjon av BKKs tariff fra 1. mars 2027 med andre
energileddsatser. Tallene er valgt for prøven og sier ingenting om hva BKK tar.
Prøvene viser det brukeren ser: energiledd-sensoren og attributtene,
satsvarselet og katalogtallet i innstillingene, alle etter dagens dato.

Kjøres av `just test-ha target=minimum` og `target=current`.
"""

from __future__ import annotations

from datetime import date

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from custom_components.stromkalkulator.config_flow import _ore
from custom_components.stromkalkulator.const import (
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_HAR_NORGESPRIS,
    CONF_POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    CONF_TARIFFMODUS,
    DOMAIN,
    TARIFF_ISSUE_PREFIX,
    compute_energiledd_inkl_mva_ved,
)
from custom_components.stromkalkulator.dso import DSO_LIST, TARIFFELT
from tests_ha._testpakke import MockConfigEntry

POWER_SENSOR = "sensor.versjon_power"
SPOT_SENSOR = "sensor.versjon_spot_price"
GYLDIG_FRA = "2027-03-01"
FOER = "2027-02-26T11:00:00+00:00"
ETTER = "2027-03-01T11:00:00+00:00"
NY_DAG, NY_NATT = 0.40, 0.25


@pytest.fixture
def bkk_med_versjon(monkeypatch):
    """BKK med en oppdiktet versjon fra 1. mars 2027, bare for denne testen."""
    bkk = DSO_LIST["bkk"]
    versjon = {
        **{felt: verdi for felt, verdi in bkk.items() if felt in TARIFFELT},
        "gyldig_fra": GYLDIG_FRA,
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-12-01",
        "energiledd_dag_eks_mva": NY_DAG,
        "energiledd_natt_eks_mva": NY_NATT,
    }
    monkeypatch.setitem(DSO_LIST, "bkk", {**bkk, "tariffversjoner": [versjon]})
    return bkk


def _data(**overstyr) -> dict:
    return {
        CONF_DSO: "bkk",
        CONF_BOLIGTYPE: "bolig",
        CONF_HAR_NORGESPRIS: False,
        CONF_POWER_SENSOR: POWER_SENSOR,
        CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
        CONF_SPOTPRIS_INKL_MVA: False,
        CONF_AVGIFTSSONE: "standard",
        **overstyr,
    }


async def _last(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    hass.states.async_set(POWER_SENSOR, "1500", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(SPOT_SENSOR, "1.20", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _energiledd(hass: HomeAssistant, entry: MockConfigEntry):
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_energiledd")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state


async def test_energiledd_sensoren_folger_versjonen_paa_dagens_dato(hass, freezer, bkk_med_versjon):
    freezer.move_to(FOER)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, _data(**{CONF_TARIFFMODUS: "catalog"}))
    coordinator = entry.runtime_data

    foer = _energiledd(hass, entry).attributes
    assert "tariff_gjelder_fra" not in foer
    assert foer["neste_tariff"]["gyldig_fra"] == GYLDIG_FRA
    assert foer["energiledd_dag"] == pytest.approx(
        compute_energiledd_inkl_mva_ved(
            bkk_med_versjon["energiledd_dag_eks_mva"], "standard", date(2027, 2, 26)
        ),
        abs=1e-6,
    )

    freezer.move_to(ETTER)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    etter = _energiledd(hass, entry).attributes
    assert etter["tariff_gjelder_fra"] == GYLDIG_FRA
    assert "neste_tariff" not in etter
    assert etter["energiledd_dag"] == pytest.approx(
        compute_energiledd_inkl_mva_ved(NY_DAG, "standard", date(2027, 3, 1)), abs=1e-6
    )
    assert etter["energiledd_dag"] == pytest.approx(foer["neste_tariff"]["energiledd_dag"], abs=1e-4)


async def test_satsvarselet_sammenligner_med_dagens_versjon(hass, freezer, bkk_med_versjon):
    """En lagret sats lik den nye versjonen er et avvik før datoen og ikke etter."""
    lagret = _data(
        **{CONF_TARIFFMODUS: "legacy_unconfirmed", CONF_ENERGILEDD_DAG: NY_DAG, CONF_ENERGILEDD_NATT: NY_NATT}
    )
    issues = ir.async_get(hass)

    freezer.move_to(FOER)
    entry = await _last(hass, lagret)
    issue = issues.async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders["katalog_dag"] == _ore(
        compute_energiledd_inkl_mva_ved(
            bkk_med_versjon["energiledd_dag_eks_mva"], "standard", date(2027, 2, 26)
        )
    )

    freezer.move_to(ETTER)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}") is None


async def test_innstillingene_viser_katalogtallet_for_dagens_dato(hass, freezer, bkk_med_versjon):
    freezer.move_to(FOER)
    entry = await _last(hass, _data(**{CONF_TARIFFMODUS: "catalog"}))

    async def katalogtall() -> tuple[str, str]:
        skjema = await hass.config_entries.options.async_init(entry.entry_id)
        plassholdere = skjema["description_placeholders"]
        hass.config_entries.options.async_abort(skjema["flow_id"])
        return plassholdere["katalog_dag"], plassholdere["katalog_natt"]

    assert await katalogtall() == (
        _ore(
            compute_energiledd_inkl_mva_ved(
                bkk_med_versjon["energiledd_dag_eks_mva"], "standard", date(2027, 2, 26)
            )
        ),
        _ore(
            compute_energiledd_inkl_mva_ved(
                bkk_med_versjon["energiledd_natt_eks_mva"], "standard", date(2027, 2, 26)
            )
        ),
    )
    freezer.move_to(ETTER)
    assert await katalogtall() == (
        _ore(compute_energiledd_inkl_mva_ved(NY_DAG, "standard", date(2027, 3, 1))),
        _ore(compute_energiledd_inkl_mva_ved(NY_NATT, "standard", date(2027, 3, 1))),
    )
