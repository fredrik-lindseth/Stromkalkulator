"""Tester for scripts/dso_skriver.py.

Skriveren fører forslag fra satsforslag.py inn i dso.py i en jobb som leser
ekstern inndata. Testene kjører den på kopier av den ekte filen, med de
formene filen faktisk har: kommentarer på linjen, flerlinjede lister,
sesongperioder, de fem fastledd-modellene og oppføringer uten
kapasitetstrinn. dso.py selv røres aldri. Tallene i de syntetiske forslagene
er oppdiktet og finnes bare i kopiene.

Hovedprøven er BKKs tariff fra 2027-01-01 slik forslagsmotoren gir den fra
fri-nettleie (commit 42d18e8, CC BY 4.0). Forslaget og BKK-oppføringen det
bygger på, står frosset her, så prøven ikke endrer seg når dso.py får nye
versjoner.
"""

from __future__ import annotations

import ast
import copy
import difflib
import importlib
import importlib.util
import json
import math
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from stromkalkulator.tariff import tariff_ved

from tests.test_dso_data_validation import KILDEKRAV, feil_i_tariffversjoner

SCRIPTS = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
skriver = importlib.import_module("dso_skriver")

DSO_PY = Path(__file__).parent.parent / "custom_components" / "stromkalkulator" / "dso.py"
EKTE = DSO_PY.read_text(encoding="utf-8")
EKTE_DATA = skriver.Katalog.les(EKTE).data
SHA = "42d18e8dc4bda4c38faf2ecff1ba6129c7712363"

# BKK slik oppføringen sto da forslaget ble laget.
BKK_BLOKK = """\
    "bkk": {
        "name": "BKK",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.2877,
        "energiledd_natt_eks_mva": 0.105,
        "url": "https://www.bkk.no/nettleiepriser/priser-privatkunder",
        # Verifisert mot BKK-fakturaer okt 2025 til apr 2026: hele 24.12 og 31.12
        # behandles som lavtariff (helg-tariff).
        "helligdager_ekstra": ["12-24", "12-31"],
        "kapasitetstrinn": [
            (2, 155),
            (5, 250),
            (10, 415),
            (15, 600),
            (20, 770),
            (25, 940),
            (50, 1800),
            (75, 2650),
            (100, 3500),
            (float("inf"), 6900),
        ],
    },
"""

# Alut slik oppføringen sto 6. desember 2026: sikringsbasert fastledd og
# ingen kapasitetstrinn.
ALUT_BLOKK = """\
    "alut": {
        "name": "Alut",
        "prisomrade": "NO4",
        # Alut leverer til Alta, Loppa og Kvænangen (alut.no/om-alut/, verifisert
        # 2026-07-28). Alta og Loppa er Finnmark, Kvænangen er en av Nord-Troms-
        # kommunene, så hele området ligger i tiltakssonen med fritak for både
        # forbruksavgift og mva. Uten dette la vi på 7,13 øre/kWh som ikke skal
        # betales, altså 54% for høyt energiledd.
        "tiltakssone": True,
        "supported": True,
        # Korrigert 2026-05-25: Alut publiserer 13,10 inkl. Enova (vanlig norsk konvensjon).
        # Ren netteierandel: 13,10 - 1,00 = 12,10. Tidligere lagret 13,10 dobbelt-tellet Enova.
        # At prislisten deres viser 13,10 og ikke 20,23 bekrefter tiltakssonen:
        # 12,10 + Enova 1,00 uten forbruksavgift. Gyldig fra 01.07.2025.
        "energiledd_dag_eks_mva": 0.121,  # 12,10 øre/kWh ren energiledd
        "energiledd_natt_eks_mva": 0.121,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://alut.no/nettleie/",
        # Fastleddet følger overbelastningsvernet, ikke målt effekt.
        # Kilde: alut.no/nettleie/ tabell "Nettleie for 2026", kundegruppe
        # "Husholdning og hytter": inntil 3 x 125 A 3 500 kr/år, over 3 x 125 A
        # 4 500 kr/år. Kryssjekket mot fri-nettleie alut.yml (tariff 2025-07-01,
        # metode OV_TREFASE, terskel 0 -> 3500 og 125 -> 4500 kr/år eks. mva).
        # NO4-husholdninger har mva-fritak, så kr/mnd = kr/år / 12.
        "fastledd_metode": FASTLEDD_OV_TREFASE,
        "fastledd_sikringstrinn": [
            {"id": "inntil_3x125a", "label": "Inntil 3 x 125 A", "kr_mnd": 292},
            {"id": "over_3x125a", "label": "Over 3 x 125 A", "kr_mnd": 375},
        ],
        "kapasitetstrinn": [],
    },
"""

NYE_TRINN = [200, 325, 550, 1000, 1350, 1700, 2050, 3975, 5950, 9000]
GAMLE_TRINN = [155, 250, 415, 600, 770, 940, 1800, 2650, 3500, 6900]
RAA_TRINN = [1920, 3120, 5280, 9600, 12960, 16320, 19680, 38160, 57120, 86400]


def _aar_til_mnd(raa: int, gammel: int, ny: int, i: int) -> dict[str, Any]:
    return {
        "gammel": gammel,
        "gammel_er_standard": False,
        "kundegruppe": "husholdning",
        "merknad": None,
        "mva_sats": 0.25,
        "ny": ny,
        "omregnet": True,
        "omregning": "kr/år eks. mva til kr/mnd inkl. mva",
        "raaenhet": "kr/år eks. mva",
        "raaverdi": raa,
        "sti": ["kapasitetstrinn", i, 1],
    }


# Utdataene fra satsforslag.py for BKK, kjørt 6. desember 2026 mot
# fri-nettleie 42d18e8 og BKK_BLOKK.
BKK_2027 = {
    "avviste_filer": [],
    "dato": "2026-12-06",
    "forslag": [
        {
            "dso_id": "bkk",
            "endring": "ny_versjon",
            "felt": [
                {
                    "gammel": 22,
                    "gammel_er_standard": True,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 20,
                    "omregnet": True,
                    "omregning": "siste time i vinduet til første time etter",
                    "raaenhet": "time",
                    "raaverdi": 19,
                    "sti": ["dag_slutt_time"],
                },
                {
                    "gammel": 6,
                    "gammel_er_standard": True,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 8,
                    "omregnet": False,
                    "omregning": "ingen",
                    "raaenhet": "time",
                    "raaverdi": 8,
                    "sti": ["dag_start_time"],
                },
                {
                    "gammel": 0.2877,
                    "gammel_er_standard": False,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 0.3968,
                    "omregnet": False,
                    "omregning": "øre/kWh til kr/kWh",
                    "raaenhet": "øre/kWh",
                    "raaverdi": 39.68,
                    "sti": ["energiledd_dag_eks_mva"],
                },
                {
                    "gammel": 0.105,
                    "gammel_er_standard": False,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 0.1568,
                    "omregnet": False,
                    "omregning": "øre/kWh til kr/kWh",
                    "raaenhet": "øre/kWh",
                    "raaverdi": 15.68,
                    "sti": ["energiledd_natt_eks_mva"],
                },
                *(
                    _aar_til_mnd(raa, gammel, ny, i)
                    for i, (raa, gammel, ny) in enumerate(zip(RAA_TRINN, GAMLE_TRINN, NYE_TRINN, strict=True))
                ),
            ],
            "fri_nettleie_sha": SHA,
            "gyldig_fra": "2027-01-01",
            "gyldig_til": None,
            "kilder": [
                "https://www.bkk.no/alt-om-nettleie/nettleiepriser",
                "https://www.bkk.no/nettleiepriser/priser-privatkunder",
                "https://www.bkk.no/alt-om-nettleie/nettleie-for-bedriftskunder",
            ],
            "sist_oppdatert": "2026-12-01",
            "slug": "bkk",
            "tariff_sti": [],
            "tidsregel": {
                "dag_slutt_time": 20,
                "dag_start_time": 8,
                "dager": [{"dager": ["virkedag"], "slag": "dag"}],
                "entydig": True,
                "forklaring": "fri-nettleie skriver timene 8-19, som etter deres beskrivelse betyr fra og "
                "med første til og med siste time, altså dagpris fra 08:00 til 20:00. Dagunntaket 8-19 "
                "gjelder virkedager, så helg og helligdager er natt.",
                "helg_som_natt": True,
                "timer": "8-19",
            },
        }
    ],
    "ikke_forslag": [],
    "ufullstendig": [],
    "ugyldige_filnavn": 0,
}


# ---------------------------------------------------------------------------
# Hjelpere


def _bytt_oppforing(tekst: str, dso_id: str, blokk: str) -> str:
    """Kopi av teksten der oppføringen er byttet med blokken, funnet med ast."""
    katalog = skriver.Katalog.les(tekst)
    nokkel, node = katalog.oppforing(dso_id)
    linjer = tekst.splitlines(keepends=True)
    slutt = node.end_lineno
    assert slutt is not None and linjer[slutt - 1].strip() == "},"
    return "".join([*linjer[: nokkel.lineno - 1], blokk, *linjer[slutt:]])


def _med_frosset_bkk() -> str:
    return _bytt_oppforing(EKTE, "bkk", BKK_BLOKK)


def _frosset() -> str:
    """Ekte dso.py med BKK og Alut frosset, for tester som har tallene deres skrevet inn."""
    return _bytt_oppforing(_med_frosset_bkk(), "alut", ALUT_BLOKK)


def _forslag(
    dso_id: str,
    felt: list[dict[str, Any]],
    *,
    endring: str = "ny_versjon",
    gyldig_fra: str = "2099-01-01",
    tariff_sti: list[Any] | None = None,
    slug: str = "testnett",
) -> dict[str, Any]:
    return {
        "dso_id": dso_id,
        "slug": slug,
        "fri_nettleie_sha": SHA,
        "gyldig_fra": gyldig_fra,
        "gyldig_til": None,
        "endring": endring,
        "tariff_sti": tariff_sti or [],
        "felt": felt,
    }


def _felt(
    sti: list[Any], gammel: Any, ny: Any, *, standard: bool = False, merknad: str | None = None
) -> dict:
    return {"sti": sti, "gammel": gammel, "ny": ny, "gammel_er_standard": standard, "merknad": merknad}


def _skriv(tekst: str, *forslag: dict[str, Any]) -> skriver.Resultat:
    lest = [skriver.les_forslag(f) for f in forslag]
    return skriver.skriv(tekst, lest, lest[0].dso_id)


def _importer(tekst: str, mappe: Path, navn: str) -> Any:
    """Resultatet importert som modul, slik integrasjonen ville lest det."""
    fil = mappe / f"{navn}.py"
    fil.write_text(tekst, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(navn, fil)
    assert spec is not None and spec.loader is not None
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _endrede_linjer(gammel: str, ny: str) -> list[tuple[str, int, int, int, int]]:
    matcher = difflib.SequenceMatcher(a=gammel.splitlines(), b=ny.splitlines(), autojunk=False)
    return [op for op in matcher.get_opcodes() if op[0] != "equal"]


def _bare_tillegg_i(gammel: str, ny: str, dso_id: str) -> list[str]:
    """De tilføyde linjene. Feiler hvis noe er fjernet eller ligger utenfor oppføringen."""
    nokkel, node = skriver.Katalog.les(gammel).oppforing(dso_id)
    tillagt = []
    for kode, i1, i2, j1, j2 in _endrede_linjer(gammel, ny):
        assert kode == "insert", f"{kode} i linje {i1 + 1}-{i2}: en eksisterende linje er endret"
        assert nokkel.lineno <= i1 < (node.end_lineno or 0), (
            f"satt inn foran linje {i1 + 1}, utenfor {dso_id}"
        )
        tillagt.extend(ny.splitlines()[j1:j2])
    return tillagt


# ---------------------------------------------------------------------------
# Hovedprøven: BKK fra 2027-01-01


class TestBkk2027:
    """Det ekte forslaget for BKK, ført inn i en kopi av dso.py."""

    @pytest.fixture
    def resultat(self) -> tuple[str, skriver.Resultat]:
        tekst = _med_frosset_bkk()
        return tekst, skriver.skriv(tekst, skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_diffen_er_bare_tilfoyde_linjer_i_bkk(self, resultat):
        foer, res = resultat
        assert res.endret
        tillagt = _bare_tillegg_i(foer, res.tekst, "bkk")
        assert '        "tariffversjoner": [' in tillagt
        assert len(tillagt) == 24

    def test_versjonen_har_de_nye_tallene_og_resten_uendret(self, resultat):
        _, res = resultat
        versjon = skriver.Katalog.les(res.tekst).data["bkk"]["tariffversjoner"]
        assert len(versjon) == 1
        assert versjon[0] == {
            "gyldig_fra": "2027-01-01",
            "kilde": "",
            "forslag_fra": f"fri-nettleie:bkk@{SHA}",
            "energiledd_dag_eks_mva": 0.3968,
            "energiledd_natt_eks_mva": 0.1568,
            "helligdager_ekstra": ["12-24", "12-31"],
            "kapasitetstrinn": [
                (2, 200),
                (5, 325),
                (10, 550),
                (15, 1000),
                (20, 1350),
                (25, 1700),
                (50, 2050),
                (75, 3975),
                (100, 5950),
                (math.inf, 9000),
            ],
            "dag_start_time": 8,
            "dag_slutt_time": 20,
        }

    def test_skriveren_fyller_aldri_ut_kontrollert(self, resultat):
        _, res = resultat
        versjon = skriver.Katalog.les(res.tekst).data["bkk"]["tariffversjoner"][0]
        assert "kontrollert" not in versjon
        assert "kontrollert" not in "".join(_bare_tillegg_i(resultat[0], res.tekst, "bkk"))

    def test_importerer_og_gir_ny_tariff_fra_2027(self, resultat, tmp_path):
        foer, res = resultat
        gammel = _importer(foer, tmp_path, "dso_foer").DSO_LIST["bkk"]
        ny = _importer(res.tekst, tmp_path, "dso_etter").DSO_LIST["bkk"]

        nyttaar = tariff_ved(ny, date(2027, 1, 1))
        assert nyttaar.energiledd_dag_eks_mva == 0.3968
        assert nyttaar.energiledd_natt_eks_mva == 0.1568
        assert [kr for _, kr in nyttaar.kapasitetstrinn] == NYE_TRINN
        assert (nyttaar.dag_start_time, nyttaar.dag_slutt_time) == (8, 20)
        assert nyttaar.helg_som_natt is True
        assert nyttaar.helligdager_ekstra == ("12-24", "12-31")

        nyttaarsaften = tariff_ved(ny, date(2026, 12, 31))
        assert nyttaarsaften == tariff_ved(gammel, date(2026, 12, 31))
        assert nyttaarsaften.energiledd_dag_eks_mva == 0.2877
        assert [kr for _, kr in nyttaarsaften.kapasitetstrinn] == GAMLE_TRINN
        assert (nyttaarsaften.dag_start_time, nyttaarsaften.dag_slutt_time) == (6, 22)

    def test_bestaar_valideringen_for_tariffversjoner(self, resultat, tmp_path):
        _, res = resultat
        oppforing = dict(_importer(res.tekst, tmp_path, "dso_validert").DSO_LIST["bkk"])
        # Mangler kontrollert-dato og prislistens adresse, er det eieren som
        # skal føre dem inn. Andre feil er skriverens.
        feil = feil_i_tariffversjoner("bkk", oppforing)
        assert len(feil) == 2, feil
        assert feil[0].startswith("bkk 2027-01-01: kontrollert"), feil
        assert feil[1].startswith("bkk 2027-01-01: mangler kilde") and feil[1].endswith(KILDEKRAV), feil
        # Kontrolldatoen alene slipper ikke gjennom: kilden må være prislisten.
        bare_dato = copy.deepcopy(oppforing)
        bare_dato["tariffversjoner"][0]["kontrollert"] = "2026-12-06"
        assert [f for f in feil_i_tariffversjoner("bkk", bare_dato) if KILDEKRAV in f], bare_dato
        # Etter eierens kontroll er versjonen gyldig uten unntak, med robotens referanse stående.
        kontrollert = copy.deepcopy(bare_dato)
        kontrollert["tariffversjoner"][0]["kilde"] = "https://www.bkk.no/nettleiepriser/priser-privatkunder"
        assert kontrollert["tariffversjoner"][0]["forslag_fra"] == f"fri-nettleie:bkk@{SHA}"
        assert feil_i_tariffversjoner("bkk", kontrollert) == []

    def test_eierens_kilde_og_dato_staar_naar_samme_forslag_kommer_igjen(self, resultat):
        """Eieren fører inn adressen og datoen i teksten. Neste kjøring rører verken dem eller forslag_fra."""
        _, res = resultat
        robotlinje = f'                "forslag_fra": "fri-nettleie:bkk@{SHA}",\n'
        tomkilde = '                "kilde": "",\n'
        assert robotlinje in res.tekst and tomkilde in res.tekst
        eierens = res.tekst.replace(
            tomkilde,
            '                "kilde": "https://www.bkk.no/nettleiepriser/priser-privatkunder",\n'
            '                "kontrollert": "2026-12-06",\n',
        )
        igjen = skriver.skriv(eierens, skriver.les_forslagsfil(BKK_2027), "bkk")
        assert not igjen.endret
        assert igjen.tekst == eierens
        assert robotlinje in igjen.tekst

    def test_samme_forslag_igjen_gir_ingen_endring(self, resultat):
        _, res = resultat
        igjen = skriver.skriv(res.tekst, skriver.les_forslagsfil(BKK_2027), "bkk")
        assert not igjen.endret
        assert igjen.tekst == res.tekst
        assert [r["status"] for r in igjen.rapport["forslag"]] == ["alt_ført_inn"]

    def test_deterministisk(self, resultat):
        foer, res = resultat
        igjen = skriver.skriv(foer, skriver.les_forslagsfil(BKK_2027), "bkk")
        assert igjen.tekst == res.tekst
        assert json.dumps(igjen.rapport, sort_keys=True) == json.dumps(res.rapport, sort_keys=True)

    def test_rapporten_har_det_pr_teksten_trenger(self, resultat):
        _, res = resultat
        (rad,) = res.rapport["forslag"]
        assert rad["endring"] == "ny_versjon"
        assert rad["status"] == "skrevet"
        assert rad["gyldig_fra"] == "2027-01-01"
        assert rad["kilde"] == ""
        assert rad["forslag_fra"] == f"fri-nettleie:bkk@{SHA}"
        assert rad["kontrollert"] is None
        assert rad["videreført"] == ["helligdager_ekstra"]
        assert len(rad["felt"]) == 14
        assert res.rapport["dso_id"] == "bkk"
        assert res.rapport["diff"].startswith("--- a/dso.py\n+++ b/dso.py\n")


class TestKommandolinjen:
    """`--dry-run` viser diffen og rører ikke filen."""

    @pytest.fixture
    def filer(self, tmp_path) -> tuple[Path, Path]:
        forslag = tmp_path / "forslag.json"
        forslag.write_text(json.dumps(BKK_2027, ensure_ascii=False), encoding="utf-8")
        dso = tmp_path / "dso.py"
        dso.write_text(_med_frosset_bkk(), encoding="utf-8")
        return forslag, dso

    def test_dry_run_viser_diff_for_ett_nettselskap(self, filer):
        forslag, dso = filer
        foer = dso.read_text(encoding="utf-8")
        svar = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "dso_skriver.py"),
                "--forslag",
                str(forslag),
                "--dso-fil",
                str(dso),
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert svar.returncode == 0, svar.stderr
        assert dso.read_text(encoding="utf-8") == foer
        hunker = [linje for linje in svar.stdout.splitlines() if linje.startswith("@@")]
        assert len(hunker) == 1
        assert not [linje for linje in svar.stdout.splitlines()[2:] if linje.startswith("-")]
        # Hunken begynner i BKK og slutter før neste nettselskap.
        nokkel, node = skriver.Katalog.les(foer).oppforing("bkk")
        start = int(hunker[0].split()[1].split(",")[0].lstrip("-"))
        assert nokkel.lineno <= start <= (node.end_lineno or 0)

    def test_skriver_filen_og_rapporten(self, filer, tmp_path):
        forslag, dso = filer
        rapport = tmp_path / "rapport.json"
        assert (
            skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--rapport-ut", str(rapport)])
            == 0
        )
        etter = dso.read_text(encoding="utf-8")
        assert "tariffversjoner" in etter
        forste = rapport.read_bytes()
        assert json.loads(forste)["endret"] is True
        # En kjøring til endrer verken filen eller noe i rapporten utenom at
        # det ikke er noe å endre.
        assert (
            skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--rapport-ut", str(rapport)])
            == 0
        )
        assert dso.read_text(encoding="utf-8") == etter
        assert json.loads(rapport.read_bytes())["endret"] is False

    def test_flere_nettselskap_krever_dso(self, tmp_path, capsys):
        data = copy.deepcopy(BKK_2027)
        data["forslag"].append({**data["forslag"][0], "dso_id": "elvia"})
        fil = tmp_path / "forslag.json"
        fil.write_text(json.dumps(data), encoding="utf-8")
        assert skriver.main(["--forslag", str(fil), "--dry-run"]) == 2
        assert "bkk, elvia" in capsys.readouterr().err

    def test_avvist_forslag_gir_exit_1_og_rorer_ikke_filen(self, filer, capsys):
        forslag, dso = filer
        data = copy.deepcopy(BKK_2027)
        data["forslag"][0]["felt"][2]["ny"] = '0.4), __import__("os"), (0'
        forslag.write_text(json.dumps(data), encoding="utf-8")
        foer = dso.read_text(encoding="utf-8")
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso)]) == 1
        assert dso.read_text(encoding="utf-8") == foer
        assert "avvist" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Hele katalogen


def _syntetisk_versjon(dso_id: str) -> dict[str, Any]:
    """En ny versjon med oppdiktede tall i hvert slags felt oppføringen har."""
    oppforing = EKTE_DATA[dso_id]
    sti, tariff = (), oppforing
    versjoner = oppforing.get("tariffversjoner", [])
    if versjoner:
        siste = max(range(len(versjoner)), key=lambda i: versjoner[i]["gyldig_fra"])
        sti, tariff = ("tariffversjoner", siste), versjoner[siste]
    felt = []

    def endre(rel: tuple[Any, ...], pluss: float) -> None:
        gammel = skriver.data_ved(tariff, rel)
        ny = round(gammel + pluss, 4) if isinstance(gammel, float) else gammel + int(pluss)
        felt.append(_felt([*sti, *rel], gammel, ny))

    endre(("energiledd_dag_eks_mva",), 0.0123)
    for navn in ("kapasitetstrinn",):
        if tariff[navn]:
            endre((navn, 0, "pris" if isinstance(tariff[navn][0], dict) else 1), 7)
    for boligtype, trinn in sorted(tariff.get("kapasitetstrinn_per_boligtype", {}).items()):
        endre(("kapasitetstrinn_per_boligtype", boligtype, 0, "pris" if isinstance(trinn[0], dict) else 1), 3)
    if tariff.get("energiledd_perioder"):
        endre(("energiledd_perioder", 0, "natt_eks_mva"), 0.0011)
    if tariff.get("fastledd_sikringstrinn"):
        endre(("fastledd_sikringstrinn", 0, "kr_mnd"), 5)
    if tariff.get("fastledd_lineaer"):
        endre(("fastledd_lineaer", "sats_kw_aar_eks_mva"), 11)
    return _forslag(dso_id, felt, tariff_sti=list(sti), gyldig_fra="2099-01-01")


def _forventet_etter(dso_id: str, forslag: dict[str, Any]) -> dict[str, Any]:
    """DSO_LIST etter innføringen, bygd her uten skriverens kode for planen."""
    forventet = copy.deepcopy(EKTE_DATA)
    sti = tuple(forslag["tariff_sti"])
    grunnlag = EKTE_DATA[dso_id]
    for ledd in sti:
        grunnlag = grunnlag[ledd]
    versjon: dict[str, Any] = {
        "gyldig_fra": forslag["gyldig_fra"],
        "kilde": "",
        "forslag_fra": f"fri-nettleie:{forslag['slug']}@{SHA}",
        **copy.deepcopy({k: v for k, v in grunnlag.items() if k in skriver.TARIFFELT}),
    }
    for felt in forslag["felt"]:
        rel = felt["sti"][len(sti) :]
        if len(rel) == 1:
            versjon[rel[0]] = felt["ny"]
            continue
        mal: Any = versjon
        for ledd in rel[:-2]:
            mal = mal[ledd]
        if isinstance(mal[rel[-2]], tuple):
            liste = list(mal[rel[-2]])
            liste[rel[-1]] = felt["ny"]
            mal[rel[-2]] = tuple(liste)
        else:
            mal[rel[-2]][rel[-1]] = felt["ny"]
    forventet[dso_id].setdefault("tariffversjoner", []).append(versjon)
    return forventet


@pytest.mark.parametrize("dso_id", sorted(EKTE_DATA))
def test_syntetisk_versjon_i_hver_oppforing(dso_id):
    """Alle fem egenkontrollene holder for en ny versjon i hver oppføring i katalogen."""
    forslag = _syntetisk_versjon(dso_id)
    res = _skriv(EKTE, forslag)
    assert res.endret
    # 1. Resultatet parser.
    ast.parse(res.tekst)
    # 2. DSO_LIST er den tilsiktede endringen og ingenting annet.
    assert skriver.Katalog.les(res.tekst).data == _forventet_etter(dso_id, forslag)
    # 3. Diffen er bare tilføyde linjer inne i oppføringen.
    assert _bare_tillegg_i(EKTE, res.tekst, dso_id)
    # 4. ruff format ville ikke endret noe.
    assert skriver.ruff_formatert(res.tekst, "dso.py") == res.tekst
    # 5. En kjøring til gir ingen endring.
    assert not _skriv(res.tekst, forslag).endret


# ---------------------------------------------------------------------------
# Retting på stedet


def _forste_trinnlinje_med_kommentar() -> tuple[str, int]:
    """Et nettselskap og trinnindeks der trinnlinjen har en kommentar."""
    katalog = skriver.Katalog.les(EKTE)
    for dso_id in sorted(EKTE_DATA):
        _, node = katalog.oppforing(dso_id)
        trinn = skriver.node_ved(node, ("kapasitetstrinn",))
        if not isinstance(trinn, ast.List):
            continue
        for i, element in enumerate(trinn.elts):
            if isinstance(element, ast.Tuple) and skriver.kommentar_paa_linjen(EKTE, element.lineno):
                pris = element.elts[1]
                if isinstance(pris, ast.Constant) and isinstance(pris.value, float):
                    return dso_id, i
    raise AssertionError("ingen trinnlinje med kommentar og desimaltall i dso.py")


class TestRetting:
    """Et tall byttes på stedet, og ingenting annet på linjen eller i filen endres."""

    def test_bytter_ett_trinnbelop_og_melder_kommentaren(self):
        dso_id, i = _forste_trinnlinje_med_kommentar()
        gammel = EKTE_DATA[dso_id]["kapasitetstrinn"][i][1]
        forslag = _forslag(dso_id, [_felt(["kapasitetstrinn", i, 1], gammel, 4321)], endring="retting")
        res = _skriv(EKTE, forslag)

        (endring,) = _endrede_linjer(EKTE, res.tekst)
        assert endring[0] == "replace" and endring[2] - endring[1] == 1 and endring[4] - endring[3] == 1
        foer, etter = EKTE.splitlines()[endring[1]], res.tekst.splitlines()[endring[3]]
        katalog = skriver.Katalog.les(EKTE)
        node = skriver.node_ved(katalog.oppforing(dso_id)[1], ("kapasitetstrinn", i, 1))
        assert node is not None
        tall = katalog.utsnitt(node)
        assert etter == foer.replace(f", {tall})", ", 4321)", 1)
        assert foer.count(tall) >= 1 and etter != foer

        (rad,) = res.rapport["forslag"]
        (felt,) = rad["felt"]
        assert felt["linje"] == endring[1] + 1
        assert felt["innlinjekommentar"] == skriver.kommentar_paa_linjen(EKTE, endring[1] + 1)
        assert felt["innlinjekommentar"].startswith("#")

    def test_energiledd_med_kommentar_paa_linjen_og_over(self):
        # Elvia har kildekommentar på linjen ved energileddet og over trinnene.
        gammel = EKTE_DATA["elvia"]["energiledd_dag_eks_mva"]
        trinn = EKTE_DATA["elvia"]["kapasitetstrinn"][0][1]
        res = _skriv(
            EKTE,
            _forslag(
                "elvia",
                [
                    _felt(["energiledd_dag_eks_mva"], gammel, 0.3111),
                    _felt(["kapasitetstrinn", 0, 1], trinn, trinn + 1),
                ],
                endring="retting",
            ),
        )
        assert len(_endrede_linjer(EKTE, res.tekst)) == 2
        (rad,) = res.rapport["forslag"]
        kommentarer = {tuple(f["sti"]): f["innlinjekommentar"] for f in rad["felt"]}
        katalog = skriver.Katalog.les(EKTE)
        linje = skriver.node_ved(katalog.oppforing("elvia")[1], ("energiledd_dag_eks_mva",)).lineno
        assert kommentarer[("energiledd_dag_eks_mva",)] == skriver.kommentar_paa_linjen(EKTE, linje)
        nokkel = skriver.barn(katalog.oppforing("elvia")[1], "kapasitetstrinn")[1]
        assert rad["kommentarer_over"] == skriver.kommentarer_over(katalog, nokkel)

    @pytest.mark.parametrize(
        ("dso_id", "sti"),
        [
            ("nettselskapet", ["energiledd_perioder", 1, "natt_eks_mva"]),
            ("barents_nett", ["kapasitetstrinn", 2, "pris"]),
            ("alut", ["fastledd_sikringstrinn", 1, "kr_mnd"]),
            ("fjellnett", ["fastledd_lineaer", "grunnbelop_aar_eks_mva"]),
            ("area_nett_omrade1", ["kapasitetstrinn_per_boligtype", "fritidsbolig", 3, 1]),
            ("sor_aurdal_energi", ["kapasitetstrinn", 4, 1]),
        ],
    )
    def test_former_i_filen(self, dso_id, sti):
        gammel = skriver.data_ved(EKTE_DATA[dso_id], tuple(sti))
        ny = round(gammel + 0.0101, 4) if isinstance(gammel, float) and gammel < 1 else gammel + 9
        res = _skriv(EKTE, _forslag(dso_id, [_felt(sti, gammel, ny)], endring="retting"))
        (endring,) = _endrede_linjer(EKTE, res.tekst)
        assert endring[0] == "replace" and endring[2] - endring[1] == 1
        forventet = copy.deepcopy(EKTE_DATA)
        forventet[dso_id] = skriver.sett_data(forventet[dso_id], tuple(sti), ny)
        assert skriver.Katalog.les(res.tekst).data == forventet

    def test_valgfritt_felt_som_mangler_legges_til(self):
        res = _skriv(
            EKTE,
            _forslag("bkk", [_felt(["dag_start_time"], 6, 7, standard=True)], endring="retting"),
        )
        tillagt = _bare_tillegg_i(EKTE, res.tekst, "bkk")
        assert tillagt == ['        "dag_start_time": 7,']
        assert skriver.Katalog.les(res.tekst).data["bkk"]["dag_start_time"] == 7

    def test_retting_i_en_versjon(self):
        tekst = SYNTETISK
        gammel = skriver.Katalog.les(tekst).data["testnett"]["tariffversjoner"][0]["kapasitetstrinn"][1][1]
        res = _skriv(
            tekst,
            _forslag(
                "testnett",
                [_felt(["tariffversjoner", 0, "kapasitetstrinn", 1, 1], gammel, 450)],
                endring="retting",
                gyldig_fra="2027-01-01",
                tariff_sti=["tariffversjoner", 0],
            ),
        )
        data = skriver.Katalog.les(res.tekst).data["testnett"]
        assert data["tariffversjoner"][0]["kapasitetstrinn"][1] == (math.inf, 450)
        assert data["kapasitetstrinn"][1] == (math.inf, 400)

    def test_retting_i_en_kontrollert_versjon_fjerner_kontrolldatoen(self):
        """Datoen gjaldt de gamle tallene. Uten den er versjonen rød i valideringen til den er kontrollert."""
        res = _skriv(
            SYNTETISK,
            _forslag(
                "testnett",
                [_felt(["tariffversjoner", 0, "energiledd_dag_eks_mva"], 0.35, 0.36)],
                endring="retting",
                gyldig_fra="2027-01-01",
                tariff_sti=["tariffversjoner", 0],
            ),
        )
        versjon = skriver.Katalog.les(res.tekst).data["testnett"]["tariffversjoner"][0]
        assert "kontrollert" not in versjon
        assert versjon["energiledd_dag_eks_mva"] == 0.36
        assert versjon["kilde"] == "https://example.invalid/prisliste"
        fjernet = [linje for linje in SYNTETISK.splitlines() if linje not in res.tekst.splitlines()]
        assert fjernet == [
            '                "kontrollert": "2026-12-05",',
            '                "energiledd_dag_eks_mva": 0.35,',
        ]
        assert skriver.MERKNAD_KONTROLLERT in res.rapport["merknader"]
        assert skriver.MERKNAD_KONTROLLERT in res.rapport["forslag"][0]["merknader"]
        oppforing = skriver.Katalog.les(res.tekst).data["testnett"]
        assert any("kontrollert" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def _retting_i_versjonen(self, gammel: float = 0.35, ny: float = 0.36) -> dict[str, Any]:
        return _forslag(
            "testnett",
            [_felt(["tariffversjoner", 0, "energiledd_dag_eks_mva"], gammel, ny)],
            endring="retting",
            gyldig_fra="2027-01-01",
            tariff_sti=["tariffversjoner", 0],
        )

    def test_retting_i_en_versjon_setter_forslag_fra_til_rettingens_referanse(self):
        """Feltet skal vise hvor tallene som står der kom fra, ikke hvor versjonen først kom fra."""
        gammel_referanse = f"fri-nettleie:testnett@{'a' * 40}"
        kilde = '                "kilde": "https://example.invalid/prisliste",\n'
        assert SYNTETISK.count(kilde) == 1
        tekst = SYNTETISK.replace(kilde, f'{kilde}                "forslag_fra": "{gammel_referanse}",\n')
        res = _skriv(tekst, self._retting_i_versjonen())
        versjon = skriver.Katalog.les(res.tekst).data["testnett"]["tariffversjoner"][0]
        assert versjon["forslag_fra"] == f"fri-nettleie:testnett@{SHA}"
        assert versjon["kilde"] == "https://example.invalid/prisliste"
        assert versjon["energiledd_dag_eks_mva"] == 0.36
        assert gammel_referanse not in res.tekst
        tillagt = [linje for linje in res.tekst.splitlines() if linje not in tekst.splitlines()]
        assert tillagt == [
            f'                "forslag_fra": "fri-nettleie:testnett@{SHA}",',
            '                "energiledd_dag_eks_mva": 0.36,',
        ]
        assert res.rapport["forslag"][0]["forslag_fra"] == f"fri-nettleie:testnett@{SHA}"

    def test_retting_i_en_versjon_uten_forslag_fra_faar_feltet_etter_kilden(self):
        """Versjonen er ført inn for hånd. Kontrolldatoen under kilden fjernes, og sporet settes inn der."""
        res = _skriv(SYNTETISK, self._retting_i_versjonen())
        linjer = res.tekst.splitlines()
        i = linjer.index('                "kilde": "https://example.invalid/prisliste",')
        assert linjer[i + 1] == f'                "forslag_fra": "fri-nettleie:testnett@{SHA}",'
        assert linjer[i + 2] == '                "energiledd_dag_eks_mva": 0.36,'
        versjon = skriver.Katalog.les(res.tekst).data["testnett"]["tariffversjoner"][0]
        assert versjon["forslag_fra"] == f"fri-nettleie:testnett@{SHA}"
        assert "kontrollert" not in versjon

    def test_ny_kjoring_etter_retting_i_versjonen_endrer_ingenting(self):
        forste = _skriv(SYNTETISK, self._retting_i_versjonen())
        andre = _skriv(forste.tekst, self._retting_i_versjonen())
        assert not andre.endret and andre.tekst == forste.tekst

    def test_retting_som_alt_er_gjort_rorer_ikke_forslag_fra(self):
        gammel_referanse = f"fri-nettleie:testnett@{'a' * 40}"
        kilde = '                "kilde": "https://example.invalid/prisliste",\n'
        tekst = SYNTETISK.replace(kilde, f'{kilde}                "forslag_fra": "{gammel_referanse}",\n')
        res = _skriv(tekst, self._retting_i_versjonen(gammel=0.30, ny=0.35))
        assert not res.endret and res.tekst == tekst

    def test_retting_i_toppnivaaet_faar_ikke_forslag_fra(self):
        res = _skriv(
            SYNTETISK,
            _forslag("testnett", [_felt(["energiledd_natt_eks_mva"], 0.2, 0.21)], endring="retting"),
        )
        assert "forslag_fra" not in res.tekst
        assert "forslag_fra" not in res.rapport["forslag"][0]

    @pytest.mark.parametrize("hale", [",  # lest mot prislisten", ", # lest", ",# lest", ","])
    def test_kontrolldatoen_fjernes_ogsaa_med_kommentar_paa_linjen(self, hale):
        gml = '                "kontrollert": "2026-12-05",\n'
        assert SYNTETISK.count(gml) == 1
        tekst = SYNTETISK.replace(gml, f'                "kontrollert": "2026-12-05"{hale}\n')
        forslag = _forslag(
            "testnett",
            [_felt(["tariffversjoner", 0, "energiledd_dag_eks_mva"], 0.35, 0.36)],
            endring="retting",
            gyldig_fra="2027-01-01",
            tariff_sti=["tariffversjoner", 0],
        )
        etter = skriver.skriv(tekst, [skriver.les_forslag(forslag)], "testnett", "dso.py").tekst
        assert "kontrollert" not in skriver.Katalog.les(etter).data["testnett"]["tariffversjoner"][0]

    def test_retting_som_alt_er_gjort_i_versjonen_rorer_ikke_kontrolldatoen(self):
        forslag = _forslag(
            "testnett",
            [_felt(["tariffversjoner", 0, "energiledd_dag_eks_mva"], 0.30, 0.35)],
            endring="retting",
            gyldig_fra="2027-01-01",
            tariff_sti=["tariffversjoner", 0],
        )
        res = _skriv(SYNTETISK, forslag)
        assert not res.endret and res.tekst == SYNTETISK
        assert skriver.MERKNAD_KONTROLLERT not in res.rapport["merknader"]

    def test_retting_i_toppnivaaet_har_ingen_kontrolldato_aa_fjerne(self):
        res = _skriv(
            SYNTETISK,
            _forslag("testnett", [_felt(["energiledd_natt_eks_mva"], 0.2, 0.21)], endring="retting"),
        )
        assert (
            skriver.Katalog.les(res.tekst).data["testnett"]["tariffversjoner"][0]["kontrollert"]
            == "2026-12-05"
        )
        assert skriver.MERKNAD_KONTROLLERT not in res.rapport["merknader"]

    def test_retting_som_alt_er_gjort_gir_ingen_endring(self):
        naa = EKTE_DATA["bkk"]["energiledd_dag_eks_mva"]
        res = _skriv(EKTE, _forslag("bkk", [_felt(["energiledd_dag_eks_mva"], 0.1, naa)], endring="retting"))
        assert not res.endret and res.tekst == EKTE

    def test_feil_gammel_verdi_avvises(self):
        naa = EKTE_DATA["bkk"]["energiledd_dag_eks_mva"]
        with pytest.raises(skriver.Avvist, match="forslaget sier gammel"):
            _skriv(
                EKTE, _forslag("bkk", [_felt(["energiledd_dag_eks_mva"], naa + 0.01, 0.5)], endring="retting")
            )

    def test_orepresisjon_skrives_som_forslaget_sier_og_merknaden_folger_med(self):
        merknad = (
            "Katalogen har hele kroner her, og forslaget er eksakt omregnet med øre. "
            "Prislisten avgjør hvordan beløpet skal stå."
        )
        gammel = EKTE_DATA["bkk"]["kapasitetstrinn"][3][1]
        res = _skriv(
            EKTE,
            _forslag(
                "bkk", [_felt(["kapasitetstrinn", 3, 1], gammel, 613.75, merknad=merknad)], endring="retting"
            ),
        )
        (endring,) = _endrede_linjer(EKTE, res.tekst)
        assert "(15, 613.75)," in res.tekst.splitlines()[endring[3]]
        assert res.rapport["merknader"] == [merknad]
        assert res.rapport["forslag"][0]["merknader"] == [merknad]
        assert merknad not in res.tekst


# ---------------------------------------------------------------------------
# Ny versjon i de ulike formene


SYNTETISK = '''\
"""Syntetisk katalog for skrivertestene. Tallene er oppdiktet."""

from typing import Final

FASTLEDD_MND_MAX: Final[str] = "MND_MAX"

DSO_LIST: Final[dict] = {
    "testnett": {
        "name": "Testnett",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        "energiledd_dag_eks_mva": 0.30,  # 30 øre
        "energiledd_natt_eks_mva": 0.20,
        "fastledd_metode": FASTLEDD_MND_MAX,
        "kapasitetstrinn": [
            (5, 100.50),
            (float("inf"), 400),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://example.invalid/prisliste",
                "kontrollert": "2026-12-05",
                "energiledd_dag_eks_mva": 0.35,
                "energiledd_natt_eks_mva": 0.20,
                "fastledd_metode": FASTLEDD_MND_MAX,
                "kapasitetstrinn": [
                    (5, 100.50),
                    (float("inf"), 400),
                ],
            },
        ],
    },
    "nabo": {
        "name": "Nabo",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        "energiledd_dag_eks_mva": 0.25,
        "energiledd_natt_eks_mva": 0.25,
        "kapasitetstrinn": [],
    },
}
'''


class TestNyVersjon:
    def test_syntetisk_kilde_er_formatert(self):
        assert skriver.ruff_formatert(SYNTETISK, "dso.py") == SYNTETISK

    def test_legges_nederst_etter_eksisterende_versjon(self):
        data = skriver.Katalog.les(SYNTETISK).data["testnett"]
        forslag = _forslag(
            "testnett",
            [_felt(["tariffversjoner", 0, "energiledd_natt_eks_mva"], 0.2, 0.22)],
            gyldig_fra="2027-07-01",
            tariff_sti=["tariffversjoner", 0],
        )
        res = _skriv(SYNTETISK, forslag)
        tillagt = _bare_tillegg_i(SYNTETISK, res.tekst, "testnett")
        assert tillagt[0] == "            {"
        versjoner = skriver.Katalog.les(res.tekst).data["testnett"]["tariffversjoner"]
        assert versjoner[0] == data["tariffversjoner"][0]
        assert versjoner[1]["gyldig_fra"] == "2027-07-01"
        assert versjoner[1]["energiledd_dag_eks_mva"] == 0.35
        assert versjoner[1]["energiledd_natt_eks_mva"] == 0.22
        # Bladene kopieres ordrett: navnet og 100.50 står som i versjonen før.
        assert '                "fastledd_metode": FASTLEDD_MND_MAX,' in tillagt
        assert "                    (5, 100.50)," in tillagt
        # Metadata fra versjonen før blir ikke med.
        assert not any("kontrollert" in linje or "example.invalid" in linje for linje in tillagt)

    def test_feil_grunnlag_avvises(self):
        forslag = _forslag(
            "testnett",
            [_felt(["energiledd_natt_eks_mva"], 0.2, 0.22)],
            gyldig_fra="2027-07-01",
            tariff_sti=[],
        )
        with pytest.raises(skriver.Avvist, match="tariffen dagen før"):
            _skriv(SYNTETISK, forslag)

    def test_dato_foran_siste_versjon_avvises(self):
        forslag = _forslag(
            "testnett", [_felt(["energiledd_natt_eks_mva"], 0.2, 0.22)], gyldig_fra="2026-07-01"
        )
        with pytest.raises(skriver.Avvist, match="nederst"):
            _skriv(SYNTETISK, forslag)

    def test_samme_dato_med_andre_tall_avvises(self):
        forslag = _forslag(
            "testnett", [_felt(["energiledd_dag_eks_mva"], 0.3, 0.36)], gyldig_fra="2027-01-01"
        )
        with pytest.raises(skriver.Avvist, match="retting"):
            _skriv(SYNTETISK, forslag)

    def test_samme_dato_med_samme_tall_er_alt_fort_inn(self):
        # Versjonen fra 2027 er toppnivået med ny dagsats, og eieren har
        # kontrollert den. Robotens forslag om det samme endrer ingenting.
        forslag = _forslag(
            "testnett", [_felt(["energiledd_dag_eks_mva"], 0.3, 0.35)], gyldig_fra="2027-01-01"
        )
        res = _skriv(SYNTETISK, forslag)
        assert not res.endret
        assert res.rapport["forslag"][0]["status"] == "alt_ført_inn"

    def test_to_versjoner_og_en_retting_i_samme_kjoring(self):
        nabo = [
            _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)], gyldig_fra="2027-01-01"),
            _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.27)], gyldig_fra="2027-07-01"),
            _forslag("nabo", [_felt(["energiledd_natt_eks_mva"], 0.25, 0.24)], endring="retting"),
        ]
        res = _skriv(SYNTETISK, *reversed(nabo))
        data = skriver.Katalog.les(res.tekst).data["nabo"]
        assert data["energiledd_natt_eks_mva"] == 0.24
        assert [v["gyldig_fra"] for v in data["tariffversjoner"]] == ["2027-01-01", "2027-07-01"]
        # Versjonene bygger på tariffen slik den sto før kjøringen.
        assert [v["energiledd_natt_eks_mva"] for v in data["tariffversjoner"]] == [0.25, 0.25]
        assert not _skriv(res.tekst, *nabo).endret

    @pytest.mark.parametrize(
        ("dso_id", "metode"),
        [
            ("bkk", None),
            ("sor_aurdal_energi", "FASTLEDD_MND_MAX"),
            ("alut", "FASTLEDD_OV_TREFASE"),
            ("fjellnett", "FASTLEDD_FEM_VEKTET_AR"),
            ("tinfos", "FASTLEDD_UKJENT"),
        ],
    )
    def test_de_fem_fastledd_modellene(self, dso_id, metode, tmp_path):
        forslag = _syntetisk_versjon(dso_id)
        res = _skriv(EKTE, forslag)
        tillagt = _bare_tillegg_i(EKTE, res.tekst, dso_id)
        metodelinjer = [linje.strip() for linje in tillagt if '"fastledd_metode"' in linje]
        assert metodelinjer == ([] if metode is None else [f'"fastledd_metode": {metode},'])
        modul = _importer(res.tekst, tmp_path, f"dso_{dso_id}")
        foer = tariff_ved(EKTE_DATA[dso_id], date(2098, 12, 31))
        etter = tariff_ved(modul.DSO_LIST[dso_id], date(2099, 1, 1))
        assert etter.fastledd_metode == foer.fastledd_metode
        assert etter.fastledd_sesongfaktor == foer.fastledd_sesongfaktor
        assert etter.energiledd_dag_eks_mva == round(foer.energiledd_dag_eks_mva + 0.0123, 4)
        assert tariff_ved(modul.DSO_LIST[dso_id], date(2098, 12, 31)) == foer

    def test_liste_som_ikke_faar_plass_lenger_inne_brettes_ut(self):
        # Linjen er 103 tegn på toppnivået. Åtte tegn lenger inne i versjonen
        # blir den 111, over bredden ruff formaterer til, og ruff ville brettet
        # den ut. Skriveren må gjøre det samme, ellers feiler egenkontrollen.
        dager = ", ".join(f'"01-0{i}"' for i in range(1, 9))
        linje = f'        "helligdager_ekstra": [{dager}],'
        assert len(linje) == 103
        tekst = SYNTETISK.replace(
            '        "kapasitetstrinn": [],\n', f'{linje}\n        "kapasitetstrinn": [],\n'
        )
        assert skriver.ruff_formatert(tekst, "dso.py") == tekst
        res = _skriv(tekst, _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)]))
        tillagt = _bare_tillegg_i(tekst, res.tekst, "nabo")
        assert '                "helligdager_ekstra": [' in tillagt
        assert '                    "01-08",' in tillagt
        assert skriver.Katalog.les(res.tekst).data["nabo"]["tariffversjoner"][0]["helligdager_ekstra"] == [
            f"01-0{i}" for i in range(1, 9)
        ]

    def test_sesongperioder_og_desimaler_fra_prislisten(self):
        forslag = _syntetisk_versjon("nettselskapet")
        res = _skriv(EKTE, forslag)
        tillagt = _bare_tillegg_i(EKTE, res.tekst, "nettselskapet")
        assert '                "energiledd_perioder": [' in tillagt
        # Uendrede trinn skal beholde skrivemåten fra tariffen forslaget bygger på,
        # også når det er en datert versjon med en annen pris enn på toppnivået.
        katalog = skriver.Katalog.les(EKTE)
        sti = (*forslag["tariff_sti"], "kapasitetstrinn", 2)
        trinn = skriver.node_ved(katalog.oppforing("nettselskapet")[1], sti)
        assert trinn is not None
        assert f"                    {katalog.utsnitt(trinn)}," in tillagt
        # Kommentarene i den gamle tariffen beskriver den, ikke den nye.
        assert not any("#" in linje for linje in tillagt)


class TestKapasitetstrinnUtenKilde:
    """Et forslag kan aldri gi trinn til en oppføring som ikke har dem."""

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    @pytest.mark.parametrize(
        "sti",
        [
            ["kapasitetstrinn", 0, 1],
            ["kapasitetstrinn", 0, 0],
            ["kapasitetstrinn_per_boligtype", "fritidsbolig", 0, 1],
        ],
    )
    def test_avvises(self, endring, sti):
        with pytest.raises(skriver.MaaForesForHaand, match="antall kapasitetstrinn"):
            _skriv(_frosset(), _forslag("alut", [_felt(sti, 300, 350)], endring=endring))

    def test_tom_liste_kopieres_som_tom(self):
        tekst = _frosset()
        forslag = _forslag("alut", [_felt(["energiledd_dag_eks_mva"], 0.121, 0.13)])
        tillagt = _bare_tillegg_i(tekst, _skriv(tekst, forslag).tekst, "alut")
        assert '                "kapasitetstrinn": [],' in tillagt

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    def test_flere_trinn_enn_listen_maa_fores_inn_for_haand(self, endring):
        forslag = _forslag("bkk", [_felt(["kapasitetstrinn", 10, 1], 100, 120)], endring=endring)
        with pytest.raises(skriver.MaaForesForHaand, match="for hånd"):
            _skriv(_frosset(), forslag)

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    def test_feil_form_paa_trinnet_sier_at_formatet_ikke_stemmer(self, endring):
        """BKK har trinnene som (grense, pris). En sti med «pris» endrer ikke antallet."""
        gammel = EKTE_DATA["bkk"]["kapasitetstrinn"][0][1]
        forslag = _forslag(
            "bkk", [_felt(["kapasitetstrinn", 0, "pris"], gammel, gammel + 10)], endring=endring
        )
        with pytest.raises(skriver.MaaForesForHaand) as feil:
            _skriv(_frosset(), forslag)
        assert "tuppelformat" in str(feil.value) and "Formatet stemmer ikke" in str(feil.value)
        assert "antall kapasitetstrinn" not in str(feil.value)

    def test_trinntabell_for_ny_boligtype_maa_fores_inn_for_haand(self):
        forslag = _forslag("bkk", [_felt(["kapasitetstrinn_per_boligtype", "fritidsbolig", 0, 1], 100, 120)])
        with pytest.raises(skriver.MaaForesForHaand, match="for hånd"):
            _skriv(_frosset(), forslag)

    def test_kommandolinjen_skiller_for_haand_fra_avvist(self, tmp_path, capsys):
        forslag = tmp_path / "forslag.json"
        forslag.write_text(
            json.dumps({"forslag": [_forslag("bkk", [_felt(["kapasitetstrinn", 10, 1], 100, 120)])]}),
            encoding="utf-8",
        )
        dso = tmp_path / "dso.py"
        dso.write_text(_frosset(), encoding="utf-8")
        rapport = tmp_path / "rapport.json"
        kode = skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--rapport-ut", str(rapport)])
        assert kode == skriver.EXIT_FOR_HAAND
        assert dso.read_text(encoding="utf-8") == _frosset()
        assert "for hånd" in capsys.readouterr().err
        lest = json.loads(rapport.read_text(encoding="utf-8"))
        assert lest["endret"] is False
        assert lest["for_haand"] is True
        assert "antall kapasitetstrinn" in lest["avvist"]


# ---------------------------------------------------------------------------
# Ekstern inndata


GYLDIG = _forslag("bkk", [_felt(["energiledd_dag_eks_mva"], 0.2877, 0.3)], endring="retting")


def _med(**endret: Any) -> dict[str, Any]:
    return {**copy.deepcopy(GYLDIG), **endret}


def _med_felt(**endret: Any) -> dict[str, Any]:
    forslag = copy.deepcopy(GYLDIG)
    forslag["felt"][0].update(endret)
    return forslag


class TestAvvisning:
    """Bare tall, ISO-datoer og slug etter strengt mønster kan skrives."""

    def test_gyldig_forslag_gaar_gjennom(self):
        assert _skriv(_frosset(), GYLDIG).endret

    @pytest.mark.parametrize(
        "forslag",
        [
            _med_felt(ny="0.3"),
            _med_felt(ny='0.3, "name": "x"'),
            _med_felt(ny=float("nan")),
            _med_felt(ny=float("inf")),
            _med_felt(ny=1e-07),
            _med_felt(ny=True),
            _med_felt(ny=None),
            _med_felt(ny=[0.3]),
            _med_felt(ny=2.0),
            _med_felt(ny=-0.6),
            _med_felt(ny=0.1234567),
            _med_felt(sti=["name"]),
            _med_felt(sti=["url"]),
            _med_felt(sti=["energiledd_dag_eks_mva", 0]),
            _med_felt(sti=['energiledd_dag_eks_mva"']),
            _med_felt(sti=[True]),
            _med_felt(sti=[]),
            _med_felt(sti="energiledd_dag_eks_mva"),
            _med_felt(merknad=3),
            _med_felt(gammel_er_standard="ja"),
            _med(slug="BKK"),
            _med(slug="bkk@x"),
            _med(slug="bkk\nimport os"),
            _med(slug="a" * 65),
            _med(fri_nettleie_sha="42d18e8"),
            _med(fri_nettleie_sha=SHA.upper()),
            _med(gyldig_fra="2027-02-30"),
            _med(gyldig_fra="2027-01-01\n"),
            _med(gyldig_fra="2027-1-1"),
            _med(gyldig_til="snart"),
            _med(dso_id='bkk"'),
            _med(dso_id="finnes_ikke"),
            _med(endring="slett"),
            _med(tariff_sti=["kapasitetstrinn"]),
            _med(tariff_sti=["tariffversjoner", "0"]),
            _med(felt=[]),
            _med(felt=[GYLDIG["felt"][0], GYLDIG["felt"][0]]),
        ],
    )
    def test_avvises(self, forslag):
        with pytest.raises(skriver.Avvist):
            _skriv(_frosset(), forslag)

    def test_time_maa_vaere_heltall(self):
        forslag = _forslag("bkk", [_felt(["dag_start_time"], 6, 8.0, standard=True)])
        with pytest.raises(skriver.Avvist, match="heltall"):
            _skriv(_frosset(), forslag)

    def test_bare_valgfrie_skalarer_kan_mangle(self):
        # Frosset BKK: forslaget bygger på toppnivået, og det gjør det ikke
        # lenger i den ekte filen når BKK har fått en versjon.
        forslag = _forslag("bkk", [_felt(["energiledd_dag_eks_mva"], 0.2877, 0.3, standard=True)])
        with pytest.raises(skriver.Avvist, match="kan mangle"):
            _skriv(_med_frosset_bkk(), forslag)

    @pytest.mark.parametrize(
        "rel",
        [
            ("name",),
            ("prisomrade",),
            ("supported",),
            ("url",),
            ("tiltakssone",),
            ("avgiftssone",),
            ("terskel_inkludert",),
            ("kildegrense_kw",),
            ("helligdager_ekstra", 0),
            ("fastledd_metode",),
            ("fastledd_sesongfaktor", 1),
            ("fastledd_sikringstrinn", 0, "id"),
            ("energiledd_perioder", 0, "fra"),
            ("gyldig_fra",),
            ("kilde",),
            ("kontrollert",),
            ("forslag_fra",),
            ("tariffversjoner", 0, "energiledd_dag_eks_mva"),
        ],
    )
    def test_felt_utenfor_listen_kan_ikke_skrives(self, rel):
        """Det er listen over skrivbare felt som stopper stien, ikke verdien som tilfeldigvis står der."""
        with pytest.raises(skriver.Avvist, match="ikke et felt skriveren kan skrive"):
            skriver.feltart(rel)

    def test_tall_utenfor_listen_byttes_ikke_selv_om_gammel_verdi_stemmer(self):
        dso_id = next(i for i in sorted(EKTE_DATA) if EKTE_DATA[i].get("fastledd_sesongfaktor"))
        maaned, faktor = next(iter(EKTE_DATA[dso_id]["fastledd_sesongfaktor"].items()))
        forslag = _forslag(
            dso_id, [_felt(["fastledd_sesongfaktor", maaned], faktor, faktor + 0.5)], endring="retting"
        )
        with pytest.raises(skriver.Avvist, match="ikke et felt skriveren kan skrive"):
            _skriv(EKTE, forslag)

    def test_tekst_i_forslaget_havner_aldri_i_filen(self):
        """Merknader og kilder er tekst fra kjeden. De går til rapporten, ikke til dso.py."""
        lur = '"); import os; os.system("x") #'
        forslag = _med_felt(merknad=lur)
        forslag["kilder"] = [lur]
        forslag["tidsregel"] = {"forklaring": lur}
        res = _skriv(_frosset(), forslag)
        assert lur not in res.tekst
        assert res.rapport["merknader"] == [lur]

    def test_forslag_for_et_annet_nettselskap_avvises(self):
        lest = [skriver.les_forslag(GYLDIG)]
        with pytest.raises(skriver.Avvist, match="samme nettselskap"):
            skriver.skriv(_frosset(), lest, "elvia")


# ---------------------------------------------------------------------------
# Egenkontrollen stopper feil fra skriveren selv


class TestEgenkontroll:
    """Hver av kontrollene stopper et resultat som er galt, før noe skrives."""

    def test_feil_tall_i_versjonen(self, monkeypatch):
        ekte = skriver.versjonstekst

        def feil_tall(*args: Any, **kwargs: Any) -> str:
            return ekte(*args, **kwargs).replace("0.3968", "0.3969")

        monkeypatch.setattr(skriver, "versjonstekst", feil_tall)
        with pytest.raises(skriver.Egenkontrollfeil, match="tilsiktede"):
            skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_endring_utenfor_oppforingen(self, monkeypatch):
        ekte = skriver.anvend

        def ogsaa_utenfor(tekst: str, endringer: list[Any]) -> str:
            return ekte(tekst, endringer).replace("Sist kontrollert: Oktober 2026.", "Sist kontrollert: nå.")

        monkeypatch.setattr(skriver, "anvend", ogsaa_utenfor)
        with pytest.raises(skriver.Egenkontrollfeil, match="utenfor"):
            skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_resultat_ruff_ville_endret(self, monkeypatch):
        ekte = skriver.versjonstekst

        def ekstra_mellomrom(*args: Any, **kwargs: Any) -> str:
            return ekte(*args, **kwargs).replace('"kilde": ', '"kilde":  ')

        monkeypatch.setattr(skriver, "versjonstekst", ekstra_mellomrom)
        with pytest.raises(skriver.Egenkontrollfeil, match="ruff"):
            skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_resultat_som_ikke_parser(self, monkeypatch):
        ekte = skriver.versjonstekst
        monkeypatch.setattr(skriver, "versjonstekst", lambda *a, **k: ekte(*a, **k).replace("},", "},,"))
        with pytest.raises(skriver.Egenkontrollfeil, match="kan ikke leses"):
            skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_kjoring_som_ikke_er_idempotent(self, monkeypatch):
        ekte = skriver.planlegg
        kall = {"n": 0}

        def ny_endring_hver_gang(*args: Any, **kwargs: Any) -> Any:
            plan = ekte(*args, **kwargs)
            kall["n"] += 1
            if kall["n"] > 1:
                plan.endringer.append(skriver.Tekstendring(0, 0, "", 99))
            return plan

        monkeypatch.setattr(skriver, "planlegg", ny_endring_hver_gang)
        with pytest.raises(skriver.Egenkontrollfeil, match="igjen"):
            skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")

    def test_kommandolinjen_skriver_ingenting_ved_feil(self, monkeypatch, tmp_path):
        monkeypatch.setattr(skriver, "versjonstekst", lambda *a, **k: "")
        forslag = tmp_path / "forslag.json"
        forslag.write_text(json.dumps(BKK_2027), encoding="utf-8")
        dso = tmp_path / "dso.py"
        dso.write_text(_med_frosset_bkk(), encoding="utf-8")
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso)]) == 1
        assert dso.read_text(encoding="utf-8") == _med_frosset_bkk()


# ---------------------------------------------------------------------------
# Datoer, ukjent nettselskap, grenser, standardverdier og videreførte felt


class TestDatoer:
    """Ugyldige og ytterliggående datoer avvises med melding, aldri med en traceback."""

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    @pytest.mark.parametrize(
        "dato",
        ["0001-01-01", "1999-12-31", "2101-01-01", "9999-12-31", "2027-02-29", "2027-04-31", "2027-13-01"],
    )
    def test_avvises(self, dato, endring):
        forslag = _forslag(
            "nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)], gyldig_fra=dato, endring=endring
        )
        with pytest.raises(skriver.Avvist, match="gyldig_fra"):
            _skriv(SYNTETISK, forslag)

    @pytest.mark.parametrize("dato", ["0001-01-01", "9999-12-31", "2101-01-01"])
    def test_gyldig_til_utenfor_spennet_avvises(self, dato):
        forslag = _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)])
        forslag["gyldig_til"] = dato
        with pytest.raises(skriver.Avvist, match="gyldig_til"):
            _skriv(SYNTETISK, forslag)

    @pytest.mark.parametrize("dato", ["2028-02-29", "2028-03-01", "2000-01-01", "2100-12-31"])
    def test_skuddag_og_ytterpunkter_i_spennet_skrives(self, dato):
        res = _skriv(
            SYNTETISK, _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)], gyldig_fra=dato)
        )
        versjon = skriver.Katalog.les(res.tekst).data["nabo"]["tariffversjoner"][0]
        assert versjon["gyldig_fra"] == dato

    def test_kommandolinjen_gir_melding_og_rorer_ikke_filen(self, tmp_path, capsys):
        forslag = tmp_path / "forslag.json"
        forslag.write_text(
            json.dumps(
                {
                    "forslag": [
                        _forslag(
                            "nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)], gyldig_fra="0001-01-01"
                        )
                    ]
                }
            ),
            encoding="utf-8",
        )
        dso = tmp_path / "dso.py"
        dso.write_text(SYNTETISK, encoding="utf-8")
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso)]) == 1
        assert dso.read_text(encoding="utf-8") == SYNTETISK
        feil = capsys.readouterr().err
        assert "gyldig_fra" in feil and "Traceback" not in feil


class TestUkjentNettselskap:
    """En skrivefeil i --dso skal ikke bli en stille grønn kjøring."""

    @pytest.fixture
    def filer(self, tmp_path) -> tuple[Path, Path]:
        forslag = tmp_path / "forslag.json"
        forslag.write_text(json.dumps(BKK_2027), encoding="utf-8")
        dso = tmp_path / "dso.py"
        dso.write_text(_med_frosset_bkk(), encoding="utf-8")
        return forslag, dso

    def test_navn_som_ikke_finnes_i_katalogen_gir_feil(self, filer, capsys):
        forslag, dso = filer
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--dso", "bkkk"]) == 2
        assert "bkkk" in capsys.readouterr().err

    def test_navn_som_ikke_folger_monsteret_gir_feil(self, filer):
        forslag, dso = filer
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--dso", "BKK"]) == 2

    def test_kjent_nettselskap_uten_forslag_er_ingen_endring(self, filer, capsys):
        forslag, dso = filer
        assert skriver.main(["--forslag", str(forslag), "--dso-fil", str(dso), "--dso", "elvia"]) == 0
        assert "Ingen forslag for elvia" in capsys.readouterr().out


class TestGrenserFolgerSatsforslag:
    """Skriveren har sine egne grenser, men de skal være satsforslags, regnet om til dso.py."""

    def test_grensene_er_de_samme(self):
        sys.path.insert(0, str(SCRIPTS))
        satsforslag = importlib.import_module("satsforslag")
        lav, hoy = satsforslag.ENERGILEDD_ORE
        assert skriver.ENERGILEDD[1:] == (lav / 100, hoy / 100)
        assert skriver.KW[1:] == satsforslag.TERSKEL
        assert skriver.KR_AAR[1:] == satsforslag.FASTLEDD_KR_AAR
        # Høyeste årspris med 25 % mva delt på 12, rundet opp til øre slik
        # satsforslag runder den nye verdien.
        maks = math.ceil(satsforslag.FASTLEDD_KR_AAR[1] * 125 / 12) / 100
        assert skriver.KR_MND[1:] == (satsforslag.FASTLEDD_KR_AAR[0], maks)


class TestStandardverdier:
    """gammel_er_standard betyr det samme for retting og ny versjon."""

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    def test_felt_som_finnes_kan_ikke_vaere_standard(self, endring):
        tekst = SYNTETISK.replace(
            '        "energiledd_natt_eks_mva": 0.25,\n',
            '        "energiledd_natt_eks_mva": 0.25,\n        "dag_start_time": 7,\n',
        )
        # Forslaget sier at feltet mangler og har standardverdien 6, men filen har 7.
        forslag = _forslag("nabo", [_felt(["dag_start_time"], 6, 8, standard=True)], endring=endring)
        with pytest.raises(skriver.Avvist, match="forslaget sier at feltet mangler"):
            _skriv(tekst, forslag)

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    @pytest.mark.parametrize(
        ("navn", "feil"), [("dag_start_time", 7), ("dag_slutt_time", 21), ("helg_som_natt", False)]
    )
    def test_standard_maa_vaere_standardverdien(self, endring, navn, feil):
        ny = True if navn == "helg_som_natt" else 8
        forslag = _forslag("nabo", [_felt([navn], feil, ny, standard=True)], endring=endring)
        with pytest.raises(skriver.Avvist, match="standardverdien"):
            _skriv(SYNTETISK, forslag)

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    @pytest.mark.parametrize(
        "felt",
        [
            [_felt(["dag_start_time"], 6, 23, standard=True)],
            [_felt(["dag_slutt_time"], 22, 5, standard=True)],
            [
                _felt(["dag_start_time"], 6, 24, standard=True),
                _felt(["dag_slutt_time"], 22, 0, standard=True),
            ],
            [
                _felt(["dag_start_time"], 6, 20, standard=True),
                _felt(["dag_slutt_time"], 22, 8, standard=True),
            ],
            [
                _felt(["dag_start_time"], 6, 10, standard=True),
                _felt(["dag_slutt_time"], 22, 10, standard=True),
            ],
        ],
    )
    def test_dagvinduet_maa_henge_sammen(self, endring, felt):
        with pytest.raises(skriver.Avvist, match="dagvinduet"):
            _skriv(SYNTETISK, _forslag("nabo", felt, endring=endring))

    @pytest.mark.parametrize("endring", ["ny_versjon", "retting"])
    def test_gyldig_dagvindu_skrives(self, endring):
        felt = [
            _felt(["dag_start_time"], 6, 0, standard=True),
            _felt(["dag_slutt_time"], 22, 24, standard=True),
        ]
        res = _skriv(SYNTETISK, _forslag("nabo", felt, endring=endring))
        data = skriver.Katalog.les(res.tekst).data["nabo"]
        tariff = data["tariffversjoner"][0] if endring == "ny_versjon" else data
        assert (tariff["dag_start_time"], tariff["dag_slutt_time"]) == (0, 24)


class TestVidereforteHelligdager:
    """helligdager_ekstra krever faktura. Videreført til en ny periode må det bekreftes."""

    def test_bkk_2027_har_merknaden(self):
        res = skriver.skriv(_med_frosset_bkk(), skriver.les_forslagsfil(BKK_2027), "bkk")
        (rad,) = res.rapport["forslag"]
        assert skriver.MERKNAD_HELLIGDAGER in rad["merknader"]
        assert skriver.MERKNAD_HELLIGDAGER in res.rapport["merknader"]
        assert "helligdager_ekstra" in skriver.MERKNAD_HELLIGDAGER

    def test_ingen_merknad_uten_feltet(self):
        res = _skriv(SYNTETISK, _forslag("nabo", [_felt(["energiledd_dag_eks_mva"], 0.25, 0.26)]))
        assert res.rapport["merknader"] == []

    def test_ingen_merknad_ved_retting(self):
        gammel = BKK_2027["forslag"][0]["felt"][2]["gammel"]
        forslag = _forslag("bkk", [_felt(["energiledd_dag_eks_mva"], gammel, 0.3)], endring="retting")
        assert _skriv(_med_frosset_bkk(), forslag).rapport["merknader"] == []
