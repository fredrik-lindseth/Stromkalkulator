"""Avtaleperioder for Norgespris per målepunkt."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Final
from zoneinfo import ZoneInfo

from .const import CONF_HAR_NORGESPRIS

if TYPE_CHECKING:
    from collections.abc import Mapping

OSLO: Final = ZoneInfo("Europe/Oslo")
CONF_NORGESPRIS_AVTALER: Final = "norgespris_avtaler"
CONF_NORGESPRIS_FRA: Final = "norgespris_fra"
NORGESPRIS_LEGACY_FRA: Final = datetime(2025, 10, 1, tzinfo=OSLO)
NORGESPRIS_LEGACY_AAR: Final = 2026
CONFIG_ENTRY_VERSION: Final = 6


def norsk_tid(tidspunkt: datetime) -> datetime:
    """Les en tidssonefri skjemaverdi som norsk lokaltid."""
    if tidspunkt.tzinfo is None:
        return tidspunkt.replace(tzinfo=OSLO)
    return tidspunkt.astimezone(OSLO)


def norgespris_avtaleaar(tidspunkt: datetime) -> int:
    """Første avtaleperiode startet høsten 2025 og varte ut 2026."""
    return max(NORGESPRIS_LEGACY_AAR, norsk_tid(tidspunkt).year)


def norgespris_avtaler(data: Mapping[str, object]) -> dict[str, str | None]:
    """Les eksplisitte valg. Et gammelt ja gjelder bare første periode."""
    lagret = data.get(CONF_NORGESPRIS_AVTALER)
    if isinstance(lagret, dict):
        return {
            aar: start
            for aar, start in lagret.items()
            if isinstance(aar, str) and (isinstance(start, str) or start is None)
        }
    if data.get(CONF_HAR_NORGESPRIS) is True:
        return {str(NORGESPRIS_LEGACY_AAR): NORGESPRIS_LEGACY_FRA.isoformat()}
    return {}


def norgespris_start_fra_verdi(verdi: object) -> datetime | None:
    """Les tidspunkt fra skjemafeltene eller et tidligere lagret valg."""
    if isinstance(verdi, str):
        try:
            verdi = datetime.fromisoformat(verdi)
        except ValueError:
            return None
    if not isinstance(verdi, datetime):
        return None
    tidspunkt = norsk_tid(verdi)
    # En lokal tid i vårens sprang finnes ikke. Et offset fra skjemaet
    # skiller også mellom de to forekomstene av kl. 02 ved vintertid.
    if tidspunkt.astimezone(UTC).astimezone(OSLO) != tidspunkt:
        return None
    return tidspunkt


def norgespris_start_ved(data: Mapping[str, object], tidspunkt: datetime) -> datetime | None:
    """Start for perioden som inneholder tidspunktet, også før starten."""
    aar = norgespris_avtaleaar(tidspunkt)
    lagret = data.get(CONF_NORGESPRIS_AVTALER)
    if isinstance(lagret, dict):
        start = norgespris_start_fra_verdi(lagret.get(str(aar)))
        if start is not None and start >= NORGESPRIS_LEGACY_FRA and norgespris_avtaleaar(start) == aar:
            return start
    elif aar == NORGESPRIS_LEGACY_AAR and data.get(CONF_HAR_NORGESPRIS) is True:
        return NORGESPRIS_LEGACY_FRA
    return None


def har_norgespris_ved(data: Mapping[str, object], tidspunkt: datetime) -> bool:
    """Om intervallet begynner i anleggets bekreftede avtaleperiode."""
    start = norgespris_start_ved(data, tidspunkt)
    return start is not None and norsk_tid(tidspunkt).astimezone(UTC) >= start.astimezone(UTC)
