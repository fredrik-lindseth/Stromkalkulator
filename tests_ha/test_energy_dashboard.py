"""Ekte Recorder-statistikk for korreksjon av månedsbeløp."""

import logging
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from homeassistant.components import sensor
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
    do_adhoc_statistics,
    statistics_during_period,
)

from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.sensor import AkkumulertKostnadSensor


@pytest.fixture
def mock_recorder_before_hass(recorder_db_url):
    """Klargjør testdatabasen før HA- og integrasjonsfixturene starter."""


async def test_nedjustering_av_akkumulert_kostnad_og_maanedsskifte(recorder_mock, hass, freezer, monkeypatch):
    """Januarkorreksjonen blir negativt delta. Ny måned starter egen syklus."""
    start = datetime(2027, 1, 31, 22, 45, tzinfo=UTC)
    freezer.move_to(start)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = MockConfigEntry(domain=DOMAIN)
    coordinator = DataUpdateCoordinator(hass, logging.getLogger(__name__), name=DOMAIN, config_entry=entry)
    coordinator.async_set_updated_data({"current_month": "2027-01", "monthly_accumulated_cost_kr": 0})
    monkeypatch.setattr(AkkumulertKostnadSensor, "_attr_entity_registry_enabled_default", True)
    kostnad = AkkumulertKostnadSensor(coordinator, entry)
    assert await async_setup_component(hass, sensor.DOMAIN, {})
    await hass.data[sensor.DATA_COMPONENT].async_add_entities([kostnad])
    entity_id = kostnad.entity_id

    async def publiser(minutter, maaned, kroner):
        tidspunkt = start + timedelta(minutes=minutter)
        freezer.move_to(tidspunkt)
        coordinator.async_set_updated_data({"current_month": maaned, "monthly_accumulated_cost_kr": kroner})
        await async_wait_recording_done(hass)
        registrert = hass.states.get(entity_id)
        assert registrert is not None
        assert float(registrert.state) == kroner
        freezer.move_to(tidspunkt + timedelta(minutes=5))
        do_adhoc_statistics(hass, start=tidspunkt)
        await async_wait_recording_done(hass)
        return registrert.attributes["last_reset"]

    januar = await publiser(0, "2027-01", 0)
    assert await publiser(5, "2027-01", 90) == januar
    assert await publiser(10, "2027-01", 55) == januar
    assert await publiser(15, "2027-02", 5) != januar

    statistikk = await hass.async_add_executor_job(
        partial(statistics_during_period, hass, start, statistic_ids={entity_id}, period="5minute")
    )
    assert [rad["sum"] for rad in statistikk[entity_id]] == [0, 90, 55, 60]
