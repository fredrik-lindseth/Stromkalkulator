"""Knytter reparasjonsvarsler til anlegget de gjelder."""

from __future__ import annotations

from inspect import signature
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import issue_registry as ir

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


def varselanlegg(entry: ConfigEntry) -> dict[str, Any]:
    """Argumentet som lar Home Assistant skjule varselet når anlegget er slått av.

    Kom i 2026.11. Eldre versjoner kjenner det ikke og ville kastet TypeError.
    """
    if "config_entry_id" in signature(ir.async_create_issue).parameters:
        return {"config_entry_id": entry.entry_id}
    return {}
