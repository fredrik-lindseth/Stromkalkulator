"""Dagens kostnadsposter og dekning fra de samme avlesningene som dagskostnaden."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isclose, isfinite
from typing import TYPE_CHECKING, Any

from .avregning import OSLO, Intervallkvalitet, Utfall, krev_aware, lokal_dato

if TYPE_CHECKING:
    from .avregning import Avlesning, AvregnetIntervall, Bokforing
    from .kostnad import Kroner


@dataclass(slots=True)
class Dagsposter:
    """Bare dagens summer og delvis prisede timer. Klokkeslett lagres i UTC."""

    kraft_kr: float = 0
    energiledd_kr: float = 0
    stromstotte_kr: float = 0
    kwh: float = 0
    kwh_uten_pris: float = 0
    kwh_estimert: float = 0
    maalehull: bool = False
    til: datetime | None = None
    delvis: dict[str, float] = field(default_factory=dict)

    def bokfoer(self, diff: Kroner) -> None:
        """Ta også med etterberegning ved nye prisprøver og endret avtale."""
        self.kraft_kr += diff.strom_kr
        self.energiledd_kr += diff.energiledd_kr
        self.stromstotte_kr += diff.stromstotte_kr
        self.kwh += diff.kwh
        self.kwh_uten_pris += diff.kwh_uten_pris

    def prisdekning(self, intervall: AvregnetIntervall) -> None:
        # To forskjellige kl. 02 ved overgang til vintertid.
        tid = intervall.start_utc.isoformat()
        if intervall.pris and intervall.pris.kvalitet is Intervallkvalitet.DELVIS_PRIS:
            self.delvis[tid] = intervall.kwh
        else:
            self.delvis.pop(tid, None)

    def maaling(self, dato: str, foering: Bokforing, avlesning: Avlesning) -> None:
        """Avgrens målevinduet til dagen. Et hull i går skal ikke følge med."""
        if not foering.fordeling:
            if (
                foering.utfall in (Utfall.AVVIST_FOR_LANGT_VINDU, Utfall.AVVIST_SPRANG, Utfall.BASELINE)
                and lokal_dato(avlesning.observed_at) == dato
                and avlesning.observed_at != self.til
                and avlesning.observed_at.astimezone(OSLO).time() != datetime.min.time()
            ):
                self.maalehull = True
            return
        if foering.vindu_fra is None:
            return
        midnatt = datetime.fromisoformat(dato).replace(tzinfo=OSLO).astimezone(UTC)
        if avlesning.observed_at <= midnatt:
            return
        if max(midnatt, foering.vindu_fra) != (self.til or midnatt):
            self.maalehull = True
        self.til = avlesning.observed_at
        if avlesning.er_estimert:
            self.kwh_estimert += sum(kwh for start, kwh in foering.fordeling.items() if start >= midnatt)

    def summer(self) -> dict[str, float | bool]:
        return {
            "kraft_kr": self.kraft_kr,
            "energiledd_kr": self.energiledd_kr,
            "stromstotte_kr": self.stromstotte_kr,
            "kwh": self.kwh,
            "kwh_uten_pris": max(0.0, self.kwh_uten_pris),
            "kwh_estimert": self.kwh_estimert,
            "maalehull": self.maalehull,
        }

    def grunnlag(self) -> dict[str, Any]:
        return {**self.summer(), "kwh_delvis_pris": sum(self.delvis.values()), "til": self.til}

    def til_lagring(self) -> dict[str, Any]:
        return {
            **self.summer(),
            "til": self.til.isoformat() if self.til else None,
            "delvis": dict(self.delvis),
        }

    @classmethod
    def fra_lagring(cls, data: Any, belop: float) -> Dagsposter | None:
        """En gammel eller uleselig oppdeling skal aldri erstatte selve dagsbeløpet."""
        if not isinstance(data, dict):
            return None
        try:
            tall = {
                k: data[k]
                for k in (
                    "kraft_kr",
                    "energiledd_kr",
                    "stromstotte_kr",
                    "kwh",
                    "kwh_uten_pris",
                    "kwh_estimert",
                )
            }
            delvis = data["delvis"]
            if not isinstance(delvis, dict) or len(delvis) > 25 or not isinstance(data["maalehull"], bool):
                return None
            if not all(type(x) in (float, int) and isfinite(x) for x in (*tall.values(), *delvis.values())):
                return None
            if not isclose(tall["kraft_kr"] + tall["energiledd_kr"], belop, abs_tol=1e-6):
                return None
            til = krev_aware(datetime.fromisoformat(data["til"])) if data["til"] is not None else None
            return cls(**tall, maalehull=data["maalehull"], til=til, delvis=dict(delvis))
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
