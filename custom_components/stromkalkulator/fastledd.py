"""Fastleddregelen: fra tariff og effekttopper til kroner per måned.

Modulen er ren på samme måte som `kostnad.py`: ingenting fra Home Assistant og
ingen tilstand. Den samme regelen gjelder tre steder, og de skal ikke kunne
drive fra hverandre:

- inneværende måned, med tariffversjonene som gjelder i fakturamåneden,
- en lukket måned som får en forsinket hale, med tariffene den ble lukket med,
- et lukket grunnlag som lastes fra lagring.

Hver av dem bygger sine `Fastleddsegment` fra sin kilde og spør her. Tariffene
fryses i lagringen som et snapshot ved månedsslutt, så formatet til
`til_snapshot`, `fra_snapshot` og `snapshot_med_segmenter` er lagringsformat og
må kunne leses av eldre utgaver.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Final, cast

from .dso import (
    FASTLEDD_FEM_VEKTET_AR,
    FASTLEDD_MND_MAX,
    FASTLEDD_OV_TREFASE,
    FASTLEDD_TRINNBASERTE,
    finn_kapasitetstrinn,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from .dso import FastleddLineaer, FastleddSikringstrinn, KapasitetstrinnTuple

__all__ = [
    "FASTLEDD_UKJENT_TEKST",
    "FEM_VEKTET_ANTALL_TOPPER",
    "SIKRINGSVALG_MANGLER_TEKST",
    "Fastleddsegment",
    "Fastleddtariff",
    "Maanedsfastledd",
    "Trinnvarsel",
    "fastledd_belop_ukjent",
    "fastledd_for_grunnlag",
    "fastledd_for_maaned",
    "fastledd_grunnlag",
    "fastledd_ukjent",
    "lineart_fastledd",
    "segmentandeler",
    "segmenter_fra_snapshot",
    "snapshot_med_segmenter",
    "snapshottariffer",
    "trinnvarsel",
    "ukestart",
    "utenfor_kildegrense",
    "vektet_kw",
]

FEM_VEKTET_ANTALL_TOPPER: Final = 5

# Trinnbeskrivelsene når det ikke finnes noe trinn å peke på. Diagnostikken
# slipper dem gjennom som kjent vokabular.
FASTLEDD_UKJENT_TEKST: Final = "fastledd ukjent"
SIKRINGSVALG_MANGLER_TEKST: Final = "sikringsstørrelse ikke valgt"


@dataclass(frozen=True, slots=True)
class Fastleddtariff:
    """Alt fastledd-oppslaget trenger fra nettselskapet og brukerens valg.

    `trinn` har `inf` som øvre grense på det åpne topptrinnet.
    `kildegrense_kw` er der kildens husholdningstabell slutter; grunnlag over
    den har ikke noe kildebekreftet beløp. `sikringstrinn` er brukerens valgte
    rad for OV_TREFASE. Snapshotet har den fra og med segmentene; en lukket
    måned fra før det beholder beløpet den ble lukket med.
    """

    metode: str
    mva_sats: float
    trinn: tuple[KapasitetstrinnTuple, ...] = ()
    terskel_inkludert: bool = True
    kildegrense_kw: float | None = None
    kildegrense_inkludert: bool = True
    lineaer: FastleddLineaer | None = None
    sesongfaktor: Mapping[int, float] = field(default_factory=dict)
    sikringstrinn: tuple[int, FastleddSikringstrinn] | None = None

    def til_snapshot(self) -> dict[str, Any]:
        """Tariffdelen av lagringens fastledd-snapshot. JSON har ingen `inf`."""
        return {
            "metode": self.metode,
            "kjent_fastledd_maks_kw": self.kildegrense_kw,
            "kjent_fastledd_maks_kw_inkludert": self.kildegrense_inkludert,
            "trinn": [[None if math.isinf(kw) else kw, kr] for kw, kr in self.trinn],
            "terskel_inkludert": self.terskel_inkludert,
            "lineaer": dict(self.lineaer) if self.lineaer else None,
            "sesongfaktor": {str(k): v for k, v in self.sesongfaktor.items()},
            "mva_sats": self.mva_sats,
            "sikringstrinn": (
                None
                if self.sikringstrinn is None
                else {"nummer": self.sikringstrinn[0], **self.sikringstrinn[1]}
            ),
        }

    @classmethod
    def fra_snapshot(cls, snapshot: Mapping[str, Any]) -> Fastleddtariff:
        """Tariffen en lukket måned ble regnet med, fra et validert snapshot."""
        kildegrense = snapshot.get("kjent_fastledd_maks_kw")
        lineaer = snapshot.get("lineaer")
        return cls(
            metode=str(snapshot["metode"]),
            mva_sats=float(snapshot.get("mva_sats", 0.0)),
            trinn=tuple((math.inf if kw is None else float(kw), float(kr)) for kw, kr in snapshot["trinn"]),
            terskel_inkludert=bool(snapshot["terskel_inkludert"]),
            kildegrense_kw=None if kildegrense is None else float(kildegrense),
            kildegrense_inkludert=bool(snapshot.get("kjent_fastledd_maks_kw_inkludert", True)),
            lineaer=cast("FastleddLineaer", lineaer) if lineaer else None,
            sesongfaktor={int(k): float(v) for k, v in snapshot.get("sesongfaktor", {}).items()},
            sikringstrinn=_sikringstrinn_fra_snapshot(snapshot.get("sikringstrinn")),
        )


def _sikringstrinn_fra_snapshot(raa: object) -> tuple[int, FastleddSikringstrinn] | None:
    """Sikringsraden i et validert snapshot, eller None der den ikke er lagret."""
    if not isinstance(raa, dict):
        return None
    trinn = cast("FastleddSikringstrinn", {"id": raa["id"], "label": raa["label"], "kr_mnd": raa["kr_mnd"]})
    return int(raa["nummer"]), trinn


def ukestart(dag: date) -> date:
    """Mandagen i uken dagen ligger i."""
    return dag - timedelta(days=dag.weekday())


def vektet_kw(kw: float, dato: str, sesongfaktor: Mapping[int, float]) -> float:
    """Ukestoppens sesongvektede effekt.

    Vekten følger mandagen i uken, ikke toppens egen måned. Fjellnett:
    «Når ei uke går over et månedsskift, vil det være mandag i starten på
    uka som bestemmer hvilken sesongfaktor som effekten blir vekta med.»
    """
    try:
        dag = date.fromisoformat(dato)
    except ValueError:
        return kw
    return kw * sesongfaktor.get(ukestart(dag).month, 1.0)


def fastledd_grunnlag(
    tariff: Fastleddtariff,
    doegnmaks_kw: Iterable[float],
    ukestopper: Iterable[tuple[float, str]],
) -> float:
    """Effektverdien i kW som nettselskapets fastledd-metode legger til grunn.

    NVE-modellen bruker snittet av de tre høyeste døgnmaksene i måneden.
    `ukestopper` er (kW, toppens dato) og brukes bare av FEM_VEKTET_ÅR. De fem
    nettselskapene som avviker, er dokumentert i docs/beregninger.md.
    """
    if tariff.metode == FASTLEDD_MND_MAX:
        return max(doegnmaks_kw, default=0.0)
    if tariff.metode == FASTLEDD_FEM_VEKTET_AR:
        vektet = sorted((vektet_kw(kw, dato, tariff.sesongfaktor) for kw, dato in ukestopper), reverse=True)[
            :FEM_VEKTET_ANTALL_TOPPER
        ]
        if not vektet:
            return 0.0
        # Nettselskapet fakturerer effekten med to desimaler.
        return round(sum(vektet) / len(vektet), 2)
    topp = sorted(doegnmaks_kw, reverse=True)[:3]
    if not topp:
        return 0.0
    return sum(topp) / len(topp)


def utenfor_kildegrense(tariff: Fastleddtariff, grunnlag_kw: float) -> bool:
    """Om grunnlaget ligger der kilden ikke oppgir noe beløp."""
    grense = tariff.kildegrense_kw
    if grense is None:
        return False
    return grunnlag_kw > grense or (grunnlag_kw == grense and not tariff.kildegrense_inkludert)


def fastledd_ukjent(tariff: Fastleddtariff, grunnlag_kw: float) -> bool:
    """Om fastleddet er ukjent fordi ingen kjenner trinnene.

    Gjelder manglende trinntabell og fakturagrunnlag utenfor den
    kildebekreftede tariffen. Sensorer som bygger på fastleddet blir ukjent,
    framfor et plausibelt beløp uten kilde.
    """
    return (tariff.metode in FASTLEDD_TRINNBASERTE and not tariff.trinn) or utenfor_kildegrense(
        tariff, grunnlag_kw
    )


def fastledd_belop_ukjent(tariff: Fastleddtariff, grunnlag_kw: float) -> bool:
    """Om månedens fastleddbeløp er ukjent, av trinnene eller sikringsvalget."""
    return fastledd_ukjent(tariff, grunnlag_kw) or (
        tariff.metode == FASTLEDD_OV_TREFASE and tariff.sikringstrinn is None
    )


def lineart_fastledd(tariff: Fastleddtariff, grunnlag_kw: float) -> int:
    """Fastledd i kr/mnd inkl. mva for grunnbeløp + sats per kW."""
    if not tariff.lineaer:
        return 0
    aar_eks_mva = (
        tariff.lineaer["grunnbelop_aar_eks_mva"] + tariff.lineaer["sats_kw_aar_eks_mva"] * grunnlag_kw
    )
    maaned = aar_eks_mva / 12 * (1 + tariff.mva_sats)
    # Denne lineære metoden runder halve kroner opp. Innebygd round() gjør bankers
    # rounding og ville gitt 453 der nettselskapet fakturerer 453,75.
    return int(Decimal(maaned).quantize(Decimal(1), ROUND_HALF_UP))


def fastledd_for_grunnlag(tariff: Fastleddtariff, grunnlag_kw: float) -> tuple[float, int | None, str]:
    """Fastledd i kr/mnd for et effektgrunnlag.

    Returns: (pris, trinnummer, trinnbeskrivelse). Trinnummer er None der
    nettselskapet ikke har trinn, eller der sikringsstørrelsen mangler.
    """
    if fastledd_ukjent(tariff, grunnlag_kw):
        # Ingen gjetning: uten kildebekreftede trinn finnes det ikke noe
        # beløp å slå opp, og 0 her betyr «regnet uten fastledd», ikke
        # «fastleddet er null». Sensorene viser Ukjent.
        return 0, None, FASTLEDD_UKJENT_TEKST

    if tariff.metode == FASTLEDD_OV_TREFASE:
        if tariff.sikringstrinn is None:
            # Ingen gjetning: sikringsstørrelse kan ikke leses av en
            # effektsensor, og et plausibelt beløp ville skjult feilen.
            return 0, None, SIKRINGSVALG_MANGLER_TEKST
        nummer, trinn = tariff.sikringstrinn
        return trinn["kr_mnd"], nummer, trinn["label"]

    if tariff.metode == FASTLEDD_FEM_VEKTET_AR:
        return lineart_fastledd(tariff, grunnlag_kw), None, f"{grunnlag_kw:.2f} kW vektet årstopp"

    return finn_kapasitetstrinn(list(tariff.trinn), grunnlag_kw, tariff.terskel_inkludert)


@dataclass(frozen=True, slots=True)
class Trinnvarsel:
    grunnlag_kw: float
    nummer: int | None
    intervall: str
    pris: float | None
    margin_kw: float
    neste_pris: float
    forskjell: float | None
    varsel: bool


def trinnvarsel(tariff: Fastleddtariff, grunnlag_kw: float, terskel_kw: float) -> Trinnvarsel:
    """Sammenlign to trinn i dagens tariff, også ved tariffbytte i måneden."""
    pris, nummer, intervall = fastledd_for_grunnlag(tariff, grunnlag_kw)
    margin = 0.0
    neste_pris = pris
    forskjell = None
    if tariff.metode in FASTLEDD_TRINNBASERTE and nummer is not None and nummer < len(tariff.trinn):
        # Trinnummeret starter på én. Varslingen bruker samme avrundede margin som visningen.
        margin = round(tariff.trinn[nummer - 1][0] - grunnlag_kw, 2)
        neste_pris = tariff.trinn[nummer][1]
        forskjell = round(neste_pris - pris, 2)
    return Trinnvarsel(
        grunnlag_kw=grunnlag_kw,
        nummer=nummer,
        intervall=intervall,
        pris=pris if nummer is not None else None,
        margin_kw=margin,
        neste_pris=neste_pris,
        forskjell=forskjell,
        varsel=forskjell is not None and (margin != 0 or neste_pris != pris) and margin < terskel_kw,
    )


@dataclass(frozen=True, slots=True)
class Fastleddsegment:
    """Den delen av fakturamåneden én fastleddtariff gjelder: `fra` med, `til` ikke."""

    fra: date
    til: date
    tariff: Fastleddtariff

    @property
    def dager(self) -> int:
        """Antall hele lokale datoer segmentet dekker."""
        return (self.til - self.fra).days


@dataclass(frozen=True, slots=True)
class Maanedsfastledd:
    """Månedens fastledd over alle segmentene.

    `belop` er kr/mnd og 0 når det er ukjent, som i `fastledd_for_grunnlag`.
    `ukjent` er at trinnene mangler eller grunnlaget ligger utenfor kilden i
    minst ett segment, `belop_ukjent` det samme eller at sikringsvalget mangler.
    """

    belop: float
    ukjent: bool
    belop_ukjent: bool


def segmentandeler(segmenter: Sequence[Fastleddsegment]) -> tuple[float, ...]:
    """Hvor stor del av månedens fastledd hvert segment står for.

    Regelen for en tariff som bytter midt i måneden bor her og bare her.
    Den er dagvektet: hvert segment teller med sin andel av månedens dager.
    Det er en antakelse uten faktura som kilde. Viser en faktura at
    nettselskapet heller tar hele måneden etter tariffen som gjaldt den 1.,
    er det denne funksjonen som skal byttes.
    """
    dager = sum(segment.dager for segment in segmenter)
    return tuple(segment.dager / dager for segment in segmenter)


def fastledd_for_maaned(
    segmenter: Sequence[Fastleddsegment],
    doegnmaks_kw: Iterable[float],
    ukestopper: Iterable[tuple[float, str]],
) -> Maanedsfastledd:
    """Fakturamånedens fastledd fra tariffsegmentene og månedens topper.

    Hvert segment slår opp sitt beløp med det samme effektgrunnlaget, altså
    de samme toppene for hele måneden lest med segmentets metode, og beløpene
    vektes med `segmentandeler`. Er beløpet ukjent i ett segment, er hele
    månedens beløp ukjent: et halvt fastledd ser riktig ut og er det ikke.
    """
    doegnmaks = list(doegnmaks_kw)
    uker = list(ukestopper)
    belop: list[float] = []
    ukjent = belop_ukjent = False
    for segment in segmenter:
        grunnlag = fastledd_grunnlag(segment.tariff, doegnmaks, uker)
        belop.append(fastledd_for_grunnlag(segment.tariff, grunnlag)[0])
        ukjent = ukjent or fastledd_ukjent(segment.tariff, grunnlag)
        belop_ukjent = belop_ukjent or fastledd_belop_ukjent(segment.tariff, grunnlag)
    if len(belop) == 1:
        # Normaltilfellet. Beløpet går urørt gjennom, så en måned uten bytte
        # gir nøyaktig samme tall og samme type som før segmentene fantes.
        return Maanedsfastledd(belop=belop[0], ukjent=ukjent, belop_ukjent=belop_ukjent)
    if belop_ukjent:
        return Maanedsfastledd(belop=0, ukjent=ukjent, belop_ukjent=True)
    vektet = sum(kr * andel for kr, andel in zip(belop, segmentandeler(segmenter), strict=True))
    return Maanedsfastledd(belop=vektet, ukjent=ukjent, belop_ukjent=False)


def snapshot_med_segmenter(segmenter: Sequence[Fastleddsegment]) -> dict[str, Any]:
    """Tariffdelen av snapshotet for en måned med ett eller flere segmenter.

    Toppnivået er tariffen ved månedens slutt i formen `fra_snapshot` alltid
    har lest, så en eldre utgave kan lese snapshotet. Segmentene står i den
    additive nøkkelen `segmenter`, hvert med `fra` og `til` som ISO-dato.
    """
    return {
        **segmenter[-1].tariff.til_snapshot(),
        "segmenter": [
            {"fra": segment.fra.isoformat(), "til": segment.til.isoformat(), **segment.tariff.til_snapshot()}
            for segment in segmenter
        ],
    }


def segmenter_fra_snapshot(
    snapshot: Mapping[str, Any], maanedsstart: date, neste_maanedsstart: date
) -> tuple[Fastleddsegment, ...]:
    """Segmentene en lukket måned ble regnet med, fra et validert snapshot.

    Et snapshot fra før segmentene fantes har én tariff, og den gjelder hele
    måneden mellom `maanedsstart` og `neste_maanedsstart`.
    """
    lagret = snapshot.get("segmenter")
    if not lagret:
        return (Fastleddsegment(maanedsstart, neste_maanedsstart, Fastleddtariff.fra_snapshot(snapshot)),)
    return tuple(
        Fastleddsegment(
            fra=date.fromisoformat(segment["fra"]),
            til=date.fromisoformat(segment["til"]),
            tariff=Fastleddtariff.fra_snapshot(segment),
        )
        for segment in lagret
    )


def snapshottariffer(snapshot: Mapping[str, Any]) -> tuple[Fastleddtariff, ...]:
    """Alle tariffene i et validert snapshot, uten datoene."""
    lagret = snapshot.get("segmenter")
    if not lagret:
        return (Fastleddtariff.fra_snapshot(snapshot),)
    return tuple(Fastleddtariff.fra_snapshot(segment) for segment in lagret)
