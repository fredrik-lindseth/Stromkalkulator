"""Kjenn igjen innebygde sensorer selv om brukeren har endret navnet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant import loader
from homeassistant.helpers import entity_registry as er

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def async_er_innebygd_sensor(
    hass: HomeAssistant, sensor: str, domene: str, nokler: frozenset[str]
) -> bool:
    """Bare direkte kilder fra HA. En mal eller et tillegg kan gi andre verdier."""
    kilde = er.async_get(hass).async_get(sensor)
    if (
        not kilde
        or kilde.platform != domene
        or kilde.translation_key not in nokler
        or not kilde.config_entry_id
    ):
        return False
    entry = hass.config_entries.async_get_entry(kilde.config_entry_id)
    if not entry or entry.domain != domene:
        return False
    try:
        integrasjon = await loader.async_get_integration(hass, domene)
    except loader.IntegrationNotFound:
        return False
    return integrasjon.is_built_in is True


async def async_er_tibber_periodeteller(hass: HomeAssistant, sensor: str | None) -> bool:
    """Tibbers døgn- og timetellere kan korrigeres og starter jevnlig på null."""
    if not sensor:
        return False
    return await async_er_innebygd_sensor(
        hass, sensor, "tibber", frozenset({"accumulated_consumption", "accumulated_consumption_last_hour"})
    )
