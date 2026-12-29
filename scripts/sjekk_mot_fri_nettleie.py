#!/usr/bin/env python3
"""Sammenlign DSO_LIST mot kraftsystemet/fri-nettleie.

Henter alle tariff-YAML-filer fra fri-nettleie (CC-BY-4.0) og sammenligner med
vår dso.py: dag/natt-energiledd (eks. mva og avgifter), fastledd-metode og
fastledd-satser. Rapporterer avvik per nettselskap, merket [X] for energiledd,
[K] for fastledd og [M] for metode.

Hvert nettselskap får ett av tre utfall, og exit-koden er det verste av dem:

    verifisert (0)    alle feltene vi kan sammenligne stemmer
    avvik (1)         minst ett felt spriker mer enn toleransen
    ufullstendig (2)  vi fikk ikke sjekket det vi skulle: ingen match i
                      fri-nettleie, 404, nettverksfeil, ingen aktiv tariff,
                      manglende energiledd, eller en fastledd-metode ingen
                      kilde har kartlagt

Ufullstendig slår avvik i exit-koden. En kjøring som ikke vet hva den ikke
sjekket, har ingen rett til å si «alt i orden», og workflowen lukker bare
pris-drift-issues på 0 fra en ukjørt-filtrert kjøring. Begge listene står i
rapporten og i `--json-ut`, så ingenting forsvinner av at 2 vinner.

Alle fem fastledd-metodene sammenlignes, hver på sin akse: kW-trinn for
TRE_DØGNMAX_MND, MND_MAX og UKJENT, sikringstrinn for OV_TREFASE og en lineær
sats for FEM_VEKTET_ÅR. Uten det ville de fem nettselskapene som avviker fra
NVE-modellen stått uten drift-vakt, som er nøyaktig den halvdekningen incident
006 handler om. Tidsvinduet for dagtariffen sammenlignes også, merket [T]:
vårt vindu (06-22 når dag_start_time og dag_slutt_time mangler) mot
høylasttimene hos fri-nettleie, når de har ett entydig vindu.

Tariffversjoner: tariffen som gjelder på --dato sammenlignes med perioden
fri-nettleie har på samme dato, som før. I tillegg sammenlignes hver av våre
andre tariffer som gjelder fra og med første dag i forrige måned, på datoen den
tar over (eller den første i forrige måned), og hver periode fri-nettleie har
med gyldig_fra etter --dato, mot vår tariff på den datoen. Det siste er
kommende tariffer: legger fri-nettleie inn en ny tariff før den gjelder, og vi
mangler en versjon med samme tall, er det et avvik med en gang, ikke først når
tariffen har trådt i kraft. Slike linjer har «kommende fra <dato>:» eller
«på <dato>:» etter nettselskapet, og datoen står også i signaturen.

Bruk:
    python scripts/sjekk_mot_fri_nettleie.py
    python scripts/sjekk_mot_fri_nettleie.py --dato 2026-07-01  # sesongprising
    python scripts/sjekk_mot_fri_nettleie.py --bare-avvik
    python scripts/sjekk_mot_fri_nettleie.py --mappe fri-nettleie/tariffer
    python scripts/sjekk_mot_fri_nettleie.py --dso bkk,tensio_tn
    python scripts/sjekk_mot_fri_nettleie.py --json-ut resultat.json

Data fra https://github.com/kraftsystemet/fri-nettleie/ (CC-BY-4.0).

Senere utvidelse: dette scriptet er strukturert slik at samme mapper og parser
kan generere const.py-data direkte. Se `match_dso()` og `hent_satser_aktiv_dato()`.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import IntEnum
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

REPO_ROOT = Path(__file__).resolve().parent.parent

# Last dso.py og const.py som en syntetisk pakke, slik at const.py sin relative
# import av dso løser seg. Går utenom __init__.py, som krever homeassistant.
import importlib  # noqa: E402
import types  # noqa: E402

_pkg = types.ModuleType("_sk")
_pkg.__path__ = [str(REPO_ROOT / "custom_components" / "stromkalkulator")]  # type: ignore[attr-defined]
sys.modules["_sk"] = _pkg
_dso_mod = importlib.import_module("_sk.dso")
DSO_LIST = _dso_mod.DSO_LIST
FASTLEDD_FEM_VEKTET_AR = _dso_mod.FASTLEDD_FEM_VEKTET_AR
FASTLEDD_OV_TREFASE = _dso_mod.FASTLEDD_OV_TREFASE
FASTLEDD_TRINNBASERTE = _dso_mod.FASTLEDD_TRINNBASERTE
FASTLEDD_UKJENT = _dso_mod.FASTLEDD_UKJENT
hent_fastledd_metode = _dso_mod.hent_fastledd_metode
PAAKREVDE_TARIFFELT = _dso_mod.Tariffgrunnlag.__required_keys__
_const = importlib.import_module("_sk.const")
resolve_avgiftssone = _const.resolve_avgiftssone
get_mva_sats_ved = _const.get_mva_sats_ved
AVGIFTSSONER = frozenset(_const.AVGIFTSSONE_OPTIONS)
DAG_START_TIME = _const.DAY_RATE_START_HOUR
DAG_SLUTT_TIME = _const.DAY_RATE_END_HOUR

GITHUB_API = "https://api.github.com/repos/kraftsystemet/fri-nettleie/contents/tariffer"
RAW_BASE = "https://raw.githubusercontent.com/kraftsystemet/fri-nettleie/main/tariffer"
TOLERANSE = 0.001  # NOK/kWh, 0,1 øre
# Fastledd lagres per måned, som oftest i hele kroner og noen steder med øre
# eller tiøre fra prislisten, og fri-nettleie oppgir årspris. 1 krone slack
# dekker avrundingen uten å skjule ekte prisendringer.
TOLERANSE_FASTLEDD = 1.0  # kr/mnd


class Utfall(IntEnum):
    """Utfall per nettselskap. Verdien er exit-koden utfallet gir alene."""

    VERIFISERT = 0
    AVVIK = 1
    UFULLSTENDIG = 2


# Feltnavn. Feltet er nøkkelen et unntak dempes på, så et nytt avvik i et annet
# felt hos samme nettselskap slipper gjennom selv om ett felt er kjent.
FELT_DAG = "dag"
FELT_NATT = "natt"
FELT_FASTLEDD = "fastledd"
FELT_METODE = "metode"
FELT_MATCH = "match"
FELT_HENTING = "henting"
FELT_TARIFF = "tariff"
FELT_ENERGILEDD = "energiledd"
FELT_FASTLEDD_METODE_UKJENT = "fastledd_metode_ukjent"
FELT_TIDSVINDU = "tidsvindu"
FELT_KATALOG = "katalog"


@dataclass(frozen=True)
class Unntak:
    """Ett kjent, akseptert funn hos ett nettselskap, med utløpsdato.

    `signatur` er den nøyaktige formen funnet har i dag. Endrer tallene seg,
    matcher ikke signaturen lenger, og funnet rapporteres som nytt. Det er
    forskjellen fra den gamle listen, som dempet alt hos et nettselskap på
    ubestemt tid: et injisert energiledd på 100 kr/kWh hos Fjellnett ble grønt.

    `gyldig_til` er eksklusiv. Etter den datoen dempes ingenting, og et unntak
    som ikke lenger treffer noe funn melder seg selv som ufullstendig, så listen
    ikke kan gro seg full av oppføringer ingen rydder.
    """

    felt: str
    signatur: str
    gyldig_til: date
    grunn: str


_ALUT_ENOVA = (
    "Alut oppgir en økning på 2 øre fra 2026. Enova trekkes fra som i 2026, "
    "slik at sluttprisen i tiltakssonen blir 15,10 øre/kWh. "
    "https://www.alut.no/aktuelt/nettleien-oker-fra-1-januar-2027"
)

_GRIUG_NYTTAAR = (
    "Prislisten fra 1. januar 2027 gjelder foran forrige periode i fri-nettleie. "
    "https://www.griug.no/nettleie/priser-nettleie/nettleiepriser-2027/nettleie-for-husholdning-og-fritidsbolig/ "
    "https://github.com/kraftsystemet/fri-nettleie/pull/561"
)

_ENIDA_FEBRUAR = (
    "Prislisten fra 1. februar 2027 gjelder foran forrige periode i fri-nettleie. "
    "https://enida.no/uploads/Tariffhefte-01.02.2027.pdf"
)

_TINFOS_METODE = (
    "Verken tinfos.no eller fri-nettleie sier hvilken kW-verdi kapasitetstrinnet "
    "slås opp med (døgnmaks, månedsmaks, snitt av tre). Prisene sammenlignes "
    "likevel som kW-trinn. Fornyes ved å spørre nettselskapet, eller ved å lese "
    "det av en ekte faktura."
)

_TINFOS_2026 = (
    "Prisene fra 1. januar 2026 er hentet fra NVE, fordi Tinfos ikke publiserer dem. "
    "NVEs energiledd regnes med 1 øre Enova. Fri-nettleie har fortsatt satsene fra 2024. "
    "https://github.com/kraftsystemet/fri-nettleie/issues/575"
)

_TINFOS_NYTTAAR = (
    "Prisene fra 1. januar 2027 er hentet fra NVE, fordi Tinfos ikke publiserer dem. "
    "Fri-nettleie har fortsatt satsene fra 2024. "
    "https://github.com/kraftsystemet/fri-nettleie/issues/575"
)


# Kjente, aksepterte funn. Her hører to slag hjemme: avvik der vi bevisst følger
# nettselskapets egen prisside framfor fri-nettleie, og hull i dekningen der
# fri-nettleie ikke har data å sammenligne med. Begge er ting en kjøring ellers
# ville ropt om hver uke, og begge er ting et menneske har tatt stilling til på
# en dato. Derfor har begge en utløpsdato: stillheten er lånt, ikke gitt.
#
# Avvik mot en kommende tariff står to ganger, fordi signaturen mister «kommende
# fra ...» den dagen tariffen tar over. Bare én av dem treffer om gangen, så
# rapporten melder den andre som ubrukt. Begge blir stående til avviket er borte.
KJENTE_AVVIK: dict[str, tuple[Unntak, ...]] = {
    "alut": (
        Unntak(
            felt=FELT_DAG,
            signatur="kommende fra 2027-01-01: 14.10 vs 15.10 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ALUT_ENOVA,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="kommende fra 2027-01-01: 14.10 vs 15.10 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ALUT_ENOVA,
        ),
        Unntak(
            felt=FELT_DAG,
            signatur="14.10 vs 15.10 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ALUT_ENOVA,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="14.10 vs 15.10 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ALUT_ENOVA,
        ),
    ),
    "enida": (
        Unntak(
            felt=FELT_DAG,
            signatur="kommende fra 2027-02-01: 31.92 vs 27.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="kommende fra 2027-02-01: 23.10 vs 21.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="kommende fra 2027-02-01: trinn 3: 510 vs 475 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
        Unntak(
            felt=FELT_DAG,
            signatur="31.92 vs 27.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="23.10 vs 21.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="trinn 3: 510 vs 475 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_ENIDA_FEBRUAR,
        ),
    ),
    "griug": (
        Unntak(
            felt=FELT_DAG,
            signatur="kommende fra 2027-01-01: 16.50 vs 12.32 øre",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="kommende fra 2027-01-01: 16.50 vs 12.32 øre",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="kommende fra 2027-01-01: trinn 1: 335 vs 250 kr/mnd",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
        Unntak(
            felt=FELT_DAG,
            signatur="16.50 vs 12.32 øre",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="16.50 vs 12.32 øre",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="trinn 1: 335 vs 250 kr/mnd",
            gyldig_til=date(2027, 2, 1),
            grunn=_GRIUG_NYTTAAR,
        ),
    ),
    "tinfos": (
        Unntak(
            felt=FELT_FASTLEDD_METODE_UKJENT,
            signatur="fastledd-metode ikke kartlagt",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_METODE,
        ),
        Unntak(
            felt=FELT_FASTLEDD_METODE_UKJENT,
            signatur="kommende fra 2027-01-01: fastledd-metode ikke kartlagt",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_METODE,
        ),
        # I januar kontrolleres også tariffen for desember.
        Unntak(
            felt=FELT_FASTLEDD_METODE_UKJENT,
            signatur="på 2026-12-01: fastledd-metode ikke kartlagt",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_METODE,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="kommende fra 2027-01-01: trinn 1: 562 vs 329 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_NYTTAAR,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="trinn 1: 562 vs 329 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_NYTTAAR,
        ),
        Unntak(
            felt=FELT_DAG,
            signatur="18.00 vs 19.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="18.00 vs 19.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="trinn 1: 423 vs 329 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
        Unntak(
            felt=FELT_DAG,
            signatur="på 2026-12-01: 18.00 vs 19.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
        Unntak(
            felt=FELT_NATT,
            signatur="på 2026-12-01: 18.00 vs 19.00 øre",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
        Unntak(
            felt=FELT_FASTLEDD,
            signatur="på 2026-12-01: trinn 1: 423 vs 329 kr/mnd",
            gyldig_til=date(2027, 3, 1),
            grunn=_TINFOS_2026,
        ),
    ),
}


# Area har felles hyttepriser i 2026 og felles priser for alle fra 2027.
# Den utgåtte oppføringen uten område brukte område 2 i 2026.
AREA_FELLES_FRA = date(2027, 1, 1)
AREA_FELLES = "area-alle"
AREA_OMRAADER = {
    "area_nett_omrade1": "area-nettinord",
    "area_nett_omrade2": "area-luostejok",
    "area_nett_omrade3": "area-lega",
    "area_nett": "area-luostejok",
}


# Mapping mellom våre DSO-IDer og fri-nettleie sine filnavn. Hvis vår ID kan
# utledes direkte (med "-" → "_") trenger vi ikke oppføring her.
EKSPLISITT_MAPPING: dict[str, str] = {
    **AREA_OMRAADER,
    "tensio_tn": "tensio-tn",
    "tensio_ts": "tensio-ts",
    "de_nett": "denett",
    "asker_nett": "asker",
    "bindal_kraftnett": "bindalkraftlag",
    "bomlo_kraftnett": "bomlokraftnett",
    "barents_nett": "barentsnett",
    "ke_nett": "kenett",
    "holand_setskog": "holandogsetskogelverk",
    "indre_hordaland": "indrehordalandkraftnett",
    "jaren_everk": "jaereneverk",
    "modalen_kraftlag": "mostraum",
    "meloy_energi": "meloy",
    "noranett_andoy": "noranett-andoy",
    "noranett_hadsel": "noranett-hadsel",
    "nordvest_nett": "nordvest",
    "norefjell_nett": "norefjell",
    "r_nett": "rnett",
    "rk_nett": "rknett",
    "rakkestad_energi": "elvia",
    # Tidligere Norgesnett-kunder bruker Glitres felles tariff fra oktober 2026.
    "norgesnett": "glitre",
    "fore": "foere",
    "foie": "foie",
    # fri-nettleie dropper "nett"/selskapsledd i slug; auto-utleding tar ikke dette.
    "etna_nett": "etna",
    "breheim_nett": "breheim",
    "straumen_nett": "straumen",
    "vestmar_nett": "vestmar",
    "vang_energiverk": "vang",
    "uvdal_kraftforsyning": "uvdal",
    # Vest-Telemark Kraftlag AS Nett heter Tnett; fri-nettleie omdøpte
    # telemark.yml til tnett.yml (deres issue #325).
    "telemark_nett": "tnett",
}


# Hvordan fri-nettleies råverdi blir til tallet dso.py lagrer.
OMREGNING_ORE = "øre/kWh til kr/kWh"
OMREGNING_AAR_TIL_MND = "kr/år eks. mva til kr/mnd inkl. mva"
OMREGNING_UTLEDET = "sats per kW utledet av tersklene"
OMREGNING_INGEN = "ingen"
# fri-nettleie skriver timer som «8-19», begge med. Vi lagrer første time etter.
OMREGNING_SISTE_TIME = "siste time i vinduet til første time etter"

# Veien inn i en oppføring i DSO_LIST, som ("kapasitetstrinn", 2, 1).
Sti = tuple[str | int, ...]


@dataclass(frozen=True)
class Feltverdi:
    """Ett tall i dso.py som avviker, og tallet fri-nettleie har på samme plass.

    `sti` peker inn i oppføringen, så det som står der er `vaar`. `raa` er tallet
    slik fri-nettleie skriver det, i `raa_enhet`. Teksten i funnet er for
    mennesker og viser bare første avvik; her står hvert felt som må endres.

    Omregningen til vår enhet gjøres ikke her. Fastleddet skal ganges med
    mva-satsen på tariffens dato, og vakten kjenner bare kjøringens dato.

    `standard` betyr at feltet ikke står i dso.py, og at `vaar` er
    standardverdien tariffen da har. Rettingen er å skrive feltet inn.
    """

    sti: Sti
    vaar: float
    raa: float
    raa_enhet: str
    omregning: str
    kundegruppe: str = "husholdning"
    standard: bool = False


@dataclass
class Funn:
    """Ett funn hos ett nettselskap: enten et avvik eller en manglende kontroll.

    `verdier` er tom når avviket ikke kan uttrykkes som nye tall i eksisterende
    felt, for eksempel et metodebytte eller et trinn fri-nettleie ikke har.

    `dato` er None når funnet gjelder tariffen på kjøringens dato. Ellers er
    det datoen sammenligningen ble gjort på, og `kommende` sier om den ligger
    etter kjøringens dato.
    """

    dso_id: str
    felt: str
    signatur: str
    tekst: str
    utfall: Utfall
    dempet_til: date | None = None
    verdier: tuple[Feltverdi, ...] = ()
    dato: date | None = None
    kommende: bool = False
    # Et funn kan gjelde en annen kildefil enn dagens husholdningstariff.
    slug: str | None = None

    @property
    def teller(self) -> bool:
        """Skal funnet påvirke exit-koden?"""
        return self.dempet_til is None


@dataclass
class Resultat:
    """Samlet utfall for ett nettselskap."""

    dso_id: str
    slug: str | None
    funn: list[Funn]

    @property
    def utfall(self) -> Utfall:
        return max((f.utfall for f in self.funn if f.teller), default=Utfall.VERIFISERT)

    @property
    def dempet(self) -> bool:
        """Grønn, men bare fordi et unntak demper noe. Ikke det samme som verifisert."""
        return self.utfall is Utfall.VERIFISERT and bool(self.funn)


def gh_get_json(url: str) -> Any:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read())


def hent_yaml(slug: str) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(f"{RAW_BASE}/{slug}.yml", timeout=30) as r:
            return yaml.safe_load(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def list_remote_dsoer() -> list[str]:
    items = gh_get_json(GITHUB_API)
    return sorted(i["name"].removesuffix(".yml") for i in items if i["name"].endswith(".yml"))


def lokale_tariffer(mappe: Path) -> tuple[set[str], Callable[[str], dict[str, Any]]]:
    """Les fra én lokal kopi av fri-nettleie uten å følge lenker ut av kopien."""
    if mappe.is_symlink():
        raise OSError(f"tariffmappen er en symbolsk lenke: {mappe}")
    filer = {sti.stem: sti for sti in mappe.iterdir() if sti.suffix == ".yml" and not sti.is_symlink()}

    def hent(slug: str) -> dict[str, Any]:
        try:
            data = yaml.safe_load(filer[slug].read_bytes())
        except yaml.YAMLError as feil:
            raise OSError(f"ugyldig YAML i {slug}.yml") from feil
        if not isinstance(data, dict):
            raise OSError(f"ugyldig tariff i {slug}.yml")
        return data

    return set(filer), hent


def match_dso(var_id: str, remote_slugs: set[str]) -> str | None:
    """Map vår DSO-ID til fri-nettleie slug. None hvis ingen match."""
    if var_id in EKSPLISITT_MAPPING:
        slug = EKSPLISITT_MAPPING[var_id]
        return slug if slug in remote_slugs else None
    kandidater = [var_id, var_id.replace("_", "-"), var_id.replace("_", "")]
    for k in kandidater:
        if k in remote_slugs:
            return k
    return None


def tariffiler(var_id: str, remote_slugs: set[str], paa: date) -> tuple[str, ...]:
    """Filene kontrollen trenger, også når forrige måned bruker en eldre tariff."""
    if var_id in AREA_OMRAADER:
        if forste_i_forrige_maaned(paa) < AREA_FELLES_FRA:
            return AREA_OMRAADER[var_id], AREA_FELLES
        return (AREA_FELLES,)
    slug = match_dso(var_id, remote_slugs)
    return (slug,) if slug else ()


def aktiv_tariff(data: dict[str, Any], paa: date, kundegruppe: str = "husholdning") -> dict[str, Any] | None:
    """Finn tariffen som er gyldig på en gitt dato for en kundegruppe."""
    for t in data.get("tariffer", []):
        if kundegruppe not in t.get("kundegrupper", []):
            continue
        if date.fromisoformat(t["gyldig_fra"]) > paa:
            continue
        if "gyldig_til" in t and date.fromisoformat(t["gyldig_til"]) <= paa:
            continue
        return t
    return None


MAANED_MAP = {
    "januar": 1,
    "februar": 2,
    "mars": 3,
    "april": 4,
    "mai": 5,
    "juni": 6,
    "juli": 7,
    "august": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "desember": 12,
}


def unntak_matcher_dato(unntak: dict[str, Any], paa: date) -> bool:
    maaneder = unntak.get("måneder")
    if maaneder is None:
        return True
    return paa.month in {MAANED_MAP[m] for m in maaneder if m in MAANED_MAP}


def hent_satser_aktiv_dato(tariff: dict[str, Any], paa: date) -> tuple[float, float] | None:
    """Returner (dag, natt) energiledd i NOK/kWh for gitt dato. None hvis ukjent."""
    ore = hent_satser_ore(tariff, paa)
    return None if ore is None else (ore[0] / 100, ore[1] / 100)


def hent_satser_ore(tariff: dict[str, Any], paa: date) -> tuple[float, float] | None:
    """Returner (dag, natt) energiledd i øre/kWh, slik fri-nettleie skriver dem.

    grunnpris er typisk laveste sats (ofte natt-pris, men ved sesongprising kan
    den være sommer-natt mens vinter-natt ligger som unntak). Vi behandler
    grunnpris som default for både dag og natt, og lar unntak overstyre.
    """
    el = tariff.get("energiledd")
    if not el:
        return None
    grunn = el["grunnpris"]
    dag = grunn
    natt = grunn
    aktuelle = [u for u in el.get("unntak") or [] if unntak_matcher_dato(u, paa)]
    # Unntak uten `timer` gjelder hele døgnet (typisk en sesongpris, f.eks. Sør
    # Aurdals "Vinter"). De setter grunnlinjen først, så tidsstyrte unntak kan
    # overstyre dag eller natt oppå den.
    for unntak in sorted(aktuelle, key=lambda u: "timer" in u):
        pris = unntak["pris"]
        if not unntak.get("timer", ""):
            dag = natt = pris
            continue
        if _er_natt(unntak):
            natt = pris
        elif _er_dag(unntak):
            dag = pris
    return dag, natt


def _er_natt(unntak: dict[str, Any]) -> bool:
    navn = unntak.get("navn", "").lower()
    timer = unntak.get("timer", "")
    return "natt" in navn or timer.startswith("22-") or "22-5" in timer or "22-6" in timer


def _er_dag(unntak: dict[str, Any]) -> bool:
    navn = unntak.get("navn", "").lower()
    timer = unntak.get("timer", "")
    return any(s in navn for s in ("dag", "høylast")) or "6-21" in timer or "6-22" in timer


TIMER_MONSTER = re.compile(r"(\d{1,2})-(\d{1,2})")


@dataclass(frozen=True)
class Dagvindu:
    """Dagtariffens vindu slik vi lagrer det, og timene fri-nettleie skrev.

    `start` og `slutt` er dag_start_time og dag_slutt_time: første time med
    dagtariff og første time etter. `raa_start` og `raa_slutt` er timetallene
    i fri-nettleie de er lest fra, med omregningen hver av dem trenger.
    `timer` er spennet slik fri-nettleie skrev det, og `dagregler` er hvert
    unntak vinduet er lest av, som (slag, dager), der slag er «dag» eller
    «natt» og dager er listen `dager` i unntaket (tom når den mangler).
    """

    start: int
    slutt: int
    raa_start: int
    raa_slutt: int
    omregning_start: str
    omregning_slutt: str
    timer: str = ""
    dagregler: frozenset[tuple[str, tuple[str, ...]]] = frozenset()


def helgeregel(vindu: Dagvindu) -> tuple[bool | None, str]:
    """helg_som_natt slik fri-nettleies dager for vinduet kan oversettes, med forklaring.

    I fri-nettleie er virkedag alle dager som ikke er helg eller helligdag, og
    det er nøyaktig det helg_som_natt=True gir oss: dagpris bare på
    virkedager. Et dagunntak uten dager (eller med «alle») gjelder hver dag,
    som er helg_som_natt=False, og det samme gjør et nattunntak uten dager.
    Alt annet, for eksempel «ukedag», der helligdager på hverdager har dagpris,
    kan ikke uttrykkes med ett sant/usant-felt. Da er svaret None, og
    forklaringen sier hva fri-nettleie skriver.
    """
    if len(vindu.dagregler) != 1:
        varianter = "; ".join(
            f"{slag}: {', '.join(dager) or 'alle'}" for slag, dager in sorted(vindu.dagregler)
        )
        return (
            None,
            f"unntakene for vinduet har ulike dager ({varianter}), helgeregelen må leses av prislisten",
        )
    ((slag, dager),) = vindu.dagregler
    if dager in ((), ("alle",)):
        return (
            False,
            f"{slag}unntaket {vindu.timer} gjelder alle dager, så helg og helligdager følger klokken",
        )
    if slag == "dag" and dager == ("virkedag",):
        return True, f"dagunntaket {vindu.timer} gjelder virkedager, så helg og helligdager er natt"
    return None, (
        f"{slag}unntaket {vindu.timer} gjelder {', '.join(dager)}, som ikke kan uttrykkes med "
        "helg_som_natt, helgeregelen må leses av prislisten"
    )


def deres_dagvindu(tariff: dict[str, Any], paa: date) -> Dagvindu | None:
    """Tidsvinduet for dagtariffen på datoen, lest av timene i unntakene.

    Et høylastunntak «8-19» er dag fra 08 til 20. Et nattunntak «22-5» er dag
    fra 06 til 22. None når ingen unntak med timer sier noe om dag og natt,
    når timene har en form vi ikke kjenner, eller når unntakene på datoen gir
    ulike vinduer. Da kan vinduet ikke sammenlignes.
    """
    el = tariff.get("energiledd") or {}
    # Et høylast- og et nattunntak kan beskrive samme vindu. Det er ett vindu.
    vinduer: dict[tuple[int, int], Dagvindu] = {}
    regler: dict[tuple[int, int], set[tuple[str, tuple[str, ...]]]] = {}
    for unntak in el.get("unntak") or []:
        timer = unntak.get("timer", "")
        if not timer or not unntak_matcher_dato(unntak, paa):
            continue
        treff = TIMER_MONSTER.fullmatch(timer)
        if treff is None:
            return None
        fra, til = int(treff[1]), int(treff[2])
        if fra > 23 or til > 23:
            return None
        if _er_natt(unntak):
            slag = "natt"
            vindu = Dagvindu((til + 1) % 24, fra, til, fra, OMREGNING_SISTE_TIME, OMREGNING_INGEN, timer)
        elif _er_dag_vindu(unntak):
            slag = "dag"
            vindu = Dagvindu(fra, til + 1, fra, til, OMREGNING_INGEN, OMREGNING_SISTE_TIME, timer)
        else:
            continue
        nokkel = (vindu.start, vindu.slutt)
        vinduer.setdefault(nokkel, vindu)
        dager = unntak.get("dager") or []
        regler.setdefault(nokkel, set()).add(
            (slag, tuple(dager) if isinstance(dager, list) else (str(dager),))
        )
    if len(vinduer) != 1:
        return None
    ((nokkel, vindu),) = vinduer.items()
    return replace(vindu, dagregler=frozenset(regler[nokkel]))


def _er_dag_vindu(unntak: dict[str, Any]) -> bool:
    """Et dagunntak, lest strengere enn `_er_dag` for energileddet.

    `_er_dag` godtar «6-21» som delstreng, så «16-21» (et brukstidstillegg om
    kvelden) blir dag. For energileddet er det slik vakten alltid har lest
    det. For vinduet ville det gitt dag fra 16, så her må navnet si dag eller
    høylast, eller timene være nøyaktig 6-21 eller 6-22.
    """
    navn = unntak.get("navn", "").lower()
    return any(s in navn for s in ("dag", "høylast")) or unntak.get("timer") in ("6-21", "6-22")


def vaare_trinn(entry: Mapping[str, Any]) -> list[tuple[float, int]]:
    """Normaliser kapasitetstrinn til (øvre kW-grense, kr/mnd inkl. mva).

    Noen DSO-er lagrer trinn som dict ({min, max, pris}) i stedet for tupler.
    """
    raw = entry["kapasitetstrinn"]
    if raw and isinstance(raw[0], dict):
        return [(float(t["max"]), int(t["pris"])) for t in raw]
    return [(float(g), int(p)) for g, p in raw]


def deres_metode(tariff: dict[str, Any]) -> str:
    """Fastledd-metoden fri-nettleie oppgir. Tom streng hvis den mangler."""
    return str((tariff.get("fastledd") or {}).get("metode", ""))


def mnd_inkl_mva(aar_eks_mva: float, mva_faktor: float) -> Fraction:
    """kr/år eks. mva -> kr/mnd inkl. mva, eksakt og uten avrunding.

    Regnes som brøk fra tallene slik de er skrevet. Med flyttall blir
    9278,4 / 12 * 1,25 litt under 966,5 og rundes ned, enda det eksakte svaret
    er en halv krone og skal rundes opp.
    """
    return Fraction(str(aar_eks_mva)) / 12 * Fraction(str(mva_faktor))


def rund_halv_opp(verdi: Fraction, desimaler: int) -> Decimal:
    """Rund til `desimaler` plasser, med halvparten bort fra null.

    Innebygd round() gjør bankers rounding og ville gitt 232 der prislistene
    skriver 233.
    """
    skalert = abs(verdi) * 10**desimaler
    heltall = math.floor(skalert + Fraction(1, 2))
    return Decimal(-heltall if verdi < 0 else heltall).scaleb(-desimaler)


def kr_mnd(aar_eks_mva: float, mva_faktor: float) -> int:
    """kr/år eks. mva -> kr/mnd inkl. mva, rundet til hele kroner.

    Brukes til å sammenligne trinnpriser med én krones slingring. De fleste
    oppføringer i dso.py har hele kroner, men noen har øre fra prislisten, så
    et nytt tall til dso.py skal ikke tas herfra.
    """
    return int(rund_halv_opp(mnd_inkl_mva(aar_eks_mva, mva_faktor), 0))


def deres_trinn(tariff: dict[str, Any], mva_faktor: float) -> list[tuple[float, int]] | None:
    """Konverter fri-nettleies fastledd til vårt kW-trinn-format.

    De oppgir (nedre kW-grense, kr/år eks. mva); vi lagrer (øvre kW-grense,
    kr/mnd inkl. mva). Øvre grense for trinn i er nedre grense for trinn i+1,
    og siste trinn er uendelig.

    Returnerer None for OV_TREFASE (tersklene er ampere) og FEM_VEKTET_ÅR (ingen
    trinn, bare en lineær sats). De har egne sammenligninger under. UKJENT
    sammenlignes som kW-trinn: metoden er ukjent, men prisene er like fullt
    verdt en drift-vakt.
    """
    metode = deres_metode(tariff)
    if metode not in FASTLEDD_TRINNBASERTE:
        return None
    terskler = (tariff.get("fastledd") or {}).get("terskler")
    if not terskler:
        return None
    ut: list[tuple[float, int]] = []
    for i, t in enumerate(terskler):
        neste = terskler[i + 1]["terskel"] if i + 1 < len(terskler) else float("inf")
        ut.append((float(neste), kr_mnd(t["pris"], mva_faktor)))
    return ut


def sammenlign_sikringstrinn(
    entry: Mapping[str, Any], tariff: dict[str, Any], mva_faktor: float
) -> str | None:
    """Sammenlign sikringsbaserte fastledd-satser. None hvis likt.

    Vi kan ha flere rader enn fri-nettleie: de koder bare én spenningskolonne,
    mens vi gjengir hele prislisten (f.eks. Netera, som har egne rader for 230 V
    og 400 V). Derfor sammenlignes settet av distinkte priser, ikke rekkefølgen.
    """
    terskler = (tariff.get("fastledd") or {}).get("terskler") or []
    deres = sorted({kr_mnd(t["pris"], mva_faktor) for t in terskler})
    vaare = sorted({int(t["kr_mnd"]) for t in entry.get("fastledd_sikringstrinn", [])})
    if not deres:
        return "fri-nettleie mangler terskler"
    if len(vaare) != len(deres) or any(
        abs(v - d) > TOLERANSE_FASTLEDD for v, d in zip(vaare, deres, strict=True)
    ):
        return f"sikringstrinn {vaare} vs {deres} kr/mnd"
    return None


def sammenlign_lineaer(entry: Mapping[str, Any], tariff: dict[str, Any]) -> str | None:
    """Sjekk vår lineære sats mot fri-nettleies punktvise terskler. None hvis likt.

    fri-nettleie koder et lineært fastledd som tabellen nettselskapet publiserer,
    altså funksjonen samplet på hele kW. Da skal `pris(n) = grunnbeløp + sats * n`
    treffe hver terskel, og et avvik betyr at grunnbeløpet eller satsen har endret
    seg. Sammenlignes i kr/år eks. mva, som er enheten begge sider lagrer.
    """
    lineaer = entry.get("fastledd_lineaer")
    if not lineaer:
        return "mangler fastledd_lineaer"
    terskler = (tariff.get("fastledd") or {}).get("terskler") or []
    if not terskler:
        return "fri-nettleie mangler terskler"
    grunn = float(lineaer["grunnbelop_aar_eks_mva"])
    sats = float(lineaer["sats_kw_aar_eks_mva"])
    for t in terskler:
        forventet = grunn + sats * float(t["terskel"])
        # 12 kr/år er 1 kr/mnd, samme slack som trinnsammenligningen.
        if abs(forventet - float(t["pris"])) > TOLERANSE_FASTLEDD * 12:
            return (
                f"{t['terskel']:g} kW: {grunn:g}+{sats:g}*{t['terskel']:g} = "
                f"{forventet:g} vs {t['pris']:g} kr/år eks. mva"
            )
    return None


def sammenlign_fastledd(vaare: list[tuple[float, int]], deres: list[tuple[float, int]]) -> str | None:
    """Returner en beskrivelse av første fastledd-avvik, eller None hvis likt.

    Vi kollapser gjerne de øverste trinnene til ett `inf`-trinn der DSO-en selv
    ikke publiserer dem for privatkunder. Det sammenlignes derfor kun så langt
    vår liste rekker, og kun prisene, ikke antall trinn.
    """
    for i, (vaar_grense, vaar_pris) in enumerate(vaare):
        if i >= len(deres):
            return f"trinn {i + 1}: vi har et trinn fri-nettleie ikke har"
        deres_grense, deres_pris = deres[i]
        if abs(vaar_pris - deres_pris) > TOLERANSE_FASTLEDD:
            return f"trinn {i + 1}: {vaar_pris} vs {deres_pris} kr/mnd"
        # Siste trinn hos oss kan være en kollaps av flere av deres trinn.
        siste = i == len(vaare) - 1
        if not siste and vaar_grense != deres_grense:
            return f"trinn {i + 1}: grense {vaar_grense:g} vs {deres_grense:g} kW"
    return None


def trinn_feltverdier(
    sti: Sti, vaare: list[Any], terskler: list[dict[str, Any]], mva_faktor: float, kundegruppe: str
) -> tuple[Feltverdi, ...] | None:
    """Hvert kW-trinn som avviker, som felt i dso.py. None hvis formen ikke stemmer.

    Følger samme regler som `sammenlign_fastledd`, men stopper ikke ved første
    avvik. `vaare` er listen slik den står i dso.py, som tupler (grense, pris)
    eller dicter med min, max og pris. Har vi et trinn fri-nettleie ikke har,
    kan avviket ikke uttrykkes som nye tall i felt vi alt har.
    """
    ut: list[Feltverdi] = []
    for i, trinn in enumerate(vaare):
        if i >= len(terskler):
            return None
        som_dict = isinstance(trinn, dict)
        vaar_grense, vaar_pris = (trinn["max"], trinn["pris"]) if som_dict else trinn
        deres_raa = terskler[i]["pris"]
        if abs(int(vaar_pris) - kr_mnd(deres_raa, mva_faktor)) > TOLERANSE_FASTLEDD:
            ut.append(
                Feltverdi(
                    (*sti, i, "pris" if som_dict else 1),
                    vaar_pris,
                    deres_raa,
                    "kr/år eks. mva",
                    OMREGNING_AAR_TIL_MND,
                    kundegruppe,
                )
            )
        if i == len(vaare) - 1:
            break
        if i + 1 >= len(terskler):
            return None
        deres_grense = terskler[i + 1]["terskel"]
        if float(vaar_grense) != float(deres_grense):
            # I dict-formatet står grensen to steder: max her og min i neste trinn.
            stier = [(*sti, i, "max"), (*sti, i + 1, "min")] if som_dict else [(*sti, i, 0)]
            for grensesti in stier:
                ut.append(Feltverdi(grensesti, vaar_grense, deres_grense, "kW", OMREGNING_INGEN, kundegruppe))
    return tuple(ut)


def sikringstrinn_feltverdier(
    entry: Mapping[str, Any], tariff: dict[str, Any], mva_faktor: float, prefiks: Sti = ()
) -> tuple[Feltverdi, ...] | None:
    """Radene i fastledd_sikringstrinn som avviker. None hvis prisene ikke kan pares.

    `sammenlign_sikringstrinn` sammenligner settene av distinkte priser, så
    her pares de i stigende rekkefølge. Vi kan ha flere rader med samme pris
    (Netera har én per spenning), og da endres alle radene med den prisen.
    """
    terskler = (tariff.get("fastledd") or {}).get("terskler") or []
    raa_per_pris: dict[int, float] = {}
    for t in terskler:
        raa_per_pris.setdefault(kr_mnd(t["pris"], mva_faktor), t["pris"])
    rader = entry.get("fastledd_sikringstrinn", [])
    vaare = sorted({int(r["kr_mnd"]) for r in rader})
    deres = sorted(raa_per_pris)
    if not deres or len(vaare) != len(deres):
        return None
    ut: list[Feltverdi] = []
    for i, rad in enumerate(rader):
        deres_pris = deres[vaare.index(int(rad["kr_mnd"]))]
        if abs(int(rad["kr_mnd"]) - deres_pris) > TOLERANSE_FASTLEDD:
            ut.append(
                Feltverdi(
                    (*prefiks, "fastledd_sikringstrinn", i, "kr_mnd"),
                    rad["kr_mnd"],
                    raa_per_pris[deres_pris],
                    "kr/år eks. mva",
                    OMREGNING_AAR_TIL_MND,
                )
            )
    return tuple(ut)


def lineaer_feltverdier(
    entry: Mapping[str, Any], tariff: dict[str, Any], prefiks: Sti = ()
) -> tuple[Feltverdi, ...] | None:
    """Grunnbeløp og sats per kW som avviker. None hvis tersklene ikke er en rett linje.

    Grunnbeløpet er prisen på 0 kW og står ordrett i fri-nettleie. Satsen er
    stigningen fram til høyeste terskel, og holder bare hvis hver terskel
    ligger på linjen innenfor samme slack som `sammenlign_lineaer` bruker.
    """
    lineaer = entry.get("fastledd_lineaer")
    terskler = (tariff.get("fastledd") or {}).get("terskler") or []
    if not lineaer or len(terskler) < 2 or terskler[0]["terskel"] != 0:
        return None
    grunn = terskler[0]["pris"]
    topp = terskler[-1]
    sats = float(
        ((Decimal(str(topp["pris"])) - Decimal(str(grunn))) / Decimal(str(topp["terskel"]))).quantize(
            Decimal("0.01"), ROUND_HALF_UP
        )
    )
    if any(abs(grunn + sats * t["terskel"] - t["pris"]) > TOLERANSE_FASTLEDD * 12 for t in terskler):
        return None
    ut: list[Feltverdi] = []
    if float(lineaer["grunnbelop_aar_eks_mva"]) != float(grunn):
        ut.append(
            Feltverdi(
                (*prefiks, "fastledd_lineaer", "grunnbelop_aar_eks_mva"),
                lineaer["grunnbelop_aar_eks_mva"],
                grunn,
                "kr/år eks. mva",
                OMREGNING_INGEN,
            )
        )
    if float(lineaer["sats_kw_aar_eks_mva"]) != sats:
        ut.append(
            Feltverdi(
                (*prefiks, "fastledd_lineaer", "sats_kw_aar_eks_mva"),
                lineaer["sats_kw_aar_eks_mva"],
                sats,
                "kr/kW/år eks. mva",
                OMREGNING_UTLEDET,
            )
        )
    return tuple(ut)


def _periode_indeks(entry: Mapping[str, Any], paa: date) -> int | None:
    """Indeksen til sesongperioden datoen faller i, eller None uten treff."""
    mm_dd = paa.strftime("%m-%d")
    for i, p in enumerate(entry.get("energiledd_perioder", [])):
        fra, til = p["fra"], p["til"]
        if (fra <= til and fra <= mm_dd <= til) or (fra > til and (mm_dd >= fra or mm_dd <= til)):
            return i
    return None


def energiledd_stier(entry: Mapping[str, Any], paa: date, prefiks: Sti = ()) -> tuple[Sti, Sti]:
    """Feltene dag- og nattsatsen for datoen er lest fra."""
    i = _periode_indeks(entry, paa)
    if i is None:
        return (*prefiks, "energiledd_dag_eks_mva"), (*prefiks, "energiledd_natt_eks_mva")
    return (*prefiks, "energiledd_perioder", i, "dag_eks_mva"), (
        *prefiks,
        "energiledd_perioder",
        i,
        "natt_eks_mva",
    )


def energiledd_for_dato(entry: Mapping[str, Any], paa: date) -> tuple[float, float]:
    """Våre dag/natt-satser for datoen, med sesongperiode hvis den finnes."""
    i = _periode_indeks(entry, paa)
    if i is None:
        return float(entry["energiledd_dag_eks_mva"]), float(entry["energiledd_natt_eks_mva"])
    p = entry["energiledd_perioder"][i]
    return float(p["dag_eks_mva"]), float(p["natt_eks_mva"])


def tariffversjoner(entry: Mapping[str, Any]) -> list[tuple[date, int]]:
    """Våre daterte versjoner som (gyldig_fra, indeks i listen), stigende.

    Indeksen er plassen i `tariffversjoner` slik dso.py har den, så en sti
    kan peke dit. Rekkefølgen er den samme som oppslaget i tariff.py bruker.
    """
    return sorted(
        ((date.fromisoformat(v["gyldig_fra"]), i) for i, v in enumerate(entry.get("tariffversjoner", []))),
        key=lambda par: par[0],
    )


def tariff_sti(entry: Mapping[str, Any], paa: date) -> Sti:
    """Stien til tariffen som gjelder på datoen: () for toppnivået, ellers versjonen."""
    sti: Sti = ()
    for gyldig_fra, indeks in tariffversjoner(entry):
        if gyldig_fra > paa:
            break
        sti = ("tariffversjoner", indeks)
    return sti


def grunnlag_ved(entry: Mapping[str, Any], paa: date) -> tuple[Sti, Mapping[str, Any]]:
    """Tariffeltene som gjelder på datoen, og stien de står under i oppføringen."""
    sti = tariff_sti(entry, paa)
    return sti, (entry["tariffversjoner"][sti[1]] if sti else entry)


def forste_i_forrige_maaned(paa: date) -> date:
    """Starten på vinduet der våre tariffer fortsatt betyr noe.

    Forrige måned er ikke fakturert ferdig når en ny måned begynner, så en
    tariff som gjaldt der, skal fortsatt stemme.
    """
    return date(paa.year - 1, 12, 1) if paa.month == 1 else date(paa.year, paa.month - 1, 1)


def kontrollpunkter(entry: Mapping[str, Any], data: dict[str, Any], paa: date) -> list[tuple[date, bool]]:
    """Datoene utover `paa` der våre tariffer sammenlignes, med om datoen er kommende.

    Hver av våre tariffer som gjelder en dag fra og med første dag i forrige
    måned, sammenlignes på datoen den tar over, eller den første i forrige
    måned om den tok over før. Tariffen som gjelder på `paa`, er alt
    sammenlignet der. Hver husholdningsperiode hos fri-nettleie som begynner
    etter `paa`, gir sin gyldig_fra, så en tariff vi ikke har ført inn ennå,
    blir sammenlignet med den vi har.
    """
    start = forste_i_forrige_maaned(paa)
    gjeldende = tariff_sti(entry, paa)
    vaare: list[tuple[date | None, Sti]] = [(None, ())]
    vaare += [(gyldig_fra, ("tariffversjoner", indeks)) for gyldig_fra, indeks in tariffversjoner(entry)]
    punkter: dict[date, bool] = {}
    for k, (gyldig_fra, sti) in enumerate(vaare):
        neste = vaare[k + 1][0] if k + 1 < len(vaare) else None
        if sti == gjeldende or (neste is not None and neste <= start):
            continue
        dato = start if gyldig_fra is None or gyldig_fra < start else gyldig_fra
        punkter[dato] = dato > paa
    for periode in data.get("tariffer", []):
        if "husholdning" not in periode.get("kundegrupper", []):
            continue
        gyldig_fra = date.fromisoformat(periode["gyldig_fra"])
        if gyldig_fra > paa:
            punkter[gyldig_fra] = True
    return sorted(punkter.items())


def _er_tall(verdi: Any) -> bool:
    """Et endelig tall vakten kan regne med."""
    return isinstance(verdi, int | float) and not isinstance(verdi, bool) and math.isfinite(verdi)


def _er_grense(verdi: Any) -> bool:
    """En kW-grense. Uendelig er lov, for det øverste trinnet har det."""
    return isinstance(verdi, int | float) and not isinstance(verdi, bool) and not math.isnan(verdi)


def _feil_i_trinn(tabell: Any) -> str | None:
    if not isinstance(tabell, list):
        return "er ikke en liste"
    for i, trinn in enumerate(tabell):
        if isinstance(trinn, dict):
            grenser, pris = [trinn.get("max"), *([trinn["min"]] if "min" in trinn else [])], trinn.get("pris")
        elif isinstance(trinn, list | tuple) and len(trinn) == 2:
            grenser, pris = [trinn[0]], trinn[1]
        else:
            return f"trinn {i + 1} er verken (grense, pris) eller min/max/pris"
        if not all(_er_grense(g) for g in grenser) or not _er_tall(pris):
            return f"trinn {i + 1} har en grense eller pris som ikke er et tall"
    return None


def _er_liste_av_tabeller(verdi: Any) -> bool:
    return isinstance(verdi, list) and all(isinstance(rad, dict) for rad in verdi)


def _feil_i_grunnlag(grunnlag: Any) -> str | None:
    """Det første som gjør at vakten ikke kan lese én tariff i oppføringen.

    Både manglende felt og felt med feil type skal bli en rad under
    ufullstendig. Det som sjekkes er det vakten og forslagene leser.
    """
    if not isinstance(grunnlag, dict):
        return "er ikke en tabell"
    for felt in sorted(PAAKREVDE_TARIFFELT):
        if felt not in grunnlag:
            return f"mangler {felt}"
    for felt in ("energiledd_dag_eks_mva", "energiledd_natt_eks_mva"):
        if not _er_tall(grunnlag[felt]):
            return f"{felt} er ikke et tall"
    tabeller = {"kapasitetstrinn": grunnlag["kapasitetstrinn"]}
    per_boligtype = grunnlag.get("kapasitetstrinn_per_boligtype", {})
    if not isinstance(per_boligtype, dict) or not all(isinstance(b, str) for b in per_boligtype):
        return "kapasitetstrinn_per_boligtype er ikke en tabell per boligtype"
    for boligtype, tabell in per_boligtype.items():
        tabeller[f"kapasitetstrinn_per_boligtype[{boligtype}]"] = tabell
    for navn, tabell in tabeller.items():
        feil = _feil_i_trinn(tabell)
        if feil:
            return f"{navn}: {feil}"
    perioder = grunnlag.get("energiledd_perioder", [])
    if not _er_liste_av_tabeller(perioder):
        return "energiledd_perioder er ikke en liste med perioder"
    for i, periode in enumerate(perioder):
        if not (
            isinstance(periode.get("fra"), str)
            and isinstance(periode.get("til"), str)
            and _er_tall(periode.get("dag_eks_mva"))
            and _er_tall(periode.get("natt_eks_mva"))
        ):
            return f"energiledd_perioder[{i}] mangler fra, til eller en sats"
    sikringstrinn = grunnlag.get("fastledd_sikringstrinn", [])
    if not _er_liste_av_tabeller(sikringstrinn):
        return "fastledd_sikringstrinn er ikke en liste med rader"
    for i, rad in enumerate(sikringstrinn):
        if not _er_tall(rad.get("kr_mnd")):
            return f"fastledd_sikringstrinn[{i}].kr_mnd er ikke et tall"
    lineaer = grunnlag.get("fastledd_lineaer")
    if lineaer is not None and not (
        isinstance(lineaer, dict)
        and all(_er_tall(lineaer.get(felt)) for felt in ("grunnbelop_aar_eks_mva", "sats_kw_aar_eks_mva"))
    ):
        return "fastledd_lineaer mangler grunnbeløp eller sats"
    if not isinstance(grunnlag.get("fastledd_metode", ""), str):
        return "fastledd_metode er ikke tekst"
    if not isinstance(grunnlag.get("helg_som_natt", True), bool):
        return "helg_som_natt er ikke sann eller usann"
    for felt in ("dag_start_time", "dag_slutt_time"):
        verdi = grunnlag.get(felt, 0)
        if isinstance(verdi, bool) or not isinstance(verdi, int) or not 0 <= verdi <= 24:
            return f"{felt} er ikke en time mellom 0 og 24"
    return None


def feil_i_oppforing(entry: Any) -> str | None:
    """Det første som gjør at vakten ikke kan lese oppføringen, eller None.

    En oppføring med et manglende felt eller et felt med feil type skal gi en
    rad under ufullstendig, ikke stoppe kjøringen for de andre nettselskapene.
    Valideringen i testene stopper slike feil før de når main, men vakten skal
    tåle en gren der de ikke er stoppet ennå.
    """
    feil = _feil_i_grunnlag(entry)
    if feil:
        return f"toppnivået {feil}"
    versjoner = entry.get("tariffversjoner", [])
    if not _er_liste_av_tabeller(versjoner):
        return "tariffversjoner er ikke en liste med versjoner"
    for i, versjon in enumerate(versjoner):
        try:
            date.fromisoformat(versjon["gyldig_fra"])
        except (KeyError, TypeError, ValueError):
            return f"tariffversjoner[{i}] mangler gyldig_fra som ÅÅÅÅ-MM-DD"
        feil = _feil_i_grunnlag(versjon)
        if feil:
            return f"versjonen fra {versjon['gyldig_fra']} {feil}"
    if not isinstance(entry.get("prisomrade"), str):
        return "mangler prisomrade"
    if not isinstance(entry.get("avgiftssone", ""), str):
        return "har en avgiftssone som ikke er tekst"
    sone = resolve_avgiftssone(entry)
    if sone not in AVGIFTSSONER:
        return f"har ukjent avgiftssone {sone}"
    return None


def _prefiks(var_id: str, slug: str, etikett: str | None) -> str:
    kilde = f"{var_id:20s} ({slug:25s})"
    return f"{kilde}  {etikett}" if etikett else kilde


def _ufullstendig(var_id: str, slug: str | None, felt: str, signatur: str, melding: str) -> Resultat:
    """Ett nettselskap vi ikke fikk kontrollert, med grunnen skrevet ut."""
    prefiks = f"{var_id:20s} ({slug:25s})" if slug else f"{var_id:20s} {'':27s}"
    return Resultat(
        var_id, slug, [Funn(var_id, felt, signatur, f"[?] {prefiks}  {melding}", Utfall.UFULLSTENDIG)]
    )


def kontroller_dso(
    var_id: str,
    entry: dict[str, Any],
    remote_slugs: set[str],
    paa: date,
    hent: Callable[[str], dict[str, Any] | None] | None = None,
) -> Resultat:
    """Kontroller ett nettselskap og returner alle funn, dempet eller ei.

    Manglende energiledd stopper ikke fastledd-sjekken. De to er uavhengige
    kontroller, og å droppe den andre fordi den første manglet var nettopp
    halvdekningen incident 006 handler om.

    `hent` erstatter nettkallet, for den som alt har filene lest og kontrollert
    fra en fast commit. Uten den hentes filen fra fri-nettleies main.
    """
    navn = tariffiler(var_id, remote_slugs, paa)
    if not navn:
        return _ufullstendig(
            var_id,
            None,
            FELT_MATCH,
            "ingen match i fri-nettleie",
            "ingen match i fri-nettleie, kan ikke kontrolleres",
        )

    def husholdning(dato: date) -> str:
        if var_id in AREA_OMRAADER and dato >= AREA_FELLES_FRA:
            return AREA_FELLES
        return navn[0]

    slug = husholdning(paa)
    feil = feil_i_oppforing(entry)
    if feil:
        return _ufullstendig(
            var_id,
            slug,
            FELT_KATALOG,
            "oppføringen i dso.py kan ikke leses",
            f"oppføringen i dso.py kan ikke leses: {feil}",
        )

    filer = {}
    for fil in navn:
        if fil not in remote_slugs:
            return _ufullstendig(var_id, fil, FELT_MATCH, "mangler tariffil", f"mangler {fil}.yml")
        try:
            data = (hent or hent_yaml)(fil)
        except OSError as feil:
            return _ufullstendig(var_id, fil, FELT_HENTING, "henting feilet", f"henting feilet: {feil}")
        if data is None:
            return _ufullstendig(
                var_id, fil, FELT_HENTING, "404 fra fri-nettleie", f"404: {fil}.yml finnes ikke lenger"
            )
        filer[fil] = data

    # En ny periode i fellesfilen skal oppdages også før den er lagt inn hos oss.
    punkter = {punkt for data in filer.values() for punkt in kontrollpunkter(entry, data, paa)}
    funn = []
    for dato, kommende in [(paa, False), *sorted(punkter)]:
        fil = husholdning(dato)
        etikett = None
        if dato != paa:
            etikett = f"kommende fra {dato}:" if kommende else f"på {dato}:"
        periode = aktiv_tariff(filer[fil], dato)
        if periode is None:
            if dato == paa:
                return _ufullstendig(
                    var_id,
                    fil,
                    FELT_TARIFF,
                    "ingen aktiv tariff for husholdning",
                    f"ingen aktiv tariff for husholdning på {paa}",
                )
            funn.append(
                Funn(
                    var_id,
                    FELT_TARIFF,
                    f"{etikett} ingen aktiv tariff for husholdning",
                    f"[?] {_prefiks(var_id, fil, etikett)}  ingen aktiv tariff for husholdning",
                    Utfall.UFULLSTENDIG,
                    dato=dato,
                    kommende=kommende,
                    slug=fil,
                )
            )
            continue
        funn.extend(_sammenlign(var_id, entry, filer, fil, periode, dato, etikett, kommende))
    return Resultat(var_id, slug, funn)


def _sammenlign(
    var_id: str,
    entry: Mapping[str, Any],
    filer: dict[str, dict[str, Any]],
    slug: str,
    tariff: dict[str, Any],
    paa: date,
    etikett: str | None,
    kommende: bool,
) -> list[Funn]:
    """Sammenlign vår tariff på datoen med fri-nettleies periode på samme dato.

    `etikett` er None for kjøringens dato, og da er tekst og signatur som de
    alltid har vært. Ellers står etiketten først i signaturen, så et unntak for
    dagens tariff aldri demper et funn i en annen.
    """
    sti, grunnlag = grunnlag_ved(entry, paa)
    prefiks = _prefiks(var_id, slug, etikett)
    dato = None if etikett is None else paa

    def signatur(tekst: str) -> str:
        return tekst if etikett is None else f"{etikett} {tekst}"

    def nytt(
        felt: str,
        sig: str,
        tekst: str,
        utfall: Utfall,
        verdier: tuple[Feltverdi, ...] = (),
        *,
        kilde: str = slug,
    ) -> Funn:
        return Funn(
            var_id,
            felt,
            signatur(sig),
            tekst,
            utfall,
            verdier=verdier,
            dato=dato,
            kommende=kommende,
            slug=kilde,
        )

    funn: list[Funn] = []

    ore = hent_satser_ore(tariff, paa)
    if ore is None:
        funn.append(
            nytt(
                FELT_ENERGILEDD,
                "mangler energiledd i tariff",
                f"[?] {prefiks}  mangler energiledd i tariff, energiledd ikke kontrollert",
                Utfall.UFULLSTENDIG,
            )
        )
    else:
        dag_deres, natt_deres = ore[0] / 100, ore[1] / 100
        dag_var, natt_var = energiledd_for_dato(grunnlag, paa)
        dag_sti, natt_sti = energiledd_stier(grunnlag, paa, sti)
        if abs(dag_var - dag_deres) > TOLERANSE or abs(natt_var - natt_deres) > TOLERANSE:
            tekst = (
                f"[X] {prefiks}  "
                f"dag {dag_var * 100:>6.2f} vs {dag_deres * 100:>6.2f}  "
                f"natt {natt_var * 100:>6.2f} vs {natt_deres * 100:>6.2f}"
            )
            # Ett funn per felt: dag og natt dempes hver for seg, så et unntak
            # for nattsatsen ikke skjuler at dagsatsen har løpt fra oss.
            for felt, var, deres, raa, felt_sti in (
                (FELT_DAG, dag_var, dag_deres, ore[0], dag_sti),
                (FELT_NATT, natt_var, natt_deres, ore[1], natt_sti),
            ):
                if abs(var - deres) > TOLERANSE:
                    funn.append(
                        nytt(
                            felt,
                            f"{var * 100:.2f} vs {deres * 100:.2f} øre",
                            tekst,
                            Utfall.AVVIK,
                            (Feltverdi(felt_sti, var, raa, "øre/kWh", OMREGNING_ORE),),
                        )
                    )

    funn.extend(_sammenlign_tidsvindu(grunnlag, sti, tariff, paa, prefiks, nytt))

    # Mva på tariffens egen dato, som forslagene regner om med. Endres satsen
    # en gang, er vakten og forslaget enige om hvilke trinn som avviker.
    sone = resolve_avgiftssone(entry)

    def mva_faktor_for(periode: dict[str, Any]) -> float:
        return 1 + get_mva_sats_ved(sone, date.fromisoformat(periode["gyldig_fra"]))

    mva_faktor = mva_faktor_for(tariff)

    # Metoden er en sats på lik linje med prisene: bytter nettselskapet
    # modell, blir beløpet feil uansett hvor riktige trinnene er.
    var_metode = hent_fastledd_metode(grunnlag)
    their_metode = deres_metode(tariff)
    if their_metode and var_metode != their_metode:
        funn.append(
            nytt(
                FELT_METODE,
                f"{var_metode} vs {their_metode}",
                f"[M] {prefiks}  fastledd-metode {var_metode} vs {their_metode}",
                Utfall.AVVIK,
            )
        )

    fastledd_verdier: tuple[Feltverdi, ...] | None
    if var_metode == FASTLEDD_OV_TREFASE:
        fastledd_avvik = sammenlign_sikringstrinn(grunnlag, tariff, mva_faktor)
        fastledd_verdier = (
            sikringstrinn_feltverdier(grunnlag, tariff, mva_faktor, sti) if fastledd_avvik else ()
        )
    elif var_metode == FASTLEDD_FEM_VEKTET_AR:
        fastledd_avvik = sammenlign_lineaer(grunnlag, tariff)
        fastledd_verdier = lineaer_feltverdier(grunnlag, tariff, sti) if fastledd_avvik else ()
    else:
        deres_kap = deres_trinn(tariff, mva_faktor)
        fastledd_verdier = None
        if deres_kap is None:
            fastledd_avvik = f"fri-nettleie har metode {their_metode or 'ukjent'} uten kW-trinn"
        else:
            fastledd_avvik = sammenlign_fastledd(vaare_trinn(grunnlag), deres_kap)
            if fastledd_avvik:
                fastledd_verdier = trinn_feltverdier(
                    (*sti, "kapasitetstrinn"),
                    grunnlag["kapasitetstrinn"],
                    tariff["fastledd"]["terskler"],
                    mva_faktor,
                    "husholdning",
                )

    if fastledd_avvik:
        funn.append(
            nytt(
                FELT_FASTLEDD,
                fastledd_avvik,
                f"[K] {prefiks}  fastledd {fastledd_avvik}",
                Utfall.AVVIK,
                fastledd_verdier or (),
            )
        )

    # Eksplisitte kundetabeller må også overvåkes; husholdning alene kan
    # være korrekt mens fritidsbolig får feil fastledd.
    for boligtype, trinn in grunnlag.get("kapasitetstrinn_per_boligtype", {}).items():
        kundegruppe = {"fritidsbolig": "fritid"}.get(boligtype, boligtype)
        felles_hytte = var_id in AREA_OMRAADER and kundegruppe == "fritid" and paa.year >= 2026
        kilde = AREA_FELLES if felles_hytte else slug
        kundeprefiks = _prefiks(var_id, kilde, etikett)
        kundetariff = aktiv_tariff(filer[kilde], paa, kundegruppe)
        kundetrinn = deres_trinn(kundetariff, mva_faktor_for(kundetariff)) if kundetariff else None
        if kundetariff is None or kundetrinn is None:
            # Datoen står bare i teksten. Signaturen må være lik fra dag til dag,
            # ellers kan et unntak i KJENTE_AVVIK aldri treffe hullet.
            mangler = f"ingen aktiv kW-trinntariff for {kundegruppe}"
            funn.append(
                nytt(
                    FELT_FASTLEDD,
                    f"{boligtype}: {mangler}",
                    f"[K] {kundeprefiks}  fastledd {boligtype}: {mangler} på {paa}",
                    Utfall.UFULLSTENDIG,
                    kilde=kilde,
                )
            )
            continue
        avvik = sammenlign_fastledd(vaare_trinn({"kapasitetstrinn": trinn}), kundetrinn)
        if avvik:
            verdier = trinn_feltverdier(
                (*sti, "kapasitetstrinn_per_boligtype", boligtype),
                trinn,
                kundetariff["fastledd"]["terskler"],
                mva_faktor_for(kundetariff),
                kundegruppe,
            )
            funn.append(
                nytt(
                    FELT_FASTLEDD,
                    f"{boligtype}: {avvik}",
                    f"[K] {kundeprefiks}  fastledd {boligtype}: {avvik}",
                    Utfall.AVVIK,
                    verdier or (),
                    kilde=kilde,
                )
            )

    if var_metode == FASTLEDD_UKJENT:
        # Prisene er sjekket, men ingen av kildene vet hvilken kW-verdi de slås
        # opp med. Da er kontrollen ufullstendig, ikke verifisert, og det står
        # den som til noen enten finner metoden eller fornyer unntaket.
        funn.append(
            nytt(
                FELT_FASTLEDD_METODE_UKJENT,
                "fastledd-metode ikke kartlagt",
                f"[?] {prefiks}  fastledd-metode ikke kartlagt hos nettselskapet",
                Utfall.UFULLSTENDIG,
            )
        )

    return funn


def _sammenlign_tidsvindu(
    grunnlag: Mapping[str, Any],
    sti: Sti,
    tariff: dict[str, Any],
    paa: date,
    prefiks: str,
    nytt: Callable[..., Funn],
) -> list[Funn]:
    """Dagtariffens tidsvindu mot høylasttimene, også når vi har standardvinduet.

    Mangler dag_start_time eller dag_slutt_time, gjelder 06 og 22, og det er
    det vinduet beregningen bruker. Det er derfor det som sammenlignes. Har
    fri-nettleie ikke ett entydig vindu (flat sats, eller unntak vi ikke kan
    lese), sammenlignes ingenting, med mindre tariffen vår har satt vinduet
    selv: da er det en kontroll vi skulle gjort og ikke fikk gjort.
    Helgeregelen, der fri-nettleie og vi skiller lag for mange nettselskap,
    sammenlignes ikke her.
    """
    satt = "dag_start_time" in grunnlag or "dag_slutt_time" in grunnlag
    vaar = (
        int(grunnlag.get("dag_start_time", DAG_START_TIME)),
        int(grunnlag.get("dag_slutt_time", DAG_SLUTT_TIME)),
    )
    deres = deres_dagvindu(tariff, paa)
    if deres is None:
        if not satt:
            return []
        return [
            nytt(
                FELT_TIDSVINDU,
                "fri-nettleie har ikke ett tidsvindu for dag",
                f"[?] {prefiks}  tidsvindu ikke kontrollert, fri-nettleie har ikke ett tidsvindu for dag",
                Utfall.UFULLSTENDIG,
            )
        ]
    if vaar == (deres.start, deres.slutt):
        return []
    beskrivelse = f"{vaar[0]:02d}-{vaar[1]:02d} vs {deres.start:02d}-{deres.slutt:02d}"
    verdier: list[Feltverdi] = []
    for felt, var, ny, raa, omregning in (
        ("dag_start_time", vaar[0], deres.start, deres.raa_start, deres.omregning_start),
        ("dag_slutt_time", vaar[1], deres.slutt, deres.raa_slutt, deres.omregning_slutt),
    ):
        if var == ny:
            continue
        verdier.append(Feltverdi((*sti, felt), var, raa, "time", omregning, standard=felt not in grunnlag))
    return [
        nytt(
            FELT_TIDSVINDU,
            beskrivelse,
            f"[T] {prefiks}  tidsvindu dag {beskrivelse}",
            Utfall.AVVIK,
            tuple(verdier),
        )
    ]


@dataclass
class UnntakStatus:
    """Hvordan unntakslisten kom ut av en kjøring."""

    brukte: list[tuple[str, Unntak]]
    ubrukte: list[tuple[str, Unntak]]
    utlopte: list[tuple[str, Unntak]]


def anvend_unntak(resultater: list[Resultat], i_dag: date) -> UnntakStatus:
    """Demp funn som har et gyldig unntak, og gjør status på listen.

    Et unntak demper kun funn med samme felt *og* samme signatur. Endrer tallene
    seg, er det et nytt funn og skal ropes om. Etter `gyldig_til` demper unntaket
    ingenting: treffer det fortsatt et funn, teller funnet igjen; treffer det
    ingenting, melder unntaket seg selv som ufullstendig så listen kan ryddes.
    """
    brukte: list[tuple[str, Unntak]] = []
    ubrukte: list[tuple[str, Unntak]] = []
    utlopte: list[tuple[str, Unntak]] = []

    per_dso = {r.dso_id: r for r in resultater}

    for dso_id, unntak_liste in sorted(KJENTE_AVVIK.items()):
        resultat = per_dso.get(dso_id)
        if resultat is None:
            # Utenfor filteret: vi vet ingenting om denne, verken brukt eller ubrukt.
            continue
        for unntak in unntak_liste:
            treff = [f for f in resultat.funn if f.felt == unntak.felt and f.signatur == unntak.signatur]
            utlopt = i_dag >= unntak.gyldig_til
            if utlopt:
                utlopte.append((dso_id, unntak))
            if treff and not utlopt:
                for f in treff:
                    f.dempet_til = unntak.gyldig_til
                brukte.append((dso_id, unntak))
            elif not treff and not utlopt:
                ubrukte.append((dso_id, unntak))
            elif not treff and utlopt:
                resultat.funn.append(
                    Funn(
                        dso_id,
                        f"unntak_{unntak.felt}",
                        "utløpt unntak uten funn",
                        f"[U] {dso_id:20s} {'':27s}  unntak for {unntak.felt} utløp "
                        f"{unntak.gyldig_til} og treffer ingenting. Fjern oppføringen i "
                        "KJENTE_AVVIK.",
                        Utfall.UFULLSTENDIG,
                    )
                )
    return UnntakStatus(brukte, ubrukte, utlopte)


def kontroller_alle(
    remote_slugs: set[str],
    paa: date,
    filter_ids: set[str] | None,
    i_dag: date,
    hent: Callable[[str], dict[str, Any] | None] | None = None,
) -> tuple[list[Resultat], UnntakStatus]:
    resultater = [
        kontroller_dso(var_id, entry, remote_slugs, paa, hent=hent)
        for var_id, entry in sorted(DSO_LIST.items())
        if var_id != "custom" and (not filter_ids or var_id in filter_ids)
    ]
    return resultater, anvend_unntak(resultater, i_dag)


def skriv_rapport(resultater: list[Resultat], status: UnntakStatus, bare_avvik: bool) -> None:
    """Skriv linjene per nettselskap og sammendraget."""
    for r in resultater:
        skrevet: set[str] = set()
        for f in r.funn:
            # dag og natt deler én linje; skriv den bare én gang.
            linje = f"[D] {f.tekst[4:]}  (dempet til {f.dempet_til})" if f.dempet_til else f.tekst
            if linje not in skrevet:
                print(linje)
                skrevet.add(linje)
        if not r.funn and not bare_avvik:
            print(f"[OK] {r.dso_id:20s} ({r.slug or '':25s})")

    avvik = sorted({r.dso_id for r in resultater if r.utfall is Utfall.AVVIK})
    ufullstendige = sorted({r.dso_id for r in resultater if r.utfall is Utfall.UFULLSTENDIG})
    verifiserte = [r for r in resultater if r.utfall is Utfall.VERIFISERT and not r.dempet]
    dempede = sorted(r.dso_id for r in resultater if r.dempet)

    print()
    print(
        f"# Sammendrag: {len(verifiserte)} verifisert, {len(avvik)} med avvik, "
        f"{len(ufullstendige)} ufullstendig, {len(dempede)} dempet av unntak"
    )
    if avvik:
        print(f"# Avvik ({len(avvik)}): {', '.join(avvik)}")
    if ufullstendige:
        print(f"# Ufullstendig ({len(ufullstendige)}): {', '.join(ufullstendige)}")
    kommende = sorted(
        {
            f"{f.dso_id} fra {f.dato}"
            for r in resultater
            for f in r.funn
            if f.kommende and f.teller and f.utfall is Utfall.AVVIK
        }
    )
    if kommende:
        print(f"# Kommende tariff uten samme tall hos oss ({len(kommende)}): {', '.join(kommende)}")
    if status.brukte:
        print(f"# {len(status.brukte)} dempet av et gyldig unntak:")
        for dso_id, unntak in status.brukte:
            print(f"#   {dso_id} [{unntak.felt}] til {unntak.gyldig_til}: {unntak.grunn}")
    if status.ubrukte:
        print(f"# {len(status.ubrukte)} unntak treffer ingenting og kan trolig fjernes:")
        for dso_id, unntak in status.ubrukte:
            print(f"#   {dso_id} [{unntak.felt}] (gyldig til {unntak.gyldig_til})")
    if status.utlopte:
        print(f"# {len(status.utlopte)} utløpt(e) unntak, må fornyes eller fjernes:")
        for dso_id, unntak in status.utlopte:
            print(f"#   {dso_id} [{unntak.felt}] utløp {unntak.gyldig_til}")


def exit_kode(resultater: list[Resultat]) -> Utfall:
    return max((r.utfall for r in resultater), default=Utfall.VERIFISERT)


def json_sammendrag(
    resultater: list[Resultat], status: UnntakStatus, paa: date, fullstendig: bool
) -> dict[str, Any]:
    kode = exit_kode(resultater)
    return {
        "dato": paa.isoformat(),
        "fullstendig": fullstendig,
        "status": kode.name.lower(),
        "exit": int(kode),
        "kontrollert": len(resultater),
        "verifisert": sorted(r.dso_id for r in resultater if r.utfall is Utfall.VERIFISERT and not r.dempet),
        "dempet_dsoer": sorted(r.dso_id for r in resultater if r.dempet),
        "avvik": sorted({r.dso_id for r in resultater if r.utfall is Utfall.AVVIK}),
        "ufullstendig": sorted({r.dso_id for r in resultater if r.utfall is Utfall.UFULLSTENDIG}),
        "dempet": [
            {"dso": dso_id, "felt": u.felt, "gyldig_til": u.gyldig_til.isoformat()}
            for dso_id, u in status.brukte
        ],
        "ubrukte_unntak": [{"dso": dso_id, "felt": u.felt} for dso_id, u in status.ubrukte],
        "utlopte_unntak": [
            {"dso": dso_id, "felt": u.felt, "gyldig_til": u.gyldig_til.isoformat()}
            for dso_id, u in status.utlopte
        ],
    }


def parse_filter(raw: str) -> set[str]:
    """Valider --dso mot DSO_LIST. Kaster ValueError med melding ved ukjent ID."""
    ids = {d.strip() for d in raw.split(",") if d.strip()}
    if not ids:
        raise ValueError("--dso er tom. Dropp flagget for å sjekke alle nettselskap.")
    ukjente = sorted(i for i in ids if i not in DSO_LIST)
    if ukjente:
        raise ValueError(
            f"ukjent DSO-ID i --dso: {', '.join(ukjente)}. "
            "IDene er nøklene i DSO_LIST i custom_components/stromkalkulator/dso.py."
        )
    if ids == {"custom"}:
        raise ValueError("custom er brukerdefinerte satser og har ingen fasit i fri-nettleie.")
    return ids


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--dato",
        type=date.fromisoformat,
        default=date.today(),
        help="Dato å sammenligne for (YYYY-MM-DD), default: i dag",
    )
    p.add_argument("--bare-avvik", action="store_true", help="Skriv bare ut avvik, ikke OK-rader")
    p.add_argument("--dso", help="Komma-separert liste over DSO-IDer å sjekke")
    p.add_argument("--mappe", type=Path, help="Les tariffene fra en lokal mappe med <slug>.yml uten nettverk")
    p.add_argument("--json-ut", help="Skriv maskinlesbart sammendrag til denne filen")
    args = p.parse_args(argv)

    filter_ids: set[str] | None = None
    if args.dso:
        try:
            filter_ids = parse_filter(args.dso)
        except ValueError as feil:
            print(f"[!] {feil}", file=sys.stderr)
            return int(Utfall.UFULLSTENDIG)

    print(f"# Sammenligning mot fri-nettleie for {args.dato}")
    print(f"# Toleranse: {TOLERANSE * 100:.2f} øre/kWh")
    if filter_ids:
        print(f"# Delvis kjøring: kun {', '.join(sorted(filter_ids))}")
    print()
    try:
        if args.mappe is None:
            slugs, hent = set(list_remote_dsoer()), hent_yaml
        else:
            slugs, hent = lokale_tariffer(args.mappe)
    except OSError as feil:  # urllib.error.URLError arver OSError
        print(f"[!] fikk ikke listet tariffer hos fri-nettleie: {feil}", file=sys.stderr)
        return int(Utfall.UFULLSTENDIG)
    print(f"# {len(slugs)} DSO-er tilgjengelig i fri-nettleie")
    print()

    resultater, status = kontroller_alle(slugs, args.dato, filter_ids, date.today(), hent=hent)
    skriv_rapport(resultater, status, args.bare_avvik)

    if args.json_ut:
        sammendrag = json_sammendrag(resultater, status, args.dato, fullstendig=filter_ids is None)
        Path(args.json_ut).write_text(json.dumps(sammendrag, indent=2, ensure_ascii=False) + "\n")

    return int(exit_kode(resultater))


if __name__ == "__main__":
    sys.exit(main())
