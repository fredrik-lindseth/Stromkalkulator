"""Tibber Pulse kan ha flere kWh-sensorer med gyldig state_class."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant import loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stromkalkulator.const import CONF_ENERGY_SENSOR, DOMAIN
from custom_components.stromkalkulator.sensorkilder import async_er_tibber_periodeteller
from tests_ha.test_konfig import (
    POWER_SENSOR,
    SPOT_SENSOR,
    _basisdata,
    _frontend_forhaandsutfylling,
    _last,
    _sett_states,
)


def _sensor(hass, nokkel, plattform="tibber"):
    kilde = MockConfigEntry(domain=plattform)
    kilde.add_to_hass(hass)
    sensor = er.async_get(hass).async_get_or_create(
        "sensor",
        plattform,
        f"bolig_rt_{nokkel}",
        config_entry=kilde,
        suggested_object_id="omdopt",
        translation_key=nokkel,
    )
    klasse = "total" if nokkel == "accumulated_consumption" else "total_increasing"
    verdi = "12345" if nokkel == "last_meter_consumption" else "15.50"
    hass.states.async_set(sensor.entity_id, verdi, {"unit_of_measurement": "kWh", "state_class": klasse})
    return sensor.entity_id


@pytest.mark.parametrize("nokkel", ["accumulated_consumption", "accumulated_consumption_last_hour"])
async def test_nytt_anlegg_krever_maalerstand(hass: HomeAssistant, nokkel: str) -> None:
    _sett_states(hass)
    flow = hass.config_entries.flow
    steg = await flow.async_init(DOMAIN, context={"source": "user"})
    steg = await flow.async_configure(
        steg["flow_id"], {"tso": "bkk", "boligtype": "bolig", "norgespris_startvalg": "av"}
    )
    felt = {"power_sensor": POWER_SENSOR, "spot_price_sensor": SPOT_SENSOR}
    sensor = _sensor(hass, nokkel)
    steg = await flow.async_configure(steg["flow_id"], {**felt, CONF_ENERGY_SENSOR: sensor})
    assert steg["errors"] == {CONF_ENERGY_SENSOR: "tibber_periodeteller"}
    assert not hass.config_entries.async_entries(DOMAIN)
    maaler = _sensor(hass, "last_meter_consumption")
    steg = await flow.async_configure(steg["flow_id"], {**felt, CONF_ENERGY_SENSOR: maaler})
    assert steg["type"] == "create_entry"
    await hass.async_block_till_done()


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
async def test_timekorreksjon_og_bytte_av_sensor(hass: HomeAssistant, freezer, inngang: str) -> None:
    await hass.config.async_update(time_zone="Europe/Oslo")
    freezer.move_to("2026-12-23T20:59:00+01:00")
    _sett_states(hass)
    sensor = _sensor(hass, "accumulated_consumption")
    data = _basisdata(energy_sensor=sensor, tariffmodus="catalog")
    entry = MockConfigEntry(domain=DOMAIN, title="Hjem", version=6, data=data)
    coord = await _last(hass, entry)
    register = ir.async_get(hass)
    issue_id = f"tibber_periodeteller_{entry.entry_id}"
    for verdi in ("15.40", "15.43"):
        freezer.tick(timedelta(minutes=1))
        hass.states.async_set(sensor, verdi, {"unit_of_measurement": "kWh", "state_class": "total"})
        await coord.async_refresh()
    assert register.async_get_issue(DOMAIN, f"energi_delta_forkastet_{entry.entry_id}") is None
    varsel = register.async_get_issue(DOMAIN, issue_id)
    assert varsel.learn_more_url.endswith("docs/input-sensorer.md#tibber-pulse")
    assert varsel.translation_placeholders == {
        "anlegg": "Hjem",
        "sensor": sensor,
    }
    assert entry.data == data
    forbruk = coord.data["monthly_consumption_total_kwh"]
    assert forbruk == pytest.approx(0.03)
    if inngang == "reconfigure":
        manager = hass.config_entries.flow
        steg = await entry.start_reconfigure_flow(hass)
    else:
        manager = hass.config_entries.options
        steg = await manager.async_init(entry.entry_id)
    felt = _frontend_forhaandsutfylling(steg["data_schema"])
    steg = await manager.async_configure(steg["flow_id"], dict(felt))
    assert steg["errors"] == {CONF_ENERGY_SENSOR: "tibber_periodeteller"}
    maaler = _sensor(hass, "last_meter_consumption")
    await manager.async_configure(steg["flow_id"], {**felt, CONF_ENERGY_SENSOR: maaler})
    await hass.async_block_till_done()
    assert entry.data[CONF_ENERGY_SENSOR] == maaler
    assert register.async_get_issue(DOMAIN, issue_id) is None
    assert entry.runtime_data.data["monthly_consumption_total_kwh"] == forbruk
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(maaler, "12346", {"unit_of_measurement": "kWh", "state_class": "total_increasing"})
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.data["monthly_consumption_total_kwh"] == pytest.approx(forbruk + 1)


async def test_stort_positivt_sprang_varsles_fortsatt(hass: HomeAssistant, freezer) -> None:
    _sett_states(hass)
    sensor = _sensor(hass, "accumulated_consumption")
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata(energy_sensor=sensor))
    coord = await _last(hass, entry)
    freezer.tick(timedelta(minutes=1))
    hass.states.async_set(sensor, "1015.50", {"unit_of_measurement": "kWh", "state_class": "total"})
    await coord.async_refresh()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"energi_delta_forkastet_{entry.entry_id}")
    assert issue.translation_key == "energi_delta_forkastet"
    assert issue.translation_placeholders["kwh"] == "1000.0"
    assert issue.translation_placeholders["grense_kw"] == "500"


async def test_lite_fall_og_stor_okning_har_egne_rad(hass: HomeAssistant, freezer) -> None:
    """Et lite fall skal være leselig. Neste sprang oppdaterer det samme varselet."""
    await hass.config.async_update(time_zone="Europe/Oslo")
    freezer.move_to("2026-12-23T20:59:00+01:00")
    _sett_states(hass)
    sensor = _sensor(hass, "last_meter_consumption")
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata(energy_sensor=sensor))
    coord = await _last(hass, entry)
    register = ir.async_get(hass)
    issue_id = f"energi_delta_forkastet_{entry.entry_id}"

    async def les(verdi):
        freezer.tick(timedelta(minutes=1))
        hass.states.async_set(
            sensor, verdi, {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
        )
        await coord.async_refresh()
        return register.async_get_issue(DOMAIN, issue_id)

    assert await les("12344.98") is None
    fall = await les("12344.99")
    assert fall.translation_key == "energi_tellerfall"
    assert fall.translation_placeholders == {
        "sensor": sensor,
        "kwh": "0.02",
        "dato": "23.12.2026",
        "tid": "20:59",
    }
    sprang = await les("13344.99")
    assert sprang.translation_key == "energi_delta_forkastet"
    assert sprang.translation_placeholders["grense_kw"] == "500"
    assert sprang.translation_placeholders["kwh"] == "1000.0"


async def test_liknende_kilder_skal_ikke_stoppes(hass: HomeAssistant) -> None:
    assert not await async_er_tibber_periodeteller(hass, "sensor.tibber_pulse_accumulated_consumption")
    mal = _sensor(hass, "accumulated_consumption", "template")
    assert not await async_er_tibber_periodeteller(hass, mal)
    sensor = _sensor(hass, "accumulated_consumption")
    with patch.object(loader, "async_get_integration", return_value=SimpleNamespace(is_built_in=False)):
        assert not await async_er_tibber_periodeteller(hass, sensor)
