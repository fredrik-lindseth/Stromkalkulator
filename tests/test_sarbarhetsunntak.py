"""Holder unntakene i osv-scanner.toml sanne.

Unntakene sier at sårbare pakker bare finnes i testmiljøet. Havner en av dem i
manifestet eller i ZIP-en, er det ikke lenger sant, og testen feiler. Utløpt
dato feiler ikke her: da teller sårbarhetene igjen i Scorecard, uten at en
release stopper av at kalenderen snudde.
"""

from __future__ import annotations

import ast
import datetime
import json
import re
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

import release_publish  # noqa: E402

UNNTAK = tomllib.loads((REPO / "osv-scanner.toml").read_text(encoding="utf-8"))
PAKKER = {post["name"] for post in UNNTAK["PackageOverrides"]}
# Pakker som importeres under et annet navn enn de installeres med.
IMPORTNAVN = {"pillow": "PIL", "pyjwt": "jwt", "pyopenssl": "OpenSSL"}
MODULER = {IMPORTNAVN.get(navn, navn) for navn in PAKKER}


def normaliser(navn: str) -> str:
    return re.sub(r"[-_.]+", "-", navn).lower()


def krav_med_unntak(krav: list[str]) -> set[str]:
    """Pakkene i en liste med krav, som `aiohttp>=3`, det er gjort unntak for."""
    navn = {normaliser(re.split(r"[^A-Za-z0-9._-]", post.strip(), maxsplit=1)[0]) for post in krav}
    return navn & PAKKER


def pakker_i_zip(sti: Path) -> set[str]:
    """Sårbare pakker som ligger i ZIP-en, eller som koden i den importerer.

    Integrasjonen må importere Home Assistant, som brukeren har fra før.
    """
    funn: set[str] = set()
    with zipfile.ZipFile(sti) as zipfil:
        for fil in zipfil.namelist():
            for del_ in fil.split("/"):
                stamme = re.split(r"-\d|\.", del_, maxsplit=1)[0]
                funn |= {stamme} & MODULER | {normaliser(stamme)} & PAKKER
            if fil.endswith(".py"):
                for node in ast.walk(ast.parse(zipfil.read(fil))):
                    if isinstance(node, ast.Import):
                        importert = {alias.name.split(".")[0] for alias in node.names}
                    elif isinstance(node, ast.ImportFrom) and node.level == 0:
                        importert = {str(node.module).split(".")[0]}
                    else:
                        continue
                    funn |= importert & (MODULER - {"homeassistant"})
    return funn


def test_hvert_unntak_gjelder_en_bestemt_versjon_og_har_grunn_og_utlop() -> None:
    assert set(UNNTAK) == {"PackageOverrides"}, "unntak per sårbarhet eller for alt skal ikke brukes"
    for post in UNNTAK["PackageOverrides"]:
        assert post["ecosystem"] == "PyPI"
        assert post["name"] and post["version"], "uten navn og versjon gjelder unntaket mer enn det sier"
        assert post["vulnerability"] == {"ignore": True}
        assert len(post["reason"]) > 20
        assert isinstance(post["effectiveUntil"], datetime.date)


def test_unntakene_gjelder_versjonene_som_er_last() -> None:
    las = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    laste = {(pakke["name"], pakke.get("version")) for pakke in las["package"]}
    foreldet = [
        (post["name"], post["version"])
        for post in UNNTAK["PackageOverrides"]
        if (post["name"], post["version"]) not in laste
    ]
    assert foreldet == [], "fjern unntakene, eller vurder den nye versjonen"


def test_ingen_unntatt_pakke_er_en_avhengighet() -> None:
    manifest = json.loads((REPO / release_publish.KOMPONENT / "manifest.json").read_text(encoding="utf-8"))
    prosjekt = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert krav_med_unntak(manifest["requirements"]) == set()
    assert krav_med_unntak(prosjekt.get("dependencies", [])) == set()
    assert "optional-dependencies" not in prosjekt


def test_ingen_unntatt_pakke_er_i_zipen(tmp_path: Path) -> None:
    git = release_publish.Git(REPO)
    mal = tmp_path / release_publish.ASSET_NAVN
    release_publish.bygg_zip(git, release_publish.full_sha(git, "HEAD"), mal)
    assert pakker_i_zip(mal) == set()


def test_vaktene_ser_et_brudd(tmp_path: Path) -> None:
    assert krav_med_unntak(["PyJWT==2.10.1", "noe-annet"]) == {"pyjwt"}
    for navn, innhold in (
        ("vendor/PIL/Image.py", ""),
        ("aiohttp/__init__.py", ""),
        ("aiohttp-3.11.11.dist-info/METADATA", ""),
        ("sensor.py", "def f():\n    from jwt import decode\n"),
        ("sensor.py", "import aiohttp.web\n"),
    ):
        sti = tmp_path / "brudd.zip"
        with zipfile.ZipFile(sti, "w") as zipfil:
            zipfil.writestr(navn, innhold)
        assert pakker_i_zip(sti), navn


@pytest.mark.parametrize("kode", ["from homeassistant.core import callback\n", "from .uv import x\n"])
def test_vaktene_godtar_home_assistant_og_egne_moduler(tmp_path: Path, kode: str) -> None:
    sti = tmp_path / "greit.zip"
    with zipfile.ZipFile(sti, "w") as zipfil:
        zipfil.writestr("sensor.py", kode)
    assert pakker_i_zip(sti) == set()
