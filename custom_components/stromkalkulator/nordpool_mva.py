"""Oppdag «inkl. mva» bare når HA kan bekrefte en direkte Nord Pool-pris."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.util import dt as dt_util

from .const import (
    AVGIFTSSONE_OPTIONS,
    AVGIFTSSONE_STANDARD,
    CONF_AVGIFTSSONE,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    get_mva_sats_ved,
)
from .sensorkilder import async_er_innebygd_sensor

if TYPE_CHECKING:
    from collections.abc import Mapping
    from typing import Any

    from homeassistant.core import HomeAssistant


# Nord Pool har også sensorer for blant annet valutakurs og tidspunkt.
_PRISER = frozenset(
    {
        "current_price",
        "last_price",
        "next_price",
        "lowest_price",
        "highest_price",
        "block_average",
        "block_min",
        "block_max",
        "daily_average",
    }
)


async def async_nordpool_mva_konflikt(hass: HomeAssistant, data: Mapping[str, Any]) -> bool:
    """HA-kildens priser er uten mva. Et tillegg med samme domene kan legge den på."""
    sensor = data.get(CONF_SPOT_PRICE_SENSOR)
    if not data.get(CONF_SPOTPRIS_INKL_MVA) or not sensor:
        return False
    sone = data.get(CONF_AVGIFTSSONE, AVGIFTSSONE_STANDARD)
    if sone not in AVGIFTSSONE_OPTIONS or get_mva_sats_ved(sone, dt_util.now().date()) == 0:
        return False
    return await async_er_innebygd_sensor(hass, sensor, "nordpool", _PRISER)
