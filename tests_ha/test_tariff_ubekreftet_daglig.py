"""Varselet om ubekreftet tariff over et versjonsskifte, gjennom ekte Home Assistant.

Klokken flyttes over 1. mars 2027 uten omstart og uten reload, og HAs egen
planlegger kjører den daglige vakten fem over midnatt. Varselet skal komme når
en versjon med andre satser enn entryet har lagret tar over, forsvinne når
versjonen tar igjen den lagrede satsen, og aldri komme for et anlegg som har
valgt.

Nettselskapet er oppdiktet. Tallene er valgt for prøven og sier ingenting om
hva noe nettselskap tar.

Kjøres av `just test-ha target=minimum` og `target=current`.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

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
)
from custom_components.stromkalkulator.dso import DSO_LIST
from custom_components.stromkalkulator.norgespris_avtale import CONFIG_ENTRY_VERSION

OSLO = ZoneInfo("Europe/Oslo")
POWER_SENSOR = "sensor.tariffvakt_power"
SPOT_SENSOR = "sensor.tariffvakt_spot_price"
DSO_ID = "testnett_tariff"

GAMMEL_DAG, GAMMEL_NATT = 0.30, 0.15
NY_DAG, NY_NATT = 0.40, 0.25

DAGEN_FOER = datetime(2027, 2, 28, 12, 0, tzinfo=OSLO)
VAKTEN = datetime(2027, 3, 1, 0, 5, tzinfo=OSLO)

_TRINN = [(2, 100), (5, 200), (float("inf"), 500)]


@pytest.fixture(autouse=True)
def testnett(monkeypatch):
    monkeypatch.setitem(
        DSO_LIST,
        DSO_ID,
        {
            "name": "Testnett",
            "prisomrade": "NO5",
            "supported": True,
            "url": "https://example.invalid/prisliste",
            "energiledd_dag_eks_mva": GAMMEL_DAG,
            "energiledd_natt_eks_mva": GAMMEL_NATT,
            "kapasitetstrinn": _TRINN,
            "tariffversjoner": [
                {
                    "gyldig_fra": "2027-03-01",
                    "kilde": "https://example.invalid/prisliste-2027",
                    "kontrollert": "2026-12-01",
                    "energiledd_dag_eks_mva": NY_DAG,
                    "energiledd_natt_eks_mva": NY_NATT,
                    "kapasitetstrinn": _TRINN,
                }
            ],
        },
    )


async def _sett_opp(hass: HomeAssistant, freezer, *, modus: str, dag: float, natt: float) -> MockConfigEntry:
    freezer.move_to(DAGEN_FOER)
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set(POWER_SENSOR, "1500", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(SPOT_SENSOR, "1.20", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=CONFIG_ENTRY_VERSION,
        data={
            CONF_DSO: DSO_ID,
            CONF_BOLIGTYPE: "bolig",
            CONF_HAR_NORGESPRIS: False,
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_SPOTPRIS_INKL_MVA: False,
            CONF_AVGIFTSSONE: "standard",
            CONF_TARIFFMODUS: modus,
            CONF_ENERGILEDD_DAG: dag,
            CONF_ENERGILEDD_NATT: natt,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _over_skiftet(hass: HomeAssistant, freezer, entry: MockConfigEntry) -> None:
    """La HAs planlegger kjøre vakten etter midnatt, og vis at ingenting lastet på nytt."""
    coordinator = entry.runtime_data
    freezer.move_to(VAKTEN)
    async_fire_time_changed(hass, VAKTEN)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is coordinator


def _varsel(hass: HomeAssistant, entry: MockConfigEntry) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}")


async def test_varselet_kommer_naar_en_ubekreftet_versjon_tar_over(hass: HomeAssistant, freezer) -> None:
    """Lagret sats lik grunnversjonen: stille i februar, varsel natt til 1. mars."""
    entry = await _sett_opp(hass, freezer, modus="legacy_unconfirmed", dag=GAMMEL_DAG, natt=GAMMEL_NATT)
    assert _varsel(hass, entry) is None

    await _over_skiftet(hass, freezer, entry)
    varsel = _varsel(hass, entry)
    assert varsel is not None
    assert varsel.is_fixable is True
    assert varsel.translation_key == "tariff_ubekreftet"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_varselet_forsvinner_naar_versjonen_tar_igjen_satsen(hass: HomeAssistant, freezer) -> None:
    """Motsatt vei: lagret sats lik den nye versjonen er bare et avvik fram til 1. mars."""
    entry = await _sett_opp(hass, freezer, modus="legacy_unconfirmed", dag=NY_DAG, natt=NY_NATT)
    assert _varsel(hass, entry) is not None

    await _over_skiftet(hass, freezer, entry)
    assert _varsel(hass, entry) is None
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("modus", ["catalog", "manual"])
async def test_bekreftet_tariff_gir_ikke_varsel_over_skiftet(hass: HomeAssistant, freezer, modus) -> None:
    """Et anlegg som har valgt kilde for satsen, skal ikke spørres når versjonen bytter."""
    entry = await _sett_opp(hass, freezer, modus=modus, dag=GAMMEL_DAG, natt=GAMMEL_NATT)
    assert _varsel(hass, entry) is None

    await _over_skiftet(hass, freezer, entry)
    assert _varsel(hass, entry) is None
    assert await hass.config_entries.async_unload(entry.entry_id)
