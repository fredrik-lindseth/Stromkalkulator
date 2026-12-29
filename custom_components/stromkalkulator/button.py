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

from .entity import DEVICE_FORRIGE_MAANED, StromkalkulatorEntity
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
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import NettleieCoordinator, StromkalkulatorConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StromkalkulatorConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up button platform."""
    coordinator: NettleieCoordinator = entry.runtime_data
    async_add_entities([FakturaRapportButton(coordinator, entry)])


class FakturaRapportButton(StromkalkulatorEntity, ButtonEntity):
    """Knapp som genererer fakturaverifiserings-rapport."""

    _attr_translation_key = "lag_fakturarapport"
    _device_group = DEVICE_FORRIGE_MAANED

    def __init__(self, coordinator: NettleieCoordinator, entry: StromkalkulatorConfigEntry) -> None:
        """Initialize the button."""
        super().__init__(coordinator, entry, "lag_fakturarapport")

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
