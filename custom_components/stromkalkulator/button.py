"""Button-platform for Strømkalkulator.

Knappen legger fakturaverifiserings-rapporten i et varsel i Home Assistant.
Rapporten bygges i fakturarapport.py, som ikke avhenger av Home Assistant.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.components.persistent_notification import async_create
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DEFAULT_NAME, DOMAIN, MANUFACTURER
from .fakturarapport import RAPPORTTITTEL, lag_fakturarapport

# Coordinator-basert entitet uten egen I/O ved oppdatering: 0 er HA-konvensjonen
# for coordinator-plattformer (ubegrenset parallellitet, coordinateren styrer).
PARALLEL_UPDATES = 0


def _read_manifest_version() -> str:
    """Les versjon fra manifest.json (kun ved import for å unngå blocking I/O)."""
    try:
        manifest_path = Path(__file__).parent / "manifest.json"
        return str(json.loads(manifest_path.read_text()).get("version", "ukjent"))
    except (OSError, ValueError):
        return "ukjent"


_MANIFEST_VERSION: str = _read_manifest_version()

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import NettleieCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button platform."""
    coordinator: NettleieCoordinator = entry.runtime_data
    async_add_entities([FakturaRapportButton(coordinator, entry)])


class FakturaRapportButton(CoordinatorEntity, ButtonEntity):
    """Knapp som genererer fakturaverifiserings-rapport."""

    _attr_has_entity_name = True
    _attr_translation_key = "lag_fakturarapport"

    def __init__(self, coordinator: NettleieCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_lag_fakturarapport"

    @property
    def device_info(self) -> DeviceInfo:
        from homeassistant.helpers.device_registry import DeviceInfo

        return DeviceInfo(
            identifiers={(DOMAIN, f"{self._entry.entry_id}_forrige_maaned")},
            name="Forrige måned",
            manufacturer=MANUFACTURER,
            model=DEFAULT_NAME,
        )

    async def async_press(self) -> None:
        """Lag rapporten og legg den i et varsel."""
        async_create(
            self.hass,
            lag_fakturarapport(self.coordinator.data, self._entry.data, _MANIFEST_VERSION),
            title=RAPPORTTITTEL,
            # notification_id blir aldri en del av teksten som deles. Den gjør
            # bare at et nytt trykk erstatter forrige rapport for samme anlegg.
            notification_id=f"stromkalkulator_fakturarapport_{self._entry.entry_id}",
        )
