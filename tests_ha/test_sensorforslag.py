"""Sensorforslagene i oppsettet, mot HAs eget entitetsregister og Energy-lager."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import homeassistant.components as ha_komponenter
import pytest
import voluptuous as vol
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import InvalidData
from homeassistant.helpers import entity_registry as er

from custom_components.stromkalkulator.const import (
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_ENERGY_SENSOR,
    CONF_POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    DOMAIN,
)
from custom_components.stromkalkulator.sensorforslag import async_foreslaa_sensorer
from tests_ha._testpakke import MockConfigEntry
from tests_ha.test_konfig import _basisdata, _frontend_forhaandsutfylling

EFFEKT = {"unit_of_measurement": "W", "device_class": "power", "state_class": "measurement"}
ENERGI = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}
PRIS = {"unit_of_measurement": "NOK/kWh", "state_class": "measurement"}

IMPORT = "sensor.han_import"
HAN_EFFEKT = "sensor.han_effekt"
STEG1 = {"tso": "bkk", "boligtype": "bolig", "norgespris_startvalg": "av"}


def _registrer(hass, plattform, unique_id, nokkel, navn, verdi, attributter) -> str:
    kilde = next(iter(hass.config_entries.async_entries(plattform)), None)
    if kilde is None:
        kilde = MockConfigEntry(domain=plattform)
        kilde.add_to_hass(hass)
    sensor = er.async_get(hass).async_get_or_create(
        "sensor",
        plattform,
        unique_id,
        config_entry=kilde,
        suggested_object_id=navn,
        translation_key=nokkel,
    )
    hass.states.async_set(sensor.entity_id, verdi, attributter)
    return sensor.entity_id


def _nordpool(hass, omrade="NO5", nokkel="current_price", enhet="NOK/kWh", verdi="0.8") -> str:
    # Navnet er med vilje uten sammenheng med innholdet, som etter en omdøping.
    return _registrer(
        hass,
        "nordpool",
        f"{omrade}-{nokkel}",
        nokkel,
        f"omdopt_{omrade.lower()}_{nokkel}",
        verdi,
        {**PRIS, "unit_of_measurement": enhet},
    )


def _tibber(hass, nokkel, attributter, hjem="hjem", verdi="100") -> str:
    return _registrer(hass, "tibber", f"{hjem}_{nokkel}", nokkel, f"{hjem}_{nokkel}", verdi, attributter)


def _maalere(hass) -> None:
    hass.states.async_set(IMPORT, "12345", ENERGI)
    hass.states.async_set(HAN_EFFEKT, "1500", EFFEKT)


def _energy(hass, hass_storage, *kilder, minor_version=1) -> None:
    """Legg Energy-oppsettet i lageret, så HA selv leser og eventuelt migrerer det."""
    hass_storage["energy"] = {
        "version": 1,
        "minor_version": minor_version,
        "key": "energy",
        "data": {"energy_sources": list(kilder), "device_consumption": []},
    }
    hass.config.components.add("energy")


def _eldre_nett(importer, effekt=(), pris=None) -> dict:
    """Formatet i HA 2025.1, og med `power` slik det var før kildene ble slått sammen."""
    kilde = {
        "type": "grid",
        "flow_from": [
            {
                "stat_energy_from": sensor,
                "stat_cost": None,
                "entity_energy_price": pris,
                "number_energy_price": None,
            }
            for sensor in importer
        ],
        "flow_to": [],
        "cost_adjustment_day": 0.0,
    }
    if effekt:
        kilde["power"] = [{"stat_rate": sensor} for sensor in effekt]
    return kilde


def _nyere_nett(importer=IMPORT, **felt) -> dict:
    """Formatet med én kilde per nettilknytning."""
    return {
        "type": "grid",
        "stat_energy_from": importer,
        "stat_energy_to": None,
        "stat_cost": None,
        "entity_energy_price": None,
        "number_energy_price": None,
        **felt,
    }


async def _sensorsteg(hass: HomeAssistant, dso: str = "bkk") -> dict:
    flow = hass.config_entries.flow
    steg = await flow.async_init(DOMAIN, context={"source": "user"})
    steg = await flow.async_configure(steg["flow_id"], {**STEG1, "tso": dso})
    assert steg["step_id"] == "sensors"
    return steg


async def _forslag(hass: HomeAssistant, dso: str = "bkk") -> dict:
    """Det nettleseren fyller ut, uten mva-bryteren, som alltid skal stå av."""
    utfylt = _frontend_forhaandsutfylling((await _sensorsteg(hass, dso))["data_schema"])
    assert utfylt.pop(CONF_SPOTPRIS_INKL_MVA) is False
    return utfylt


# ---------------------------------------------------------------------------
# Kildene slik HA leverer dem
# ---------------------------------------------------------------------------


def test_noklene_finnes_i_denne_ha_versjonen() -> None:
    """Forslagene slår opp disse nøklene. Bytter HA dem, forsvinner forslagene stille."""
    rot = Path(ha_komponenter.__path__[0])
    kilder = {
        "nordpool/sensor.py": ['translation_key="current_price"'],
        "nordpool/entity.py": ['f"{area}-{entity_description.key}"'],
        # Leses fra koden, for Tibbers effektsensor står ikke i strings.json i nyere HA.
        "tibber/sensor.py": ['translation_key="power"', 'translation_key="last_meter_consumption"'],
    }
    for fil, linjer in kilder.items():
        kode = (rot / fil).read_text(encoding="utf-8")
        for linje in linjer:
            assert linje in kode, f"{fil} mangler {linje}"


# ---------------------------------------------------------------------------
# Nettselskap
# ---------------------------------------------------------------------------


async def test_nettselskap_maa_velges(hass: HomeAssistant) -> None:
    flow = hass.config_entries.flow
    steg = await flow.async_init(DOMAIN, context={"source": "user"})
    utfylt = _frontend_forhaandsutfylling(steg["data_schema"])
    assert "tso" not in utfylt
    with pytest.raises((InvalidData, vol.Invalid)):
        await flow.async_configure(steg["flow_id"], utfylt)
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_valgt_nettselskap_staar_etter_feil_i_samme_steg(hass: HomeAssistant, freezer) -> None:
    freezer.move_to("2027-01-06T10:00:00+00:00")
    flow = hass.config_entries.flow
    steg = await flow.async_init(DOMAIN, context={"source": "user"})
    # Valget finnes i skjemaet, men slutter å gjelde når året skifter underveis.
    freezer.move_to("2027-03-01T10:00:00+00:00")
    steg = await flow.async_configure(
        steg["flow_id"], {"tso": "elvia", "boligtype": "fritidsbolig", "norgespris_startvalg": "fra_nyttaar"}
    )
    assert steg["errors"]
    utfylt = _frontend_forhaandsutfylling(steg["data_schema"])
    assert (utfylt["tso"], utfylt["boligtype"]) == ("elvia", "fritidsbolig")


# ---------------------------------------------------------------------------
# Forslag
# ---------------------------------------------------------------------------


async def test_uten_kilder_er_skjemaet_tomt(hass: HomeAssistant) -> None:
    _maalere(hass)
    hass.states.async_set("sensor.nordpool_kwh_no5_nok", "0.8", PRIS)
    assert await _forslag(hass) == {}


async def test_nordpool_og_energy_gir_ferdig_utfylt_skjema(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    pris = _nordpool(hass)
    # `stat_rate` finnes ikke i HA 2025.1, men feltet skal leses der det står.
    _energy(hass, hass_storage, _eldre_nett([IMPORT], [HAN_EFFEKT]))
    steg = await _sensorsteg(hass)
    utfylt = _frontend_forhaandsutfylling(steg["data_schema"])
    assert utfylt == {
        CONF_POWER_SENSOR: HAN_EFFEKT,
        CONF_SPOT_PRICE_SENSOR: pris,
        CONF_SPOTPRIS_INKL_MVA: False,
        CONF_ENERGY_SENSOR: IMPORT,
    }
    steg = await hass.config_entries.flow.async_configure(steg["flow_id"], utfylt)
    assert steg["type"] == "create_entry"
    await hass.async_block_till_done()


async def test_energy_uten_effekt(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    _energy(hass, hass_storage, _eldre_nett([IMPORT]))
    assert await _forslag(hass) == {CONF_ENERGY_SENSOR: IMPORT}


async def test_energy_i_nyere_format(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    solcelle = {"type": "solar", "stat_energy_from": "sensor.sol", "stat_rate": "sensor.sol_effekt"}
    hass.states.async_set("sensor.sol", "10", ENERGI)
    hass.states.async_set("sensor.sol_effekt", "10", EFFEKT)
    _energy(hass, hass_storage, solcelle, _nyere_nett(stat_rate=HAN_EFFEKT), minor_version=5)
    assert await _forslag(hass) == {CONF_ENERGY_SENSOR: IMPORT, CONF_POWER_SENSOR: HAN_EFFEKT}


async def test_importsensoren_foreslaas_framfor_differansen(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    differanse = "sensor.energy_grid_net_power"
    hass.states.async_set(differanse, "-200", EFFEKT)
    kilde = _nyere_nett(
        stat_rate=differanse,
        power_config={"stat_rate_from": HAN_EFFEKT, "stat_rate_to": "sensor.han_eksport"},
    )
    _energy(hass, hass_storage, kilde, minor_version=5)
    assert (await _forslag(hass))[CONF_POWER_SENSOR] == HAN_EFFEKT


async def test_energy_satt_opp_men_tomt(hass: HomeAssistant) -> None:
    hass.config.components.add("energy")
    assert await _forslag(hass) == {}


async def test_energy_uten_kjent_api_stopper_ikke_oppsettet(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    _energy(hass, hass_storage, _eldre_nett([IMPORT], [HAN_EFFEKT]))
    # None i sys.modules gir ImportError, som om HA har flyttet modulen.
    with patch.dict("sys.modules", {"homeassistant.components.energy.data": None}):
        assert await _forslag(hass) == {}


async def test_flere_maalere_i_energy_gir_ingen(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    hass.states.async_set("sensor.hytte", "1", ENERGI)
    hass.states.async_set("sensor.hytte_effekt", "1", EFFEKT)
    _tibber(hass, "power", EFFEKT)
    _tibber(hass, "last_meter_consumption", ENERGI)
    _energy(hass, hass_storage, _eldre_nett([IMPORT, "sensor.hytte"], [HAN_EFFEKT, "sensor.hytte_effekt"]))
    assert await _forslag(hass) == {}


@pytest.mark.parametrize(
    "attributter",
    [
        {**ENERGI, "last_reset": "2026-12-29T00:00:00+01:00"},
        {**ENERGI, "state_class": "measurement"},
        {**ENERGI, "unit_of_measurement": "m³"},
        {"device_class": "energy", "state_class": "total"},
        {**ENERGI, "device_class": "energy_storage"},
    ],
)
async def test_teller_som_ikke_er_maalerstand(hass: HomeAssistant, hass_storage, attributter) -> None:
    hass.states.async_set(IMPORT, "12", attributter)
    _energy(hass, hass_storage, _eldre_nett([IMPORT]))
    assert await _forslag(hass) == {}


async def test_ekstern_statistikk_i_energy_er_ikke_en_sensor(hass: HomeAssistant, hass_storage) -> None:
    _energy(hass, hass_storage, _eldre_nett(["tibber:energy_consumption_hjem"]))
    assert await _forslag(hass) == {}


# ---------------------------------------------------------------------------
# Tibber
# ---------------------------------------------------------------------------


async def test_tibber_gir_maalere_men_aldri_spotpris(hass: HomeAssistant, hass_storage) -> None:
    effekt = _tibber(hass, "power", EFFEKT)
    _tibber(hass, "average_power", EFFEKT)
    maaler = _tibber(hass, "last_meter_consumption", ENERGI)
    doegn = _tibber(hass, "accumulated_consumption", {**ENERGI, "state_class": "total"})
    totalpris = _tibber(hass, "electricity_price", PRIS, verdi="1.2")
    _energy(hass, hass_storage, _eldre_nett([doegn], pris=totalpris))
    forslag = await _forslag(hass)
    assert forslag == {CONF_POWER_SENSOR: effekt, CONF_ENERGY_SENSOR: maaler}


async def test_to_tibber_hjem_gir_ingen(hass: HomeAssistant) -> None:
    for hjem in ("hus", "hytte"):
        _tibber(hass, "power", EFFEKT, hjem)
        _tibber(hass, "last_meter_consumption", ENERGI, hjem)
    assert await _forslag(hass) == {}


# ---------------------------------------------------------------------------
# Spotpris
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nordpool", "dso"),
    [
        ({"enhet": "SEK/kWh"}, "bkk"),
        ({"enhet": "EUR/kWh"}, "bkk"),
        ({"omrade": "SE3"}, "bkk"),
        ({"omrade": "SE3"}, "custom"),
        ({"omrade": "NO1"}, "bkk"),
        ({"nokkel": "daily_average"}, "bkk"),
    ],
)
async def test_nordpool_som_ikke_passer(hass: HomeAssistant, nordpool, dso) -> None:
    _nordpool(hass, **nordpool)
    assert await _forslag(hass, dso) == {}


async def test_nordpool_foer_foerste_pris_etter_omstart(hass: HomeAssistant) -> None:
    pris = _nordpool(hass, verdi="unknown")
    assert await _forslag(hass) == {CONF_SPOT_PRICE_SENSOR: pris}


async def test_egendefinert_nettselskap_har_ukjent_omraade(hass: HomeAssistant) -> None:
    pris = _nordpool(hass, "NO3")
    assert await _forslag(hass, "custom") == {CONF_SPOT_PRICE_SENSOR: pris}


async def test_flere_omraader_avgjoeres_bare_av_energy(hass: HomeAssistant, hass_storage) -> None:
    pris = _nordpool(hass, "NO5")
    _nordpool(hass, "NO1")
    assert await _forslag(hass) == {}
    _energy(hass, hass_storage, _eldre_nett(["sensor.finnes_ikke"], pris=pris))
    assert await _forslag(hass) == {CONF_SPOT_PRICE_SENSOR: pris}
    assert await _forslag(hass, "elvia") == {}


async def test_ukjent_pris_i_energy_foreslaas_ikke(hass: HomeAssistant, hass_storage) -> None:
    """En mal kan ha med mva, påslag og nettleie, og HA vet det ikke."""
    hass.states.async_set("sensor.min_totalpris", "1.9", PRIS)
    _energy(hass, hass_storage, _eldre_nett(["sensor.finnes_ikke"], pris="sensor.min_totalpris"))
    assert await _forslag(hass) == {}


async def test_egendefinert_nordpool_med_samme_domene(hass: HomeAssistant) -> None:
    _nordpool(hass)
    with patch.object(loader, "async_get_integration", return_value=SimpleNamespace(is_built_in=False)):
        assert await async_foreslaa_sensorer(hass, prisomrade="NO5", foerste_anlegg=True) == {}


# ---------------------------------------------------------------------------
# Brukerens valg
# ---------------------------------------------------------------------------


async def test_anlegg_nummer_to_faar_bare_spotpris(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    pris = _nordpool(hass)
    _energy(hass, hass_storage, _eldre_nett([IMPORT], [HAN_EFFEKT]))
    MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata()).add_to_hass(hass)
    assert await _forslag(hass) == {CONF_SPOT_PRICE_SENSOR: pris}


async def test_fjernet_forslag_kommer_ikke_tilbake_etter_feil(hass: HomeAssistant, hass_storage) -> None:
    _maalere(hass)
    pris = _nordpool(hass)
    _energy(hass, hass_storage, _eldre_nett([IMPORT], [HAN_EFFEKT]))
    hass.states.async_set("sensor.annen_effekt", "900", EFFEKT)
    hass.states.async_set("sensor.leverandor", "1.4", PRIS)
    valgt = {
        CONF_POWER_SENSOR: "sensor.annen_effekt",
        CONF_SPOT_PRICE_SENSOR: pris,
        CONF_SPOTPRIS_INKL_MVA: True,
        CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: "sensor.leverandor",
    }
    steg = await _sensorsteg(hass)
    steg = await hass.config_entries.flow.async_configure(steg["flow_id"], valgt)
    assert steg["errors"] == {CONF_SPOTPRIS_INKL_MVA: "nordpool_mva"}
    assert _frontend_forhaandsutfylling(steg["data_schema"]) == valgt
