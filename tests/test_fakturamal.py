"""Veiledningen og issue-malen holdes i takt med fakturarapporten.

Rapporten bygges i fakturarapport.py, mens veiledningen som forklarer den og
malen den limes inn i er håndskrevne. Uten disse testene kan en seksjon få nytt
navn i rapporten mens veiledningen fortsatt forklarer den gamle.
"""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path

import pytest
from stromkalkulator import fakturarapport
from stromkalkulator.fakturarapport import OVERSKRIFT_BEREGNET_OG_FAKTURA, SEKSJONSOVERSKRIFTER

REPO = Path(__file__).resolve().parents[1]
VEILEDNING = REPO / "docs" / "fakturaer" / "verifiser-din-faktura.md"
BIDRA = REPO / "docs" / "fakturaer" / "bidra-med-faktura.md"
MALER = (
    REPO / ".github" / "ISSUE_TEMPLATE" / "faktura-verifisering.md",
    REPO / ".forgejo" / "issue_template" / "faktura-verifisering.md",
)


def _rapportstrenger() -> str:
    """Strengene rapportmodulen kan skrive, uten docstrings og kommentarer.

    En docstring som nevner et ord, betyr ikke at brukeren ser det i rapporten.
    """
    tre = ast.parse(inspect.getsource(fakturarapport))
    docstrings = {
        id(node.value)
        for node in ast.walk(tre)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
    }
    strenger = [
        node.value
        for node in ast.walk(tre)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]
    # Fet skrift er markdown rundt feltnavnet, ikke en del av det.
    return "\n".join(strenger).replace("**", "").casefold()


RAPPORTKILDE = _rapportstrenger()
KNAPPENAVN = json.loads((REPO / "custom_components" / "stromkalkulator" / "strings.json").read_text("utf-8"))[
    "entity"
]["button"]["lag_fakturarapport"]["name"]


def _seksjon(tekst: str, overskrift: str) -> str:
    """Teksten under en ##-overskrift, fram til neste ##-overskrift."""
    treff = re.search(rf"(?ms)^## {re.escape(overskrift)}\n(.*?)(?=^## |\Z)", tekst)
    assert treff, f"Fant ikke «## {overskrift}»"
    return treff.group(1)


def _gjennomgang() -> str:
    return _seksjon(VEILEDNING.read_text("utf-8"), "Rapporten seksjon for seksjon")


def test_github_og_forgejo_har_samme_mal() -> None:
    github, forgejo = (mal.read_text("utf-8") for mal in MALER)
    assert github == forgejo


def test_veiledningen_gaar_gjennom_rapportens_seksjoner_i_rekkefolge() -> None:
    overskrifter = tuple(re.findall(r"(?m)^### (.+)$", _gjennomgang()))
    assert overskrifter == SEKSJONSOVERSKRIFTER


def test_sitatene_i_veiledningen_finnes_i_rapporten() -> None:
    tekst = VEILEDNING.read_text("utf-8")
    sitater = re.findall(r"«([^»]+)»", tekst)
    assert sitater
    mangler = [sitat for sitat in sitater if sitat.casefold() not in RAPPORTKILDE]
    assert not mangler, f"Veiledningen siterer tekst rapporten ikke har: {mangler}"


def test_feltnavnene_i_gjennomgangen_finnes_i_rapporten() -> None:
    feltnavn = re.findall(r"\*\*([^*]+)\*\*", _gjennomgang())
    assert feltnavn
    mangler = [navn for navn in feltnavn if navn.casefold() not in RAPPORTKILDE]
    assert not mangler, f"Veiledningen nevner felt rapporten ikke har: {mangler}"


def test_linjene_i_fakturatabellen_finnes_i_rapporten() -> None:
    tabell = _seksjon(_gjennomgang().replace("### ", "## "), OVERSKRIFT_BEREGNET_OG_FAKTURA)
    rader = re.findall(r"(?m)^\| ([^|]+?) \|", tabell)
    linjer = [linje for rad in rader[1:] if not rad.startswith("---") for linje in rad.split(" eller ")]
    assert len(linjer) >= 6
    mangler = [linje for linje in linjer if f"| {linje.casefold()}" not in RAPPORTKILDE]
    assert not mangler, f"Tabellen i veiledningen har linjer rapporten ikke har: {mangler}"


@pytest.mark.parametrize(
    "dokument", [VEILEDNING, BIDRA, *MALER], ids=lambda sti: sti.parent.name + "/" + sti.name
)
def test_knappenavnet_er_det_brukeren_ser(dokument: Path) -> None:
    assert f"**{KNAPPENAVN}**" in dokument.read_text("utf-8")


@pytest.mark.parametrize("mal", MALER, ids=lambda sti: sti.parent.name)
def test_malen_ber_ikke_om_det_rapporten_alt_har(mal: Path) -> None:
    tekst = mal.read_text("utf-8")
    dupliserte = [overskrift for overskrift in SEKSJONSOVERSKRIFTER if f"## {overskrift}\n" in tekst]
    assert not dupliserte, f"Malen har egne seksjoner med rapportens navn: {dupliserte}"
    assert f"**{OVERSKRIFT_BEREGNET_OG_FAKTURA}**" in tekst


@pytest.mark.parametrize("mal", MALER, ids=lambda sti: sti.parent.name)
def test_malen_lenker_til_filer_som_finnes(mal: Path) -> None:
    stier = re.findall(
        r"https://github\.com/fredrik-lindseth/Stromkalkulator/blob/main/([^)\s#]+)", mal.read_text("utf-8")
    )
    assert stier
    for sti in stier:
        assert (REPO / sti).is_file(), sti
