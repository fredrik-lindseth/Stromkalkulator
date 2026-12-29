"""Binary sensor platform for Strømkalkulator."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory

from .const import STROMSTOTTE_LEVEL
from .entity import DEVICE_NORGESPRIS, DEVICE_STROMSTOTTE, StromkalkulatorEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .coordinator import NettleieCoordinator, StromkalkulatorConfigEntry

# Coordinator-basert plattform uten egen I/O ved oppdatering: 0 er HA-
# konvensjonen for coordinator-entiteter (ubegrenset parallellitet).
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: StromkalkulatorConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensor platform."""
    coordinator: NettleieCoordinator = entry.runtime_data
    async_add_entities(
        [
            KapasitetVarselBinarySensor(coordinator, entry),
            MaaledataProblemBinarySensor(coordinator, entry),
            NorgesprisAktivBinarySensor(coordinator, entry),
            StromstotteAktivBinarySensor(coordinator, entry),
        ]
    )


class StromkalkulatorBinarySensor(StromkalkulatorEntity, BinarySensorEntity):
    """Base class for Strømkalkulator binary sensors."""


class KapasitetVarselBinarySensor(StromkalkulatorBinarySensor):
    """Varsler når effekten nærmer seg neste kapasitetstrinn."""

    _attr_translation_key = "kapasitet_varsel"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: NettleieCoordinator, entry: StromkalkulatorConfigEntry) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry, "kapasitet_varsel")

    @property
    def is_on(self) -> bool | None:
        """True når margin til neste kapasitetstrinn er under terskelen."""
        if self.coordinator.data:
            return bool(self.coordinator.data.get("kapasitet_varsel", False))
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra attributes."""
        if self.coordinator.data:
            return {
                "margin_kw": self.coordinator.data.get("margin_neste_trinn_kw"),
                "fastledd_metode": self.coordinator.data.get("fastledd_metode"),
                "trinnforskjell_kr_mnd": self.coordinator.data.get("trinnforskjell_kr_mnd"),
            }
        return None


class MaaledataProblemBinarySensor(StromkalkulatorBinarySensor):
    """Vakthold: på når en input-sensor har sviktet.

    Aldri spot-gatet. Poenget med sensoren er å si fra når inputen er borte, og
    et bortfall av spotprisen er nettopp et av tilfellene den skal fange. Gates
    den på gyldig spot, blir den utilgjengelig akkurat når den trengs.
    """

    _attr_translation_key = "maaledata_problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: NettleieCoordinator, entry: StromkalkulatorConfigEntry) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry, "maaledata_problem")

    @property
    def is_on(self) -> bool | None:
        """True når minst ett vakthold-problem er aktivt."""
        if self.coordinator.data:
            return bool(self.coordinator.data.get("maaledata_problem", False))
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Hvilke inputer som svikter, og hvor lenge."""
        if not self.coordinator.data:
            return None
        problemer = self.coordinator.data.get("input_problemer") or []
        return {
            "problemer": problemer,
            "antall_problemer": len(problemer),
            "berorte_inputer": [p.get("input") for p in problemer],
            "sist_energi_okning": self.coordinator.data.get("sist_energi_okning"),
            "spotpris_gyldig": self.coordinator.data.get("spot_price_valid"),
            "leverandorpris_gyldig": self.coordinator.data.get("leverandorpris_gyldig"),
            "frossen_terskel_timer": self.coordinator.data.get("energi_frossen_terskel_timer"),
        }


class NorgesprisAktivBinarySensor(StromkalkulatorBinarySensor):
    """Viser om Norgespris er aktiv for kontoen.

    Ren av/på-status uten device_class: dette er ikke et problem eller en
    varsel, bare en indikator på hvilken prismodell som gjelder.
    """

    _device_group = DEVICE_NORGESPRIS
    _attr_translation_key = "norgespris_aktiv"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: NettleieCoordinator, entry: StromkalkulatorConfigEntry) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry, "norgespris_aktiv")

    @property
    def is_on(self) -> bool | None:
        """True når Norgespris er aktiv."""
        if self.coordinator.data:
            return bool(self.coordinator.data.get("har_norgespris", False))
        return None


class StromstotteAktivBinarySensor(StromkalkulatorBinarySensor):
    """Viser om strømstøtte er aktiv nå (spotpris over terskel).

    Ingen device_class: «på» betyr at timen gir strømstøtte, ikke et problem.
    Spot-gatet: uten gyldig spotpris kan vi ikke avgjøre støtten, så is_on er
    None (unavailable) i stedet for en misvisende «av».
    """

    _device_group = DEVICE_STROMSTOTTE
    _attr_translation_key = "stromstotte_aktiv"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: NettleieCoordinator, entry: StromkalkulatorConfigEntry) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, entry, "stromstotte_aktiv")

    @property
    def is_on(self) -> bool | None:
        """True når strømstøtte er aktiv (None ved manglende/ugyldig spotdata)."""
        if self.coordinator.data and self._spot_price_valid():
            return bool(self.coordinator.data.get("stromstotte", 0) > 0)
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return attributes."""
        if self.coordinator.data:
            spot_price = self.coordinator.data.get("spot_price", 0)
            terskel = self.coordinator.data.get("stromstotte_terskel", STROMSTOTTE_LEVEL)
            stromstotte = self.coordinator.data.get("stromstotte", 0)
            boligtype = self.coordinator.data.get("boligtype", "bolig")
            return {
                "spotpris": spot_price,
                "terskel": terskel,
                "over_terskel": spot_price > terskel,
                "stromstotte_per_kwh": stromstotte,
                "boligtype": boligtype,
                "note": f"Timer hvor spotpris > {terskel * 100:.2f} øre/kWh gir strømstøtte på fakturaen",
            }
        return None
