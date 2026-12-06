"""Nettselskapets tariff på en dato.

Modulen er ren på samme måte som `kostnad.py` og `fastledd.py`: ingenting fra
Home Assistant og ingen tilstand. En oppføring i `DSO_LIST` har en grunntariff
på toppnivået og kan ha en liste `tariffversjoner` med tariffer som gjelder
fra en lokal dato. Her slås den gjeldende tariffen opp og gjøres om til én
fast form, uansett hvordan kilden skrev den:

- kapasitetstrinn er tupler `(kW-grense, kr/mnd)` også når kilden bruker
  `{"min", "max", "pris"}`, med samme lesning som coordinatoren alltid har
  brukt (`max` blir grensen),
- valgfrie felt som mangler, har standardverdien sin og arves ikke fra
  versjonen før,
- alt er tupler og frosne dataklasser, så en tariff kan sammenlignes, hashes
  og deles mellom intervaller uten at noen kan endre den underveis.

Hvilken dato som spørres om, er kallerens sak. Energiledd og dag/natt-regel
hører til intervallets lokale dato, fastleddet til fakturamåneden.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Final

from .const import DAY_RATE_END_HOUR, DAY_RATE_START_HOUR
from .dso import hent_fastledd_metode, trinnboligtype

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = [
    "AVTRYKK_LENGDE",
    "Lineaersats",
    "Sesongperiode",
    "Sikringstrinn",
    "Tariff",
    "Tariffsegment",
    "katalogavtrykk",
    "tariff_ved",
    "tariffsegmenter",
    "versjonsdatoer",
]

# Seksten heksadesimale tegn er 64 bit. Avtrykket skal skille tariffene til
# ett nettselskap fra hverandre, ikke stå imot noen som prøver å lage kollisjon.
AVTRYKK_LENGDE: Final = 16

type Trinntabell = tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class Sesongperiode:
    """En sesongperiode i en tariff. `fra` og `til` er `MM-DD`, begge med."""

    fra: str
    til: str
    dag_eks_mva: float
    natt_eks_mva: float


@dataclass(frozen=True, slots=True)
class Sikringstrinn:
    """En rad i sikringsbasert fastledd (OV_TREFASE).

    `id` er lagret i brukerens config og betyr det samme i alle versjoner.
    """

    id: str
    label: str
    kr_mnd: float


@dataclass(frozen=True, slots=True)
class Lineaersats:
    """Grunnbeløp og sats per kW for FEM_VEKTET_ÅR, eks. mva i kr/år."""

    grunnbelop_aar_eks_mva: float
    sats_kw_aar_eks_mva: float


@dataclass(frozen=True, slots=True)
class Tariff:
    """Én hel tariff fra et nettselskap, slik den gjelder på en dato.

    Feltnavnene følger `Tariffgrunnlag` i dso.py, med to unntak:
    `kjent_fastledd_maks_kw` og `kjent_fastledd_maks_kw_inkludert` heter
    `kildegrense_kw` og `kildegrense_inkludert`, som i `Fastleddtariff`.
    Metadata som kilde og kontrolldato er ikke med, for de endrer ikke tallene.
    """

    energiledd_dag_eks_mva: float
    energiledd_natt_eks_mva: float
    energiledd_perioder: tuple[Sesongperiode, ...]
    kapasitetstrinn: Trinntabell
    # Sortert på boligtype, så rekkefølgen i kilden ikke gir en annen tariff.
    kapasitetstrinn_per_boligtype: tuple[tuple[str, Trinntabell], ...]
    terskel_inkludert: bool
    kildegrense_kw: float | None
    kildegrense_inkludert: bool
    helg_som_natt: bool
    # Sortert: listen er en mengde datoer, og rekkefølgen betyr ingenting.
    helligdager_ekstra: tuple[str, ...]
    dag_start_time: int
    dag_slutt_time: int
    fastledd_metode: str
    fastledd_sikringstrinn: tuple[Sikringstrinn, ...]
    fastledd_lineaer: Lineaersats | None
    # Sortert på måned (1-12).
    fastledd_sesongfaktor: tuple[tuple[int, float], ...]

    def kapasitetstrinn_for(self, boligtype: str) -> Trinntabell:
        """Kildebekreftet trinntabell for boligtypen, ellers standardtabellen."""
        onsket = trinnboligtype(boligtype)
        for navn, trinn in self.kapasitetstrinn_per_boligtype:
            if navn == onsket:
                return trinn
        return self.kapasitetstrinn


@dataclass(frozen=True, slots=True)
class Tariffsegment:
    """Den delen av et datovindu der én tariff gjelder: `fra` med, `til` ikke."""

    fra: date
    til: date
    tariff: Tariff

    @property
    def dager(self) -> int:
        """Antall hele lokale datoer i segmentet."""
        return (self.til - self.fra).days


def versjonsdatoer(oppforing: Mapping[str, Any]) -> tuple[date, ...]:
    """Datoene der en ny tariffversjon tar over, stigende.

    Tom for et nettselskap uten `tariffversjoner`. Da gjelder toppnivået for
    alle datoer, akkurat som før versjonene fantes.
    """
    return tuple(dato for dato, _ in _versjoner(oppforing))


def tariff_ved(oppforing: Mapping[str, Any], dato: date) -> Tariff:
    """Tariffen som gjelder på den lokale datoen `dato`.

    Den siste versjonen med `gyldig_fra` på eller før datoen vinner. Før den
    første versjonen gjelder toppnivået.

    Et tidspunkt avvises. `datetime` er en underklasse av `date`, så det ville
    gått stille gjennom for et nettselskap uten versjoner og kastet først den
    dagen nettselskapet fikk sin første. Hvilken lokal dato et tidspunkt
    hører til, avgjøres av kalleren med riktig tidssone.
    """
    if isinstance(dato, datetime):
        raise TypeError(
            f"tariff_ved tar en lokal dato, ikke et tidspunkt ({dato!r}). Regn om til Europe/Oslo og bruk .date()."
        )
    return _normaliser(_grunnlag_ved(oppforing, dato))


def tariffsegmenter(
    oppforing: Mapping[str, Any], fra_dato: date, til_dato: date
) -> tuple[Tariffsegment, ...]:
    """Del vinduet `[fra_dato, til_dato)` opp der tariffen bytter versjon.

    For en kalendermåned er `til_dato` den første i neste måned. Segmentene
    dekker vinduet uten hull og overlapp, i stigende rekkefølge, og et
    nettselskap uten versjoner gir ett segment for hele vinduet.
    """
    if til_dato <= fra_dato:
        raise ValueError(f"Tomt datovindu: {fra_dato} til {til_dato}")
    bytter = [dato for dato in versjonsdatoer(oppforing) if fra_dato < dato < til_dato]
    starter = [fra_dato, *bytter]
    slutter = [*bytter, til_dato]
    return tuple(
        Tariffsegment(fra=start, til=slutt, tariff=tariff_ved(oppforing, start))
        for start, slutt in zip(starter, slutter, strict=True)
    )


def katalogavtrykk(oppforing: Mapping[str, Any], dato: date) -> str:
    """Et stabilt avtrykk av tariffen som gjelder på datoen.

    To datoer med samme tariff gir samme avtrykk, også når tariffen er skrevet
    på en annen måte i kilden (heltall eller desimaltall, trinn som tupler
    eller som `min`/`max`/`pris`). Avtrykket endres når et tall i tariffen
    endres, og når `Tariff` får et nytt felt.
    """
    kanonisk = json.dumps(
        _uten_uendelig(asdict(tariff_ved(oppforing, dato))),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(kanonisk.encode()).hexdigest()[:AVTRYKK_LENGDE]


def _versjoner(oppforing: Mapping[str, Any]) -> list[tuple[date, Mapping[str, Any]]]:
    """Versjonene med datoen tolket, sortert stigende på `gyldig_fra`.

    Listen i dso.py skal alt være sortert, og valideringen krever det. At
    oppslaget sorterer selv, gjør bare at en feil rekkefølge ikke kan gi feil
    tariff i kjøretid.
    """
    return sorted(
        (
            (date.fromisoformat(versjon["gyldig_fra"]), versjon)
            for versjon in oppforing.get("tariffversjoner", [])
        ),
        key=lambda par: par[0],
    )


def _grunnlag_ved(oppforing: Mapping[str, Any], dato: date) -> Mapping[str, Any]:
    """Tariffeltene som gjelder på datoen, før normalisering."""
    gjeldende: Mapping[str, Any] = oppforing
    for gyldig_fra, versjon in _versjoner(oppforing):
        if gyldig_fra > dato:
            break
        gjeldende = versjon
    return gjeldende


def _trinntabell(raa: list[Any]) -> Trinntabell:
    """Trinn som `(kW-grense, kr/mnd)`, også fra `{"min", "max", "pris"}`.

    Dict-formatet leses som coordinatoren alltid har lest det: `max` er
    grensen. Barents Nett skriver det øverste trinnet med `max: 999`, og det
    blir stående som 999, ikke uendelig, så tallene er de samme som før.
    """
    return tuple(
        (float(trinn["max"]), float(trinn["pris"]))
        if isinstance(trinn, dict)
        else (float(trinn[0]), float(trinn[1]))
        for trinn in raa
    )


def _normaliser(grunnlag: Mapping[str, Any]) -> Tariff:
    """Gjør tariffeltene om til en `Tariff` med standardverdier for det som mangler."""
    kildegrense = grunnlag.get("kjent_fastledd_maks_kw")
    lineaer = grunnlag.get("fastledd_lineaer")
    return Tariff(
        energiledd_dag_eks_mva=float(grunnlag["energiledd_dag_eks_mva"]),
        energiledd_natt_eks_mva=float(grunnlag["energiledd_natt_eks_mva"]),
        energiledd_perioder=tuple(
            Sesongperiode(
                fra=str(periode["fra"]),
                til=str(periode["til"]),
                dag_eks_mva=float(periode["dag_eks_mva"]),
                natt_eks_mva=float(periode["natt_eks_mva"]),
            )
            for periode in grunnlag.get("energiledd_perioder", [])
        ),
        kapasitetstrinn=_trinntabell(grunnlag["kapasitetstrinn"]),
        kapasitetstrinn_per_boligtype=tuple(
            sorted(
                (str(boligtype), _trinntabell(trinn))
                for boligtype, trinn in grunnlag.get("kapasitetstrinn_per_boligtype", {}).items()
            )
        ),
        terskel_inkludert=bool(grunnlag.get("terskel_inkludert", True)),
        kildegrense_kw=None if kildegrense is None else float(kildegrense),
        kildegrense_inkludert=bool(grunnlag.get("kjent_fastledd_maks_kw_inkludert", True)),
        helg_som_natt=bool(grunnlag.get("helg_som_natt", True)),
        helligdager_ekstra=tuple(sorted(str(dag) for dag in grunnlag.get("helligdager_ekstra", []))),
        dag_start_time=int(grunnlag.get("dag_start_time", DAY_RATE_START_HOUR)),
        dag_slutt_time=int(grunnlag.get("dag_slutt_time", DAY_RATE_END_HOUR)),
        fastledd_metode=hent_fastledd_metode(grunnlag),
        fastledd_sikringstrinn=tuple(
            Sikringstrinn(id=str(trinn["id"]), label=str(trinn["label"]), kr_mnd=float(trinn["kr_mnd"]))
            for trinn in grunnlag.get("fastledd_sikringstrinn", [])
        ),
        fastledd_lineaer=(
            None
            if not lineaer
            else Lineaersats(
                grunnbelop_aar_eks_mva=float(lineaer["grunnbelop_aar_eks_mva"]),
                sats_kw_aar_eks_mva=float(lineaer["sats_kw_aar_eks_mva"]),
            )
        ),
        fastledd_sesongfaktor=tuple(
            sorted(
                (int(maned), float(faktor))
                for maned, faktor in grunnlag.get("fastledd_sesongfaktor", {}).items()
            )
        ),
    )


def _uten_uendelig(verdi: Any) -> Any:
    """JSON har ingen uendelig. Det åpne topptrinnet skrives som null."""
    if isinstance(verdi, float) and math.isinf(verdi):
        return None
    if isinstance(verdi, dict):
        return {nokkel: _uten_uendelig(del_) for nokkel, del_ in verdi.items()}
    if isinstance(verdi, (list, tuple)):
        return [_uten_uendelig(del_) for del_ in verdi]
    return verdi
