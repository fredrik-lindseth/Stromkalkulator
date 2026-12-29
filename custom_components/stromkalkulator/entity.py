"""Felles grunnlag for alle entitetene i Strømkalkulator."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DSO, DEFAULT_DSO, DEFAULT_NAME, DOMAIN, MANUFACTURER
from .dso import DSO_LIST

if TYPE_CHECKING:
    from .coordinator import NettleieCoordinator, StromkalkulatorConfigEntry
    from .dso import DSOEntry

# Gruppene er siste ledd i enhetens id i registeret. Endres en av dem, får
# brukeren en ny enhet og mister rom og egne navn på den gamle.
DEVICE_NETTLEIE = "stromkalkulator"
DEVICE_STROMSTOTTE = "stromstotte"
DEVICE_NORGESPRIS = "norgespris"
DEVICE_MAANEDLIG = "maanedlig"
DEVICE_FORRIGE_MAANED = "forrige_maaned"
DEVICE_EKSPORT = "eksport"

# DEVICE_NETTLEIE mangler, for navnet dens har nettselskapet i seg.
_ENHETSNAVN = {
    DEVICE_STROMSTOTTE: "Strømstøtte",
    DEVICE_NORGESPRIS: "Norgespris",
    DEVICE_MAANEDLIG: "Månedlig forbruk",
    DEVICE_FORRIGE_MAANED: "Forrige måned",
    DEVICE_EKSPORT: "Eksport (solceller)",
}


class StromkalkulatorEntity(CoordinatorEntity["NettleieCoordinator"]):
    """Entitet som leser fra coordinatoren og hører til en av enhetsgruppene."""

    _attr_has_entity_name = True
    _attr_unique_id: str
    _device_group: str = DEVICE_NETTLEIE

    def __init__(
        self,
        coordinator: NettleieCoordinator,
        entry: StromkalkulatorConfigEntry,
        unique_suffix: str,
    ) -> None:
        """Knytt entiteten til anlegget gjennom entry_id."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._dso: DSOEntry = DSO_LIST.get(entry.data.get(CONF_DSO, DEFAULT_DSO), DSO_LIST[DEFAULT_DSO])

    @property
    def device_info(self) -> DeviceInfo:
        """Enheten entiteten vises under. Den er en beregning, ikke et apparat."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._entry.entry_id}_{self._device_group}")},
            name=_ENHETSNAVN.get(self._device_group, f"Nettleie ({self._dso['name']})"),
            manufacturer=MANUFACTURER,
            model=DEFAULT_NAME,
            entry_type=DeviceEntryType.SERVICE,
        )

    def _spot_price_valid(self) -> bool:
        """True hvis coordinator har gyldig spotpris (ikke kaldstart/bortfall).

        Mangler nøkkelen (eldre data eller test-stub) antas spot gyldig, slik at
        gatingen ikke gjør ellers fungerende sensorer utilgjengelige.
        """
        return bool(self.coordinator.data and self.coordinator.data.get("spot_price_valid", True))
