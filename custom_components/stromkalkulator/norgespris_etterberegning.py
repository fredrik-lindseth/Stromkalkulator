"""Etterberegning av kraft og støtte ved avtaleendring og nye januarsatser."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from math import isfinite
from typing import TYPE_CHECKING, Any

from .avregning import (
    AVREGNINGSINTERVALL,
    OSLO,
    AvregnetIntervall,
    Energikvalitet,
    Prisintervall,
    Tariff,
    intervallstart,
    lokal_dato,
    lokal_maned,
)
from .kostnad import INGEN_KRONER, Kroner, Satser, kroner_for_intervall

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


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
) -> Kroner:
    """Regn med årsavtalen, delt ved oppstart i en påbegynt time."""
    start = avtale_start.astimezone(UTC) if avtale_start is not None else None
    fra = intervall.observert_fra or intervall.start_utc
    slutt = intervall.observert_til or intervall.slutt_utc
    if start is not None and fra < start < slutt:
        # Avregningsboken har kWh per time. Ved en grense inne i timen
        # fordeles den energien jevnt, slik boken ellers fordeler målerdelta.
        forbruk_for = intervall.kwh * ((start - fra) / (slutt - fra))
        for_avtale = kroner_for_intervall(
            replace(intervall, kwh=forbruk_for), replace(satser, har_norgespris=False), kwh_for=kwh_for
        )
        med_norgespris = kroner_for_intervall(
            replace(intervall, kwh=intervall.kwh - forbruk_for),
            replace(satser, har_norgespris=True),
            kwh_for=kwh_for + forbruk_for,
        )
        return replace(for_avtale, norgespris_kompensasjon_kr=0.0) + med_norgespris

    aktiv = start is not None and start <= fra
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
    observert_fra: datetime | None = None

    @classmethod
    def fra_intervall(
        cls,
        intervall: AvregnetIntervall,
        satser: Satser,
        bokfort: Kroner,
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
            intervall.observert_til,
            intervall.observert_fra,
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
            observert_fra=self.observert_fra,
            observert_til=self.observert_til,
        )
        return kraftdeler(med_avtale(intervall, self.satser(sats), kwh_for, start))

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
            self.observert_fra.timestamp() if self.observert_fra is not None else None,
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
            fra,
        ) = [*rad, None] if len(rad) == 15 else rad
        start = datetime.fromtimestamp(_tall(tid), UTC)
        if start != intervallstart(start) or type(prover) is not int or not 0 <= prover <= 4:
            raise ValueError("Ugyldig time eller antall prisprøver")
        if (spot is None) != (prover == 0) or type(estimert) is not bool:
            raise ValueError("Ugyldig pris- eller energikvalitet")
        observert_til = datetime.fromtimestamp(_tall(til), UTC) if til is not None else None
        if observert_til is not None and not start < observert_til < start + AVREGNINGSINTERVALL:
            raise ValueError("Ugyldig avslutning for delvis time")
        observert_fra = datetime.fromtimestamp(_tall(fra), UTC) if fra is not None else None
        if observert_fra and not start < observert_fra < (observert_til or start + AVREGNINGSINTERVALL):
            raise ValueError("Ugyldig start for delvis time")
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
            observert_fra,
        )


def _tall(verdi: object) -> float:
    if isinstance(verdi, bool) or not isinstance(verdi, int | float) or not isfinite(verdi):
        raise ValueError("Forventet et endelig tall")
    return float(verdi)


def _omregn_poster(
    poster: dict[datetime, Kraftpost],
    avtale_start: datetime | None,
    sats_for: Callable[[Kraftpost], float | None],
    kwh_for: float,
    terskel_for: Callable[[Kraftpost], float] | None = None,
) -> Iterator[tuple[Kraftpost, float | None, Kroner]]:
    """Del samme forbrukstak i tidsrekkefølge og reverser det faktiske bidraget.

    Begge arkivene leser inn Kraftpost. Januar beholder målekvalitet og kan
    oppdatere satser. Vanlige måneder beholder satsen per time og lagrer
    poster med delt satstabell og UTC-timeindeks.
    """
    for _, post in sorted(poster.items()):
        grunnlag = replace(post, stotteterskel=terskel_for(post)) if terskel_for else post
        sats = sats_for(grunnlag)
        nye = grunnlag.regn(sats, avtale_start, kwh_for)
        diff = INGEN_KRONER if nye == post.bokfort else nye - post.bokfort
        yield replace(grunnlag, bokfort=nye), sats, diff
        kwh_for += post.kwh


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
        for post, _, diff in _omregn_poster(self.poster, avtale_start, sats_for, kwh_for, terskel_for):
            if diff != INGEN_KRONER:
                endringer.append((post.start, diff))
            self.poster[post.start] = post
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
        # UTC-timeindeks skiller begge kl. 02 ved vintertid. Ferdige
        # rader kan gjenbrukes uten å serialisere alle postene i hver poll.
        self.poster: dict[datetime, Kraftpost] = {}
        self._timer: list[tuple[float | None, ...] | None] = []
        self._avvik: dict[str, tuple[int, float | None, float | None]] = {}
        self._arkiverte = 0
        self._rettelser: set[int] = set()

    def stemmer_med_eldre_belop(
        self, stotte: float, komp: float | None, diff: float | None, *, kraft: float | None, fastpris: float
    ) -> bool:
        """Kontroller at alle beløpene passer med den valgte ordningen under taket."""
        if komp is None or diff is None or kraft is None:
            return False
        # Ved spot er kraft + differanse lik Norgespris. Også når støtten
        # er null og spot koster like mye som eller mer enn Norgespris.
        if self.start is None:
            return abs(diff - (komp + stotte)) < 1e-6 and abs(kraft + diff - fastpris) < 1e-6
        # Null støtte og riktig fortegn alene utelukker ikke en blandet
        # måned. Hele kraftkostnaden må stemme med den faste prisen.
        return (
            self.start == self._foerste
            and abs(kraft - fastpris) < 1e-6
            and abs(stotte) < 1e-6
            and diff + komp <= 1e-6
        )

    def _nr(self, tid: datetime) -> int:
        return (tid - self._foerste) // AVREGNINGSINTERVALL

    def sats(self, tid: datetime) -> float | None:
        indeks, _, _ = self._avvik.get(str(self._nr(tid)), (0, None, None))
        return self._satser[indeks][-1]

    def registrer(self, post: Kraftpost, sats: float | None) -> None:
        satser = (post.mva, post.stotteterskel, post.stottetak, post.norgespristak, sats)
        if satser not in self._satser:
            self._satser.append(satser)
        indeks = self._satser.index(satser)
        nr = self._nr(post.start)
        if nr >= len(self._timer):
            self._timer.extend([None] * (nr + 1 - len(self._timer)))
        self.poster[post.start] = post
        kr = post.bokfort
        rad = (
            post.kwh,
            post.spot,
            kr.strom_kr,
            kr.stromstotte_kr,
            kr.norgespris_kompensasjon_kr,
            kr.norgespris_differanse_kr,
            kr.kwh_uten_norgespris_sats,
        )
        if nr < self._arkiverte and self._timer[nr] != rad:
            self._rettelser.add(nr)
        self._timer[nr] = rad
        if indeks or post.observert_til or post.observert_fra:
            self._avvik[str(nr)] = (
                indeks,
                post.observert_til.timestamp() if post.observert_til else None,
                post.observert_fra.timestamp() if post.observert_fra else None,
            )
        else:
            self._avvik.pop(str(nr), None)

    def koble_arkiv(self, antall: int, rettelser: set[int]) -> bool:
        """Koble bare hvis alle de arkiverte timene ble lest inn."""
        if antall > len(self._timer):
            return False
        self._arkiverte = antall
        self._rettelser = rettelser
        return True

    def bekreft_arkiv(self, rader: list[Any]) -> None:
        """Ta vare på observasjoner som kom mens arkivbyttet ventet på disk."""
        self._arkiverte = len(rader)
        self._rettelser = {nr for nr, rad in enumerate(rader) if self._timer[nr] != rad}

    def til_lagring(self, *, delt: bool = False) -> dict[str, object]:
        data: dict[str, object] = {
            "start": self.start.isoformat() if self.start else None,
            "ukjent": self.ukjent,
            "satser": list(self._satser),
            "avvik": self._avvik.copy(),
        }
        if delt and self._arkiverte:
            data["dagstimer"] = self._timer[self._arkiverte :]
            data["rettelser"] = {str(nr): self._timer[nr] for nr in self._rettelser}
        else:
            data["timer"] = self._timer.copy()
        return data

    @classmethod
    def fra_lagring(cls, raw: object, maned: str) -> Avtalegrunnlag:
        if not isinstance(raw, dict):
            raise ValueError("Mangler avtalegrunnlag")
        start = datetime.fromisoformat(raw["start"]) if raw["start"] is not None else None
        if start and (start.tzinfo is None or lokal_maned(start) != maned):
            raise ValueError("Ugyldig avtalestart")
        grunnlag = cls(maned, start)
        grunnlag.ukjent = raw["ukjent"] is not False
        timer, avvik, satser = raw["timer"], raw["avvik"], raw["satser"]
        if not isinstance(timer, list) or not isinstance(avvik, dict) or not isinstance(satser, list):
            raise ValueError("Ugyldig timegrunnlag")
        if timer and lokal_maned(grunnlag._foerste + (len(timer) - 1) * AVREGNINGSINTERVALL) != maned:
            raise ValueError("Timer utenfor måneden")
        for nokkel in avvik:
            nr = int(nokkel)
            if not 0 <= nr < len(timer) or timer[nr] is None or str(nr) != nokkel:
                raise ValueError("Ukjent time")
        for nr, rad in enumerate(timer):
            if rad is None:
                continue
            indeks, til, fra = avvik.get(str(nr), (0, None, None))
            if type(indeks) is not int or not 0 <= indeks < len(satser):
                raise ValueError("Ukjent sats")
            mva, terskel, stotte, tak, sats = satser[indeks]
            tid = grunnlag._foerste + nr * AVREGNINGSINTERVALL
            kwh, spot, strom, bidrag, komp, diff, uten = rad
            post = Kraftpost.fra_lagring(
                [
                    tid.timestamp(),
                    kwh,
                    spot,
                    int(spot is not None),
                    False,
                    mva,
                    terskel,
                    stotte,
                    tak,
                    strom,
                    bidrag,
                    komp,
                    diff,
                    uten,
                    til,
                    fra,
                ]
            )
            grunnlag.registrer(post, None if sats is None else _tall(sats))
        return grunnlag

    def korriger(self, start: datetime | None, total_kwh: float) -> list[tuple[datetime, Kroner]]:
        """Før bare differansen fra det som faktisk ble bokført, én gang."""
        if self.start == start:
            return []
        self.start = start
        if self.ukjent:
            return []
        if abs(sum(post.kwh for post in self.poster.values()) - total_kwh) > 1e-6:
            self.ukjent = True
            return []
        endringer = []
        for post, sats, diff in _omregn_poster(self.poster, start, lambda p: self.sats(p.start), 0.0):
            endringer.append((post.start, diff))
            self.registrer(post, sats)
        return endringer

    def korriger_maaned(
        self, start: datetime | None, total_kwh: float, januararkiv: Januargrunnlag | None
    ) -> dict[str, Kroner] | None:
        """Returner endringene per dag, eller None når arkivet er uendret."""
        if januararkiv is not None:
            # Januar regnes separat også ved nye satser. Kontroller dekningen
            # uten å bokføre timepostene fra de to arkivene dobbelt.
            if self.start == start and not self.ukjent:
                return None
            lagret = sum(post.kwh for post in januararkiv.poster.values())
            self.ukjent = abs(lagret - total_kwh) > 1e-6
            self.start = start
            return {}
        if self.start == start:
            return None
        # Summer før rettelsen føres. Veksling mellom ordninger skal ikke
        # gi avrundingsstøy ved hver enkelt time.
        per_dag: dict[str, Kroner] = {}
        for tid, diff in self.korriger(start, total_kwh):
            dato = lokal_dato(tid)
            per_dag[dato] = per_dag.get(dato, INGEN_KRONER) + diff
        return per_dag
