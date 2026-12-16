"""Prøv YAML-eksemplene i veiledningen med Home Assistants malmotor."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_mock_service

VEILEDNING = Path(__file__).resolve().parents[1] / "docs" / "dashboard-eksempler.md"
SAMMENLIGNING = "sensor.manedlig_forbruk_norgespris_savings"
LEIE = "sensor.manedlig_forbruk_monthly_grid_tariff"
TOTAL = "sensor.manedlig_forbruk_monthly_grid_tariff_total"


@pytest.fixture(scope="module")
def eksempler() -> dict:
    tekst = VEILEDNING.read_text(encoding="utf-8")
    blokker = re.findall(r"^```yaml\n(.*?)^```", tekst, re.MULTILINE | re.DOTALL)
    kort = [yaml.safe_load(blokk) for blokk in blokker]
    return {k.get("title") or k.get("alias") or k["type"]: k for k in kort}


def _vis(hass, mal, **variabler):
    return Template(mal, hass).async_render(variabler, parse_result=False).strip()


@pytest.mark.parametrize(
    ("verdi", "uten", "delvis", "forventet"),
    [
        ("42.5", 0, 0, "42,50 kr mindre"),
        ("-42.5", 0, 0, "42,50 kr mer"),
        ("0", 0, 0, "like mye"),
        ("unknown", 0, 0, "utilgjengelig"),
        ("unavailable", 0, 0, "utilgjengelig"),
        ("0", None, None, "ukjent"),
        ("0", 1.25, 0, "1,25 kWh"),
        ("17", 0, 2, "delvis prisdekning"),
    ],
)
async def test_hverdagskort(hass: HomeAssistant, eksempler, verdi, uten, delvis, forventet):
    hass.states.async_set("sensor.manedlig_forbruk_monthly_consumption_total", "18.5")
    hass.states.async_set(SAMMENLIGNING, verdi, {"kwh_uten_pris": uten, "kwh_delvis_pris": delvis})
    mal = eksempler["vertical-stack"]["cards"][1]["content"]
    tekst = _vis(hass, mal)
    assert forventet in tekst
    if uten or uten is None:
        assert "like mye" not in tekst


@pytest.mark.parametrize(
    ("metode", "forskjell", "grunnlag"),
    [
        ("TRE_DØGNMAX_MND", 125.5, "Snittet"),
        ("MND_MAX", 100, "timeeffekten"),
        ("UKJENT", None, "effektgrunnlaget"),
    ],
)
async def test_varsel(hass: HomeAssistant, eksempler, metode, forskjell, grunnlag):
    varsel = eksempler["Kapasitetsvarsel"]
    mal = varsel["actions"][0]["choose"][0]["sequence"][0]["data"]["message"]
    tilstand = State(
        varsel["triggers"][0]["entity_id"],
        "on",
        {
            "margin_kw": 0.3,
            "fastledd_metode": metode,
            "trinnforskjell_kr_mnd": forskjell,
        },
    )
    tekst = " ".join(_vis(hass, mal, trigger={"to_state": tilstand}).split())
    assert grunnlag in tekst
    assert "0,3 kW" in tekst
    if forskjell is None:
        assert "kr" not in tekst
    else:
        assert f"{forskjell:.2f} kr mer per måned".replace(".", ",") in tekst


async def test_nettleie(hass: HomeAssistant, eksempler):
    mal = eksempler["Nettleie hittil i måneden"]["content"]
    assert "ukjent" in _vis(hass, mal)
    hass.states.async_set(
        LEIE,
        "300",
        {"energiledd_dag_kr": 70, "energiledd_natt_kr": 30, "avgifter_kr": 25, "kapasitetsledd_kr": 175},
    )
    hass.states.async_set(TOTAL, "287.50", {"stromstotte_kr": 12.5})
    tekst = _vis(hass, mal)
    for tall in ("70,00", "30,00", "25,00", "175,00", "12,50", "287,50"):
        assert f"{tall} kr" in tekst
    hass.states.async_set(LEIE, "unavailable")
    assert "287,50" not in _vis(hass, mal)


async def test_topper(hass: HomeAssistant, eksempler):
    mal = eksempler["Topp-3 effektdager"]["content"]
    assert "Ingen registrerte" in _vis(hass, mal)
    hass.states.async_set("sensor.nettleie_bkk_peak_demand", "4.7", {"dato": "2026-10-02", "time": 0})
    tekst = _vis(hass, mal)
    assert "2026-10-02 kl. 00" in tekst
    assert "4,7 kW" in tekst
    assert "Ingen registrerte" not in tekst


async def test_forste_maaling_mangler(hass: HomeAssistant, eksempler):
    hass.states.async_set(SAMMENLIGNING, "0", {"kwh_uten_pris": 0, "kwh_delvis_pris": 0})
    hass.states.async_set("sensor.manedlig_forbruk_monthly_consumption_total", "0")
    mal = eksempler["vertical-stack"]["cards"][1]["content"]
    assert "Ingen registrert" in _vis(hass, mal)


async def test_varsel_og_opphor(hass: HomeAssistant, eksempler):
    varsel = eksempler["Kapasitetsvarsel"]
    sensor = "binary_sensor.nettleie_bkk_capacity_warning"
    hass.states.async_set(sensor, "off")
    assert await async_setup_component(hass, "automation", {"automation": [varsel]})
    await hass.async_block_till_done()
    meldinger = async_mock_service(hass, "persistent_notification", "create")
    hass.states.async_set(sensor, "on", {"margin_kw": 0.6, "trinnforskjell_kr_mnd": 150})
    await hass.async_block_till_done()
    hass.states.async_set(sensor, "off")
    await hass.async_block_till_done()
    aktiv, opphort = (kall.data for kall in meldinger)
    assert "0,6 kW" in aktiv["message"]
    assert "150,00 kr" in aktiv["message"]
    assert aktiv["notification_id"] == opphort["notification_id"]
    assert "opphørt" in opphort["title"]
