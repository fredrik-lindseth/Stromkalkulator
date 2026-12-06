"""Testpakkens tariff-test mot tariff-sensoren i ekte Home Assistant.

Malen for «Test: Tariff korrekt» i packages/stromkalkulator_test.yaml rendres
med Home Assistants egen template-motor mot attributtene integrasjonen
publiserer. Den skal gi OK der integrasjonen regner riktig, også når
nettselskapets regel avviker fra 06-22 med helg og helligdag som natt: BKK har
natt hele døgnet 24. og 31. desember, og et nettselskap kan bytte dagvindu med
en ny tariffversjon.

Testnett er oppdiktet: BKKs tariff uten helgeregel, og fra 1. januar 2027 en
versjon med dagvindu 08-20. Det sier ingenting om hva noe nettselskap har.

Kjøres av `just test-ha target=minimum` og `target=current`.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
import yaml
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.template import Template
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stromkalkulator.const import (
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_HAR_NORGESPRIS,
    CONF_POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    CONF_TARIFFMODUS,
    DOMAIN,
)
from custom_components.stromkalkulator.dso import DSO_LIST, TARIFFELT

PAKKE = Path(__file__).resolve().parents[1] / "packages" / "stromkalkulator_test.yaml"
OSLO = ZoneInfo("Europe/Oslo")
POWER_SENSOR = "sensor.regel_power"
SPOT_SENSOR = "sensor.regel_spot_price"


@pytest.fixture
def testnett(monkeypatch: pytest.MonkeyPatch) -> None:
    bkk = DSO_LIST["bkk"]
    grunn = {
        **{felt: verdi for felt, verdi in bkk.items() if felt in TARIFFELT},
        "helg_som_natt": False,
        "helligdager_ekstra": [],
    }
    versjon = {
        **grunn,
        "gyldig_fra": "2027-01-01",
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-12-01",
        "dag_start_time": 8,
        "dag_slutt_time": 20,
    }
    monkeypatch.setitem(
        DSO_LIST, "testnett", {**bkk, **grunn, "name": "Testnett", "tariffversjoner": [versjon]}
    )


def _pakkens_maler() -> tuple[str, str]:
    """State-malen og `forventet_tariff` for tariff-testen, slik de står i pakken."""
    pakke = yaml.safe_load(PAKKE.read_text(encoding="utf-8"))
    for blokk in pakke["template"]:
        for oppforing in blokk.get("sensor", []):
            if oppforing.get("unique_id") == "stromkalkulator_test_tariff":
                return oppforing["state"], oppforing["attributes"]["forventet_tariff"]
    raise AssertionError("tariff-testen finnes ikke i pakken")


def _render(hass: HomeAssistant, mal: str, entity_id: str) -> str:
    # Pakken peker på sensor.tariff. Her har entiteten device-prefiks, som hos
    # de fleste brukere, så referansen byttes til den faktiske entiteten.
    mal = mal.replace("'sensor.tariff'", f"'{entity_id}'")
    return str(Template(mal, hass).async_render(parse_result=False)).strip()


async def _dom(hass: HomeAssistant, freezer, dso: str, naa: datetime) -> tuple[State, str, str]:
    """(tariff-sensoren, pakkens forventede tariff, pakkens dom) på tidspunktet."""
    freezer.move_to(naa)
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set(POWER_SENSOR, "1500", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(SPOT_SENSOR, "1.20", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            CONF_DSO: dso,
            CONF_BOLIGTYPE: "bolig",
            CONF_HAR_NORGESPRIS: False,
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_SPOTPRIS_INKL_MVA: False,
            CONF_AVGIFTSSONE: "standard",
            CONF_TARIFFMODUS: "catalog",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_tariff")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    tilstand_mal, forventet_mal = _pakkens_maler()
    return state, _render(hass, forventet_mal, entity_id), _render(hass, tilstand_mal, entity_id)


@pytest.mark.parametrize(
    ("naa", "ventet"),
    [
        (datetime(2026, 12, 24, 10, tzinfo=OSLO), "natt"),
        (datetime(2026, 12, 31, 10, tzinfo=OSLO), "natt"),
        (datetime(2026, 12, 9, 10, tzinfo=OSLO), "dag"),  # onsdag
        (datetime(2026, 12, 12, 10, tzinfo=OSLO), "natt"),  # lørdag
        (datetime(2026, 12, 24, 23, tzinfo=OSLO), "natt"),
    ],
)
async def test_bkk_julaften_og_nyttaarsaften_gir_ok(hass, freezer, naa: datetime, ventet: str) -> None:
    tariff, forventet, dom = await _dom(hass, freezer, "bkk", naa)
    assert tariff.state == ventet
    assert forventet == ventet
    assert dom == "OK"


@pytest.mark.parametrize(
    ("naa", "ventet"),
    [
        (datetime(2026, 12, 30, 7, tzinfo=OSLO), "dag"),
        (datetime(2026, 12, 19, 10, tzinfo=OSLO), "dag"),  # lørdag, uten helgeregel
        (datetime(2027, 1, 2, 7, tzinfo=OSLO), "natt"),
        (datetime(2027, 1, 2, 10, tzinfo=OSLO), "dag"),
        (datetime(2027, 1, 2, 21, tzinfo=OSLO), "natt"),
        (datetime(2027, 1, 4, 7, tzinfo=OSLO), "natt"),
    ],
)
async def test_nytt_dagvindu_og_nettselskap_uten_helgeregel_gir_ok(
    hass, freezer, testnett, naa: datetime, ventet: str
) -> None:
    tariff, forventet, dom = await _dom(hass, freezer, "testnett", naa)
    assert tariff.state == ventet
    assert forventet == ventet
    assert dom == "OK"


async def test_attributtene_er_regelen_paa_datoen(hass, freezer, testnett) -> None:
    tariff, _, _ = await _dom(hass, freezer, "testnett", datetime(2027, 1, 4, 12, tzinfo=OSLO))
    attrs = tariff.attributes
    assert (attrs["dag_start_time"], attrs["dag_slutt_time"]) == (8, 20)
    assert attrs["helg_som_natt"] is False
    assert attrs["helligdager_ekstra"] == []
    assert attrs["dag_periode"] == "Alle dager 08:00-20:00"
    assert attrs["natt_periode"] == "20:00-08:00 alle dager"


async def test_pakken_sier_fra_naar_regelen_mangler(hass: HomeAssistant) -> None:
    """En eldre integrasjon uten regelattributtene skal ikke gi OK eller FEIL."""
    hass.states.async_set("sensor.tariff", "dag", {"is_day_rate": True})
    tilstand_mal, forventet_mal = _pakkens_maler()
    assert _render(hass, tilstand_mal, "sensor.tariff") == "REGEL MANGLER"
    assert _render(hass, forventet_mal, "sensor.tariff") == "ukjent"
