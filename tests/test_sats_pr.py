"""Tester for scripts/sats_pr.py.

Jobben skriver kode fra et eksternt datasett inn i grener og PR-er, så testene
dekker tre ting: hva som skjer med en gren og en PR i hver tilstand, at
PR-teksten har det kontrolløren trenger og ingenting fra datasettet slipper
rått inn, og at alt som ikke kan bli en PR havner i issue-flyten med grunnen.

git er ekte: et bart repo står for GitHub-remoten, og eieren redigerer
grenene fra en egen klone. gh er falsk og holder PR-ene i minnet. Skriveren er
falsk i tilstandstestene, så de prøver grenlogikken alene, og ekte i
prøvene med BKKs tariff for 2027, der den frosne BKK-oppføringen og
forslaget fra skrivertestene brukes. Ingen test går på nett.
"""

from __future__ import annotations

import copy
import importlib
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from tests.test_dso_skriver import BKK_2027 as BKK_2027_FORSLAG
from tests.test_dso_skriver import _med_frosset_bkk
from tests.test_satsforslag import KATALOG, UTSNITT

SCRIPTS = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sats_pr = importlib.import_module("sats_pr")
sjekk = importlib.import_module("sjekk_mot_fri_nettleie")
satsforslag = importlib.import_module("satsforslag")

DSO = sats_pr.DSO_RELATIV
SHA_A = "a" * 40
SHA_B = "b" * 40
I_DAG = date(2026, 12, 7)

DSO_TEKST = """\
DSO_LIST = {
    "elvia": {
        "name": "Elvia",
        "energiledd_dag_eks_mva": 0.3,
    },
    "bkk": {
        "name": "BKK",
        "url": "https://www.bkk.no/nettleiepriser/priser-privatkunder",
        "energiledd_dag_eks_mva": 0.2877,
    },
}
"""

TEST_KATALOG = {
    "elvia": {"name": "Elvia", "energiledd_dag_eks_mva": 0.3},
    "bkk": {
        "name": "BKK",
        "url": "https://www.bkk.no/nettleiepriser/priser-privatkunder",
        "energiledd_dag_eks_mva": 0.2877,
    },
}


def _forslag(
    ny: float = 0.3968,
    *,
    dso_id: str = "bkk",
    gyldig_fra: str = "2027-01-01",
    endring: str = "ny_versjon",
    sha: str = SHA_A,
    tariff_sti: list[Any] | None = None,
) -> dict[str, Any]:
    return {
        "dso_id": dso_id,
        "slug": "bkk",
        "fri_nettleie_sha": sha,
        "gyldig_fra": gyldig_fra,
        "gyldig_til": None,
        "tariff_sti": tariff_sti or [],
        "endring": endring,
        "tidsregel": None,
        "sist_oppdatert": "2026-12-01",
        "kilder": ["https://www.bkk.no/nettleiepriser/priser-privatkunder"],
        "felt": [
            {
                "sti": [*(tariff_sti or []), "energiledd_dag_eks_mva"],
                "kundegruppe": "husholdning",
                "gammel": 0.2877,
                "ny": ny,
                "raaverdi": round(ny * 100, 4),
                "raaenhet": "øre/kWh",
                "omregning": "øre/kWh til kr/kWh",
                "omregnet": False,
                "mva_sats": None,
                "merknad": None,
                "gammel_er_standard": False,
            }
        ],
    }


def _data(*forslag: dict[str, Any], **ekstra: Any) -> dict[str, Any]:
    return {
        "dato": "2026-12-07",
        "forslag": list(forslag),
        "ikke_forslag": [],
        "ufullstendig": [],
        "avviste_filer": [],
        "ugyldige_filnavn": 0,
        **ekstra,
    }


# ---------------------------------------------------------------------------
# git og gh


@pytest.fixture(autouse=True)
def isoler_git_miljo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Testrepoene skal ikke se repoet som kjører hooken, eller brukerens git-oppsett."""
    lokale = subprocess.run(
        ["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    for navn in lokale:
        monkeypatch.delenv(navn, raising=False)
    tom = tmp_path / ".gitconfig-tom"
    tom.write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tom))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", str(tom))
    for navn, verdi in {
        "GIT_AUTHOR_NAME": "Eier",
        "GIT_AUTHOR_EMAIL": "eier@example.invalid",
        "GIT_COMMITTER_NAME": "Eier",
        "GIT_COMMITTER_EMAIL": "eier@example.invalid",
    }.items():
        monkeypatch.setenv(navn, verdi)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)


def _git(rot: Path, *argv: str) -> str:
    return subprocess.run(
        ["git", "-C", str(rot), *argv], capture_output=True, encoding="utf-8", check=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path]:
    """(arbeidsrepoet jobben kjører i, det bare repoet som står for GitHub)."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    arbeid = tmp_path / "arbeid"
    (arbeid / "custom_components" / "stromkalkulator").mkdir(parents=True)
    (arbeid / DSO).write_text(DSO_TEKST, encoding="utf-8")
    (arbeid / "README.md").write_text("repo\n")
    _git(arbeid, "init", "-q", "-b", "main")
    _git(arbeid, "add", "-A")
    _git(arbeid, "commit", "-q", "-m", "start")
    _git(arbeid, "remote", "add", "origin", str(origin))
    _git(arbeid, "push", "-q", "origin", "main")
    return arbeid, origin


def _fjernhode(origin: Path, gren: str) -> str | None:
    svar = subprocess.run(
        ["git", "-C", str(origin), "rev-parse", "--verify", f"refs/heads/{gren}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return svar.stdout.strip() if svar.returncode == 0 else None


def _fil_paa_gren(origin: Path, gren: str) -> str:
    return _git(origin, "show", f"refs/heads/{gren}:{DSO}")


def _flytt_main(arbeid: Path, gammel: str = "0.3", ny: str = "0.31") -> None:
    """En annen endring i dso.py lander på main."""
    sti = arbeid / DSO
    sti.write_text(sti.read_text(encoding="utf-8").replace(f": {gammel},", f": {ny},", 1), encoding="utf-8")
    _git(arbeid, "commit", "-q", "-am", "Elvia")
    _git(arbeid, "push", "-q", "origin", "main")


def _eier_redigerer(tmp_path: Path, origin: Path, gren: str, endre, navn: str = "eier") -> str:
    """Eieren sjekker ut grenen i sin egen klone, endrer dso.py og pusher."""
    klone = tmp_path / navn
    if not klone.exists():
        _git(tmp_path, "clone", "-q", str(origin), str(klone))
    _git(klone, "fetch", "-q", "origin")
    _git(klone, "checkout", "-q", "-B", gren, f"origin/{gren}")
    sti = klone / DSO
    sti.write_text(endre(sti.read_text(encoding="utf-8")), encoding="utf-8")
    _git(klone, "commit", "-q", "-am", "Kontrollert mot prislisten")
    _git(klone, "push", "-q", "origin", gren)
    return _git(klone, "rev-parse", "HEAD")


def _kontrollert(tekst: str) -> str:
    kilde = re.search(r'( +)"kilde": "[^"]*",\n', tekst)
    assert kilde, tekst
    innrykk = kilde.group(1)
    return tekst.replace(
        kilde.group(0),
        f'{innrykk}"kilde": "https://www.bkk.no/nettleiepriser/priser-privatkunder",\n'
        f'{innrykk}"kontrollert": "2026-12-10",\n',
    )


class FalskGh:
    """PR-ene i minnet. headRefOid for åpne PR-er leses fra det bare repoet, som hos GitHub."""

    def __init__(self, origin: Path, *, bare_les: bool = False) -> None:
        self.origin = origin
        self.bare_les = bare_les
        self.prer: list[dict[str, Any]] = []
        self.kall: list[tuple[str, Any]] = []

    def _skriver(self, hva: str, *argv: Any) -> None:
        if self.bare_les:
            raise sats_pr.Feil(f"tørrkjøringen forsøkte å skrive: {hva}")
        self.kall.append((hva, argv))

    def _pr(self, nummer: int) -> dict[str, Any]:
        return next(p for p in self.prer if p["number"] == nummer)

    def pr_liste(self) -> list[dict[str, Any]]:
        for p in self.prer:
            if p["state"] == "OPEN" and not p.get("isCrossRepository"):
                p["headRefOid"] = _fjernhode(self.origin, p["headRefName"])
        return copy.deepcopy(self.prer)

    def opprett(self, gren: str, base: str, tittel: str, tekst: str, *, utkast: bool) -> int:
        self._skriver("opprett", gren, base)
        nummer = 100 + len(self.prer)
        self.prer.append(
            {
                "number": nummer,
                "state": "OPEN",
                "headRefName": gren,
                "headRefOid": _fjernhode(self.origin, gren),
                "isCrossRepository": False,
                "createdAt": "2026-12-07T06:00:00Z",
                "labels": [{"name": sats_pr.ETIKETT}],
                "isDraft": utkast,
                "title": tittel,
                "body": tekst,
                "kommentarer": [],
            }
        )
        return nummer

    def rediger(self, nummer: int, tittel: str, tekst: str) -> None:
        self._skriver("rediger", nummer)
        self._pr(nummer).update(title=tittel, body=tekst)

    def kommenter(self, nummer: int, tekst: str) -> None:
        self._skriver("kommenter", nummer)
        self._pr(nummer)["kommentarer"].append(tekst)

    def lukk(self, nummer: int, tekst: str) -> None:
        self._skriver("lukk", nummer)
        pr = self._pr(nummer)
        pr["kommentarer"].append(tekst)
        pr["headRefOid"] = _fjernhode(self.origin, pr["headRefName"])
        pr["state"] = "CLOSED"

    def etikett(self, nummer: int, etikett: str) -> None:
        self._skriver("etikett", nummer, etikett)
        self._pr(nummer)["labels"].append({"name": etikett})

    def skrivekall(self, hva: str | None = None) -> list[tuple[str, Any]]:
        return [k for k in self.kall if hva is None or k[0] == hva]


def falsk_skriver(forslag: list[dict[str, Any]], dso_id: str, tekst: str) -> Any:
    """Setter inn en versjon etter BKKs energiledd, slik skriveren gjør med en ny versjon."""
    f = forslag[0]
    anker = '        "energiledd_dag_eks_mva": 0.2877,\n'
    blokk = (
        '        "tariffversjoner": [\n'
        "            {\n"
        f'                "gyldig_fra": "{f["gyldig_fra"]}",\n'
        '                "kilde": "",\n'
        f'                "forslag_fra": "fri-nettleie:{f["slug"]}@{f["fri_nettleie_sha"]}",\n'
        f'                "energiledd_dag_eks_mva": {f["felt"][0]["ny"]},\n'
        "            },\n"
        "        ],\n"
    )
    assert anker in tekst
    rapport = {"forslag": [{"videreført": [], "merknader": []}], "merknader": [], "diff": "diff"}
    return sats_pr.Skriveutfall(tekst.replace(anker, anker + blokk, 1), rapport, 0)


def _jobb(arbeid: Path, gh: FalskGh, **endret: Any) -> Any:
    oppsett = {
        "git": sats_pr.Git(arbeid),
        "gh": gh,
        "skriver": falsk_skriver,
        "rundtur": lambda *a: [],
        "dso_list": TEST_KATALOG,
        "repo": "eier/repo",
        "mappe": arbeid,
        "i_dag": I_DAG,
        "eier": "eier",
    }
    oppsett.update(endret)
    return sats_pr.Satsjobb(**oppsett)


@pytest.fixture
def gh(repo: tuple[Path, Path]) -> FalskGh:
    return FalskGh(repo[1])


GREN = "satser/bkk/2027-01-01"


# ---------------------------------------------------------------------------
# Grenene og PR-ene


class TestNyPr:
    def test_pr_opprettes_naar_ingen_finnes(self, repo, gh):
        arbeid, origin = repo
        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))

        hode = _fjernhode(origin, GREN)
        assert hode is not None
        assert [g.handling for g in utfall.grupper] == ["opprett"]
        (pr,) = gh.prer
        assert pr["headRefName"] == GREN and pr["state"] == "OPEN"
        assert pr["title"] == "Ny tariff for BKK fra 2027-01-01"
        assert {"name": "satser"} in pr["labels"]
        assert pr["isDraft"] is False
        assert utfall.dekket == ["bkk"]
        assert utfall.til_issue == []

    def test_jobbens_commit_rorer_bare_dso_py_og_har_markorene(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        hode = _fjernhode(origin, GREN)
        assert _git(origin, "diff-tree", "-r", "--name-only", "--no-commit-id", "main", hode).split() == [DSO]
        assert _git(origin, "rev-parse", f"{hode}^") == _git(origin, "rev-parse", "main")
        markorer = sats_pr.les_markorer(_git(origin, "log", "-1", "--format=%B", hode))
        assert markorer[sats_pr.MARKOR_AVTRYKK] == sats_pr.avtrykk([_forslag()])
        assert markorer[sats_pr.MARKOR_SHA] == SHA_A
        assert markorer[sats_pr.MARKOR_DSO] == _git(origin, "rev-parse", f"{hode}:{DSO}")

    def test_commit_som_rorer_annen_fil_stopper_gruppen(self, repo, gh, monkeypatch):
        arbeid, origin = repo
        git = sats_pr.Git(arbeid)
        ekte = git.endrede_filer
        monkeypatch.setattr(git, "endrede_filer", lambda a, b: [*ekte(a, b), "README.md"])
        utfall = _jobb(arbeid, gh, git=git).kjor(_data(_forslag()))
        assert _fjernhode(origin, GREN) is None
        assert gh.prer == []
        assert any("bare" in r["grunn"] and DSO in r["grunn"] for r in utfall.til_issue)
        assert utfall.dekket == []

    def test_retting_i_en_versjon_er_ikke_utkast(self, repo, gh):
        """Skriveren fjerner kontrolldatoen, så valideringen holder PR-en rød. Utkast trengs ikke."""
        arbeid, _ = repo
        f = _forslag(endring="retting", gyldig_fra="2027-01-01", tariff_sti=["tariffversjoner", 0])
        _jobb(arbeid, gh).kjor(_data(f))
        (pr,) = gh.prer
        assert pr["isDraft"] is False

    def test_retting_aapnes_som_utkast(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(endring="retting", gyldig_fra="2026-01-01")))
        (pr,) = gh.prer
        assert pr["isDraft"] is True
        assert pr["title"] == "Retting av satsene til BKK (tariff fra 2026-01-01)"

    def test_ett_nettselskap_to_datoer_gir_to_grener(self, repo, gh):
        arbeid, origin = repo
        utfall = _jobb(arbeid, gh).kjor(
            _data(_forslag(), _forslag(0.4, gyldig_fra="2027-07-01")),
        )
        assert sorted(g.gren for g in utfall.grupper) == [GREN, "satser/bkk/2027-07-01"]
        assert _fjernhode(origin, "satser/bkk/2027-07-01") is not None
        assert len(gh.prer) == 2


class TestOmkjoring:
    def test_likt_tre_rores_ikke(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        hode = _fjernhode(origin, GREN)
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["uendret"]
        assert _fjernhode(origin, GREN) == hode
        assert gh.skrivekall() == []
        assert utfall.dekket == ["bkk"]

    def test_ny_commit_i_fri_nettleie_med_samme_tall_rorer_ikke_grenen(self, repo, gh):
        """Kilden i versjonen beholder commiten fra forrige gang, ellers ville hver uke gitt en push."""
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(sha=SHA_A)))
        hode = _fjernhode(origin, GREN)
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(sha=SHA_B)))
        assert [g.handling for g in utfall.grupper] == ["uendret"]
        assert _fjernhode(origin, GREN) == hode
        assert SHA_A in _fil_paa_gren(origin, GREN)

    def test_pr_oppdateres_naar_forslaget_endrer_seg(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(0.3968)))
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(0.4001, sha=SHA_B)))
        assert [g.handling for g in utfall.grupper] == ["oppdater"]
        tekst = _fil_paa_gren(origin, GREN)
        assert "0.4001" in tekst and "0.3968" not in tekst
        assert SHA_B in tekst
        assert [k[0] for k in gh.skrivekall()] == ["rediger", "kommenter"]
        (pr,) = gh.prer
        assert "0.4001" in pr["body"]
        assert "Kryssene i sjekklisten er tatt bort" in pr["kommentarer"][-1]

    def test_main_som_flytter_seg_gir_ny_gren_fra_main(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _flytt_main(arbeid)

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["oppdater"]
        hode = _fjernhode(origin, GREN)
        assert _git(origin, "rev-parse", f"{hode}^") == _git(origin, "rev-parse", "main")
        assert '"energiledd_dag_eks_mva": 0.31,' in _fil_paa_gren(origin, GREN)

    def test_pr_lukkes_naar_forslaget_er_borte(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))

        utfall = _jobb(arbeid, gh).kjor(_data())
        (pr,) = gh.prer
        assert pr["state"] == "CLOSED"
        assert "Lukker automatisk" in pr["kommentarer"][-1]
        assert _fjernhode(origin, GREN) is None
        assert [r["gren"] for r in utfall.lukket] == [GREN]

    def test_pr_lukkes_ikke_naar_nettselskapet_ikke_ble_kontrollert(self, repo, gh):
        """Et hull i kontrollen kan være grunnen til at forslaget mangler."""
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))

        hull = [
            {"dso_id": "bkk", "felt": "henting", "signatur": "404", "grunn": "vakten fikk ikke kontrollert"}
        ]
        utfall = _jobb(arbeid, gh).kjor(_data(ufullstendig=hull))
        assert gh.prer[0]["state"] == "OPEN"
        assert _fjernhode(origin, GREN) is not None
        assert utfall.beholdt and utfall.lukket == []

    def test_filter_lukker_bare_innenfor_filteret(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _jobb(arbeid, gh).kjor(_data(), {"elvia"})
        assert gh.prer[0]["state"] == "OPEN"

    def test_pr_fra_en_fork_med_samme_grennavn_rores_ikke(self, repo, gh):
        arbeid, _ = repo
        gh.prer.append(
            {
                "number": 7,
                "state": "OPEN",
                "headRefName": GREN,
                "headRefOid": "c" * 40,
                "isCrossRepository": True,
                "createdAt": "2026-01-01T00:00:00Z",
                "labels": [],
                "kommentarer": [],
            }
        )
        utfall = _jobb(arbeid, gh).kjor(_data())
        assert gh.skrivekall() == []
        assert utfall.lukket == [] and utfall.eskalert == []


class TestEierensArbeid:
    def test_kontrollert_baeres_med_naar_main_flytter_seg(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _eier_redigerer(tmp_path, origin, GREN, _kontrollert)
        _flytt_main(arbeid)

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(sha=SHA_B)))
        assert [g.handling for g in utfall.grupper] == ["flytt"]
        tekst = _fil_paa_gren(origin, GREN)
        assert '"kontrollert": "2026-12-10",' in tekst
        assert '"energiledd_dag_eks_mva": 0.31,' in tekst, "main sin endring skal være med"
        assert '"kilde": "https://www.bkk.no/nettleiepriser/priser-privatkunder",' in tekst, (
            "eierens kilde skal stå"
        )
        assert f'"forslag_fra": "fri-nettleie:bkk@{SHA_A}",' in tekst, "robotens referanse skal stå"
        hode = _fjernhode(origin, GREN)
        assert _git(origin, "log", "-1", "--format=%s", hode) == "Kontrollert mot prislisten"
        robot = _git(origin, "rev-parse", f"{hode}^")
        assert _git(origin, "rev-parse", f"{robot}^") == _git(origin, "rev-parse", "main")
        assert utfall.dekket == ["bkk"]

    def test_eierens_gren_rores_ikke_naar_ingenting_er_endret(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        eiers = _eier_redigerer(tmp_path, origin, GREN, _kontrollert)
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["uendret"]
        assert _fjernhode(origin, GREN) == eiers
        assert gh.skrivekall() == []

    def test_kontrollert_nullstilles_naar_tallene_endrer_seg(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(0.3968)))
        eiers = _eier_redigerer(tmp_path, origin, GREN, _kontrollert)

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(0.4001)))
        assert [g.handling for g in utfall.grupper] == ["nullstill"]
        tekst = _fil_paa_gren(origin, GREN)
        assert "kontrollert" not in tekst
        assert "0.4001" in tekst
        (pr,) = gh.prer
        assert eiers in pr["kommentarer"][-1]
        assert "kontrollen må gjøres på nytt" in pr["kommentarer"][-1]

    def test_eierens_endring_i_jobbens_commit_rores_ikke(self, repo, gh, tmp_path):
        """En amend kan ikke skilles fra jobbens arbeid, så grenen står til tallene endrer seg."""
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        klone = tmp_path / "eier"
        _git(tmp_path, "clone", "-q", str(origin), str(klone))
        _git(klone, "checkout", "-q", "-B", GREN, f"origin/{GREN}")
        (klone / DSO).write_text(_kontrollert((klone / DSO).read_text(encoding="utf-8")), encoding="utf-8")
        _git(klone, "commit", "-q", "-a", "--amend", "--no-edit")
        _git(klone, "push", "-q", "-f", "origin", GREN)
        amend = _git(klone, "rev-parse", "HEAD")
        _flytt_main(arbeid)

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["uendret"]
        assert _fjernhode(origin, GREN) == amend

    def test_konflikt_ved_flytting_lar_grenen_staa(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        # Eieren og main endrer samme linje.
        eiers = _eier_redigerer(
            tmp_path, origin, GREN, lambda t: t.replace('"name": "BKK"', '"name": "BKK AS"')
        )
        sti = arbeid / DSO
        sti.write_text(sti.read_text().replace('"name": "BKK"', '"name": "BKK Nett"'))
        _git(arbeid, "commit", "-q", "-am", "BKK-navn")
        _git(arbeid, "push", "-q", "origin", "main")

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["flytt_konflikt"]
        assert _fjernhode(origin, GREN) == eiers
        assert utfall.dekket == ["bkk"], "PR-en står åpen, eieren ser konflikten der"
        assert not _git(arbeid, "worktree", "list").count("sats-pr-plukk")

    def test_eierens_gren_lukkes_ikke_naar_forslaget_er_borte(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _eier_redigerer(tmp_path, origin, GREN, _kontrollert)

        utfall = _jobb(arbeid, gh).kjor(_data())
        assert gh.prer[0]["state"] == "OPEN"
        assert utfall.beholdt[0]["grunn"] == "eieren har endret grenen"

    def test_pr_lukket_av_eieren_aapnes_ikke_igjen(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        gh.lukk(gh.prer[0]["number"], "nei")
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["avvist_av_eier"]
        assert gh.skrivekall() == []
        assert utfall.dekket == []
        assert any(
            "lukket uten merge" in r["grunn"] and "KJENTE_AVVIK" in r["grunn"] for r in utfall.til_issue
        )

    def test_lukket_pr_med_nye_tall_gir_ny_pr(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(0.3968)))
        gh.lukk(gh.prer[0]["number"], "nei")

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(0.4001)))
        assert [g.handling for g in utfall.grupper] == ["oppdater"]
        assert [p["state"] for p in gh.prer] == ["CLOSED", "OPEN"]


class TestTorrkjoring:
    def test_torrkjoring_med_github_skriver_ingenting(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        hode = _fjernhode(origin, GREN)
        lesende = FalskGh(origin, bare_les=True)
        lesende.prer = gh.prer

        utfall = _jobb(arbeid, lesende, torrkjoring=True).kjor(_data(_forslag(0.4001)))
        assert [g.handling for g in utfall.grupper] == ["oppdater"]
        assert _fjernhode(origin, GREN) == hode
        assert "0.4001" in utfall.grupper[0].tekst

    def test_torrkjoring_lukker_ikke(self, repo, gh):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        lesende = FalskGh(origin, bare_les=True)
        lesende.prer = gh.prer
        utfall = _jobb(arbeid, lesende, torrkjoring=True).kjor(_data())
        assert [r["gren"] for r in utfall.lukket] == [GREN]
        assert gh.prer[0]["state"] == "OPEN"
        assert _fjernhode(origin, GREN) is not None


class TestEskalering:
    def test_aapen_sats_pr_eskaleres_etter_grensen(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        gh.prer[0]["createdAt"] = "2026-11-10T06:00:00Z"

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert utfall.eskalert == [gh.prer[0]["number"]]
        assert {"name": "pris-drift-eskalert"} in gh.prer[0]["labels"]
        assert gh.prer[0]["kommentarer"][-1].startswith("@eier sats-PR-en har stått åpen i 27 dager")

        gh.kall.clear()
        igjen = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert igjen.eskalert == [] and gh.skrivekall() == []

    def test_ny_pr_eskaleres_ikke(self, repo, gh):
        arbeid, _ = repo
        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert utfall.eskalert == []


class TestTilIssue:
    def test_for_haand_og_avvist_gaar_til_issue(self, repo, gh):
        arbeid, origin = repo

        def avviser(forslag, dso_id, tekst):
            kode = 3 if forslag[0]["gyldig_fra"] == "2027-01-01" else 1
            return sats_pr.Skriveutfall(
                None, {}, kode, "bkk 2027-01-01: forslaget endrer antall kapasitetstrinn"
            )

        utfall = _jobb(arbeid, gh, skriver=avviser).kjor(_data(_forslag(), _forslag(gyldig_fra="2027-07-01")))
        felt = sorted(r["felt"] for r in utfall.til_issue)
        assert felt == ["for hånd", "skriveren"]
        assert any("må føres inn for hånd" in r["grunn"] for r in utfall.til_issue)
        assert gh.prer == [] and _fjernhode(origin, GREN) is None
        assert utfall.dekket == []

    def test_rundtur_som_ikke_gaar_opp_gaar_til_issue(self, repo, gh):
        arbeid, _ = repo
        utfall = _jobb(arbeid, gh, rundtur=lambda *a: [_forslag()]).kjor(_data(_forslag()))
        assert [r["felt"] for r in utfall.til_issue] == ["rundtur"]
        assert gh.prer == []

    def test_rader_fra_satsforslag_gaar_til_issue_og_hindrer_dekning(self, repo, gh):
        arbeid, _ = repo
        data = _data(
            _forslag(),
            ikke_forslag=[
                {"dso_id": "bkk", "felt": "metode", "signatur": "x", "grunn": "fastledd-metoden avviker"}
            ],
            avviste_filer=[{"slug": "elvia", "feil": ["kilder[0]: er ikke en ren http(s)-adresse"]}],
        )
        utfall = _jobb(arbeid, gh).kjor(data)
        assert len(gh.prer) == 1, "energileddet blir PR selv om metoden går til issue"
        assert utfall.dekket == []
        grunner = [r["grunn"] for r in utfall.til_issue]
        assert "fastledd-metoden avviker" in grunner
        assert "filen elvia.yml i fri-nettleie er avvist" in grunner

    def test_issue_teksten_har_grunnene(self):
        utfall = sats_pr.Utfall(aktiv=True, torrkjoring=False)
        utfall.til_issue = [
            {"dso_id": "bkk", "felt": "for hånd", "grunn": "må føres inn for hånd: [x](y) @noen"}
        ]
        tekst = sats_pr.issue_tekst(utfall)
        assert "`bkk`" in tekst and "må føres inn for hånd" in tekst
        assert "@noen" not in tekst and "](" not in tekst

    def test_base_utenfor_main_stopper(self, repo, gh):
        arbeid, _ = repo
        _git(arbeid, "checkout", "-q", "-b", "sidegren")
        (arbeid / "README.md").write_text("annet\n")
        _git(arbeid, "commit", "-q", "-am", "side")
        with pytest.raises(sats_pr.Feil, match="ligger ikke på main"):
            _jobb(arbeid, gh).kjor(_data(_forslag()))


class TestVurder:
    """Tabellen i docstringen, én rad om gangen."""

    ROBOT = sats_pr.Robotcommit("r" * 40, "avtrykk", SHA_A, ren=True)

    @staticmethod
    def _tilstand(**endret: Any) -> Any:
        grunn = {
            "hode": "r" * 40,
            "robot": TestVurder.ROBOT,
            "eier_etter": False,
            "aapen_pr": {"number": 1},
            "avvist_av_eier": False,
        }
        return sats_pr.Grentilstand(**{**grunn, **endret})

    @pytest.mark.parametrize(
        ("tilstand", "avtrykk", "robot_dso", "forventet"),
        [
            ({"hode": None, "robot": None}, "avtrykk", None, "opprett"),
            ({"robot": None}, "avtrykk", None, "eier_har_skrevet_om"),
            ({}, "avtrykk", "a", "uendret"),
            ({}, "avtrykk", "gammel", "oppdater"),
            ({}, "annet", "a", "oppdater"),
            ({"eier_etter": True}, "avtrykk", "a", "uendret"),
            ({"eier_etter": True}, "avtrykk", "gammel", "flytt"),
            ({"eier_etter": True}, "annet", "a", "nullstill"),
            (
                {"robot": sats_pr.Robotcommit("r" * 40, "avtrykk", SHA_A, ren=False)},
                "avtrykk",
                "gammel",
                "uendret",
            ),
            (
                {"robot": sats_pr.Robotcommit("r" * 40, "avtrykk", SHA_A, ren=False)},
                "annet",
                "a",
                "nullstill",
            ),
            ({"aapen_pr": None, "avvist_av_eier": True}, "avtrykk", "a", "avvist_av_eier"),
            ({"aapen_pr": None, "avvist_av_eier": True}, "annet", "a", "oppdater"),
        ],
    )
    def test_handling(self, tilstand, avtrykk, robot_dso, forventet):
        assert sats_pr.vurder(self._tilstand(**tilstand), avtrykk, robot_dso, "a") == forventet


class TestAvtrykk:
    def test_avtrykket_avhenger_bare_av_tallene(self):
        a = _forslag(sha=SHA_A)
        b = {**_forslag(sha=SHA_B), "sist_oppdatert": "2027-01-01", "kilder": [], "tidsregel": {"x": 1}}
        assert sats_pr.avtrykk([a]) == sats_pr.avtrykk([b])
        assert sats_pr.avtrykk([a]) != sats_pr.avtrykk([_forslag(0.4)])
        assert sats_pr.avtrykk([a]) != sats_pr.avtrykk([_forslag(endring="retting")])

    @pytest.mark.parametrize(
        ("dso_id", "dato"), [("bkk;rm", "2027-01-01"), ("bkk", "2027-1-1"), ("BKK", "2027-01-01")]
    )
    def test_grennavn_avviser_alt_utenom_moenstrene(self, dso_id, dato):
        with pytest.raises(sats_pr.Feil):
            sats_pr.grennavn(dso_id, dato)


# ---------------------------------------------------------------------------
# PR-teksten


def _bkk_oppforing() -> dict[str, Any]:
    """BKK slik den frosne blokken har den, lest uten å kjøre dso.py."""
    katalog = importlib.import_module("dso_skriver").Katalog.les(_med_frosset_bkk()).data
    return katalog["bkk"]


@pytest.fixture(scope="module")
def bkk_2027() -> tuple[Any, dict[str, Any], str]:
    """Det ekte BKK-forslaget skrevet av den ekte skriveren inn i dso.py med frosset BKK."""
    gruppe = sats_pr.grupper(BKK_2027_FORSLAG)[0]
    tekst = _med_frosset_bkk()
    skrevet = sats_pr.SkriverCli()(list(gruppe.forslag), "bkk", tekst)
    assert skrevet.kode == 0, skrevet.melding
    return gruppe, skrevet.rapport, sats_pr.pr_tekst(gruppe, skrevet.rapport, _bkk_oppforing())


def _uten_kode(tekst: str) -> str:
    """Teksten med kodespenn tatt ut. Det som er igjen, er det GitHub kan gjøre lenker og nevninger av."""
    return re.sub(r"`[^`\n]*`", "", tekst)


class TestPrTekst:
    def test_tabellen_har_gammel_og_ny_verdi_per_felt(self, bkk_2027):
        _, _, tekst = bkk_2027
        assert "| Energiledd dag, kr/kWh eks. mva | 0.2877 | 0.3968 | 39.68 øre/kWh |  |" in tekst
        assert (
            "| Kapasitetstrinn 1 (til 2 kW), kr/mnd inkl. mva | 155 | 200 | 1920 kr/år eks. mva | ja |"
            in tekst
        )
        assert "| Kapasitetstrinn 10 (over 100 kW), kr/mnd inkl. mva | 6900 | 9000 |" in tekst
        assert "| Dagtariff fra kl. | 6 (standard) | 8 | time 8 |  |" in tekst
        assert (
            tekst.index("Dagtariff fra kl.")
            < tekst.index("Dagtariff til kl.")
            < tekst.index("Energiledd dag")
        )

    def test_endringen_og_kontrollporten_er_forklart(self, bkk_2027):
        _, _, tekst = bkk_2027
        assert "ny tariff for BKK i fri-nettleie, gyldig fra 2027-01-01" in tekst
        assert "ny tariffversjon" in tekst
        assert "PR-en er rød til satsene er kontrollert" in tekst
        assert "ikke at jobben har feilet" in tekst
        assert "`kilde` er https-adressen til nettselskapets egen prisliste" in tekst
        assert "`forslag_fra`" in tekst

    def test_ny_versjon_fra_ekte_skriver_har_robotreferansen_i_forslag_fra(self, bkk_2027):
        gruppe, rapport, _ = bkk_2027
        (rad,) = rapport["forslag"]
        assert rad["forslag_fra"] == f"fri-nettleie:bkk@{gruppe.sha}"
        assert rad["kilde"] == ""

    def test_lenker_til_prissiden_og_fri_nettleie_paa_commiten(self, bkk_2027):
        gruppe, _, tekst = bkk_2027
        assert "[Prissiden til BKK](https://www.bkk.no/nettleiepriser/priser-privatkunder)" in tekst
        assert f"https://github.com/kraftsystemet/fri-nettleie/blob/{gruppe.sha}/tariffer/bkk.yml" in tekst
        assert "sist oppdatert 2026-12-01" in tekst

    def test_merknadene_fra_skriveren_staar_ordrett(self, bkk_2027):
        _, rapport, tekst = bkk_2027
        merknad = importlib.import_module("dso_skriver").MERKNAD_HELLIGDAGER
        assert rapport["merknader"] == [merknad]
        assert f"- {sats_pr.trygg_tekst(merknad)}" in tekst
        assert sats_pr.trygg_tekst(merknad).replace("\\", "") == merknad

    def test_merknad_om_oerepresisjon_staar_ordrett(self):
        merknad = (
            "Katalogen har hele kroner her, og forslaget er eksakt omregnet med øre. "
            "Prislisten avgjør hvordan beløpet skal stå."
        )
        gruppe = sats_pr.grupper(_data(_forslag()))[0]
        tekst = sats_pr.pr_tekst(gruppe, {"merknader": [merknad]}, TEST_KATALOG["bkk"])
        assert f"- {merknad}" in tekst

    def test_sjekklisten_har_kontrollen(self, bkk_2027):
        _, _, tekst = bkk_2027
        for punkt in (
            "- [ ] Tallene i tabellen stemmer med prislisten.",
            "- [ ] Prislisten gjelder fra 2027-01-01.",
            "- [ ] Dag er fra 08 til 20, og helg og helligdager er natt.",
            "- [ ] `helligdager_ekstra` er bekreftet for den nye perioden, eller fjernet.",
            "- [ ] `kontrollert` er satt til datoen du kontrollerte, og `kilde` er https-adressen til "
            "nettselskapets egen prisliste, ikke fri-nettleie. `forslag_fra` blir stående.",
        ):
            assert punkt in tekst

    def test_omregning_kapasitetstrinn_og_release_er_forklart(self, bkk_2027):
        _, _, tekst = bkk_2027
        assert "Har prislisten en kolonne per måned med mva, er det den som gjelder" in tekst
        assert "Kapasitetstrinn skal aldri godtas uten kilde" in tekst
        assert "docs/incidents/006-kapasitetstrinn-uten-kilde.md" in tekst
        assert "når ikke brukerne av seg selv" in tekst and "manifestversjonen heves" in tekst
        assert "Videreført uendret fra tariffen før: `helligdager_ekstra`." in tekst

    def test_teksten_er_flytende_uten_hardbrudd_og_uten_overskrifter(self, bkk_2027):
        _, _, tekst = bkk_2027
        for avsnitt in tekst.split("\n\n"):
            linjer = avsnitt.splitlines()
            if linjer and not linjer[0].startswith(("|", "- ", "Kilder:", "Kontroll:", "Merknader")):
                assert len(linjer) == 1, avsnitt
        assert not re.search(r"^#", tekst, re.MULTILINE)

    def test_retting_ber_om_kommentarene_og_klar_for_review(self):
        gruppe = sats_pr.grupper(_data(_forslag(endring="retting", gyldig_fra="2026-01-01")))[0]
        rapport = {
            "forslag": [
                {
                    "felt": [{"linje": 401, "innlinjekommentar": "# 28,77 øre (per 01.07.2026)"}],
                    "kommentarer_over": ["# Kilde: bkk.no, tariff fra 2026-01-01"],
                }
            ],
            "merknader": [],
        }
        tekst = sats_pr.pr_tekst(gruppe, rapport, TEST_KATALOG["bkk"])
        assert "åpnet som utkast" in tekst
        assert "linje 401: `# 28,77 øre (per 01.07.2026)`" in tekst
        assert "over feltet: `# Kilde: bkk.no, tariff fra 2026-01-01`" in tekst
        assert "- [ ] PR-en er markert klar for review." in tekst
        assert "`kontrollert` i versjonen" not in tekst

    def test_retting_i_versjon_sier_at_kontrolldatoen_er_fjernet(self):
        merknad = importlib.import_module("dso_skriver").MERKNAD_KONTROLLERT
        f = _forslag(endring="retting", gyldig_fra="2027-01-01", tariff_sti=["tariffversjoner", 0])
        tekst = sats_pr.pr_tekst(sats_pr.grupper(_data(f))[0], {"merknader": [merknad]}, TEST_KATALOG["bkk"])
        assert "Kontrolldatoen er fjernet fordi tallene er endret, så PR-en er rød" in tekst
        assert f"- {sats_pr.trygg_tekst(merknad)}" in tekst
        assert "`kontrollert` i versjonen er satt til datoen du kontrollerte" in tekst
        assert "`kilde` er https-adressen til nettselskapets egen prisliste" in tekst
        assert "utkast" not in tekst and "markert klar for review" not in tekst


class TestUskadeligTekst:
    FIENDTLIG = "@noen [klikk her](https://evil.example/x) <img src=x> `kode` **fet**\n# overskrift"

    def test_tekst_fra_forslaget_blir_verken_lenke_nevning_eller_markup(self):
        f = _forslag()
        f["kilder"] = [self.FIENDTLIG, "https://evil.example/@noen"]
        f["sist_oppdatert"] = self.FIENDTLIG
        f["tidsregel"] = {"forklaring": self.FIENDTLIG, "timer": self.FIENDTLIG}
        f["felt"][0]["raaenhet"] = self.FIENDTLIG
        f["felt"][0]["raaverdi"] = self.FIENDTLIG
        f["slug"] = "bkk) [x](https://evil.example"
        oppforing = {"name": self.FIENDTLIG, "url": "javascript:alert(1)"}
        rapport = {
            "merknader": [self.FIENDTLIG],
            "forslag": [
                {
                    "videreført": [self.FIENDTLIG],
                    "felt": [{"linje": 1, "innlinjekommentar": self.FIENDTLIG}],
                    "kommentarer_over": [self.FIENDTLIG],
                }
            ],
        }
        gruppe = sats_pr.grupper(_data(f))[0]
        tekst = sats_pr.pr_tekst(gruppe, rapport, oppforing)
        assert "@noen" not in tekst
        assert "\n# overskrift" not in tekst
        synlig = _uten_kode(tekst)
        assert "**fet**" not in synlig
        assert re.search(r"(?<!\\)<img", synlig) is None
        assert "](https://evil" not in synlig
        assert "://evil" not in synlig
        assert "javascript:" not in synlig
        # Tittelen vises som ren tekst hos GitHub. Der er det nevningen som teller.
        tittel = sats_pr.pr_tittel(gruppe, oppforing)
        assert "@noen" not in tittel and "\n" not in tittel

    def test_satsforslag_avviser_fiendtlige_kilder_og_ingenting_naar_prteksten(self, tmp_path, monkeypatch):
        """Hele veien fra YAML: @ og markdown i kildene stopper i satsforslag, navnet når aldri PR-en."""
        katalog = copy.deepcopy(KATALOG)
        katalog["bkk"].pop("tariffversjoner", None)
        monkeypatch.setattr(sjekk, "DSO_LIST", katalog)
        monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {})
        mappe = tmp_path / "fri"
        mappe.mkdir()
        tekst = (UTSNITT / "bkk.yml").read_text(encoding="utf-8")
        # Unntaksnavnet kontrolleres bare som tekst og når aldri forslaget.
        tekst = tekst.replace(
            "navn: 'Høylast virkedag'", "navn: 'Høylast @noen [klikk](https://evil.example)'"
        )
        (mappe / "bkk.yml").write_text(tekst, encoding="utf-8")
        data = satsforslag.lag_forslag(mappe, date(2026, 12, 5), date(2026, 12, 5), filter_ids={"bkk"})
        (gruppe,) = sats_pr.grupper(data)
        pr = sats_pr.pr_tekst(gruppe, {}, katalog["bkk"])
        assert "@noen" not in pr and "evil.example" not in pr

        tekst = tekst.replace(
            "- 'https://www.bkk.no/alt-om-nettleie/nettleiepriser'", "- '[klikk](https://evil.example) @noen'"
        )
        (mappe / "bkk.yml").write_text(tekst, encoding="utf-8")
        data = satsforslag.lag_forslag(mappe, date(2026, 12, 5), date(2026, 12, 5), filter_ids={"bkk"})
        assert data["forslag"] == []
        utfall = sats_pr.Utfall(aktiv=True, torrkjoring=False)
        utfall.til_issue = sats_pr.til_issue_fra_forslag(data, {"bkk"})
        issue = sats_pr.issue_tekst(utfall)
        assert "avvist" in issue
        assert "@noen" not in issue and "evil.example" not in issue

    def test_unntak_i_vakten_demper_ogsaa_pr(self, tmp_path, monkeypatch):
        katalog = copy.deepcopy(KATALOG)
        katalog["bkk"].pop("tariffversjoner", None)
        monkeypatch.setattr(sjekk, "DSO_LIST", katalog)
        monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {})
        resultat = sjekk.kontroller_dso(
            "bkk",
            katalog["bkk"],
            {"bkk"},
            date(2026, 12, 5),
            hent=lambda s: __import__("yaml").safe_load((UTSNITT / "bkk.yml").read_text(encoding="utf-8")),
        )
        unntak = tuple(
            sjekk.Unntak(felt=f.felt, signatur=f.signatur, gyldig_til=date(2027, 2, 1), grunn="test")
            for f in resultat.funn
        )
        assert unntak
        monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {"bkk": unntak})
        data = satsforslag.lag_forslag(UTSNITT, date(2026, 12, 5), date(2026, 12, 5), filter_ids={"bkk"})
        assert sats_pr.grupper(data) == []


class TestRens:
    @pytest.mark.parametrize(
        "farlig", ["@noen", "a`b", "linje\nto", "‮omvendt", "x" * 500, "<script>", "[a](b)"]
    )
    def test_kode_holder_seg_i_ett_kodespenn(self, farlig):
        ut = sats_pr.kode(farlig)
        assert ut.startswith("`") and ut.endswith("`") and ut.count("`") == 2
        assert "@" not in ut and "\n" not in ut and "‮" not in ut
        assert len(ut) <= 202

    def test_trygg_tekst_noytraliserer_markdown_og_adresser(self):
        ut = sats_pr.trygg_tekst("[a](https://x.example) **b** <i> | c")
        assert "](" not in ut and "https://x" not in ut
        assert "\\*\\*b\\*\\*" in ut and "\\<i\\>" in ut
        assert "|" not in ut, "| ville delt en tabellcelle"

    @pytest.mark.parametrize("entitet", ["&commat;noen", "&#64;noen", "&#x40;noen", "Fixes &num;1"])
    def test_trygg_tekst_lar_ingen_entitet_bli_nevning_eller_saksnummer(self, entitet):
        ut = sats_pr.trygg_tekst(entitet)
        assert re.search(r"(?<!\\)&", ut) is None, ut


# ---------------------------------------------------------------------------
# Skriveren og rundturen for ekte


class TestEkteSkriverOgRundtur:
    def test_skriveren_avviser_uten_rapport_og_svarer_med_exit_koden(self):
        f = copy.deepcopy(BKK_2027_FORSLAG["forslag"][0])
        f["gyldig_fra"] = "0001-01-01"
        svar = sats_pr.SkriverCli()([f], "bkk", _med_frosset_bkk())
        assert svar.tekst is None and svar.kode == 1
        assert "0001-01-01" in svar.melding
        assert svar.rapport == {}

    def test_endret_antall_trinn_gir_for_haand(self):
        f = copy.deepcopy(BKK_2027_FORSLAG["forslag"][0])
        trinn = copy.deepcopy(next(felt for felt in f["felt"] if felt["sti"] == ["kapasitetstrinn", 9, 1]))
        trinn["sti"] = ["kapasitetstrinn", 10, 1]
        f["felt"].append(trinn)
        svar = sats_pr.SkriverCli()([f], "bkk", _med_frosset_bkk())
        assert svar.kode == 3 and svar.tekst is None
        assert "antall kapasitetstrinn" in svar.melding
        assert svar.rapport["for_haand"] is True

    def test_rundturen_gaar_opp_for_bkk_2027(self, bkk_2027):
        """satsforslag mot den skrevne filen gir ingen forslag for BKK fra 2027-01-01."""
        gruppe, _, _ = bkk_2027
        skrevet = sats_pr.SkriverCli()(list(gruppe.forslag), "bkk", _med_frosset_bkk())
        igjen = sats_pr.RundturCli()(skrevet.tekst, "bkk", UTSNITT, gruppe.sha, "2026-12-06")
        assert [f for f in igjen if f["gyldig_fra"] == "2027-01-01"] == []

    def test_rundturen_ser_forslaget_naar_ingenting_er_skrevet(self, bkk_2027):
        gruppe, _, _ = bkk_2027
        igjen = sats_pr.RundturCli()(_med_frosset_bkk(), "bkk", UTSNITT, gruppe.sha, "2026-12-06")
        assert [f["gyldig_fra"] for f in igjen] == ["2027-01-01"]


# ---------------------------------------------------------------------------
# Kommandolinjen


def _uten_nett(tmp_path: Path) -> dict[str, str]:
    """PATH med gh og git som skriver en markør og feiler, så et nettkall synes."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    for navn in ("gh", "git"):
        sti = bin_ / navn
        sti.write_text(f'#!/bin/sh\necho "$0 $*" >> "{tmp_path}/nettkall"\nexit 1\n')
        sti.chmod(0o755)
    miljo = {**os.environ, "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"}
    miljo.pop("GH_TOKEN", None)
    return miljo


class TestKommandolinjen:
    def test_torrkjoring_skriver_planen_uten_nettkall(self, tmp_path):
        forslagsfil = tmp_path / "forslag.json"
        forslagsfil.write_text(json.dumps(BKK_2027_FORSLAG), encoding="utf-8")
        dso = tmp_path / "dso.py"
        dso.write_text(_med_frosset_bkk(), encoding="utf-8")
        for_ = dso.read_text(encoding="utf-8")
        svar = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "sats_pr.py"),
                "--dry-run",
                "--forslag",
                str(forslagsfil),
                "--dso-fil",
                str(dso),
                "--utfall",
                str(tmp_path / "utfall.json"),
            ],
            capture_output=True,
            text=True,
            env=_uten_nett(tmp_path),
            check=False,
        )
        assert svar.returncode == 0, svar.stderr
        assert not (tmp_path / "nettkall").exists(), (tmp_path / "nettkall").read_text()
        assert "satser/bkk/2027-01-01" in svar.stdout
        assert "Ny tariff for BKK fra 2027-01-01" in svar.stdout
        assert '+                "energiledd_dag_eks_mva": 0.3968,' in svar.stdout
        assert dso.read_text(encoding="utf-8") == for_, "tørrkjøringen skal ikke skrive i dso.py"
        utfall = json.loads((tmp_path / "utfall.json").read_text())
        assert utfall["torrkjoring"] is True and utfall["til_issue"] == []

    def test_uten_token_staar_pr_delen_stille(self, tmp_path, monkeypatch):
        monkeypatch.delenv("GH_TOKEN", raising=False)
        utdata = tmp_path / "github_output"
        monkeypatch.setenv("GITHUB_OUTPUT", str(utdata))
        forslagsfil = tmp_path / "forslag.json"
        forslagsfil.write_text(json.dumps(_data(_forslag())), encoding="utf-8")
        kode = sats_pr.main(
            [
                "--forslag",
                str(forslagsfil),
                "--mappe",
                str(tmp_path),
                "--repo",
                "eier/repo",
                "--utfall",
                str(tmp_path / "utfall.json"),
                "--sammendrag",
                str(tmp_path / "sammendrag.md"),
            ]
        )
        assert kode == 0
        utfall = json.loads((tmp_path / "utfall.json").read_text())
        assert utfall["aktiv"] is False and utfall["dekket"] == [] and utfall["grupper"] == []
        assert "Appen til sats-PR-ene" in (tmp_path / "sammendrag.md").read_text()
        assert "aktiv=false" in utdata.read_text() and "dekket=\n" in utdata.read_text()

    @pytest.mark.parametrize(
        "argv",
        [
            ["--repo", "eier/repo"],
            ["--mappe", "."],
            ["--dry-run", "--repo", "eier/repo; rm"],
        ],
    )
    def test_bruksfeil_gir_2(self, tmp_path, argv):
        forslagsfil = tmp_path / "forslag.json"
        forslagsfil.write_text(json.dumps(_data()), encoding="utf-8")
        assert sats_pr.main(["--forslag", str(forslagsfil), *argv]) == 2


# ---------------------------------------------------------------------------
# Rettinger etter reviewen


def _rebase_merge(arbeid: Path, gren: str) -> None:
    """Grenen havner på main slik en rebase-merge gjør det: commiten med markørene ligger på main."""
    _git(arbeid, "fetch", "-q", "origin")
    _git(arbeid, "merge", "-q", "--ff-only", f"origin/{gren}")
    _git(arbeid, "push", "-q", "origin", "main")


class TestBareCommitsUtenforMain:
    def test_jobbcommit_paa_main_gjor_ikke_eierens_gren_til_jobbens(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _rebase_merge(arbeid, GREN)
        assert "Satsforslag-avtrykk" in _git(arbeid, "log", "-1", "--format=%B", "main")

        # Eieren lager grenen for neste dato selv, med én commit uten markører.
        gren = "satser/bkk/2027-07-01"
        klone = tmp_path / "eier"
        _git(tmp_path, "clone", "-q", str(origin), str(klone))
        _git(klone, "checkout", "-q", "-b", gren)
        (klone / "README.md").write_text("eierens\n")
        _git(klone, "commit", "-q", "-am", "Eierens egen")
        _git(klone, "push", "-q", "origin", gren)
        eiers = _git(klone, "rev-parse", "HEAD")
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag(0.41, gyldig_fra="2027-07-01")))
        assert [g.handling for g in utfall.grupper] == ["eier_har_skrevet_om"]
        assert _fjernhode(origin, gren) == eiers
        assert gh.skrivekall() == []
        assert any("uten satsjobbens commit" in r["grunn"] for r in utfall.til_issue)

    def test_merget_gren_som_ikke_er_slettet_gir_ny_pr(self, repo, gh):
        """En gren som bare har commits fra main, er merget. Ny endring fra samme dato er en ny PR."""
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _rebase_merge(arbeid, GREN)
        gh.prer[0]["state"] = "MERGED"
        gammel = _fjernhode(origin, GREN)

        f = _forslag(0.41, endring="retting", tariff_sti=["tariffversjoner", 0])
        utfall = _jobb(arbeid, gh).kjor(_data(f))
        assert [g.handling for g in utfall.grupper] == ["opprett"]
        assert _fjernhode(origin, GREN) != gammel
        assert [p["state"] for p in gh.prer] == ["MERGED", "OPEN"]

    def test_flytting_tar_ikke_med_main_sine_commits_fra_en_merge(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        _flytt_main(arbeid)
        # Eieren trykker «Update branch» (merger main inn) og kontrollerer.
        klone = tmp_path / "eier"
        _git(tmp_path, "clone", "-q", str(origin), str(klone))
        _git(klone, "checkout", "-q", "-B", GREN, f"origin/{GREN}")
        _git(klone, "merge", "-q", "--no-edit", "origin/main")
        (klone / DSO).write_text(_kontrollert((klone / DSO).read_text(encoding="utf-8")), encoding="utf-8")
        _git(klone, "commit", "-q", "-am", "Kontrollert mot prislisten")
        _git(klone, "push", "-q", "origin", GREN)
        _flytt_main(arbeid, "0.31", "0.32")

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["flytt"]
        hode = _fjernhode(origin, GREN)
        assert _git(origin, "rev-list", "--count", f"main..{hode}") == "2", (
            "jobbens commit og eierens, ingenting annet"
        )
        tekst = _fil_paa_gren(origin, GREN)
        assert '"kontrollert": "2026-12-10",' in tekst and '"energiledd_dag_eks_mva": 0.32,' in tekst


class TestSjekklisten:
    def test_bevar_kryss(self):
        gammel = "- [x] Tallene stemmer.\n- [ ] Datoen stemmer.\n- [X] Fjernet punkt."
        ny = "- [ ] Tallene stemmer.\n- [ ] Datoen stemmer.\n- [ ] Nytt punkt."
        assert (
            sats_pr.bevar_kryss(gammel, ny)
            == "- [x] Tallene stemmer.\n- [ ] Datoen stemmer.\n- [ ] Nytt punkt."
        )

    def test_kryss_staar_naar_main_flytter_seg(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        (pr,) = gh.prer
        pr["body"] = pr["body"].replace("- [ ] Tallene i tabellen", "- [x] Tallene i tabellen")
        _flytt_main(arbeid)
        gh.kall.clear()

        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert [g.handling for g in utfall.grupper] == ["oppdater"]
        assert "- [x] Tallene i tabellen stemmer med prislisten." in pr["body"]
        assert gh.skrivekall("rediger") == [], "teksten er lik, så den skrives ikke på nytt"

    def test_kryss_tas_bort_naar_tallene_endrer_seg(self, repo, gh):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        (pr,) = gh.prer
        pr["body"] = pr["body"].replace("- [ ] Tallene i tabellen", "- [x] Tallene i tabellen")

        _jobb(arbeid, gh).kjor(_data(_forslag(0.4001)))
        assert "- [ ] Tallene i tabellen stemmer med prislisten." in pr["body"]
        assert "Kryssene i sjekklisten er tatt bort" in pr["kommentarer"][-1]


class TestNullstillingKanHentesTilbake:
    def test_eierens_arbeid_ligger_paa_egen_gren_og_kommentaren_sier_hvordan(self, repo, gh, tmp_path):
        arbeid, origin = repo
        _jobb(arbeid, gh).kjor(_data(_forslag(0.3968)))
        eiers = _eier_redigerer(tmp_path, origin, GREN, _kontrollert)

        _jobb(arbeid, gh).kjor(_data(_forslag(0.4001)))
        assert _fjernhode(origin, "satser-forrige/bkk/2027-01-01") == eiers
        kommentar = gh.prer[0]["kommentarer"][-1]
        assert "git fetch origin satser-forrige/bkk/2027-01-01" in kommentar
        assert f"git cherry-pick {eiers}" in kommentar


class TestGamlePrer:
    def test_gammel_pr_listes_hver_kjoring_og_i_utdataene(self, repo, gh, tmp_path, monkeypatch):
        arbeid, _ = repo
        _jobb(arbeid, gh).kjor(_data(_forslag()))
        gh.prer[0]["createdAt"] = "2026-11-10T06:00:00Z"
        nummer = gh.prer[0]["number"]

        forste = _jobb(arbeid, gh).kjor(_data(_forslag()))
        andre = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert forste.eskalert == [nummer] and andre.eskalert == []
        assert [r["pr"] for r in andre.gamle] == [nummer] and andre.gamle[0]["dager"] == 27
        assert "lenger enn grensen" in sats_pr.sammendrag(andre)

        utdata = tmp_path / "out"
        monkeypatch.setenv("GITHUB_OUTPUT", str(utdata))
        args = sats_pr.lag_parser().parse_args(["--forslag", "x", "--sammendrag", str(tmp_path / "s.md")])
        sats_pr.skriv_utdata(andre, args)
        assert f"gamle_prer=#{nummer}\n" in utdata.read_text()

    def test_ny_pr_er_ikke_gammel(self, repo, gh):
        arbeid, _ = repo
        utfall = _jobb(arbeid, gh).kjor(_data(_forslag()))
        assert utfall.gamle == []


class TestToFaser:
    def test_publiseringen_kjorer_verken_skriver_eller_rundtur(self, repo, gh):
        arbeid, origin = repo

        def nei(*_: Any) -> Any:
            raise AssertionError("publiseringen skal ikke kjøre dette")

        forb = _jobb(arbeid, None).forbered(_data(_forslag()))
        rundtur = sats_pr.Forberedelse.fra_json(json.loads(json.dumps(forb.til_json())))
        utfall = _jobb(arbeid, gh, skriver=nei, rundtur=nei).publiser(rundtur)
        assert [g.handling for g in utfall.grupper] == ["opprett"]
        assert _fjernhode(origin, GREN) is not None

    def test_planen_kontrolleres_paa_nytt(self):
        post = {
            "dso_id": "bkk",
            "gyldig_fra": "2027-01-01",
            "gren": "satser/bkk/2027-01-01/../../main",
            "endring": "ny_versjon",
            "avtrykk": "a" * 64,
            "sha": SHA_A,
            "dso_tekst": "",
            "tittel": "",
            "tekst": "",
            "melding": "",
            "utkast": False,
            "diff": "",
        }
        with pytest.raises(sats_pr.Feil, match="gren"):
            sats_pr.Forberedelse.fra_json({"base": SHA_A, "poster": [post]})

    def test_forberedelsen_nekter_med_token_i_miljoet(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GH_TOKEN", "hemmelig")
        forslagsfil = tmp_path / "forslag.json"
        forslagsfil.write_text(json.dumps(_data()), encoding="utf-8")
        assert sats_pr.main(["--forbered", str(tmp_path / "plan"), "--forslag", str(forslagsfil)]) == 2
        assert not (tmp_path / "plan").exists()

    def test_publiseringen_tar_ikke_forslag_eller_fri_nettleie(self, tmp_path):
        assert sats_pr.main(["--publiser", str(tmp_path), "--forslag", "x", "--repo", "eier/repo"]) == 2
        assert sats_pr.main(["--publiser", str(tmp_path), "--mappe", "x", "--repo", "eier/repo"]) == 2

    def test_skriveren_faar_ikke_tokenet(self, tmp_path, monkeypatch):
        for navn in ("GH_TOKEN", "GITHUB_TOKEN", "SATS_PR_APP_PRIVATE_KEY"):
            monkeypatch.setenv(navn, "hemmelig")
        script = tmp_path / "skriver.py"
        script.write_text(
            "import json, os, sys\n"
            f"open({str(tmp_path / 'miljo.json')!r}, 'w').write(json.dumps(dict(os.environ)))\n"
            "sys.exit(1)\n"
        )
        sats_pr.SkriverCli(script=script)([_forslag()], "bkk", DSO_TEKST)
        miljo = json.loads((tmp_path / "miljo.json").read_text())
        assert "hemmelig" not in miljo.values()
        assert "PATH" in miljo


# ---------------------------------------------------------------------------
# Workflowen


WORKFLOW = Path(__file__).parent.parent / ".github" / "workflows" / "fri-nettleie-sjekk.yml"


class TestWorkflow:
    @pytest.fixture(scope="class")
    def wf(self) -> dict[str, Any]:
        return importlib.import_module("yaml").safe_load(WORKFLOW.read_text(encoding="utf-8"))

    def test_minste_rettigheter_og_ingen_pull_request_target(self, wf):
        assert wf["permissions"] == {"contents": "read", "issues": "write", "pull-requests": "read"}
        assert "pull_request_target" not in WORKFLOW.read_text(encoding="utf-8")
        assert set(wf[True]) == {"schedule", "push", "workflow_dispatch"}

    def test_ingen_uttrykk_rett_i_run_linjene(self, wf):
        for steg in wf["jobs"]["sjekk-fri-nettleie"]["steps"]:
            assert "${{" not in steg.get("run", ""), steg["name"]

    @staticmethod
    def _steg(wf: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {s["name"]: s for s in wf["jobs"]["sjekk-fri-nettleie"]["steps"]}

    def test_tokenet_kommer_fra_appen_og_ligger_bare_i_publiseringen(self, wf):
        steg = self._steg(wf)
        assert steg["Checkout"]["with"]["persist-credentials"] is False
        token = steg["Hent token for sats-PR-ene"]
        assert token["uses"].startswith("actions/create-github-app-token@")
        assert token["with"]["permission-contents"] == "write"
        assert token["with"]["permission-pull-requests"] == "write"
        assert {k for k in token["with"] if k.startswith("permission-")} == {
            "permission-contents",
            "permission-pull-requests",
        }
        hvor = [
            navn
            for navn, s in steg.items()
            if "steps.token.outputs.token" in json.dumps(s) or "SATS_PR_APP_PRIVATE_KEY" in json.dumps(s)
        ]
        assert hvor == ["Hent token for sats-PR-ene", "Åpne eller oppdater sats-PR-er"]
        publiser = steg["Åpne eller oppdater sats-PR-er"]
        assert "--publiser" in publiser["run"] and "python3 scripts/sats_pr.py" in publiser["run"]
        assert "uv run" not in publiser["run"] and "pip" not in publiser["run"]
        assert publiser["continue-on-error"] is True

    def test_stegene_som_leser_fri_nettleie_har_ingen_token(self, wf):
        steg = self._steg(wf)
        for navn in (
            "Hent fri-nettleie",
            "Lag satsforslag",
            "Forbered sats-PR-er",
            "Kjør sjekk mot fri-nettleie",
        ):
            tekst = json.dumps(steg[navn])
            assert "token" not in tekst.lower() and "secrets." not in tekst, navn
        assert "--forbered" in steg["Forbered sats-PR-er"]["run"]

    def test_vakten_og_satsforslagene_bruker_samme_klone(self, wf):
        steg = self._steg(wf)
        hent = steg["Hent fri-nettleie"]
        sjekk = steg["Kjør sjekk mot fri-nettleie"]
        forslag = steg["Lag satsforslag"]
        assert list(steg).index("Hent fri-nettleie") < list(steg).index("Kjør sjekk mot fri-nettleie")
        assert "if" not in hent and hent["continue-on-error"] is True
        assert sjekk["env"]["HENTING"] == "${{ steps.fri.outcome }}"
        for trinn in (sjekk, forslag):
            assert '--mappe "$RUNNER_TEMP/fri-nettleie/tariffer"' in trinn["run"]
        assert forslag["if"] == "github.ref == 'refs/heads/main' && steps.fri.outcome == 'success'"

    def test_ingen_upinnet_installasjon(self):
        tekst = WORKFLOW.read_text(encoding="utf-8")
        assert "pip install" not in tekst
        assert "setup-python" not in tekst

    def test_actions_er_pinnet_paa_commit(self, wf):
        for steg in wf["jobs"]["sjekk-fri-nettleie"]["steps"]:
            if "uses" in steg:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", steg["uses"]), steg["uses"]

    def test_gamle_sats_prer_feller_jobben(self, wf):
        feil = next(
            s for s in wf["jobs"]["sjekk-fri-nettleie"]["steps"] if s["name"].startswith("Feil jobben")
        )
        assert "steps.satspr.outputs.gamle_prer != ''" in feil["if"]
