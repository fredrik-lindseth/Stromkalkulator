"""Reparasjonsdialogene gjennom HAs egen repairs-integrasjon, fra varsel til lukket.

Varselet reises av integrasjonen, HA finner dialogen selv og sletter varselet
når den er ferdig. Etterpå skal svaret ligge på anlegget, og varselet skal ikke
komme tilbake av seg selv.
"""

from __future__ import annotations

import pycares
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.stromkalkulator.const import (
    CONF_DSO,
    CONF_EGENDEFINERT_SATSER_BEKREFTET,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_PRISENHET_BEKREFTET,
    CONF_TARIFFMODUS,
    DOMAIN,
    DSO_EGENDEFINERT,
    EGENDEFINERT_ISSUE_PREFIX,
    TARIFF_ISSUE_PREFIX,
)
from custom_components.stromkalkulator.repairs import PRISENHET_ISSUE_PREFIX
from tests_ha._testpakke import MockConfigEntry
from tests_ha.test_konfig import LEVERANDOR_SENSOR, SPOT_SENSOR, _basisdata, _last, _sett_states


@pytest.fixture(scope="module", autouse=True)
def _navneoppslag():
    """Testklienten starter en tråd som lever ut prosessen.

    Testpakken i `ha-minimum` melder den som gjenglemt i den første testen som
    starter den. Den nyere pakken kjenner den igjen.
    """
    pycares.Channel()


@pytest.fixture
async def dialog(hass: HomeAssistant, hass_client):
    """Åpne og svar på dialogen med de samme HTTP-kallene som HAs frontend."""
    assert await async_setup_component(hass, "repairs", {})
    klient = await hass_client()

    async def kall(sti: str, data: dict) -> dict:
        svar = await klient.post(f"/api/repairs/issues/fix{sti}", json=data)
        assert svar.status == 200, await svar.text()
        await hass.async_block_till_done()
        return await svar.json()

    class Dialog:
        async def aapne(self, issue_id: str) -> dict:
            return await kall("", {"handler": DOMAIN, "issue_id": issue_id})

        async def svar(self, steg: dict, data: dict) -> dict:
            return await kall(f"/{steg['flow_id']}", data)

    return Dialog()


def _varsel(hass: HomeAssistant, issue_id: str) -> ir.IssueEntry | None:
    return ir.async_get(hass).async_get_issue(DOMAIN, issue_id)


async def _anlegg_uten_prisenhet(hass: HomeAssistant, **data) -> tuple[MockConfigEntry, str]:
    _sett_states(hass)
    hass.states.async_set(SPOT_SENSOR, "1.20", {})
    entry = MockConfigEntry(
        domain=DOMAIN, version=6, data=_basisdata(**{CONF_TARIFFMODUS: "catalog", **data})
    )
    await _last(hass, entry)
    return entry, f"{PRISENHET_ISSUE_PREFIX}{entry.entry_id}"


async def test_bekreftet_prisenhet_huskes_og_ny_sensor_gir_nytt_sporsmaal(
    hass: HomeAssistant, dialog
) -> None:
    entry, issue_id = await _anlegg_uten_prisenhet(hass)
    skjema = await dialog.aapne(issue_id)
    assert (skjema["type"], skjema["step_id"]) == ("form", "confirm")
    assert skjema["description_placeholders"]["entity_id"] == SPOT_SENSOR
    assert CONF_PRISENHET_BEKREFTET not in entry.data, "Å åpne dialogen er ikke et svar"

    assert (await dialog.svar(skjema, {}))["type"] == "create_entry"
    assert entry.data[CONF_PRISENHET_BEKREFTET] == ["spotpris"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _varsel(hass, issue_id) is None

    # En leverandørpris uten enhet er en ny antakelse, og den forrige bekreftelsen skal stå.
    hass.states.async_set(LEVERANDOR_SENSOR, "0.05", {})
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: LEVERANDOR_SENSOR}
    )
    await hass.async_block_till_done()
    skjema = await dialog.aapne(issue_id)
    assert skjema["description_placeholders"]["entity_id"] == LEVERANDOR_SENSOR
    await dialog.svar(skjema, {})
    assert entry.data[CONF_PRISENHET_BEKREFTET] == ["spotpris", "leverandorpris"]
    assert _varsel(hass, issue_id) is None


async def test_prisenhet_bekreftet_i_en_annen_fane_foeres_ikke_to_ganger(hass: HomeAssistant, dialog) -> None:
    entry, issue_id = await _anlegg_uten_prisenhet(hass)
    faner = [await dialog.aapne(issue_id) for _ in range(2)]
    for skjema in faner:
        assert (await dialog.svar(skjema, {}))["type"] == "create_entry"
    assert entry.data[CONF_PRISENHET_BEKREFTET] == ["spotpris"]


async def test_egendefinert_sats_bekreftes_og_varselet_blir_borte(hass: HomeAssistant, dialog) -> None:
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data=_basisdata(
            **{
                CONF_DSO: DSO_EGENDEFINERT,
                CONF_TARIFFMODUS: "manual",
                CONF_ENERGILEDD_DAG: 0.40,
                CONF_ENERGILEDD_NATT: 0.20,
            }
        ),
    )
    await _last(hass, entry)
    issue_id = f"{EGENDEFINERT_ISSUE_PREFIX}{entry.entry_id}"
    skjema = await dialog.aapne(issue_id)
    assert skjema["description_placeholders"] == _varsel(hass, issue_id).translation_placeholders
    await dialog.svar(skjema, {})
    assert entry.data[CONF_EGENDEFINERT_SATSER_BEKREFTET] is True
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _varsel(hass, issue_id) is None


@pytest.mark.parametrize("sort", ["prisenhet", "energiledd", "tariff"])
async def test_dialogen_taaler_at_anlegget_slettes_mens_den_er_aapen(
    hass: HomeAssistant, dialog, sort: str
) -> None:
    _sett_states(hass)
    hass.states.async_set(SPOT_SENSOR, "1.20", {})
    data = {
        "prisenhet": {CONF_TARIFFMODUS: "catalog"},
        "energiledd": {
            CONF_DSO: DSO_EGENDEFINERT,
            CONF_TARIFFMODUS: "manual",
            CONF_ENERGILEDD_DAG: 0.40,
            CONF_ENERGILEDD_NATT: 0.20,
        },
        "tariff": {CONF_TARIFFMODUS: "legacy_unconfirmed", CONF_ENERGILEDD_DAG: 0.40},
    }[sort]
    prefiks = {
        "prisenhet": PRISENHET_ISSUE_PREFIX,
        "energiledd": EGENDEFINERT_ISSUE_PREFIX,
        "tariff": TARIFF_ISSUE_PREFIX,
    }[sort]
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata(**data))
    await _last(hass, entry)
    steg = await dialog.aapne(f"{prefiks}{entry.entry_id}")

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    svar = {"next_step_id": "folg_katalog"} if sort == "tariff" else {}
    assert (await dialog.svar(steg, svar))["type"] == "create_entry"
    assert not hass.config_entries.async_entries(DOMAIN)
    assert _varsel(hass, f"{prefiks}{entry.entry_id}") is None
