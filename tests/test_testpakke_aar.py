"""Testpakkens satser og helligdager følger const.py over årsskiftet.

Pakken hadde terskelen og de bevegelige helligdagene for 2026 skrevet inn for
hånd. Fra 1. januar ville live-testen da vist FEIL for en integrasjon som
regnet riktig. Nå skrives de årsbundne linjene fra oppslagene i const.py av
`scripts/sjekk_testpakke.py --oppdater-aar`, og denne filen feiler når den
committede pakken er ute av takt: et tall som avviker fra oppslaget for samme
år, et ført år som mangler, eller helligdager som ikke dekker inneværende og
neste år.

Sammenligningen går mot de datostyrte oppslagene, ikke mot tabellene bak dem,
så den tåler at årstabellene i const.py organiseres om.
"""

from __future__ import annotations

import ast
import re
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml
from stromkalkulator import const

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from sjekk_testpakke import (  # noqa: E402
    AARSBUNDNE_NAVN,
    BEVEGELIGE_HELLIGDAGER,
    PAKKE,
    SATSNAVN,
    SET_LINJE,
    avvik_i_aarsbundne,
    oppdater_aarsbundne,
    sats_for_aar,
)

# En dato der const.py har ført satsene, så testene av selve vakten ikke
# avhenger av hva som er ført når de kjøres.
FAST_DAG = date(2026, 6, 15)


@pytest.fixture(scope="module")
def pakketekst() -> str:
    return PAKKE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def generert(pakketekst: str) -> str:
    """Pakken med de årsbundne linjene skrevet for `FAST_DAG`."""
    return oppdater_aarsbundne(pakketekst, const, FAST_DAG)


def _bytt_verdi(tekst: str, navn: str, ny: str) -> str:
    """Tekst der hver `{% set navn = ... %}` har fått verdien `ny`."""
    return SET_LINJE.sub(
        lambda t: f"{t['innrykk']}{{% set {navn} = {ny} %}}" if t["navn"] == navn else t[0],
        tekst,
    )


def _verdi(tekst: str, navn: str) -> object:
    treff = next(t for t in SET_LINJE.finditer(tekst) if t["navn"] == navn)
    return ast.literal_eval(treff["verdi"])


def test_committet_pakke_er_i_takt_med_const(pakketekst: str) -> None:
    """Feiler til `--oppdater-aar` er kjørt og committet.

    Det skjer når const.py har fått en sats pakken mangler, og når helligdagene
    ikke lenger dekker neste år.
    """
    avvik = avvik_i_aarsbundne(pakketekst, const, date.today())
    assert not avvik, (
        "testpakken er ute av takt med const.py. Kjør "
        "`uv run --with pyyaml python scripts/sjekk_testpakke.py --oppdater-aar` "
        "og legg pakken ut på nytt:\n" + "\n".join(avvik)
    )


def test_alle_aarsbundne_linjer_finnes_i_pakken(pakketekst: str) -> None:
    navn = {t["navn"] for t in SET_LINJE.finditer(pakketekst)}
    assert set(AARSBUNDNE_NAVN) <= navn


def test_ingen_aarstall_utenfor_de_genererte_linjene(pakketekst: str) -> None:
    """Et årstall i en template utenfor de genererte linjene eldes uten vakt."""
    linjer = [
        linje.strip()
        for linje in pakketekst.splitlines()
        if not linje.lstrip().startswith("#")
        and not SET_LINJE.fullmatch(linje)
        and re.search(r"\b20\d\d\b", linje)
        and "lovdata.no" not in linje
    ]
    assert not linjer, f"årstall skrevet inn for hånd: {linjer}"


def test_generert_pakke_parser_og_bestaar(generert: str) -> None:
    assert isinstance(yaml.safe_load(generert), dict)
    assert avvik_i_aarsbundne(generert, const, FAST_DAG) == []
    assert oppdater_aarsbundne(generert, const, FAST_DAG) == generert


@pytest.mark.parametrize("navn", SATSNAVN)
def test_generert_sats_er_oppslaget_for_aaret(generert: str, navn: str) -> None:
    satser = _verdi(generert, navn)
    assert isinstance(satser, dict)
    assert satser[FAST_DAG.year] == sats_for_aar(const, navn, FAST_DAG.year)


def test_terskelen_er_oppslaget_inkl_mva() -> None:
    """Pakken sammenligner strømstøtten inkl. mva i standardsonen."""
    dag = date(FAST_DAG.year, 1, 1)
    ventet = const.get_stromstotte_terskel_eks_mva_ved(dag) * (
        1 + const.get_mva_sats_ved(const.AVGIFTSSONE_STANDARD, dag)
    )
    assert sats_for_aar(const, "terskel_per_aar", FAST_DAG.year) == pytest.approx(ventet)


@pytest.mark.parametrize("navn", SATSNAVN)
def test_avvikende_sats_feller_vakten(generert: str, navn: str) -> None:
    satser = _verdi(generert, navn)
    assert isinstance(satser, dict)
    endret = {**satser, FAST_DAG.year: satser[FAST_DAG.year] + 0.0001}
    avvik = avvik_i_aarsbundne(_bytt_verdi(generert, navn, repr(endret)), const, FAST_DAG)
    assert any(f"{navn}: {FAST_DAG.year} er" in linje for linje in avvik), avvik


@pytest.mark.parametrize("navn", SATSNAVN)
def test_manglende_fort_aar_feller_vakten(generert: str, navn: str) -> None:
    avvik = avvik_i_aarsbundne(_bytt_verdi(generert, navn, "{}"), const, FAST_DAG)
    assert any(f"{navn}: {FAST_DAG.year} er ført" in linje for linje in avvik), avvik


def test_aar_som_ikke_er_fort_feller_vakten(generert: str) -> None:
    """Pakken skal ikke ha en sats const.py ikke har, altså ingen uvedtatte tall."""
    ufort = next(
        aar for aar in range(FAST_DAG.year, 2100) if sats_for_aar(const, "terskel_per_aar", aar) is None
    )
    satser = _verdi(generert, "terskel_per_aar")
    assert isinstance(satser, dict)
    endret = {**satser, ufort: satser[FAST_DAG.year]}
    avvik = avvik_i_aarsbundne(_bytt_verdi(generert, "terskel_per_aar", repr(endret)), const, FAST_DAG)
    assert any(f"{ufort} står i pakken" in linje for linje in avvik), avvik


def test_en_av_flere_linjer_ute_av_takt_feller_vakten(generert: str) -> None:
    """Hver template setter verdien selv, så hver forekomst sjekkes."""
    treff = [t for t in SET_LINJE.finditer(generert) if t["navn"] == "terskel_per_aar"]
    assert len(treff) > 1
    siste = treff[-1]
    endret = f"{generert[: siste.start()]}{siste['innrykk']}{{% set terskel_per_aar = {{}} %}}{generert[siste.end() :]}"
    assert avvik_i_aarsbundne(endret, const, FAST_DAG)


def test_helligdagene_dekker_inneverende_og_neste_aar(generert: str) -> None:
    dager = _verdi(generert, BEVEGELIGE_HELLIGDAGER)
    assert isinstance(dager, list)
    aar = {date.fromisoformat(dag).year for dag in dager}
    assert {FAST_DAG.year, FAST_DAG.year + 1} <= aar


@pytest.mark.parametrize("mangler", [FAST_DAG.year, FAST_DAG.year + 1])
def test_manglende_helligdagsaar_feller_vakten(generert: str, mangler: int) -> None:
    dager = _verdi(generert, BEVEGELIGE_HELLIGDAGER)
    assert isinstance(dager, list)
    uten = [dag for dag in dager if not dag.startswith(str(mangler))]
    avvik = avvik_i_aarsbundne(_bytt_verdi(generert, BEVEGELIGE_HELLIGDAGER, repr(uten)), const, FAST_DAG)
    assert f"{BEVEGELIGE_HELLIGDAGER} mangler {mangler}" in avvik


def test_feil_helligdag_feller_vakten(generert: str) -> None:
    dager = _verdi(generert, BEVEGELIGE_HELLIGDAGER)
    assert isinstance(dager, list)
    flyttet = [f"{FAST_DAG.year}-01-02", *dager[1:]]
    avvik = avvik_i_aarsbundne(_bytt_verdi(generert, BEVEGELIGE_HELLIGDAGER, repr(flyttet)), const, FAST_DAG)
    assert any(linje.startswith(f"{BEVEGELIGE_HELLIGDAGER}: {FAST_DAG.year} har") for linje in avvik), avvik


def test_helligdagene_er_de_avregningen_bruker(generert: str) -> None:
    """Pakken og avregningen skal være enige om hvilke dager som er natt."""
    dager = _verdi(generert, BEVEGELIGE_HELLIGDAGER)
    assert isinstance(dager, list)
    assert set(const._bevegelige_helligdager(FAST_DAG.year)) <= set(dager)
    assert _verdi(generert, "faste_helligdager") == list(const.HELLIGDAGER_FASTE)
