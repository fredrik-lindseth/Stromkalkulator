"""Etterberegning av kraft og støtte ved avtaleendring og nye januarsatser."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING

from .avregning import (
    AVREGNINGSINTERVALL,
    OSLO,
    AvregnetIntervall,
    Energikvalitet,
    Prisintervall,
    Tariff,
    intervallstart,
    lokal_maned,
)
from .kostnad import Kroner, Satser, kroner_for_intervall

if TYPE_CHECKING:
    from collections.abc import Callable


def januar(naa: datetime) -> str | None:
    """Januar kan korrigeres mens den er aktiv eller vises som forrige måned."""
    lokal = naa.astimezone(OSLO)
    return f"{lokal.year}-01" if lokal.year >= 2027 and lokal.month in (1, 2) else None


def kraftdeler(kroner: Kroner) -> Kroner:
    """Delene som påvirkes av hvilken kraftordning som gjelder."""
    return Kroner(
        strom_kr=kroner.strom_kr,
        stromstotte_kr=kroner.stromstotte_kr,
        norgespris_kompensasjon_kr=kroner.norgespris_kompensasjon_kr,
        norgespris_differanse_kr=kroner.norgespris_differanse_kr,
        kwh_uten_norgespris_sats=kroner.kwh_uten_norgespris_sats,
    )


def med_avtale(
    intervall: AvregnetIntervall,
    satser: Satser,
    kwh_for: float,
    avtale_start: datetime | None,
    observert_til: datetime | None = None,
) -> Kroner:
    """Regn med årsavtalen, delt ved oppstart i en påbegynt time."""
    start = avtale_start.astimezone(UTC) if avtale_start is not None else None
    slutt = observert_til or intervall.slutt_utc
    if start is not None and intervall.start_utc < start < slutt:
        # Avregningsboken har kWh per time. Ved en grense inne i timen
        # fordeles den energien jevnt, slik boken ellers fordeler målerdelta.
        forbruk_for = intervall.kwh * ((start - intervall.start_utc) / (slutt - intervall.start_utc))
        for_avtale = kroner_for_intervall(
            replace(intervall, kwh=forbruk_for), replace(satser, har_norgespris=False), kwh_for=kwh_for
        )
        med_norgespris = kroner_for_intervall(
            replace(intervall, kwh=intervall.kwh - forbruk_for),
            replace(satser, har_norgespris=True),
            kwh_for=kwh_for + forbruk_for,
        )
        return replace(for_avtale, norgespris_kompensasjon_kr=0.0) + med_norgespris

    aktiv = start is not None and start <= intervall.start_utc
    kroner = kroner_for_intervall(intervall, replace(satser, har_norgespris=aktiv), kwh_for=kwh_for)
    # Med en avtale i måneden viser kompensasjonslinjen de faktiske
    # avtaletimene. En måned uten avtale kan fortsatt vise sammenligningen.
    if start is not None and lokal_maned(start) == intervall.lokal_maned and not aktiv:
        return replace(kroner, norgespris_kompensasjon_kr=0.0)
    return kroner


@dataclass(frozen=True, slots=True)
class Kraftpost:
    """Timegrunnlag og beløpet som allerede er lagt til i måneden."""

    start: datetime
    kwh: float
    spot: float | None
    prisprover: int
    estimert: bool
    mva: float
    stotteterskel: float
    stottetak: float
    norgespristak: float
    bokfort: Kroner
    observert_til: datetime | None = None

    @classmethod
    def fra_intervall(
        cls,
        intervall: AvregnetIntervall,
        satser: Satser,
        bokfort: Kroner,
        observert_til: datetime | None = None,
    ) -> Kraftpost:
        return cls(
            intervall.start_utc,
            intervall.kwh,
            intervall.nok_per_kwh_eks_mva,
            intervall.pris.pris_prover if intervall.pris else 0,
            intervall.energikvalitet is Energikvalitet.ESTIMERT,
            satser.mva_sats,
            satser.stromstotte_terskel,
            satser.stromstotte_max_kwh,
            satser.norgespris_max_kwh,
            kraftdeler(bokfort),
            observert_til,
        )

    def satser(self, norgespris: float | None) -> Satser:
        return Satser(
            0.0, 0.0, self.mva, norgespris, self.stotteterskel, self.stottetak, self.norgespristak, False
        )

    def regn(self, sats: float | None, start: datetime | None, kwh_for: float) -> Kroner:
        slutt = self.start + AVREGNINGSINTERVALL
        pris = Prisintervall(self.start, slutt, self.spot, pris_prover=self.prisprover)
        intervall = AvregnetIntervall(
            self.start,
            slutt,
            self.kwh,
            lokal_maned(self.start),
            self.start.astimezone(OSLO).hour,
            Tariff.DAG,
            pris,
            "",
            pris.kvalitet,
            False,
        )
        return kraftdeler(med_avtale(intervall, self.satser(sats), kwh_for, start, self.observert_til))

    def til_lagring(self) -> list[object]:
        # Faste posisjoner holder januararkivet lite når Store skriver det.
        return [
            int(self.start.timestamp()),
            self.kwh,
            self.spot,
            self.prisprover,
            self.estimert,
            self.mva,
            self.stotteterskel,
            self.stottetak,
            self.norgespristak,
            self.bokfort.strom_kr,
            self.bokfort.stromstotte_kr,
            self.bokfort.norgespris_kompensasjon_kr,
            self.bokfort.norgespris_differanse_kr,
            self.bokfort.kwh_uten_norgespris_sats,
            self.observert_til.timestamp() if self.observert_til is not None else None,
        ]

    @classmethod
    def fra_lagring(cls, rad: list[object]) -> Kraftpost:
        (
            tid,
            kwh,
            spot,
            prover,
            estimert,
            mva,
            terskel,
            stottetak,
            nptak,
            strom,
            stotte,
            komp,
            diff,
            uten,
            til,
        ) = rad
        start = datetime.fromtimestamp(_tall(tid), UTC)
        if start != intervallstart(start) or type(prover) is not int or not 0 <= prover <= 4:
            raise ValueError("Ugyldig time eller antall prisprøver")
        if (spot is None) != (prover == 0) or type(estimert) is not bool:
            raise ValueError("Ugyldig pris- eller energikvalitet")
        observert_til = datetime.fromtimestamp(_tall(til), UTC) if til is not None else None
        if observert_til is not None and not start < observert_til < start + AVREGNINGSINTERVALL:
            raise ValueError("Ugyldig avslutning for delvis time")
        mengde = _tall(kwh)
        if mengde < 0:
            raise ValueError("Negativt forbruk")
        return cls(
            start,
            mengde,
            _tall(spot) if spot is not None else None,
            prover,
            estimert,
            _tall(mva),
            _tall(terskel),
            _tall(stottetak),
            _tall(nptak),
            Kroner(
                strom_kr=_tall(strom),
                stromstotte_kr=_tall(stotte),
                norgespris_kompensasjon_kr=_tall(komp),
                norgespris_differanse_kr=_tall(diff),
                kwh_uten_norgespris_sats=_tall(uten),
            ),
            observert_til,
        )


def _tall(verdi: object) -> float:
    if isinstance(verdi, bool) or not isinstance(verdi, int | float) or not isfinite(verdi):
        raise ValueError("Forventet et endelig tall")
    return float(verdi)


class Januargrunnlag:
    """Behold bare januarpostene for anlegget, også når februar er aktiv."""

    def __init__(self) -> None:
        self.poster: dict[datetime, Kraftpost] = {}

    @classmethod
    def fra_lagring(cls, raw: object, naa: datetime) -> Januargrunnlag:
        grunnlag = cls()
        relevant = januar(naa)
        if relevant is not None and isinstance(raw, list):
            for rad in raw:
                if not isinstance(rad, list):
                    continue
                try:
                    post = Kraftpost.fra_lagring(rad)
                except (ValueError, OverflowError, OSError):
                    continue
                if lokal_maned(post.start) == relevant:
                    grunnlag.poster[post.start] = post
        return grunnlag

    def til_lagring(self, naa: datetime) -> list[list[object]]:
        maned = januar(naa)
        return [post.til_lagring() for post in self.poster.values() if lokal_maned(post.start) == maned]

    def korriger(
        self,
        avtale_start: datetime | None,
        sats_for: Callable[[Kraftpost], float | None],
        total_kwh: float,
        *,
        terskel_for: Callable[[Kraftpost], float] | None = None,
    ) -> list[tuple[datetime, Kroner]]:
        """Differanser mot lagrede bidrag. Uten et nytt grunnlag blir summen null."""
        kwh_for = max(0.0, total_kwh - sum(post.kwh for post in self.poster.values()))
        endringer = []
        for start, post in sorted(self.poster.items()):
            grunnlag = replace(post, stotteterskel=terskel_for(post)) if terskel_for else post
            nye = grunnlag.regn(sats_for(grunnlag), avtale_start, kwh_for)
            if nye != post.bokfort:
                endringer.append((start, nye - post.bokfort))
            self.poster[start] = replace(grunnlag, bokfort=nye)
            kwh_for += post.kwh
        return endringer

    def dekning(self, naa: datetime, maned: str) -> dict[str, float | int]:
        start = datetime.fromisoformat(f"{maned}-01").replace(tzinfo=OSLO).astimezone(UTC)
        slutt = min(intervallstart(naa), start + timedelta(days=31))
        lukkede = [post for post in self.poster.values() if start <= post.start < slutt]
        return {
            "mangler_timer": max(0, int((slutt - start) / AVREGNINGSINTERVALL) - len(lukkede)),
            "kwh_uten_spotpris": round(sum(p.kwh for p in self.poster.values() if p.spot is None), 3),
            "kwh_delvis_spotpris": round(sum(p.kwh for p in self.poster.values() if 0 < p.prisprover < 4), 3),
            "kwh_estimert": round(sum(p.kwh for p in self.poster.values() if p.estimert), 3),
        }


def avtale_i_maaneden(start: datetime | None, maned: str) -> datetime | None:
    """Normaliser årsavtalen til den delen som berører måneden."""
    if start is None or lokal_maned(start) > maned:
        return None
    foerste = datetime.fromisoformat(f"{maned}-01").replace(tzinfo=OSLO)
    return max(start.astimezone(UTC), foerste.astimezone(UTC))


class Avtalegrunnlag:
    """Behold timeforbruk og timepris for å kunne regne om en endret avtale.

    Satsene deles mellom timene. Bokført avtale følger beløpene i samme
    Store-skriving selv når innstillingene allerede er endret før unload.
    """

    def __init__(self, maned: str, start: datetime | None) -> None:
        self._foerste = datetime.fromisoformat(f"{maned}-01").replace(tzinfo=OSLO).astimezone(UTC)
        self.start = start
        self.ukjent = False
        self._satser: list[tuple[float, float, float, float, float | None]] = []
        # Indeksen er antall faktiske timer etter månedens start, også ved
        # sommertid. Vanlige timer trenger bare to tall i Store.
        self._timer: list[tuple[float, float | None] | None] = []
        self._avvik: dict[str, tuple[int, float | None]] = {}

    def registrer(self, post: Kraftpost, sats: float | None) -> None:
        satser = (post.mva, post.stotteterskel, post.stottetak, post.norgespristak, sats)
        if satser not in self._satser:
            self._satser.append(satser)
        indeks = self._satser.index(satser)
        nr = (post.start - self._foerste) // AVREGNINGSINTERVALL
        if nr >= len(self._timer):
            self._timer.extend([None] * (nr + 1 - len(self._timer)))
        self._timer[nr] = (post.kwh, post.spot)
        if indeks or post.observert_til:
            self._avvik[str(nr)] = (indeks, post.observert_til.timestamp() if post.observert_til else None)
        else:
            self._avvik.pop(str(nr), None)

    def til_lagring(self) -> dict[str, object]:
        return {
            "start": self.start.isoformat() if self.start else None,
            "ukjent": self.ukjent,
            "satser": list(self._satser),
            "timer": self._timer.copy(),
            "avvik": self._avvik.copy(),
        }

    @classmethod
    def fra_lagring(cls, raw: object, maned: str) -> Avtalegrunnlag:
        if not isinstance(raw, dict):
            raise ValueError("Mangler avtalegrunnlag")
        start = datetime.fromisoformat(raw["start"]) if raw["start"] is not None else None
        if start and (start.tzinfo is None or lokal_maned(start) != maned):
            raise ValueError("Ugyldig avtalestart")
        grunnlag = cls(maned, start)
        grunnlag.ukjent = raw["ukjent"] is not False
        for mva, terskel, stotte, tak, sats in raw["satser"]:
            grunnlag._satser.append(
                (
                    _tall(mva),
                    _tall(terskel),
                    _tall(stotte),
                    _tall(tak),
                    _tall(sats) if sats is not None else None,
                )
            )
        timer = raw["timer"]
        if not isinstance(timer, list) or not isinstance(raw["avvik"], dict):
            raise ValueError("Ugyldige timer")
        if timer and lokal_maned(grunnlag._foerste + (len(timer) - 1) * AVREGNINGSINTERVALL) != maned:
            raise ValueError("Timer utenfor måneden")
        for rad in timer:
            if rad is None:
                grunnlag._timer.append(None)
                continue
            kwh, spot = rad
            if not grunnlag._satser or _tall(kwh) < 0:
                raise ValueError("Ugyldig time")
            grunnlag._timer.append((_tall(kwh), None if spot is None else _tall(spot)))
        for nokkel, (indeks, til) in raw["avvik"].items():
            nr = int(nokkel)
            if not 0 <= nr < len(timer) or timer[nr] is None or str(nr) != nokkel:
                raise ValueError("Ukjent time")
            if type(indeks) is not int or not 0 <= indeks < len(grunnlag._satser):
                raise ValueError("Ukjent sats")
            tid = (grunnlag._foerste + nr * AVREGNINGSINTERVALL).timestamp()
            if til is not None and not tid < _tall(til) < tid + 3600:
                raise ValueError("Ugyldig observasjonstid")
            grunnlag._avvik[nokkel] = (indeks, til)
        return grunnlag

    def korriger(self, start: datetime | None, total_kwh: float) -> list[tuple[datetime, Kroner]]:
        """Før bare differansen for kraft, støtte og sammenligning, én gang."""
        gammel = self.start
        self.start = start
        if self.ukjent or gammel == start:
            return []
        if abs(sum(rad[0] for rad in self._timer if rad is not None) - total_kwh) > 1e-6:
            self.ukjent = True
            return []
        endringer = []
        kwh_for = 0.0
        for nr, rad in enumerate(self._timer):
            if rad is None:
                continue
            kwh, spot = rad
            indeks, til = self._avvik.get(str(nr), (0, None))
            mva, terskel, stotte, tak, sats = self._satser[indeks]
            time = self._foerste + nr * AVREGNINGSINTERVALL
            post = Kraftpost(
                time,
                kwh,
                spot,
                int(spot is not None),
                False,
                mva,
                terskel,
                stotte,
                tak,
                Kroner(),
                datetime.fromtimestamp(til, UTC) if til is not None else None,
            )
            diff = post.regn(sats, start, kwh_for) - post.regn(sats, gammel, kwh_for)
            endringer.append((time, diff))
            kwh_for += kwh
        return endringer
