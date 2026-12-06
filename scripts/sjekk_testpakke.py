#!/usr/bin/env python3
"""Sjekk at testpakken i repoet stemmer med den som kjører på Home Assistant.

`packages/stromkalkulator_test.yaml` finnes to steder: her i repoet og
installert på HA. De har driftet fra hverandre før uten at noe fanget det,
så dette scriptet sammenligner de to og slår opp hver entitetsreferanse i
pakken mot faktiske states.

Først sjekkes at de årsbundne verdiene i pakken stemmer med const.py (se
under). Deretter tre ting mot HA:

1. Filen på HA er byte-identisk med repoets.
2. Hver entitet pakken refererer til finnes i state-maskinen.
3. Hver test-sensor pakken definerer står i en grei tilstand, altså ikke FEIL,
   SATS MANGLER, REGEL MANGLER, SENSOR MANGLER, unavailable eller unknown.

Exit 0 hvis alt er grønt, 1 ellers.

Bruk:
    just sjekk-testpakke
    just sjekk-testpakke <vert>
    just oppdater-testpakke-aar

Uten argument brukes ssh-verten `ha-vert`. Vertsnavnet skrives alene, uten
`host=` foran. Oppskriftene kjører scriptet i unit-miljøet, der pyyaml er låst
i uv.lock. `--states` og `--hopp-over-fil` har ingen egen oppskrift og kjøres i
samme miljø:

    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit \
        python scripts/sjekk_testpakke.py --states states.json

`--states` leser en JSON-dump i stedet for å spørre HA, og hopper da over
filsammenligningen av seg selv. `--hopp-over-fil` gjør det samme mot en
kjørende HA.

Satsene og helligdagene i pakken skrives ikke for hånd. Hver av dem står på
en egen `{% set navn = ... %}`-linje, og `--oppdater-aar` skriver dem om fra
oppslagene i const.py og avslutter uten å kontakte HA. Kjør den når et nytt år
er ført i const.py, og ved nyttår, så helligdagene dekker inneværende og neste
år. tests/test_testpakke_aar.py feiler når pakken er ute av takt.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import re
import subprocess
import sys
import types
import unicodedata
from datetime import date
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
PAKKE = REPO_ROOT / "packages" / "stromkalkulator_test.yaml"
FJERN_STI = "/config/packages/stromkalkulator_test.yaml"
SSH_OPTS = ["-o", "IdentitiesOnly=yes"]

# En template i HA ser ikke variabler fra en annen template, så hver template
# som trenger en årsbundet verdi, setter den selv på en egen linje.
SET_LINJE = re.compile(
    r"^(?P<innrykk>[ \t]*)\{% set (?P<navn>[a-z_]+) = (?P<verdi>.+?) %\}[ \t]*$",
    re.MULTILINE,
)
# Satsene er inkl. mva i standardsonen, som er sonen pakken regner i.
SATSNAVN = ("terskel_per_aar", "forbruksavgift_per_aar", "enova_per_aar")
FASTE_HELLIGDAGER = "faste_helligdager"
BEVEGELIGE_HELLIGDAGER = "bevegelige_helligdager"
AARSBUNDNE_NAVN = (*SATSNAVN, FASTE_HELLIGDAGER, BEVEGELIGE_HELLIGDAGER)
# Oppslagene i const.py sier om et år er ført. Spennet må bare romme alle år
# tabellene kan ha.
SKANNEDE_AAR = range(2020, 2100)
# Inneværende år og de tre neste, så pakken holder et par nyttår uten ny kjøring.
HELLIGDAGSAAR = 4

# states('x.y'), state_attr("x.y", ...), is_state('x.y', ...), expand(...)
REF_MONSTER = re.compile(
    r"""(?:states|state_attr|is_state|is_state_attr|expand|device_id|area_id)\s*\(\s*"""
    r"""["']([a-z_]+\.[a-z0-9_]+)["']"""
)

# Tilstander som ikke er en bestått test.
DARLIGE_TILSTANDER = {"FEIL", "unavailable", "unknown", "SENSOR MANGLER", "SATS MANGLER", "REGEL MANGLER"}

# Tilstandene sjekken slipper gjennom. Hver tilstand pakken kan skrive ut skal
# stå enten her eller over, og tests/test_testpakke.py feiler ellers. Uten det
# ble en ny tilstand i pakken stille regnet som grei.
GODE_TILSTANDER = {"OK"}
# Testen har ikke noe å regne på ennå: ingen måling, eller første måned uten
# en avsluttet måned bak seg. Sjekken har alltid sluppet disse gjennom.
UTEN_DATA_TILSTANDER = {
    "MANGLER DATA",
    "INGEN DATA",
    "INGEN DATA (venter på månedsskifte)",
    "INGEN TOPP-DATA",
}

# Samlesensoren i pakken, som rapporterer "X/Y OK".
SAMLESENSOR = "sensor.test_alle_tester_ok"
SAMLEMONSTER = re.compile(r"^(\d+)\s*/\s*(\d+)")


def slugify(navn: str) -> str:
    """Samme entity-id-slug som Home Assistant lager av et sensornavn."""
    tekst = navn.lower()
    for fra, til in (("ø", "o"), ("æ", "ae"), ("å", "a"), ("ß", "ss")):
        tekst = tekst.replace(fra, til)
    tekst = unicodedata.normalize("NFKD", tekst)
    tekst = "".join(c for c in tekst if not unicodedata.combining(c))
    tekst = re.sub(r"[^a-z0-9]+", "_", tekst)
    return tekst.strip("_")


def les_pakke(sti: Path) -> dict[str, Any]:
    with sti.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{sti} er ikke et YAML-objekt")
    return data


def definerte_entiteter(pakke: dict[str, Any]) -> dict[str, str]:
    """Entity-id -> navn for alt template-pakken selv definerer."""
    funnet: dict[str, str] = {}
    blokker = pakke.get("template") or []
    if isinstance(blokker, dict):
        blokker = [blokker]
    for blokk in blokker:
        if not isinstance(blokk, dict):
            continue
        for domene, oppforinger in blokk.items():
            if domene not in ("sensor", "binary_sensor"):
                continue
            if isinstance(oppforinger, dict):
                oppforinger = [oppforinger]
            for oppforing in oppforinger or []:
                navn = (oppforing or {}).get("name")
                if navn:
                    funnet[f"{domene}.{slugify(str(navn))}"] = str(navn)
    return funnet


def _strenger(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strenger(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strenger(v)]
    return []


def refererte_entiteter(pakke: dict[str, Any]) -> set[str]:
    return {treff for tekst in _strenger(pakke) for treff in REF_MONSTER.findall(tekst)}


def last_const() -> types.ModuleType:
    """const.py som en syntetisk pakke, utenom __init__.py, som krever homeassistant."""
    if "_sk_testpakke" not in sys.modules:
        pakke = types.ModuleType("_sk_testpakke")
        pakke.__path__ = [str(REPO_ROOT / "custom_components" / "stromkalkulator")]  # type: ignore[attr-defined]
        sys.modules["_sk_testpakke"] = pakke
    return importlib.import_module("_sk_testpakke.const")


def sats_for_aar(const: Any, navn: str, aar: int) -> float | None:
    """Satsen pakken skal ha for `aar`, eller None når året ikke er ført.

    Verdien hentes fra de datostyrte oppslagene, ikke fra tabellene bak dem,
    så den følger med uansett hvordan årstabellene er organisert.
    """
    dag = date(aar, 1, 1)
    sone = const.AVGIFTSSONE_STANDARD
    if navn == "terskel_per_aar":
        if not const.stromstotte_terskel_kjent(dag):
            return None
        return round(const.get_stromstotte_terskel_ved(sone, dag), 6)
    if not const.nasjonale_avgifter_kjent(dag):
        return None
    mva = const.get_mva_sats_ved(sone, dag)
    if navn == "forbruksavgift_per_aar":
        return round(const.get_forbruksavgift_ved(sone, dag) * (1 + mva), 6)
    if navn == "enova_per_aar":
        return round(const.get_enova_avgift_ved(dag) * (1 + mva), 6)
    raise ValueError(f"ukjent sats: {navn}")


def aarsbundne_verdier(const: Any, idag: date) -> dict[str, str]:
    """Jinja-literalen hver årsbundne linje skal ha, skrevet fra const.py.

    Satsene tar med førte år fra og med i år. Tidligere år brukes ikke av en
    test som ser på dagens dato.
    """
    verdier: dict[str, str] = {}
    for navn in SATSNAVN:
        satser: dict[int, float] = {}
        for aar in SKANNEDE_AAR:
            sats = sats_for_aar(const, navn, aar) if aar >= idag.year else None
            if sats is not None:
                satser[aar] = sats
        verdier[navn] = repr(satser)
    verdier[FASTE_HELLIGDAGER] = repr(list(const.HELLIGDAGER_FASTE))
    verdier[BEVEGELIGE_HELLIGDAGER] = repr(
        [
            dag
            for aar in range(idag.year, idag.year + HELLIGDAGSAAR)
            for dag in const._bevegelige_helligdager(aar)
        ]
    )
    return verdier


def oppdater_aarsbundne(tekst: str, const: Any, idag: date) -> str:
    """Pakketeksten med hver årsbundne linje skrevet om fra const.py."""
    verdier = aarsbundne_verdier(const, idag)

    def bytt(treff: re.Match[str]) -> str:
        navn = treff["navn"]
        if navn not in verdier:
            return treff[0]
        return f"{treff['innrykk']}{{% set {navn} = {verdier[navn]} %}}"

    return SET_LINJE.sub(bytt, tekst)


def avvik_i_aarsbundne(tekst: str, const: Any, idag: date) -> list[str]:
    """Hvor pakkens årsbundne linjer ikke stemmer med const.py.

    Et år i pakken skal ha samme sats som oppslaget for året, og et år const.py
    har ført fra og med i år, skal stå i pakken. Helligdagene skal være
    påskeutledet riktig for hvert år de nevner, og dekke inneværende og neste år.
    """
    funnet: dict[str, list[str]] = {}
    for treff in SET_LINJE.finditer(tekst):
        funnet.setdefault(treff["navn"], []).append(treff["verdi"])

    avvik = [f"{navn} står ikke i pakken" for navn in AARSBUNDNE_NAVN if navn not in funnet]

    for navn in SATSNAVN:
        for verdi in funnet.get(navn, []):
            satser = _literal(verdi)
            if not isinstance(satser, dict):
                avvik.append(f"{navn} = {verdi} er ikke en tabell over år")
                continue
            for aar, sats in sorted(satser.items()):
                ventet = sats_for_aar(const, navn, aar)
                if ventet is None:
                    avvik.append(f"{navn}: {aar} står i pakken, men const.py har ikke ført året")
                elif abs(float(sats) - ventet) > 1e-9:
                    avvik.append(f"{navn}: {aar} er {sats} i pakken, const.py gir {ventet}")
            for aar in SKANNEDE_AAR:
                if aar >= idag.year and aar not in satser and sats_for_aar(const, navn, aar) is not None:
                    avvik.append(f"{navn}: {aar} er ført i const.py, men mangler i pakken")

    for verdi in funnet.get(FASTE_HELLIGDAGER, []):
        if _literal(verdi) != list(const.HELLIGDAGER_FASTE):
            avvik.append(f"{FASTE_HELLIGDAGER} = {verdi}, const.py har {list(const.HELLIGDAGER_FASTE)}")

    for verdi in funnet.get(BEVEGELIGE_HELLIGDAGER, []):
        dager = _literal(verdi)
        if not isinstance(dager, list):
            avvik.append(f"{BEVEGELIGE_HELLIGDAGER} = {verdi} er ikke en liste")
            continue
        per_aar: dict[int, set[str]] = {}
        for dag in dager:
            try:
                per_aar.setdefault(date.fromisoformat(dag).year, set()).add(dag)
            except (TypeError, ValueError):
                avvik.append(f"{BEVEGELIGE_HELLIGDAGER}: {dag!r} er ikke en dato")
        for aar, datoer in sorted(per_aar.items()):
            ventet = set(const._bevegelige_helligdager(aar))
            if datoer != ventet:
                avvik.append(f"{BEVEGELIGE_HELLIGDAGER}: {aar} har {sorted(datoer)}, ventet {sorted(ventet)}")
        for aar in (idag.year, idag.year + 1):
            if aar not in per_aar:
                avvik.append(f"{BEVEGELIGE_HELLIGDAGER} mangler {aar}")

    # Samme avvik i flere templates er ett avvik for den som skal rette det.
    return list(dict.fromkeys(avvik))


def _literal(verdi: str) -> Any:
    try:
        return ast.literal_eval(verdi)
    except (ValueError, SyntaxError):
        return None


def hent_states_fra_ha(host: str) -> dict[str, str]:
    kommando = 'curl -s -H "Authorization: Bearer $SUPERVISOR_TOKEN" http://supervisor/core/api/states'
    resultat = subprocess.run(
        ["ssh", *SSH_OPTS, host, kommando],
        capture_output=True,
        text=True,
        check=False,
    )
    if resultat.returncode != 0:
        raise RuntimeError(f"ssh mot {host} feilet ({resultat.returncode}): {resultat.stderr.strip()}")
    return _parse_states(resultat.stdout, f"{host} (supervisor-proxy)")


def _parse_states(rå: str, kilde: str) -> dict[str, str]:
    try:
        data = json.loads(rå)
    except json.JSONDecodeError as feil:
        raise RuntimeError(f"Fikk ikke JSON fra {kilde}: {feil}") from feil
    if not isinstance(data, list):
        raise RuntimeError(f"Forventet en liste med states fra {kilde}")
    return {e["entity_id"]: e.get("state", "") for e in data if "entity_id" in e}


# ssh bruker 255 for sine egne feil (vert nede, auth, ukjent host). Alt annet
# kommer fra kommandoen som kjørte på HA.
SSH_EGEN_FEIL = 255


def hent_fjernfil(host: str) -> str | None:
    """Innholdet i pakkefilen på HA, eller None hvis filen ikke finnes.

    Feiler ssh selv, er svaret ukjent og ikke «filen mangler». Da hever vi,
    så ingen får beskjed om å deploye en pakke som kanskje ligger der alt.
    """
    resultat = subprocess.run(
        ["ssh", *SSH_OPTS, host, f"cat {FJERN_STI}"],
        capture_output=True,
        text=True,
        check=False,
    )
    if resultat.returncode == SSH_EGEN_FEIL:
        raise RuntimeError(f"ssh mot {host} feilet ({resultat.returncode}): {resultat.stderr.strip()}")
    if resultat.returncode != 0:
        return None
    return resultat.stdout


def main() -> int:
    """Kjør sjekken. En feil scriptet selv melder, gir én linje og exit 1, ikke en traceback."""
    try:
        return _sjekk()
    except RuntimeError as feil:
        print(f"Sjekken ble ikke gjennomført: {feil}", file=sys.stderr)
        return 1


def _sjekk() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="ha-vert", help="ssh-vert (default ha-vert)")
    parser.add_argument(
        "--states",
        type=Path,
        help="les states fra en JSON-fil i stedet for å spørre HA",
    )
    parser.add_argument(
        "--hopp-over-fil",
        action="store_true",
        help="ikke sammenlign pakkefilen på HA med repoets",
    )
    parser.add_argument(
        "--oppdater-aar",
        action="store_true",
        help="skriv satsene og helligdagene i pakken fra const.py og avslutt",
    )
    args = parser.parse_args()

    const = last_const()
    idag = date.today()
    if args.oppdater_aar:
        gammel = PAKKE.read_text(encoding="utf-8")
        ny = oppdater_aarsbundne(gammel, const, idag)
        PAKKE.write_text(ny, encoding="utf-8")
        print("Årsbundne verdier: " + ("oppdatert" if ny != gammel else "uendret"))
        return 0

    pakke = les_pakke(PAKKE)
    definert = definerte_entiteter(pakke)
    referert = refererte_entiteter(pakke)

    if args.states:
        states = _parse_states(args.states.read_text(encoding="utf-8"), str(args.states))
    else:
        states = hent_states_fra_ha(args.host)

    problemer: list[str] = []

    # Årsbundne verdier mot const.py, før noe sammenlignes med HA.
    aarsavvik = avvik_i_aarsbundne(PAKKE.read_text(encoding="utf-8"), const, idag)
    print(f"Årsbundne verdier: {len(aarsavvik)} avvik fra const.py")
    for avvik in aarsavvik:
        problemer.append(f"{avvik} (kjør `just oppdater-testpakke-aar`)")
        print(f"  AVVIK    {avvik}")

    # 1. Filen på HA mot repoets.
    if args.states or args.hopp_over_fil:
        print("Pakkefil: hoppet over")
    else:
        fjern = hent_fjernfil(args.host)
        lokal = PAKKE.read_text(encoding="utf-8")
        if fjern is None:
            problemer.append(f"fant ikke {FJERN_STI} på {args.host}")
            print(f"Pakkefil: MANGLER på {args.host}")
        elif fjern != lokal:
            problemer.append(
                f"{FJERN_STI} på {args.host} er ulik repoets pakke (kjør `just deploy-testpakke`)"
            )
            print("Pakkefil: DRIFT, ulik repoets")
        else:
            print("Pakkefil: identisk med repoets")

    # 2. Referanser.
    mangler = sorted(e for e in referert if e not in states and e not in definert)
    print(f"Referanser: {len(referert)} sjekket, {len(mangler)} manglende")
    for entitet in mangler:
        problemer.append(f"referanse finnes ikke på HA: {entitet}")
        print(f"  MANGLER  {entitet}")

    # 3. Test-sensorenes tilstand.
    ok = 0
    for entitet in sorted(definert):
        tilstand = states.get(entitet)
        if tilstand is None:
            problemer.append(f"test-sensor mangler på HA: {entitet}")
            print(f"  MANGLER  {entitet}")
            continue
        tilstand = tilstand.strip()
        if tilstand in DARLIGE_TILSTANDER:
            problemer.append(f"{entitet} står i {tilstand}")
            print(f"  {tilstand:<8} {entitet}")
        else:
            ok += 1
            print(f"  OK       {entitet} = {tilstand}")
    print(f"Test-sensorer: {ok}/{len(definert)} i grei tilstand")

    # 4. Samlesensoren skal si X/X, ikke bare finnes.
    samlet = (states.get(SAMLESENSOR) or "").strip()
    treff = SAMLEMONSTER.match(samlet)
    if not treff:
        problemer.append(f"{SAMLESENSOR} sier {samlet!r}, forventet «X/Y OK»")
        print(f"Samlet: uleselig ({samlet!r})")
    elif treff.group(1) != treff.group(2):
        problemer.append(f"{SAMLESENSOR} sier {samlet}, ikke alle kjernetestene er OK")
        print(f"Samlet: {samlet}")
    else:
        print(f"Samlet: {samlet}")

    if problemer:
        print()
        print(f"{len(problemer)} problem(er):")
        for problem in problemer:
            print(f"  - {problem}")
        return 1

    print()
    print("Testpakken er i takt med HA.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
