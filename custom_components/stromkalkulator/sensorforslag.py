"""Foreslå sensorer i oppsettet fra det Home Assistant alt vet.

Et forslag brukeren ikke legger merke til, blir et valg. Derfor foreslås bare
kilder der HA selv forteller hva sensoren måler, og ingenting når flere kan
være riktige. Entitetsnavn brukes aldri, for dem kan brukeren endre.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypeGuard

from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_ENERGY_SENSOR,
    CONF_POWER_SENSOR,
    CONF_SPOT_PRICE_SENSOR,
    INPUT_ROLLE_EFFEKT,
    INPUT_ROLLE_ENERGI,
    INPUT_ROLLE_SPOTPRIS,
)
from .inputadapter import KUMULATIVE_STATE_CLASS, vurder_enhet
from .sensorkilder import async_er_innebygd_sensor

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from homeassistant.core import HomeAssistant

_NORDPOOL_PRIS = "current_price"
_TIBBER_EFFEKT = "power"
_TIBBER_MAALERSTAND = "last_meter_consumption"

# Nord Pool-integrasjonen lager unique_id som «NO5-current_price».
_NORDPOOL_NORGE = {f"NO{nummer}-{_NORDPOOL_PRIS}": f"NO{nummer}" for nummer in range(1, 6)}


async def async_foreslaa_sensorer(
    hass: HomeAssistant, *, prisomrade: str | None, foerste_anlegg: bool
) -> dict[str, str]:
    """Forslag per felt. Et felt uten sikker kilde er ikke med.

    `prisomrade` er None når nettselskapet ikke er i katalogen. Målere foreslås
    bare for det første anlegget: med ett anlegg fra før vet ikke HA om måleren
    hører til huset eller hytten.

    Prisen fra Tibber og en vilkårlig pris i Energy foreslås ikke som spotpris.
    Tibbers pris har med mva og opprinnelsesgaranti, og Energy sier ikke hva
    prisen inneholder.
    """
    nett = await _async_nettkilder(hass)
    forslag = {CONF_SPOT_PRICE_SENSOR: await _async_spotpris(hass, nett, prisomrade)}
    if foerste_anlegg:
        forslag[CONF_POWER_SENSOR] = await _async_effekt(hass, nett)
        forslag[CONF_ENERGY_SENSOR] = await _async_energi(hass, nett)
    return {felt: sensor for felt, sensor in forslag.items() if sensor}


async def _async_nettkilder(hass: HomeAssistant) -> list[Mapping[str, Any]]:
    """Strøm fra nettet i Energy-oppsettet, som én liste uansett HA-versjon.

    Eldre HA har én nettkilde med listene `flow_from` og `power`. Nyere har én
    kilde per nettilknytning med feltene rett på.
    """
    if "energy" not in hass.config.components:
        return []
    try:
        from homeassistant.components.energy.data import async_get_manager
    except ImportError:
        return []

    data: Mapping[str, Any] = (await async_get_manager(hass)).data or {}
    kilder: list[Mapping[str, Any]] = []
    for kilde in data.get("energy_sources", []):
        if kilde.get("type") != "grid":
            continue
        if "flow_from" in kilde:
            kilder.extend([*kilde["flow_from"], *kilde.get("power", [])])
        else:
            kilder.append(kilde)
    return kilder


async def _async_spotpris(
    hass: HomeAssistant, nett: list[Mapping[str, Any]], prisomrade: str | None
) -> str | None:
    """Gjeldende pris i NOK fra den innebygde Nord Pool-integrasjonen, som er uten mva."""
    register = er.async_get(hass)
    priser: dict[str, str] = {}
    for sensor in await _async_innebygde(hass, "nordpool", _NORDPOOL_PRIS):
        oppforing = register.async_get(sensor)
        omrade = _NORDPOOL_NORGE.get(oppforing.unique_id) if oppforing else None
        if omrade and _passer(sensor, hass, INPUT_ROLLE_SPOTPRIS):
            priser[sensor] = omrade

    # Har brukeren flere områder, kan prisen i Energy avgjøre hvilket som gjelder.
    valgte = {pris for kilde in nett if (pris := kilde.get("entity_energy_price")) in priser}
    valgt = _eneste(valgte or priser)
    if valgt is None or (prisomrade is not None and priser[valgt] != prisomrade):
        return None
    return valgt


async def _async_effekt(hass: HomeAssistant, nett: list[Mapping[str, Any]]) -> str | None:
    valgte: set[str] = set()
    for kilde in nett:
        # Med egne sensorer for import og eksport lager Energy en ny sensor for
        # differansen. Importsensoren er den effektmåleren skal være.
        sensor: str | None = (kilde.get("power_config") or {}).get("stat_rate_from") or kilde.get("stat_rate")
        if _passer(sensor, hass, INPUT_ROLLE_EFFEKT, "power"):
            valgte.add(sensor)
    return _eneste(valgte or await _async_tibber(hass, _TIBBER_EFFEKT, INPUT_ROLLE_EFFEKT, "power"))


async def _async_energi(hass: HomeAssistant, nett: list[Mapping[str, Any]]) -> str | None:
    register = er.async_get(hass)
    valgte: set[str] = set()
    for kilde in nett:
        sensor: str | None = kilde.get("stat_energy_from")
        if not _passer(sensor, hass, INPUT_ROLLE_ENERGI, "energy"):
            continue
        oppforing = register.async_get(sensor)
        if oppforing and oppforing.platform == "tibber" and oppforing.translation_key != _TIBBER_MAALERSTAND:
            continue
        valgte.add(sensor)
    return _eneste(valgte or await _async_tibber(hass, _TIBBER_MAALERSTAND, INPUT_ROLLE_ENERGI, "energy"))


async def _async_tibber(hass: HomeAssistant, nokkel: str, rolle: str, device_class: str) -> list[str]:
    return [
        sensor
        for sensor in await _async_innebygde(hass, "tibber", nokkel)
        if _passer(sensor, hass, rolle, device_class)
    ]


async def _async_innebygde(hass: HomeAssistant, domene: str, nokkel: str) -> list[str]:
    """Sensorene med denne translation_key fra integrasjonen som følger med HA."""
    register = er.async_get(hass)
    return [
        oppforing.entity_id
        for entry in hass.config_entries.async_entries(domene)
        for oppforing in er.async_entries_for_config_entry(register, entry.entry_id)
        if oppforing.translation_key == nokkel
        and await async_er_innebygd_sensor(hass, oppforing.entity_id, domene, frozenset({nokkel}))
    ]


def _passer(
    sensor: str | None, hass: HomeAssistant, rolle: str, device_class: str | None = None
) -> TypeGuard[str]:
    """Om sensoren finnes nå og oppgir en enhet og type som passer feltet.

    Verdien sjekkes ikke, for en kilde kan være `unknown` rett etter en omstart.
    Id-ene i Energy kan også være statistikk uten entitet, og de har ingen state.
    """
    state = hass.states.get(sensor) if sensor else None
    if state is None:
        return False
    enhet = state.attributes.get("unit_of_measurement")
    if not enhet or isinstance(vurder_enhet(enhet, rolle), str):
        return False
    if device_class and state.attributes.get("device_class") != device_class:
        return False
    if rolle != INPUT_ROLLE_ENERGI:
        return True
    # Energy godtar tellere som nullstilles, for eksempel utility_meter per
    # døgn. Fakturakontrollen trenger samlet målerstand.
    return (
        state.attributes.get("state_class") in KUMULATIVE_STATE_CLASS
        and state.attributes.get("last_reset") is None
    )


def _eneste(sensorer: Iterable[str]) -> str | None:
    """Den ene kandidaten, eller None når det er ingen eller flere å velge mellom."""
    kandidater = list(sensorer)
    return kandidater[0] if len(kandidater) == 1 else None
