#!/usr/bin/env python3
"""Fører et forslag fra satsforslag.py inn i dso.py uten å røre noe annet.

Forslagene fra `scripts/satsforslag.py` er av to slag, og skriveren holder dem
fra hverandre:

- `ny_versjon`: nettselskapet har en ny tariff fra `gyldig_fra`. Den legges inn
  som en ny versjon nederst i `tariffversjoner` (listen opprettes om den
  mangler). Versjonen bygges fra tariffen som gjelder dagen før: feltene
  forslaget gjelder, får de nye tallene, og resten kopieres uendret. Ingen
  eksisterende linje røres.
- `retting`: et tall i en tariff som alt står i dso.py, er galt. Tallet byttes
  på stedet, og ingenting annet på linjen endres. Står det en kommentar på
  linjen, meldes den tilbake, fordi den kan beskrive det gamle tallet. Er
  tariffen en versjon med `kontrollert`, fjernes den linjen: datoen gjaldt de
  gamle tallene, og uten den er versjonen ukontrollert til eieren har lest
  prislisten på nytt. `forslag_fra` i versjonen settes til referansen
  rettingen kom fra, så feltet følger tallene. `kilde` røres ikke.

Posisjonene finnes med `ast` og teksten spleises. Ingen regex går over filen.
Fra forslaget skrives bare tall, ISO-datoer og en referanse bygget av slug og
commit-SHA som begge følger strenge mønstre. Navn, nøkler og kommentarer i
resultatet kommer enten fra dso.py selv eller fra faste tekster her.

Versjonen får referansen `fri-nettleie:<slug>@<sha>` i `forslag_fra`, en tom
`kilde` og ingen `kontrollert`. Skriveren fyller aldri ut kilden eller
kontrolldatoen: det er eieren som leser nettselskapets prisliste, fører inn
datoen og https-adressen til prislisten og retter tall som prislisten runder
annerledes. fri-nettleie er en avskrift av prislistene og kan ikke være
kilden til en kontroll av seg selv. Valideringen holder versjonen rød til
begge feltene er fylt ut, og `forslag_fra` blir stående som spor av hvor
tallene kom fra.

Før noe skrives, kontrollerer skriveren sitt eget resultat:

1. resultatet parser,
2. DSO_LIST etter er lik DSO_LIST før med nøyaktig den tilsiktede endringen,
3. tekstdiffen ligger innenfor nettselskapets oppføring,
4. `ruff format` ville ikke endret noe (samme ruff-versjon som `just check`),
5. en ny kjøring med samme forslag gir ingen endring.

Feiler én av dem, skrives ingenting. Et forslag som alt er ført inn, gir
ingen endring.

Et forslag som endrer antall kapasitetstrinn, eller gir trinn til en tabell
som ikke finnes, kan ikke skrives. Det avvises med egen exit-kode, fordi
endringen må føres inn for hånd etter prislisten (incident 006).

Bruk:
    python scripts/dso_skriver.py --forslag forslag.json --dso bkk --dry-run
    python scripts/dso_skriver.py --forslag forslag.json --dso bkk --rapport-ut rapport.json

Exit-koder: 0 skrevet eller ingenting å gjøre, 1 forslaget er avvist eller
egenkontrollen feilet, 2 bruksfeil (også ukjent nettselskap i --dso), 3
endringen må føres inn for hånd.

Rapporten er deterministisk JSON med det neste ledd trenger til PR-teksten:
feltene som er skrevet, feltene som er videreført uendret, merknadene fra
forslaget (som ørepresisjon), merknad om helligdager som er ført videre uten
kilde, merknad når kontrolldatoen er fjernet, og kommentarene som står på
linjer med byttede tall. Er forslaget
avvist, sier rapporten hvorfor (`avvist`) og om det skal føres inn for hånd
(`for_haand`).
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import copy
import difflib
import functools
import importlib
import io
import json
import math
import os
import re
import subprocess
import sys
import tokenize
import types
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DSO_PY = REPO_ROOT / "custom_components" / "stromkalkulator" / "dso.py"
PYPROJECT = REPO_ROOT / "pyproject.toml"


def _last_skjema() -> tuple[Any, Any]:
    """dso.py og const.py fra repoet, uten __init__.py, som krever Home Assistant.

    const.py importerer dso relativt, så begge lastes som en egen pakke.
    """
    pakke = types.ModuleType("_dso_skriver_skjema")
    pakke.__path__ = [str(DSO_PY.parent)]  # type: ignore[attr-defined]
    sys.modules["_dso_skriver_skjema"] = pakke
    return (
        importlib.import_module("_dso_skriver_skjema.dso"),
        importlib.import_module("_dso_skriver_skjema.const"),
    )


_skjema, _const = _last_skjema()
TARIFFELT: frozenset[str] = _skjema.TARIFFELT
VERSJONSMETADATA: frozenset[str] = (
    _skjema.Tariffversjon.__required_keys__ | _skjema.Tariffversjon.__optional_keys__
) - TARIFFELT

# Bredden ruff formaterer til, fra [tool.ruff] i pyproject.toml.
LINJEBREDDE = 110
INNRYKK = 4

DSO_ID_MONSTER = re.compile(r"[a-z0-9_]+")
SLUG_MONSTER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SLUG_MAKS = 64
SHA_MONSTER = re.compile(r"[0-9a-f]{40}")
DATO_MONSTER = re.compile(r"\d{4}-\d{2}-\d{2}")
NOKKEL_MONSTER = re.compile(r"[a-z_]+")
# Desimaltall slik de skal stå i dso.py. Utelukker 1e-05, inf og nan.
TALLTEKST = re.compile(r"-?\d+(?:\.\d{1,6})?")

ENDRING_NY_VERSJON = "ny_versjon"
ENDRING_RETTING = "retting"

# Feltene som kan mangle i en tariff og da har standardverdien. Bare disse kan
# skriveren legge til. Alt annet forslaget gjelder, må finnes fra før, så
# kapasitetstrinn aldri havner hos en oppføring som ikke har dem.
VALGFRIE_SKALARER = ("dag_start_time", "dag_slutt_time", "helg_som_natt")
# Verdien et valgfritt felt har når det mangler, som i tariff.py.
STANDARDVERDIER: dict[str, int | bool] = {
    "dag_start_time": _const.DAY_RATE_START_HOUR,
    "dag_slutt_time": _const.DAY_RATE_END_HOUR,
    "helg_som_natt": True,
}

# Grensene er de samme som i satsforslag.py (ENERGILEDD_ORE, FASTLEDD_KR_AAR,
# TERSKEL), regnet om til enhetene i dso.py. Skriveren kontrollerer selv fordi
# filen kan ha vært endret mellom de to stegene. tests/satser/test_dso_skriver.py
# feiler hvis de to kommer ut av takt.
ENERGILEDD = ("energiledd", -0.5, 1.5)
FASTLEDD_KR_AAR_MAKS = 1_000_000.0
KR_AAR = ("kr/år", 0.0, FASTLEDD_KR_AAR_MAKS)
# Høyeste årspris med 25 % mva per måned, rundet opp til øre som satsforslag runder.
KR_MND = ("kr/mnd", 0.0, math.ceil(FASTLEDD_KR_AAR_MAKS * 125 / 12) / 100)
KW = ("kW", 0.0, 10_000.0)
TIME = ("time", 0, 24)
SANNHET = ("sannhetsverdi", None, None)

# Tariffer før 2000 eller etter 2100 er skrivefeil. Grensene holder også
# datoregningen (dagen før gyldig_fra) unna kanten av det date kan uttrykke.
FORSTE_DATO = date(2000, 1, 1)
SISTE_DATO = date(2100, 12, 31)

MERKNAD_KONTROLLERT = (
    "kontrolldatoen er fjernet fordi tallene er endret. Versjonen må kontrolleres mot prislisten på nytt, "
    "og kontrollert settes til datoen det ble gjort."
)

MERKNAD_HELLIGDAGER = (
    "helligdager_ekstra er ført videre fra tariffen før, uten kilde for den nye perioden. "
    "Dagene må bekreftes mot prislisten eller en faktura før versjonen kontrolleres."
)

EXIT_AVVIST = 1
EXIT_BRUK = 2
EXIT_FOR_HAAND = 3

type Sti = tuple[str | int, ...]


class Avvist(Exception):
    """Forslaget kan ikke føres inn. Meldingen er grunnen."""


class MaaForesForHaand(Avvist):
    """Forslaget endrer noe skriveren ikke kan uttrykke, og må føres inn for hånd."""


class Egenkontrollfeil(Exception):
    """Resultatet besto ikke egenkontrollen, og ingenting er skrevet."""


def feltart(rel: Sti) -> tuple[str, float | None, float | None]:
    """Hva slags tall som står på stien i en tariff, eller Avvist.

    Listen er det skriveren kan skrive. En sti utenfor den avvises, uansett
    hva den peker på, så forslaget ikke kan styre hva som endres.
    """
    match rel:
        case ("energiledd_dag_eks_mva",) | ("energiledd_natt_eks_mva",):
            return ENERGILEDD
        case ("energiledd_perioder", int(), "dag_eks_mva" | "natt_eks_mva"):
            return ENERGILEDD
        case ("kapasitetstrinn", int(), 1 | "pris"):
            return KR_MND
        case ("kapasitetstrinn", int(), 0 | "min" | "max"):
            return KW
        case ("kapasitetstrinn_per_boligtype", str(boligtype), int(), 1 | "pris") if NOKKEL_MONSTER.fullmatch(
            boligtype
        ):
            return KR_MND
        case ("kapasitetstrinn_per_boligtype", str(boligtype), int(), 0 | "min" | "max") if (
            NOKKEL_MONSTER.fullmatch(boligtype)
        ):
            return KW
        case ("fastledd_sikringstrinn", int(), "kr_mnd"):
            return KR_MND
        case ("fastledd_lineaer", "grunnbelop_aar_eks_mva" | "sats_kw_aar_eks_mva"):
            return KR_AAR
        case ("dag_start_time",) | ("dag_slutt_time",):
            return TIME
        case ("helg_som_natt",):
            return SANNHET
    raise Avvist(f"stien {list(rel)} er ikke et felt skriveren kan skrive")


def tall_tekst(verdi: Any) -> str:
    """Tallet slik det skrives i dso.py. Alt annet enn tall og sannhetsverdier avvises."""
    if isinstance(verdi, bool):
        return "True" if verdi else "False"
    if isinstance(verdi, int):
        return str(verdi)
    if isinstance(verdi, float) and math.isfinite(verdi):
        tekst = repr(verdi)
        if TALLTEKST.fullmatch(tekst):
            return tekst
    raise Avvist(f"{verdi!r} kan ikke skrives som tall i dso.py")


def _kontroller_verdi(verdi: Any, art: tuple[str, float | None, float | None], sted: str) -> None:
    navn, lav, hoy = art
    if art is SANNHET:
        if not isinstance(verdi, bool):
            raise Avvist(f"{sted}: {navn} må være true eller false")
        return
    if isinstance(verdi, bool) or not isinstance(verdi, int | float):
        raise Avvist(f"{sted}: må være et tall ({navn})")
    if art is TIME and not isinstance(verdi, int):
        raise Avvist(f"{sted}: timen må være et heltall")
    tall_tekst(verdi)
    assert lav is not None and hoy is not None
    if not lav <= verdi <= hoy:
        raise Avvist(f"{sted}: {verdi} er utenfor {lav} til {hoy} ({navn})")


def _iso_dato(verdi: Any) -> date | None:
    if not isinstance(verdi, str) or not DATO_MONSTER.fullmatch(verdi):
        return None
    try:
        return date.fromisoformat(verdi)
    except ValueError:
        return None


def _kontroller_dato(verdi: Any, sted: str) -> None:
    dato = _iso_dato(verdi)
    if dato is None:
        raise Avvist(f"{sted} er ikke en dato på formen ÅÅÅÅ-MM-DD")
    if not FORSTE_DATO <= dato <= SISTE_DATO:
        raise Avvist(f"{sted} {verdi} er utenfor {FORSTE_DATO} til {SISTE_DATO}")


# ---------------------------------------------------------------------------
# Forslaget


@dataclass(frozen=True)
class Felt:
    sti: Sti
    rel: Sti
    gammel: Any
    ny: Any
    gammel_er_standard: bool
    merknad: str | None


@dataclass(frozen=True)
class Forslag:
    dso_id: str
    slug: str
    sha: str
    gyldig_fra: str
    gyldig_til: str | None
    endring: str
    tariff_sti: Sti
    felt: tuple[Felt, ...]

    @property
    def forslag_fra(self) -> str:
        return f"fri-nettleie:{self.slug}@{self.sha}"


def _som_sti(raa: Any, sted: str) -> Sti:
    if not isinstance(raa, list) or not raa:
        raise Avvist(f"{sted}: stien er ikke en liste")
    for ledd in raa:
        if isinstance(ledd, bool) or not isinstance(ledd, int | str):
            raise Avvist(f"{sted}: stien har et ledd som verken er nøkkel eller indeks")
        if isinstance(ledd, int) and ledd < 0:
            raise Avvist(f"{sted}: negativ indeks i stien")
        if isinstance(ledd, str) and not NOKKEL_MONSTER.fullmatch(ledd):
            raise Avvist(f"{sted}: nøkkel i stien følger ikke mønsteret")
    return tuple(raa)


def les_forslag(raa: Any) -> Forslag:
    """Kontroller ett forslag fra satsforslag.py. Avvist hvis noe ikke stemmer."""
    if not isinstance(raa, dict):
        raise Avvist("forslaget er ikke en tabell")
    dso_id = raa.get("dso_id")
    if not isinstance(dso_id, str) or not DSO_ID_MONSTER.fullmatch(dso_id):
        raise Avvist("dso_id følger ikke mønsteret")
    sted = dso_id
    slug = raa.get("slug")
    if not isinstance(slug, str) or len(slug) > SLUG_MAKS or not SLUG_MONSTER.fullmatch(slug):
        raise Avvist(f"{sted}: slug følger ikke mønsteret")
    sha = raa.get("fri_nettleie_sha")
    if not isinstance(sha, str) or not SHA_MONSTER.fullmatch(sha):
        raise Avvist(f"{sted}: fri_nettleie_sha er ikke 40 små heksadesimale tegn")
    gyldig_fra = raa.get("gyldig_fra")
    _kontroller_dato(gyldig_fra, f"{sted}: gyldig_fra")
    gyldig_til = raa.get("gyldig_til")
    if gyldig_til is not None:
        _kontroller_dato(gyldig_til, f"{sted}: gyldig_til")
    endring = raa.get("endring")
    if endring not in (ENDRING_NY_VERSJON, ENDRING_RETTING):
        raise Avvist(f"{sted}: endring må være {ENDRING_NY_VERSJON} eller {ENDRING_RETTING}")
    tariff_sti_raa = raa.get("tariff_sti")
    if tariff_sti_raa == []:
        tariff_sti: Sti = ()
    else:
        tariff_sti = _som_sti(tariff_sti_raa, f"{sted} tariff_sti")
        if len(tariff_sti) != 2 or tariff_sti[0] != "tariffversjoner" or not isinstance(tariff_sti[1], int):
            raise Avvist(f"{sted}: tariff_sti peker ikke på toppnivået eller en tariffversjon")
    felt_raa = raa.get("felt")
    if not isinstance(felt_raa, list) or not felt_raa:
        raise Avvist(f"{sted}: forslaget har ingen felt")
    felt = []
    for rad in felt_raa:
        if not isinstance(rad, dict):
            raise Avvist(f"{sted}: et felt er ikke en tabell")
        sti = _som_sti(rad.get("sti"), f"{sted} felt")
        if sti[: len(tariff_sti)] != tariff_sti:
            raise Avvist(f"{sted}: feltet {list(sti)} ligger ikke i tariffen {list(tariff_sti)}")
        rel = sti[len(tariff_sti) :]
        art = feltart(rel)
        feltsted = f"{sted} {list(sti)}"
        _kontroller_verdi(rad.get("ny"), art, f"{feltsted} ny")
        _kontroller_verdi(rad.get("gammel"), art, f"{feltsted} gammel")
        standard = rad.get("gammel_er_standard", False)
        if not isinstance(standard, bool):
            raise Avvist(f"{feltsted}: gammel_er_standard er ikke true eller false")
        if standard:
            if len(rel) != 1 or rel[0] not in VALGFRIE_SKALARER:
                raise Avvist(f"{feltsted}: bare {', '.join(VALGFRIE_SKALARER)} kan mangle i tariffen")
            if not _samme(rad["gammel"], STANDARDVERDIER[str(rel[0])]):
                raise Avvist(f"{feltsted}: gammel er ikke standardverdien {STANDARDVERDIER[str(rel[0])]!r}")
        merknad = rad.get("merknad")
        if merknad is not None and not isinstance(merknad, str):
            raise Avvist(f"{feltsted}: merknad er verken null eller tekst")
        felt.append(Felt(sti, rel, rad["gammel"], rad["ny"], standard, merknad))
    stier = [f.sti for f in felt]
    if len(set(stier)) != len(stier):
        raise Avvist(f"{sted}: samme felt står to ganger")
    return Forslag(dso_id, slug, sha, gyldig_fra, gyldig_til, endring, tariff_sti, tuple(felt))


def les_forslagsfil(data: Any) -> list[Forslag]:
    """Alle forslagene i utdataene fra satsforslag.py."""
    if not isinstance(data, dict) or not isinstance(data.get("forslag"), list):
        raise Avvist("filen har ikke formen fra satsforslag.py (mangler listen forslag)")
    return [les_forslag(raa) for raa in data["forslag"]]


# ---------------------------------------------------------------------------
# dso.py som tekst og tre


class Uleselig(Exception):
    """Et uttrykk i dso.py som ikke er en ren verdi."""


def verdi(node: ast.expr, navn: dict[str, Any]) -> Any:
    """Verdien til et uttrykk uten å kjøre kode.

    Godtar det dso.py faktisk bruker i DSO_LIST: konstanter, negative tall,
    lister, tupler, tabeller, `float("inf")` og navn på konstanter definert
    tidligere i filen.
    """
    match node:
        case ast.Constant(value=v) if v is None or isinstance(v, bool | int | float | str):
            return v
        case ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=v)) if isinstance(
            v, int | float
        ) and not isinstance(v, bool):
            return -v
        case ast.Call(func=ast.Name(id="float"), args=[ast.Constant(value="inf" | "-inf" as v)], keywords=[]):
            return float(v)
        case ast.Name(id=n) if n in navn:
            return navn[n]
        case ast.List(elts=elts):
            return [verdi(e, navn) for e in elts]
        case ast.Tuple(elts=elts):
            return tuple(verdi(e, navn) for e in elts)
        case ast.Dict(keys=nokler, values=verdier):
            ut = {}
            for k, v in zip(nokler, verdier, strict=True):
                if k is None:
                    raise Uleselig("utpakking med ** i en tabell")
                ut[verdi(k, navn)] = verdi(v, navn)
            return ut
    raise Uleselig(f"uttrykket på linje {node.lineno} er ikke en ren verdi")


@dataclass
class Katalog:
    """dso.py lest som tekst og tre, med verdien av DSO_LIST."""

    tekst: str
    tre: ast.Module
    liste: ast.Dict
    data: dict[str, Any]
    linjestart: list[int]

    @classmethod
    def les(cls, tekst: str) -> Katalog:
        try:
            tre = ast.parse(tekst)
        except SyntaxError as feil:
            raise Avvist(f"dso.py parser ikke: {feil}") from None
        navn: dict[str, Any] = {}
        liste: ast.Dict | None = None
        for setning in tre.body:
            if isinstance(setning, ast.AnnAssign | ast.Assign):
                mal = setning.target if isinstance(setning, ast.AnnAssign) else setning.targets[0]
                if not isinstance(mal, ast.Name) or setning.value is None:
                    continue
                if mal.id == "DSO_LIST":
                    if not isinstance(setning.value, ast.Dict):
                        raise Avvist("DSO_LIST er ikke en tabell")
                    liste = setning.value
                    break
                # Konstanter som FASTLEDD_OV_TREFASE trengs for å lese DSO_LIST.
                # Resten av filen (frozenset-er, funksjoner) har ingen verdi her.
                with contextlib.suppress(Uleselig):
                    navn[mal.id] = verdi(setning.value, navn)
        if liste is None:
            raise Avvist("fant ikke DSO_LIST i filen")
        try:
            data = verdi(liste, navn)
        except Uleselig as feil:
            raise Avvist(f"DSO_LIST kan ikke leses uten å kjøre kode: {feil}") from None
        linjestart = [0]
        for linje in tekst.splitlines(keepends=True):
            linjestart.append(linjestart[-1] + len(linje))
        return cls(tekst, tre, liste, data, linjestart)

    def linje(self, nummer: int) -> str:
        """Linjen med 1-basert nummer, uten linjeskift."""
        return self.tekst[self.linjestart[nummer - 1] : self.linjestart[nummer]].rstrip("\r\n")

    def posisjon(self, linje: int, kolonne_byte: int) -> int:
        """Tegnposisjonen i teksten. ast oppgir kolonnen i UTF-8-byte, og dso.py har æ, ø og å."""
        forran = self.linje(linje).encode("utf-8")[:kolonne_byte].decode("utf-8")
        return self.linjestart[linje - 1] + len(forran)

    def utsnitt(self, node: ast.expr) -> str:
        """Kildeteksten til et uttrykk som står på én linje."""
        if node.lineno != node.end_lineno:
            raise Avvist(f"uttrykket på linje {node.lineno} går over flere linjer")
        assert node.end_col_offset is not None
        return self.tekst[
            self.posisjon(node.lineno, node.col_offset) : self.posisjon(node.lineno, node.end_col_offset)
        ]

    def oppforing(self, dso_id: str) -> tuple[ast.Constant, ast.Dict]:
        for nokkel, node in zip(self.liste.keys, self.liste.values, strict=True):
            if isinstance(nokkel, ast.Constant) and nokkel.value == dso_id:
                if not isinstance(node, ast.Dict):
                    raise Avvist(f"{dso_id}: oppføringen er ikke en tabell")
                return nokkel, node
        raise Avvist(f"{dso_id} finnes ikke i DSO_LIST")


def barn(node: ast.expr, ledd: str | int) -> tuple[ast.expr, ast.expr | None] | None:
    """Verdien under ett ledd i en sti, og nøkkelen når forelderen er en tabell."""
    if isinstance(node, ast.Dict):
        for nokkel, verdinode in zip(node.keys, node.values, strict=True):
            if isinstance(nokkel, ast.Constant) and type(nokkel.value) is type(ledd) and nokkel.value == ledd:
                return verdinode, nokkel
        return None
    if isinstance(node, ast.List | ast.Tuple) and isinstance(ledd, int) and ledd < len(node.elts):
        return node.elts[ledd], None
    return None


def node_ved(node: ast.expr, sti: Sti) -> ast.expr | None:
    for ledd in sti:
        funnet = barn(node, ledd)
        if funnet is None:
            return None
        node = funnet[0]
    return node


def data_ved(data: Any, sti: Sti) -> Any:
    for ledd in sti:
        data = data[ledd]
    return data


def sett_data(data: Any, sti: Sti, ny: Any) -> Any:
    """Kopi av data med ny verdi på stien. Tupler bygges på nytt."""
    if not sti:
        return ny
    ledd, rest = sti[0], sti[1:]
    if isinstance(data, tuple):
        assert isinstance(ledd, int)
        return (*data[:ledd], sett_data(data[ledd], rest, ny), *data[ledd + 1 :])
    kopi = copy.copy(data)
    # Bare siste ledd kan mangle: det er et valgfritt felt som legges til.
    kopi[ledd] = sett_data(data[ledd] if rest else None, rest, ny)
    return kopi


def _samme(a: Any, b: Any) -> bool:
    """Likhet der sannhetsverdier ikke er lik 0 og 1."""
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def kommentar_paa_linjen(tekst: str, linje: int) -> str | None:
    """Kommentaren som står etter koden på linjen, eller None."""
    linjetekst = tekst.splitlines()[linje - 1]
    for tok in tokenize.generate_tokens(io.StringIO(linjetekst + "\n").readline):
        if tok.type == tokenize.COMMENT and linjetekst[: tok.start[1]].strip():
            return tok.string
    return None


def kommentarer_over(katalog: Katalog, nokkel: ast.expr) -> list[str]:
    """Kommentarlinjene rett over en nøkkel, som ofte sier hvor tallet kommer fra."""
    ut: list[str] = []
    nummer = nokkel.lineno - 1
    while nummer >= 1 and katalog.linje(nummer).strip().startswith("#"):
        ut.insert(0, katalog.linje(nummer).strip())
        nummer -= 1
    return ut


# ---------------------------------------------------------------------------
# Tekst for en ny versjon


@dataclass
class Gjengiver:
    """Skriver et uttrykk fra dso.py på nytt, med noen tall byttet.

    Bladene (tall, tekst, navn, `float("inf")`) kopieres tegn for tegn fra
    filen, så 162.50 forblir 162.50 og FASTLEDD_OV_TREFASE forblir et navn.
    Lister og tabeller skrives slik ruff ville skrevet dem: utbrettet med
    komma etter siste element når de var det i filen eller ikke får plass på
    linjen, ellers på én linje. Kommentarer inne i et kopiert felt blir ikke
    med, fordi de beskriver tariffen de sto i.
    """

    katalog: Katalog
    erstatt: dict[Sti, Any]

    def uttrykk(self, node: ast.expr, sti: Sti, innrykk: int, kolonne: int) -> str:
        if sti in self.erstatt:
            return tall_tekst(self.erstatt[sti])
        if not isinstance(node, ast.Dict | ast.List | ast.Tuple):
            return self.katalog.utsnitt(node)
        flat = None if node.lineno != node.end_lineno else self._flat(node, sti)
        if flat is not None and kolonne + len(flat) + len(",") <= LINJEBREDDE:
            return flat
        return self._utbrettet(node, sti, innrykk)

    def _barn(self, node: ast.Dict | ast.List | ast.Tuple, sti: Sti) -> list[tuple[str, ast.expr, Sti]]:
        """(nøkkeltekst med kolon, verdi, sti) for hvert element."""
        if isinstance(node, ast.Dict):
            ut = []
            for nokkel, verdinode in zip(node.keys, node.values, strict=True):
                if not isinstance(nokkel, ast.Constant):
                    raise Avvist(f"tabellen på linje {node.lineno} har en nøkkel som ikke er en konstant")
                ut.append((self.katalog.utsnitt(nokkel) + ": ", verdinode, (*sti, nokkel.value)))
            return ut
        return [("", element, (*sti, i)) for i, element in enumerate(node.elts)]

    def _flat(self, node: ast.Dict | ast.List | ast.Tuple, sti: Sti) -> str | None:
        deler = []
        for nokkel, verdinode, understi in self._barn(node, sti):
            if understi in self.erstatt:
                deler.append(nokkel + tall_tekst(self.erstatt[understi]))
            elif isinstance(verdinode, ast.Dict | ast.List | ast.Tuple):
                indre = None if verdinode.lineno != verdinode.end_lineno else self._flat(verdinode, understi)
                if indre is None:
                    return None
                deler.append(nokkel + indre)
            else:
                deler.append(nokkel + self.katalog.utsnitt(verdinode))
        apne, lukke = _klammer(node)
        if isinstance(node, ast.Tuple) and len(deler) == 1:
            return f"({deler[0]},)"
        return apne + ", ".join(deler) + lukke

    def _utbrettet(self, node: ast.Dict | ast.List | ast.Tuple, sti: Sti, innrykk: int) -> str:
        apne, lukke = _klammer(node)
        if not self._barn(node, sti):
            return apne + lukke
        indre = innrykk + INNRYKK
        linjer = [apne]
        for nokkel, verdinode, understi in self._barn(node, sti):
            tekst = self.uttrykk(verdinode, understi, indre, indre + len(nokkel))
            linjer.append(" " * indre + nokkel + tekst + ",")
        linjer.append(" " * innrykk + lukke)
        return "\n".join(linjer)


def _klammer(node: ast.expr) -> tuple[str, str]:
    if isinstance(node, ast.Dict):
        return "{", "}"
    if isinstance(node, ast.List):
        return "[", "]"
    return "(", ")"


def versjonstekst(
    katalog: Katalog,
    grunnlag: ast.Dict,
    forslag: Forslag,
    innrykk: int,
) -> str:
    """Den nye versjonen som tekst, med `{` på linjen `innrykk` og `},` til slutt."""
    erstatt = {f.rel: f.ny for f in forslag.felt}
    gjengiver = Gjengiver(katalog, erstatt)
    indre = innrykk + INNRYKK
    # Kilde er obligatorisk. La feltet stå tomt til prislisten er kontrollert manuelt.
    linjer = [
        " " * innrykk + "{",
        f'{" " * indre}"gyldig_fra": "{forslag.gyldig_fra}",',
        f'{" " * indre}"kilde": "",',
        f'{" " * indre}"forslag_fra": "{forslag.forslag_fra}",',
    ]
    finnes = set()
    for nokkel, verdinode in zip(grunnlag.keys, grunnlag.values, strict=True):
        if not isinstance(nokkel, ast.Constant) or nokkel.value not in TARIFFELT:
            continue
        finnes.add(nokkel.value)
        nokkeltekst = katalog.utsnitt(nokkel) + ": "
        tekst = gjengiver.uttrykk(verdinode, (nokkel.value,), indre, indre + len(nokkeltekst))
        linjer.append(" " * indre + nokkeltekst + tekst + ",")
    for navn in VALGFRIE_SKALARER:
        if (navn,) in erstatt and navn not in finnes:
            linjer.append(f'{" " * indre}"{navn}": {tall_tekst(erstatt[(navn,)])},')
    linjer.append(" " * innrykk + "},")
    return "\n".join(linjer) + "\n"


# ---------------------------------------------------------------------------
# Planen


@dataclass(frozen=True)
class Tekstendring:
    start: int
    slutt: int
    tekst: str
    rekkefolge: int


@dataclass
class Plan:
    endringer: list[Tekstendring] = field(default_factory=list)
    forventet: dict[str, Any] = field(default_factory=dict)
    rapport: list[dict[str, Any]] = field(default_factory=list)


def _slett_linjen(katalog: Katalog, nokkel: ast.expr, verdinode: ast.expr, feltsted: str) -> Tekstendring:
    """Fjern en nøkkel som står alene på sin linje, med kommentaren på linjen."""
    linje = nokkel.lineno
    if verdinode.end_lineno != linje or katalog.linje(linje)[: nokkel.col_offset].strip():
        raise Avvist(f"{feltsted}: kontrollert står ikke alene på én linje og kan ikke fjernes")
    assert verdinode.end_col_offset is not None
    etter = katalog.linje(linje).encode("utf-8")[verdinode.end_col_offset :].decode("utf-8").strip()
    # Etter verdien står det bare komma og kanskje en kommentar, med så mange mellomrom ruff setter.
    etter = etter.removeprefix(",").strip()
    if etter and not etter.startswith("#"):
        raise Avvist(f"{feltsted}: linjen med kontrollert har mer enn feltet og kan ikke fjernes")
    return Tekstendring(katalog.linjestart[linje - 1], katalog.linjestart[linje], "", -1)


def _sett_forslag_fra(
    katalog: Katalog, tariffnode: ast.Dict, referanse: str, feltsted: str
) -> Tekstendring | None:
    """Endringen som gjør at versjonen viser referansen de nye tallene kom fra.

    Står feltet der, byttes verdien. Mangler det, settes linjen inn etter
    `kilde`, der skriveren selv legger den i en ny versjon.
    """
    ny = f'"{referanse}"'
    funnet = barn(tariffnode, "forslag_fra")
    if funnet is not None:
        node = funnet[0]
        if (
            not (isinstance(node, ast.Constant) and isinstance(node.value, str))
            or node.lineno != node.end_lineno
        ):
            raise Avvist(f"{feltsted}: forslag_fra er ikke en tekst på én linje og kan ikke oppdateres")
        if node.value == referanse:
            return None
        assert node.end_col_offset is not None
        return Tekstendring(
            katalog.posisjon(node.lineno, node.col_offset),
            katalog.posisjon(node.lineno, node.end_col_offset),
            ny,
            0,
        )
    anker = barn(tariffnode, "kilde") or barn(tariffnode, "gyldig_fra")
    if anker is None or anker[1] is None:
        raise Avvist(f"{feltsted}: versjonen har verken kilde eller gyldig_fra å sette forslag_fra inn etter")
    verdinode, nokkel = anker
    assert verdinode.end_lineno is not None
    if verdinode.end_lineno >= (tariffnode.end_lineno or 0):
        raise Avvist(f"{feltsted}: versjonen lukkes på samme linje som feltet forslag_fra skal stå etter")
    start = katalog.linjestart[verdinode.end_lineno]
    # Lavere enn linjeslettingen (-1): står kontrollert på linjen under, fjernes
    # den først, og den nye linjen settes inn der den sto.
    return Tekstendring(start, start, f'{" " * nokkel.col_offset}"forslag_fra": {ny},\n', -2)


def _tariff_dagen_for(oppforing: dict[str, Any], gyldig_fra: date) -> Sti:
    """Stien til tariffen som gjelder dagen før datoen: () for toppnivået."""
    sti: Sti = ()
    dagen_for = gyldig_fra - timedelta(days=1)
    for i, versjon in sorted(
        enumerate(oppforing.get("tariffversjoner", [])), key=lambda par: par[1]["gyldig_fra"]
    ):
        if date.fromisoformat(versjon["gyldig_fra"]) <= dagen_for:
            sti = ("tariffversjoner", i)
    return sti


def _finnes_ikke(tariff: dict[str, Any], f: Felt, sted: str) -> Avvist:
    """Avvisningen for en sti som ikke finnes i tariffen.

    En sti inn i kapasitetstrinnene som ikke finnes, betyr at antall trinn
    (eller tabeller) er endret. Det kan ikke uttrykkes som nye tall i felt vi
    har, og trinn uten kilde er det incident 006 handler om. Det må føres inn
    for hånd.
    """
    if f.rel[0] in ("kapasitetstrinn", "kapasitetstrinn_per_boligtype"):
        tabell = tariff.get(str(f.rel[0]))
        if f.rel[0] == "kapasitetstrinn_per_boligtype":
            tabell = (tabell or {}).get(f.rel[1]) if isinstance(tabell, dict) else None
        antall = len(tabell) if isinstance(tabell, list) else 0
        trinn_ledd = 2 if f.rel[0] == "kapasitetstrinn_per_boligtype" else 1
        indeks = f.rel[trinn_ledd] if len(f.rel) > trinn_ledd else None
        if isinstance(tabell, list) and isinstance(indeks, int) and 0 <= indeks < antall:
            # Trinnet finnes, men leddet passer ikke formen det står på: (grense, pris)
            # leses med 0 og 1, {"min", "max", "pris"} med navn. Antallet er det samme.
            form = (
                "tuppelformat (grense, pris)" if isinstance(tabell[indeks], tuple | list) else "tabellformat"
            )
            return MaaForesForHaand(
                f"{sted}: forslaget peker på {f.rel[trinn_ledd + 1 :]!r} i trinn {indeks + 1}, men trinnet står i "
                f"{form} i dso.py. Formatet stemmer ikke, så endringen må føres inn for hånd etter prislisten."
            )
        return MaaForesForHaand(
            f"{sted}: forslaget endrer antall kapasitetstrinn (dso.py har {antall} her). "
            "Det kan ikke skrives automatisk og må føres inn for hånd etter prislisten."
        )
    return Avvist(f"{sted}: stien finnes ikke i tariffen, og skriveren legger ikke til felt")


def _kontroller_gammel(tariff: dict[str, Any], f: Felt, sted: str) -> None:
    """Forslagets gamle verdi skal være det som står i tariffen nå."""
    if f.gammel_er_standard:
        if f.rel[0] in tariff:
            raise Avvist(f"{sted}: forslaget sier at feltet mangler, men det står i dso.py")
        return
    try:
        naa = data_ved(tariff, f.rel)
    except (KeyError, IndexError, TypeError):
        raise _finnes_ikke(tariff, f, sted) from None
    if not _samme(naa, f.gammel):
        raise Avvist(f"{sted}: dso.py har {naa!r}, forslaget sier gammel {f.gammel!r}")


def _kontroller_dagvindu(tariff: dict[str, Any], forslag: Forslag, sted: str) -> None:
    """Dagvinduet etter endringen skal henge sammen, som valideringen av dso.py krever."""
    if not any(f.rel[0] in ("dag_start_time", "dag_slutt_time") for f in forslag.felt):
        return
    start = tariff.get("dag_start_time", STANDARDVERDIER["dag_start_time"])
    slutt = tariff.get("dag_slutt_time", STANDARDVERDIER["dag_slutt_time"])
    if not 0 <= start < slutt <= 24:
        raise Avvist(f"{sted}: dagvinduet blir {start}-{slutt}, det skal være 0 <= start < slutt <= 24")


def _har_verdi(tariff: Any, rel: Sti, ny: Any) -> bool:
    try:
        return _samme(data_ved(tariff, rel), ny)
    except (KeyError, IndexError, TypeError):
        return False


def _tariffelt(tariff: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in tariff.items() if k in TARIFFELT}


def _ny_versjon_data(grunnlag: dict[str, Any], forslag: Forslag) -> dict[str, Any]:
    versjon: dict[str, Any] = {
        "gyldig_fra": forslag.gyldig_fra,
        "kilde": "",
        "forslag_fra": forslag.forslag_fra,
    }
    versjon.update(_tariffelt(grunnlag))
    for f in forslag.felt:
        versjon = sett_data(versjon, f.rel, f.ny)
    return versjon


def _felt_rapport(f: Felt) -> dict[str, Any]:
    return {
        "sti": list(f.sti),
        "gammel": f.gammel,
        "ny": f.ny,
        "gammel_er_standard": f.gammel_er_standard,
        "merknad": f.merknad,
    }


def planlegg(katalog: Katalog, forslagsliste: list[Forslag], dso_id: str) -> Plan:
    """Tekstendringene og DSO_LIST slik den skal bli. Endrer ingenting selv.

    Alt slås opp i filen slik den er før kjøringen. Et forslag om ny versjon
    bygger på tariffen som gjaldt dagen før i den, og en retting på tallet som
    står der. Derfor kan en retting av dagens tariff og en ny versjon for
    neste år føres inn i samme kjøring.
    """
    if any(f.dso_id != dso_id for f in forslagsliste):
        raise Avvist("alle forslagene i én kjøring skal gjelde samme nettselskap")
    if dso_id not in katalog.data:
        raise Avvist(f"{dso_id} finnes ikke i DSO_LIST")
    _, oppforingsnode = katalog.oppforing(dso_id)
    oppforing = katalog.data[dso_id]
    plan = Plan(forventet=copy.deepcopy(katalog.data))
    nye_versjoner: list[tuple[Forslag, dict[str, Any]]] = []
    rekkefolge = 0

    for forslag in sorted(
        (f for f in forslagsliste if f.endring == ENDRING_RETTING), key=lambda f: (f.gyldig_fra, f.tariff_sti)
    ):
        sted = f"{dso_id} {forslag.gyldig_fra}"
        tariffnode = node_ved(oppforingsnode, forslag.tariff_sti)
        if not isinstance(tariffnode, ast.Dict):
            raise Avvist(f"{sted}: tariffen {list(forslag.tariff_sti)} finnes ikke")
        tariff = data_ved(oppforing, forslag.tariff_sti)
        rapport_felt = []
        nye: list[str] = []
        for f in forslag.felt:
            feltsted = f"{sted} {list(f.sti)}"
            node = node_ved(tariffnode, f.rel)
            if node is None and f.gammel_er_standard:
                nye.append(str(f.rel[0]))
                rapport_felt.append({**_felt_rapport(f), "linje": None, "innlinjekommentar": None})
                plan.forventet[dso_id] = sett_data(plan.forventet[dso_id], f.sti, f.ny)
                continue
            if node is None:
                raise _finnes_ikke(tariff, f, feltsted)
            try:
                naa = verdi(node, {})
            except Uleselig:
                raise Avvist(f"{feltsted}: verdien er ikke et tall skriveren kan bytte") from None
            if not isinstance(node, ast.Constant | ast.UnaryOp) or node.lineno != node.end_lineno:
                raise Avvist(f"{feltsted}: verdien er ikke et tall på én linje")
            if _samme(naa, f.ny):
                # Alt ført inn. En ny kjøring skal ikke endre noe.
                continue
            if f.gammel_er_standard:
                raise Avvist(f"{feltsted}: forslaget sier at feltet mangler, men det står i dso.py")
            if not _samme(naa, f.gammel):
                raise Avvist(f"{feltsted}: dso.py har {naa!r}, forslaget sier gammel {f.gammel!r}")
            assert node.end_col_offset is not None
            plan.endringer.append(
                Tekstendring(
                    katalog.posisjon(node.lineno, node.col_offset),
                    katalog.posisjon(node.lineno, node.end_col_offset),
                    tall_tekst(f.ny),
                    rekkefolge,
                )
            )
            rekkefolge += 1
            plan.forventet[dso_id] = sett_data(plan.forventet[dso_id], f.sti, f.ny)
            rapport_felt.append(
                {
                    **_felt_rapport(f),
                    "linje": node.lineno,
                    "innlinjekommentar": kommentar_paa_linjen(katalog.tekst, node.lineno),
                }
            )
        kontrollert_fjernet = False
        if forslag.tariff_sti and rapport_felt:
            # Tallene i en kontrollert versjon er byttet, og datoen gjaldt de gamle.
            # Uten den er versjonen ukontrollert, og valideringen holder PR-en rød.
            versjon = dict(data_ved(plan.forventet[dso_id], forslag.tariff_sti))
            funnet = barn(tariffnode, "kontrollert")
            if funnet is not None and funnet[1] is not None:
                plan.endringer.append(_slett_linjen(katalog, funnet[1], funnet[0], feltsted=sted))
                versjon.pop("kontrollert", None)
                kontrollert_fjernet = True
            # Tallene kommer nå fra dette forslaget, så sporet skal vise det.
            # Kilden er eierens adresse til prislisten og røres ikke.
            sporet = _sett_forslag_fra(katalog, tariffnode, forslag.forslag_fra, sted)
            if sporet is not None:
                plan.endringer.append(sporet)
            versjon["forslag_fra"] = forslag.forslag_fra
            plan.forventet[dso_id] = sett_data(plan.forventet[dso_id], forslag.tariff_sti, versjon)
        if nye:
            ankerlinje, innrykk = _etter_siste_tariffelt(tariffnode)
            tekst = "".join(
                f'{" " * innrykk}"{navn}": {tall_tekst(_felt_for(forslag, navn).ny)},\n'
                for navn in VALGFRIE_SKALARER
                if navn in nye
            )
            plan.endringer.append(
                Tekstendring(
                    katalog.linjestart[ankerlinje], katalog.linjestart[ankerlinje], tekst, rekkefolge
                )
            )
            rekkefolge += 1
        _kontroller_dagvindu(data_ved(plan.forventet[dso_id], forslag.tariff_sti), forslag, sted)
        if not rapport_felt:
            plan.rapport.append(_forslag_rapport(forslag, "alt_ført_inn"))
            continue
        kommentarer = []
        for rad in rapport_felt:
            funnet = barn(tariffnode, rad["sti"][len(forslag.tariff_sti)])
            if funnet is not None and funnet[1] is not None:
                for linje in kommentarer_over(katalog, funnet[1]):
                    if linje not in kommentarer:
                        kommentarer.append(linje)
        rapport = _forslag_rapport(forslag, "skrevet")
        if kontrollert_fjernet:
            rapport["merknader"] = sorted({*rapport["merknader"], MERKNAD_KONTROLLERT})
        if forslag.tariff_sti:
            rapport["forslag_fra"] = forslag.forslag_fra
        plan.rapport.append({**rapport, "felt": rapport_felt, "kommentarer_over": kommentarer})

    versjoner = oppforing.get("tariffversjoner", [])
    siste = max((v["gyldig_fra"] for v in versjoner), default=None)
    for forslag in sorted(
        (f for f in forslagsliste if f.endring == ENDRING_NY_VERSJON), key=lambda f: f.gyldig_fra
    ):
        sted = f"{dso_id} {forslag.gyldig_fra}"
        lik_dato = [v for v in versjoner if v["gyldig_fra"] == forslag.gyldig_fra]
        if lik_dato:
            # Ført inn er det når hvert felt i forslaget har det nye tallet i
            # versjonen. Resten sammenlignes ikke, og grunnlaget heller ikke:
            # eieren kan ha rettet et tall etter prislisten, og en retting eller
            # en tidligere versjon i samme kjøring har endret tariffen dagen før.
            if all(_har_verdi(lik_dato[0], f.rel, f.ny) for f in forslag.felt):
                plan.rapport.append(_forslag_rapport(forslag, "alt_ført_inn"))
                continue
            raise Avvist(
                f"{sted}: en versjon fra samme dato finnes alt med andre tall. Det er en retting, ikke en ny versjon."
            )
        grunnsti = _tariff_dagen_for(oppforing, date.fromisoformat(forslag.gyldig_fra))
        if grunnsti != forslag.tariff_sti:
            raise Avvist(
                f"{sted}: tariffen dagen før er {list(grunnsti)}, forslaget bygger på {list(forslag.tariff_sti)}"
            )
        grunnlag = data_ved(oppforing, grunnsti)
        for f in forslag.felt:
            _kontroller_gammel(grunnlag, f, f"{sted} {list(f.sti)}")
        ny = _ny_versjon_data(grunnlag, forslag)
        _kontroller_dagvindu(ny, forslag, sted)
        if siste is not None and forslag.gyldig_fra <= siste:
            raise Avvist(f"{sted}: nye versjoner legges nederst, og listen har alt en versjon fra {siste}")
        if nye_versjoner and nye_versjoner[-1][0].gyldig_fra == forslag.gyldig_fra:
            raise Avvist(f"{sted}: to forslag om ny versjon fra samme dato")
        nye_versjoner.append((forslag, ny))

    if nye_versjoner:
        plan.endringer.append(_sett_inn_versjoner(katalog, oppforingsnode, nye_versjoner, rekkefolge))
        liste = list(plan.forventet[dso_id].get("tariffversjoner", []))
        liste.extend(ny for _, ny in nye_versjoner)
        plan.forventet[dso_id] = {**plan.forventet[dso_id], "tariffversjoner": liste}
        for forslag, ny in nye_versjoner:
            grunnlag = data_ved(oppforing, forslag.tariff_sti)
            endret = {f.rel[0] for f in forslag.felt}
            videreført = sorted(k for k in _tariffelt(grunnlag) if k not in endret)
            rapport = _forslag_rapport(forslag, "skrevet")
            if "helligdager_ekstra" in videreført:
                # Ekstra helligdager krever faktura (AGENTS.md). Fri-nettleie
                # sier ingenting om dem, så den nye perioden har ingen kilde.
                rapport["merknader"] = sorted({*rapport["merknader"], MERKNAD_HELLIGDAGER})
            plan.rapport.append(
                {
                    **rapport,
                    "felt": [_felt_rapport(f) for f in forslag.felt],
                    "videreført": videreført,
                    "kilde": ny["kilde"],
                    "forslag_fra": ny["forslag_fra"],
                    "kontrollert": None,
                }
            )
    return plan


def _felt_for(forslag: Forslag, navn: str) -> Felt:
    return next(f for f in forslag.felt if f.rel == (navn,))


def _forslag_rapport(forslag: Forslag, status: str) -> dict[str, Any]:
    return {
        "endring": forslag.endring,
        "gyldig_fra": forslag.gyldig_fra,
        "gyldig_til": forslag.gyldig_til,
        "tariff_sti": list(forslag.tariff_sti),
        "status": status,
        "merknader": sorted({f.merknad for f in forslag.felt if f.merknad}),
    }


def _etter_siste_tariffelt(tariffnode: ast.Dict) -> tuple[int, int]:
    """Linjen et nytt felt settes inn foran (0-basert) og innrykket til nøklene.

    Nytt felt kommer etter det siste feltet i tabellen, men foran
    `tariffversjoner`, så toppnivåets tariff står samlet.
    """
    par = [
        (k, v)
        for k, v in zip(tariffnode.keys, tariffnode.values, strict=True)
        if not (isinstance(k, ast.Constant) and k.value == "tariffversjoner")
    ]
    if not par or par[-1][0] is None:
        raise Avvist(f"tabellen på linje {tariffnode.lineno} har ingen felt å sette inn etter")
    nokkel, siste = par[-1]
    assert siste.end_lineno is not None and nokkel is not None
    if siste.end_lineno >= (tariffnode.end_lineno or 0):
        raise Avvist(f"tabellen på linje {tariffnode.lineno} lukkes på samme linje som siste felt")
    return siste.end_lineno, nokkel.col_offset


def _sett_inn_versjoner(
    katalog: Katalog,
    oppforingsnode: ast.Dict,
    nye: list[tuple[Forslag, dict[str, Any]]],
    rekkefolge: int,
) -> Tekstendring:
    funnet = barn(oppforingsnode, "tariffversjoner")
    if funnet is not None:
        liste = funnet[0]
        if not isinstance(liste, ast.List) or not liste.elts:
            raise Avvist("tariffversjoner er ikke en liste med versjoner")
        siste = liste.elts[-1]
        assert siste.end_lineno is not None
        if siste.end_lineno >= (liste.end_lineno or 0):
            raise Avvist("tariffversjoner lukkes på samme linje som siste versjon")
        innrykk = siste.col_offset
        tekst = ""
        anker = siste.end_lineno
    else:
        anker, nokkelinnrykk = _etter_siste_tariffelt(oppforingsnode)
        innrykk = nokkelinnrykk + INNRYKK
        tekst = " " * nokkelinnrykk + '"tariffversjoner": [\n'
    for forslag, _ in nye:
        grunnlag = node_ved(oppforingsnode, forslag.tariff_sti) if forslag.tariff_sti else oppforingsnode
        assert isinstance(grunnlag, ast.Dict)
        tekst += versjonstekst(katalog, grunnlag, forslag, innrykk)
    if funnet is None:
        tekst += " " * (innrykk - INNRYKK) + "],\n"
    return Tekstendring(katalog.linjestart[anker], katalog.linjestart[anker], tekst, rekkefolge)


def anvend(tekst: str, endringer: list[Tekstendring]) -> str:
    """Spleis endringene inn, bakfra så posisjonene foran ikke flytter seg."""
    for e in sorted(endringer, key=lambda e: (e.start, e.rekkefolge), reverse=True):
        tekst = tekst[: e.start] + e.tekst + tekst[e.slutt :]
    return tekst


# ---------------------------------------------------------------------------
# Egenkontrollen


@functools.cache
def ruff_sti() -> str:
    """ruff fra samme låste miljø som `just check`, så formateringen er den samme."""
    miljo = {**os.environ, "UV_PROJECT_ENVIRONMENT": ".venv-kvalitet"}
    miljo.pop("VIRTUAL_ENV", None)
    try:
        svar = subprocess.run(
            [
                "uv",
                "run",
                "--frozen",
                "--python",
                "3.13",
                "--group",
                "kvalitet",
                "python",
                "-c",
                "import shutil; print(shutil.which('ruff') or '')",
            ],
            cwd=REPO_ROOT,
            env=miljo,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError) as feil:
        raise Egenkontrollfeil(f"fant ikke ruff i kvalitetsmiljøet: {feil}") from None
    sti = svar.stdout.strip()
    if not sti:
        raise Egenkontrollfeil("fant ikke ruff i kvalitetsmiljøet")
    return sti


def ruff_formatert(tekst: str, filnavn: str) -> str:
    svar = subprocess.run(
        [ruff_sti(), "format", "--config", str(PYPROJECT), "--stdin-filename", filnavn, "-"],
        input=tekst,
        capture_output=True,
        text=True,
        check=False,
    )
    if svar.returncode != 0:
        raise Egenkontrollfeil(f"ruff format feilet: {svar.stderr.strip()}")
    return svar.stdout


def _innenfor_oppforingen(gammel: str, ny: str, fra: int, til: int) -> bool:
    """Alle endrede linjer ligger mellom linje `fra` og `til` (1-basert, begge med)."""
    matcher = difflib.SequenceMatcher(a=gammel.splitlines(), b=ny.splitlines(), autojunk=False)
    for kode, i1, i2, _, _ in matcher.get_opcodes():
        if kode == "equal":
            continue
        if kode == "insert":
            # Satt inn foran linje i1 + 1. Det må være etter oppføringens første
            # linje og senest foran den som lukker den.
            if not fra <= i1 < til:
                return False
        elif not (fra <= i1 + 1 and i2 <= til):
            return False
    return True


def egenkontroll(
    katalog: Katalog, ny_tekst: str, plan: Plan, forslagsliste: list[Forslag], dso_id: str, filnavn: str
) -> None:
    """De fem kontrollene. Egenkontrollfeil ved første som feiler."""
    try:
        ny = Katalog.les(ny_tekst)
    except Avvist as feil:
        raise Egenkontrollfeil(f"resultatet kan ikke leses: {feil}") from None
    if ny.data != plan.forventet:
        endret = sorted(
            k for k in set(ny.data) | set(plan.forventet) if ny.data.get(k) != plan.forventet.get(k)
        )
        raise Egenkontrollfeil(f"DSO_LIST etter er ikke den tilsiktede endringen, avvik i {endret}")
    nokkel, node = katalog.oppforing(dso_id)
    assert node.end_lineno is not None
    if not _innenfor_oppforingen(katalog.tekst, ny_tekst, nokkel.lineno, node.end_lineno):
        raise Egenkontrollfeil(f"diffen går utenfor oppføringen {dso_id}")
    if ruff_formatert(ny_tekst, filnavn) != ny_tekst:
        raise Egenkontrollfeil("ruff format ville endret resultatet")
    igjen = planlegg(ny, forslagsliste, dso_id)
    if igjen.endringer or anvend(ny_tekst, igjen.endringer) != ny_tekst:
        raise Egenkontrollfeil("en ny kjøring med samme forslag ville endret filen igjen")


@dataclass(frozen=True)
class Resultat:
    tekst: str
    endret: bool
    rapport: dict[str, Any]


def skriv(tekst: str, forslagsliste: list[Forslag], dso_id: str, filnavn: str = "dso.py") -> Resultat:
    """Ny tekst for dso.py med forslagene ført inn, kontrollert. Rører ikke disken."""
    katalog = Katalog.les(tekst)
    plan = planlegg(katalog, forslagsliste, dso_id)
    ny_tekst = anvend(tekst, plan.endringer)
    if ny_tekst != tekst:
        egenkontroll(katalog, ny_tekst, plan, forslagsliste, dso_id, filnavn)
    diff = "".join(
        difflib.unified_diff(
            tekst.splitlines(keepends=True),
            ny_tekst.splitlines(keepends=True),
            fromfile=f"a/{filnavn}",
            tofile=f"b/{filnavn}",
        )
    )
    rapport = {
        "dso_id": dso_id,
        "endret": ny_tekst != tekst,
        "forslag": plan.rapport,
        "merknader": sorted({m for r in plan.rapport for m in r["merknader"]}),
        "diff": diff,
    }
    return Resultat(ny_tekst, ny_tekst != tekst, rapport)


# ---------------------------------------------------------------------------
# Kommandolinjen


def _visningsnavn(sti: Path) -> str:
    try:
        return sti.resolve().relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return sti.name


def _skriv_rapport(sti: Path, rapport: dict[str, Any]) -> None:
    sti.write_text(json.dumps(rapport, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--forslag", type=Path, required=True, help="JSON fra satsforslag.py")
    p.add_argument("--dso", help="Nettselskapet som skal skrives. Trengs når filen har flere.")
    p.add_argument("--dso-fil", type=Path, default=DSO_PY, help="Filen som skrives, default dso.py i repoet")
    p.add_argument("--dry-run", action="store_true", help="Vis diffen uten å skrive")
    p.add_argument("--rapport-ut", type=Path, help="Skriv rapporten som JSON hit")
    args = p.parse_args(argv)

    try:
        forslag = les_forslagsfil(json.loads(args.forslag.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as feil:
        print(f"[!] kan ikke lese {args.forslag}: {feil}", file=sys.stderr)
        return EXIT_BRUK
    except Avvist as feil:
        print(f"[!] forslaget er avvist: {feil}", file=sys.stderr)
        return EXIT_AVVIST
    filnavn = _visningsnavn(args.dso_fil)
    try:
        tekst = args.dso_fil.read_text(encoding="utf-8")
        katalog = Katalog.les(tekst)
    except OSError as feil:
        print(f"[!] kan ikke lese {args.dso_fil}: {feil}", file=sys.stderr)
        return EXIT_BRUK
    except Avvist as feil:
        print(f"[!] {filnavn} kan ikke leses: {feil}", file=sys.stderr)
        return EXIT_AVVIST
    if args.dso is not None and args.dso not in katalog.data:
        # En skrivefeil i workflowen skal stoppe kjøringen, ikke bli «ingen forslag».
        print(f"[!] nettselskapet {args.dso!r} finnes ikke i DSO_LIST i {filnavn}", file=sys.stderr)
        return EXIT_BRUK
    ids = sorted({f.dso_id for f in forslag})
    if args.dso is None:
        if len(ids) > 1:
            print(
                f"[!] filen har forslag for flere nettselskap, velg ett med --dso: {', '.join(ids)}",
                file=sys.stderr,
            )
            return EXIT_BRUK
        if not ids:
            print("Ingen forslag i filen.")
            return 0
        dso_id = ids[0]
    else:
        dso_id = args.dso
    valgte = [f for f in forslag if f.dso_id == dso_id]
    if not valgte:
        print(f"Ingen forslag for {dso_id}.")
        return 0

    try:
        resultat = skriv(tekst, valgte, dso_id, filnavn)
    except Avvist as feil:
        for_haand = isinstance(feil, MaaForesForHaand)
        print(f"[!] forslaget er avvist: {feil}", file=sys.stderr)
        if args.rapport_ut:
            _skriv_rapport(
                args.rapport_ut,
                {
                    "dso_id": dso_id,
                    "endret": False,
                    "avvist": str(feil),
                    "for_haand": for_haand,
                    "forslag": [],
                    "merknader": [],
                    "diff": "",
                },
            )
        return EXIT_FOR_HAAND if for_haand else EXIT_AVVIST
    except Egenkontrollfeil as feil:
        print(f"[!] egenkontrollen feilet, ingenting er skrevet: {feil}", file=sys.stderr)
        return EXIT_AVVIST

    if args.rapport_ut:
        _skriv_rapport(args.rapport_ut, {**resultat.rapport, "avvist": None, "for_haand": False})
    if args.dry_run:
        sys.stdout.write(resultat.rapport["diff"])
        return 0
    if resultat.endret:
        args.dso_fil.write_text(resultat.tekst, encoding="utf-8")
        print(f"Skrev {dso_id} til {filnavn}.")
    else:
        print(f"Ingen endring: forslaget for {dso_id} er alt ført inn.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
