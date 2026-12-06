"""Tester for scripts/satsforslag.py.

Forslagene skal en dag bli kodeendringer i dso.py, laget av en jobb som leser
ekstern inndata. Derfor testes både at riktige felt og tall kommer ut, og at
alt som ikke ser ut som en tariff stopper før det blir et forslag.

Utsnittene i fixtures/fri_nettleie er ordrette kopier fra fri-nettleie
(CC BY 4.0) med commit-SHA i første linje. Katalogen er syntetisk, så testene
ikke endrer seg når dso.py får nye satser. Ingen test går på nett.
"""

from __future__ import annotations

import copy
import importlib
import json
import sys
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
sjekk = importlib.import_module("sjekk_mot_fri_nettleie")
satsforslag = importlib.import_module("satsforslag")

FIXTURER = Path(__file__).parent / "fixtures" / "fri_nettleie"
UTSNITT = FIXTURER / "utsnitt"
ENDRET_DAGSATS = FIXTURER / "endret_dagsats"
SHA = "42d18e8dc4bda4c38faf2ecff1ba6129c7712363"
DESEMBER = date(2026, 12, 5)
I_DAG = date(2026, 12, 5)

# BKKs tariff fra 2027-01-01 i utsnittet, regnet om til katalogens enheter.
BKK_2027: dict = {
    "gyldig_fra": "2027-01-01",
    "kilde": "https://example.invalid/bkk-2027",
    "energiledd_dag_eks_mva": 0.3968,
    "energiledd_natt_eks_mva": 0.1568,
    # Høylast 8-19 på virkedager er dag fra 08 til 20, helg og helligdager natt.
    "dag_start_time": 8,
    "dag_slutt_time": 20,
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
        (float("inf"), 9000),
    ],
}

# Stemmer med utsnittene på 2026-12-05, også med BKKs kommende tariff.
KATALOG: dict = {
    "bkk": {
        "name": "BKK",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid/bkk",
        "energiledd_dag_eks_mva": 0.2877,
        "energiledd_natt_eks_mva": 0.105,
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
        "tariffversjoner": [BKK_2027],
    },
    "alut": {
        "name": "Alut",
        "prisomrade": "NO4",
        "supported": True,
        "url": "https://example.invalid/alut",
        "energiledd_dag_eks_mva": 0.121,
        "energiledd_natt_eks_mva": 0.121,
        "fastledd_metode": "OV_TREFASE",
        "fastledd_sikringstrinn": [
            {"id": "inntil", "label": "Inntil 3 x 125 A", "kr_mnd": 292},
            {"id": "over", "label": "Over 3 x 125 A", "kr_mnd": 375},
        ],
        "kapasitetstrinn": [],
    },
    "fjellnett": {
        "name": "Fjellnett",
        "prisomrade": "NO1",
        "supported": True,
        "url": "https://example.invalid/fjellnett",
        "energiledd_dag_eks_mva": 0.148,
        "energiledd_natt_eks_mva": 0.148,
        "fastledd_metode": "FEM_VEKTET_ÅR",
        "fastledd_lineaer": {"grunnbelop_aar_eks_mva": 2000, "sats_kw_aar_eks_mva": 589},
        "kapasitetstrinn": [],
    },
    "midtnett": {
        "name": "Midtnett",
        "prisomrade": "NO1",
        "supported": True,
        "url": "https://example.invalid/midtnett",
        "energiledd_dag_eks_mva": 0.31,
        "energiledd_natt_eks_mva": 0.26,
        "kapasitetstrinn": [
            (5, 275),
            (10, 413),
            (15, 625),
            (20, 938),
            (25, 1250),
            (50, 1746),
            (75, 2620),
            (100, 3250),
            (float("inf"), 3750),
        ],
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (5, 330),
                (10, 495),
                (15, 750),
                (20, 1125),
                (25, 1500),
                (50, 2096),
                (75, 3144),
                (100, 3900),
                (float("inf"), 4500),
            ],
        },
    },
    "nettselskapet": {
        "name": "Nettselskapet",
        "prisomrade": "NO3",
        "supported": True,
        "url": "https://example.invalid/nettselskapet",
        "energiledd_dag_eks_mva": 0.127,
        "energiledd_natt_eks_mva": 0.027,
        "energiledd_perioder": [
            {"fra": "11-01", "til": "04-30", "dag_eks_mva": 0.127, "natt_eks_mva": 0.027},
            {"fra": "05-01", "til": "10-31", "dag_eks_mva": 0.116, "natt_eks_mva": 0.016},
        ],
        "kapasitetstrinn": [
            (2, 163),
            (5, 300),
            (10, 513),
            (15, 763),
            (20, 988),
            (25, 1238),
            (50, 2125),
            (float("inf"), 3325),
        ],
    },
}


@pytest.fixture
def katalog(monkeypatch):
    """Syntetisk katalog og tom unntaksliste. Gir katalogen tilbake for justering."""
    kopi = copy.deepcopy(KATALOG)
    monkeypatch.setattr(sjekk, "DSO_LIST", kopi)
    monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {})
    return kopi


def _forslag(mappe: Path = UTSNITT, paa: date = DESEMBER, **kwargs) -> dict:
    return satsforslag.lag_forslag(mappe, paa, I_DAG, **kwargs)


def _kopier_utsnitt(tmp_path: Path, slug: str, endre=None) -> Path:
    """Kopier et utsnitt til tmp_path, eventuelt med en endring i teksten."""
    tekst = (UTSNITT / f"{slug}.yml").read_text()
    if endre:
        tekst = endre(tekst)
    (tmp_path / f"{slug}.yml").write_text(tekst)
    return tmp_path


class TestForslag:
    def test_uendrede_utsnitt_gir_ingen_forslag(self, katalog):
        resultat = _forslag()
        assert resultat["forslag"] == []
        assert resultat["ikke_forslag"] == []
        assert resultat["ufullstendig"] == []
        assert resultat["avviste_filer"] == []

    def test_endret_dagsats_gir_ett_forslag_med_ett_felt(self, katalog):
        (forslag,) = _forslag(ENDRET_DAGSATS, filter_ids={"bkk"})["forslag"]
        assert forslag == {
            "dso_id": "bkk",
            "slug": "bkk",
            "fri_nettleie_sha": SHA,
            "gyldig_fra": "2026-01-01",
            "gyldig_til": "2027-01-01",
            "sist_oppdatert": "2026-12-01",
            "kilder": [
                "https://www.bkk.no/alt-om-nettleie/nettleiepriser",
                "https://www.bkk.no/nettleiepriser/priser-privatkunder",
                "https://www.bkk.no/alt-om-nettleie/nettleie-for-bedriftskunder",
            ],
            "tariff_sti": [],
            "endring": "retting",
            "tidsregel": None,
            "felt": [
                {
                    "sti": ["energiledd_dag_eks_mva"],
                    "kundegruppe": "husholdning",
                    "gammel": 0.2877,
                    "ny": 0.2977,
                    "raaverdi": 29.77,
                    "raaenhet": "øre/kWh",
                    "omregning": sjekk.OMREGNING_ORE,
                    "omregnet": False,
                    "mva_sats": None,
                    "merknad": None,
                    "gammel_er_standard": False,
                }
            ],
        }

    def test_dempet_funn_gir_ingen_forslag(self, katalog, monkeypatch):
        unntak = sjekk.Unntak(sjekk.FELT_DAG, "28.77 vs 29.77 øre", date(2099, 1, 1), "Testunntak.")
        monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {"bkk": (unntak,)})
        resultat = _forslag(ENDRET_DAGSATS, filter_ids={"bkk"})
        assert resultat["forslag"] == []
        assert resultat["ikke_forslag"] == []

    def test_utlopt_unntak_demper_ikke(self, katalog, monkeypatch):
        unntak = sjekk.Unntak(sjekk.FELT_DAG, "28.77 vs 29.77 øre", I_DAG, "Utløper i dag.")
        monkeypatch.setattr(sjekk, "KJENTE_AVVIK", {"bkk": (unntak,)})
        assert len(_forslag(ENDRET_DAGSATS, filter_ids={"bkk"})["forslag"]) == 1

    def test_kommende_tariff_regnes_om_med_mva(self, katalog):
        """BKK fra 2027: nye satser i hvert felt, fastleddet fra kr/år til kr/mnd inkl. mva."""
        del katalog["bkk"]["tariffversjoner"]
        (forslag,) = _forslag(paa=date(2027, 1, 15), filter_ids={"bkk"})["forslag"]
        assert (forslag["gyldig_fra"], forslag["gyldig_til"]) == ("2027-01-01", None)
        felt = {tuple(f["sti"]): f for f in forslag["felt"]}
        assert felt[("energiledd_dag_eks_mva",)]["ny"] == 0.3968
        assert felt[("energiledd_natt_eks_mva",)]["ny"] == 0.1568
        trinn1 = felt[("kapasitetstrinn", 0, 1)]
        assert (trinn1["gammel"], trinn1["ny"], trinn1["raaverdi"]) == (155, 200, 1920)
        assert (trinn1["omregnet"], trinn1["mva_sats"]) == (True, 0.25)
        assert [tuple(f["sti"]) for f in forslag["felt"]] == [
            ("dag_slutt_time",),
            ("dag_start_time",),
            ("energiledd_dag_eks_mva",),
            ("energiledd_natt_eks_mva",),
            *[("kapasitetstrinn", i, 1) for i in range(10)],
        ]

    def test_mva_slaas_opp_paa_tariffens_dato(self, katalog, monkeypatch):
        kall = []

        def mva(sone, dato):
            kall.append((sone, dato))
            return 0.25

        monkeypatch.setattr(satsforslag, "get_mva_sats_ved", mva)
        del katalog["bkk"]["tariffversjoner"]
        _forslag(paa=date(2027, 1, 15), filter_ids={"bkk"})
        assert set(kall) == {("standard", date(2027, 1, 1))}

    def test_mva_fri_sone_deler_paa_tolv(self, katalog):
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 380
        (forslag,) = _forslag(filter_ids={"alut"})["forslag"]
        (felt,) = forslag["felt"]
        assert felt["sti"] == ["fastledd_sikringstrinn", 1, "kr_mnd"]
        assert (felt["gammel"], felt["ny"], felt["raaverdi"], felt["mva_sats"]) == (380, 375, 4500, 0.0)

    def test_lineaer_sats(self, katalog):
        katalog["fjellnett"]["fastledd_lineaer"]["sats_kw_aar_eks_mva"] = 534
        (forslag,) = _forslag(filter_ids={"fjellnett"})["forslag"]
        (felt,) = forslag["felt"]
        assert felt["sti"] == ["fastledd_lineaer", "sats_kw_aar_eks_mva"]
        assert (felt["gammel"], felt["ny"], felt["omregnet"], felt["mva_sats"]) == (534, 589.0, True, None)

    def test_husholdning_og_fritid_i_samme_periode_blir_ett_forslag(self, katalog):
        katalog["midtnett"]["energiledd_dag_eks_mva"] = 0.32
        katalog["midtnett"]["kapasitetstrinn_per_boligtype"]["fritidsbolig"][0] = (5, 340)
        (forslag,) = _forslag(filter_ids={"midtnett"})["forslag"]
        assert [(f["sti"], f["kundegruppe"], f["ny"]) for f in forslag["felt"]] == [
            (["energiledd_dag_eks_mva"], "husholdning", 0.31),
            (["kapasitetstrinn_per_boligtype", "fritidsbolig", 0, 1], "fritid", 330),
        ]

    def test_sesongperiode(self, katalog):
        katalog["nettselskapet"]["energiledd_perioder"][0]["natt_eks_mva"] = 0.03
        (forslag,) = _forslag(filter_ids={"nettselskapet"})["forslag"]
        assert [(f["sti"], f["gammel"], f["ny"]) for f in forslag["felt"]] == [
            (["energiledd_perioder", 0, "natt_eks_mva"], 0.03, 0.027)
        ]

    def test_metodebytte_gir_ikke_forslag_for_fastleddet(self, katalog):
        katalog["nettselskapet"]["fastledd_metode"] = "MND_MAX"
        katalog["nettselskapet"]["kapasitetstrinn"][0] = (2, 150)
        resultat = _forslag(filter_ids={"nettselskapet"})
        assert resultat["forslag"] == []
        assert [(r["felt"], r["grunn"]) for r in resultat["ikke_forslag"]] == [
            ("fastledd", "fastledd-metoden avviker, prisene hører til en annen modell"),
            ("metode", "kan ikke uttrykkes som nye tall i eksisterende felt"),
        ]

    def test_ufullstendige_funn_listes(self, katalog):
        resultat = _forslag(filter_ids={"bkk", "fjellnett"}, mappe=ENDRET_DAGSATS)
        assert resultat["ufullstendig"] == [
            {
                "dso_id": "fjellnett",
                "slug": None,
                "felt": sjekk.FELT_MATCH,
                "signatur": "ingen match i fri-nettleie",
                "grunn": "vakten fikk ikke kontrollert feltet",
            }
        ]

    def test_ufullstendig_gir_exit_to(self, katalog):
        assert satsforslag.main(["--mappe", str(ENDRET_DAGSATS), "--dso", "bkk,fjellnett"]) == 2

    def test_bare_forslag_gir_exit_null(self, katalog, capsys):
        assert satsforslag.main(["--mappe", str(ENDRET_DAGSATS), "--dso", "bkk", "--dato", "2026-12-05"]) == 0
        assert len(json.loads(capsys.readouterr().out)["forslag"]) == 1


class TestDeterministiskUtdata:
    def test_to_kjoringer_gir_bytelike_filer(self, katalog, tmp_path):
        args = ["--mappe", str(UTSNITT), "--dato", "2027-01-15"]
        del katalog["bkk"]["tariffversjoner"]
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 380
        assert satsforslag.main([*args, "--json-ut", str(tmp_path / "a.json")]) == 0
        assert satsforslag.main([*args, "--json-ut", str(tmp_path / "b.json")]) == 0
        a = (tmp_path / "a.json").read_bytes()
        assert a == (tmp_path / "b.json").read_bytes()
        assert len(json.loads(a)["forslag"]) == 2

    def test_rekkefolgen_i_mappen_spiller_ingen_rolle(self, katalog, tmp_path, monkeypatch):
        del katalog["bkk"]["tariffversjoner"]
        forste = satsforslag.til_json(_forslag(paa=date(2027, 1, 15)))
        ekte_glob = Path.glob
        monkeypatch.setattr(Path, "glob", lambda self, m: reversed(list(ekte_glob(self, m))))
        assert satsforslag.til_json(_forslag(paa=date(2027, 1, 15))) == forste


class TestInndata:
    """Alt som ikke ser ut som en tariff, avvises som ufullstendig."""

    def _avvist(self, mappe: Path) -> tuple[dict, list[str]]:
        resultat = _forslag(mappe, filter_ids={"bkk"})
        assert resultat["forslag"] == []
        assert resultat["ufullstendig"] == [
            {
                "dso_id": "bkk",
                "slug": "bkk",
                "felt": "inndata",
                "signatur": "filen er avvist",
                "grunn": "se avviste_filer",
            }
        ]
        (avvist,) = resultat["avviste_filer"]
        return resultat, avvist["feil"]

    def test_hundre_ganger_for_hoy_sats_blir_ikke_forslag(self, katalog, tmp_path):
        """Fjellnett-tilfellet: 100 kr/kWh skal stoppe her, ikke bli en PR."""
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("pris: 28.77", "pris: 2877"))
        _, feil = self._avvist(tmp_path)
        assert feil == [
            "tariffer[0].energiledd.unntak[0].pris: mangler eller er utenfor (-50.0, 150.0) øre/kWh"
        ]

    def test_fastledd_utenfor_grensene(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("pris: 1488", "pris: -1488"))
        _, feil = self._avvist(tmp_path)
        assert feil == [
            "tariffer[0].fastledd.terskler[0].pris: mangler eller er utenfor (0.0, 1000000.0) kr/år"
        ]

    def test_sannhetsverdi_er_ikke_et_tall(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("grunnpris: 10.5", "grunnpris: true"))
        _, feil = self._avvist(tmp_path)
        assert feil == ["tariffer[0].energiledd.grunnpris: mangler eller er utenfor (-50.0, 150.0) øre/kWh"]

    def test_terskler_maa_stige(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("terskel: 5\n", "terskel: 1\n", 1))
        _, feil = self._avvist(tmp_path)
        assert feil == ["tariffer[0].fastledd.terskler[2].terskel: ikke stigende"]

    @pytest.mark.parametrize(
        "erstatt",
        [
            "gyldig_fra: 2026-01-01",  # uten anførselstegn blir det et datoobjekt
            "gyldig_fra: '2026-13-01'",
            "gyldig_fra: '1. januar 2026'",
        ],
    )
    def test_dato_maa_vaere_iso(self, katalog, tmp_path, erstatt):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("gyldig_fra: '2026-01-01'", erstatt))
        _, feil = self._avvist(tmp_path)
        assert feil == ["tariffer[0].gyldig_fra: mangler eller er ikke en ISO-dato"]

    def test_manglende_sist_oppdatert(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("sist_oppdatert: '2026-12-01'\n", ""))
        _, feil = self._avvist(tmp_path)
        assert feil == ["sist_oppdatert: mangler eller er ikke en ISO-dato"]

    @pytest.mark.parametrize(
        "kilde",
        [
            "https://example.invalid/@noen",
            "javascript:alert(1)",
            "https://example.invalid/[lenke](https://annet.invalid)",
        ],
    )
    def test_kilder_maa_vaere_rene_adresser(self, katalog, tmp_path, kilde):
        _kopier_utsnitt(
            tmp_path,
            "bkk",
            lambda t: t.replace("'https://www.bkk.no/alt-om-nettleie/nettleiepriser'", f"'{kilde}'"),
        )
        resultat, feil = self._avvist(tmp_path)
        assert feil == ["kilder[0]: er ikke en ren http(s)-adresse"]
        assert kilde not in satsforslag.til_json(resultat)

    def test_metodenavn_med_markup_avvises(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("metode: TRE_DØGNMAX_MND", "metode: '@noen'", 1))
        _, feil = self._avvist(tmp_path)
        assert feil == ["tariffer[0].fastledd.metode: følger ikke mønsteret for metodenavn"]

    def test_ugyldig_yaml(self, katalog, tmp_path):
        (tmp_path / "bkk.yml").write_text(
            f"# Kilde: kraftsystemet/fri-nettleie tariffer/bkk.yml @ {SHA}, CC BY 4.0\ntariffer: [\n"
        )
        _, feil = self._avvist(tmp_path)
        assert feil == ["filen er ikke gyldig YAML"]

    def test_filnavn_utenfor_slugmonsteret_hoppes_over(self, katalog, tmp_path):
        (tmp_path / "BKK.yml").write_text((UTSNITT / "bkk.yml").read_text())
        (tmp_path / "bkk_ny.yml").write_text((UTSNITT / "bkk.yml").read_text())
        resultat = _forslag(tmp_path, filter_ids={"bkk"})
        assert resultat["ugyldige_filnavn"] == 2
        assert [r["felt"] for r in resultat["ufullstendig"]] == [sjekk.FELT_MATCH]

    def test_fil_uten_sha_avvises(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.split("\n", 1)[1])
        _, feil = self._avvist(tmp_path)
        assert feil == ["mangler commit-SHA: gi --sha eller en kildelinje øverst i filen"]

    def test_sha_kan_gis_for_en_klone(self, katalog, tmp_path):
        """En klone av fri-nettleie har ingen kildelinje; SHA-en kommer fra git."""
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.split("\n", 1)[1].replace("pris: 28.77", "pris: 29.77"))
        (forslag,) = _forslag(tmp_path, filter_ids={"bkk"}, sha="a" * 40)["forslag"]
        assert forslag["fri_nettleie_sha"] == "a" * 40

    def test_motstridende_sha_avvises(self, katalog):
        _, feil = self._avvist_med_sha("b" * 40)
        assert feil == ["kildelinjen har en annen commit-SHA enn --sha"]

    def _avvist_med_sha(self, sha: str) -> tuple[dict, list[str]]:
        resultat = _forslag(ENDRET_DAGSATS, filter_ids={"bkk"}, sha=sha)
        assert resultat["forslag"] == []
        (avvist,) = resultat["avviste_filer"]
        return resultat, avvist["feil"]

    def test_kildelinje_for_annen_fil_avvises(self, katalog, tmp_path):
        _kopier_utsnitt(tmp_path, "bkk", lambda t: t.replace("tariffer/bkk.yml", "tariffer/elvia.yml", 1))
        _, feil = self._avvist(tmp_path)
        assert feil == ["kildelinjen nevner en annen fil"]

    def test_ugyldig_sha_paa_kommandolinjen(self, katalog, capsys):
        assert satsforslag.main(["--mappe", str(UTSNITT), "--sha", "main"]) == 2
        assert "--sha" in capsys.readouterr().err

    def test_ukjent_dso_paa_kommandolinjen(self, katalog, capsys):
        assert satsforslag.main(["--mappe", str(UTSNITT), "--dso", "finnesikke"]) == 2
        assert "ukjent DSO-ID" in capsys.readouterr().err

    def test_alle_utsnitt_bestaar_kontrollen(self):
        for sti in sorted(UTSNITT.glob("*.yml")) + sorted(ENDRET_DAGSATS.glob("*.yml")):
            fil, feil = satsforslag.les_tariffil(sti, None)
            assert feil == [], sti.name
            assert fil.sha == SHA


def test_utsnittene_har_kildelinje_med_lisens():
    """Utsnittene er fri-nettleies data, og kreditering følger med dem."""
    for sti in sorted(FIXTURER.glob("*/*.yml")):
        forste = sti.read_text().split("\n", 1)[0]
        assert satsforslag.KILDELINJE.fullmatch(forste), sti
        assert yaml.safe_load(sti.read_text())["tariffer"], sti


PRISER = yaml.safe_load((FIXTURER / "fastleddpriser.yml").read_text())["priser"]
DESIMALTRINN = yaml.safe_load((FIXTURER / "desimaltrinn.yml").read_text())["nettselskap"]


def _desimalfasit(raa: float, faktor: str, kvantum: str) -> Decimal:
    """Uavhengig fasit: desimalregning med rikelig presisjon, rundet én gang."""
    with localcontext() as ctx:
        ctx.prec = 60
        eksakt = Decimal(str(raa)) * Decimal(faktor) / Decimal(12)
    return eksakt.quantize(Decimal(kvantum), ROUND_HALF_UP)


def _fastleddverdi(raa: float) -> sjekk.Feltverdi:
    return sjekk.Feltverdi(("kapasitetstrinn", 0, 1), 0, raa, "kr/år eks. mva", sjekk.OMREGNING_AAR_TIL_MND)


class TestOmregningAvFastledd:
    """Fra kr/år eks. mva til kr/mnd inkl. mva: eksakt, og rundet én gang."""

    @pytest.mark.parametrize("faktor", ["1.25", "1.0"])
    def test_hele_kroner_for_hver_pris_hos_fri_nettleie(self, faktor):
        """Alle 2262 terskler ved 42d18e8 (1404 ulike priser), med og uten mva."""
        avvik = [p for p in PRISER if sjekk.kr_mnd(p, float(faktor)) != _desimalfasit(p, faktor, "1")]
        assert avvik == []

    @pytest.mark.parametrize("faktor", ["1.25", "1.0"])
    def test_ore_for_hver_pris_hos_fri_nettleie(self, faktor):
        mva = float(faktor) - 1
        avvik = [
            p
            for p in PRISER
            if Decimal(str(satsforslag.ny_verdi(_fastleddverdi(p), mva))) != _desimalfasit(p, faktor, "0.01")
        ]
        assert avvik == []

    @pytest.mark.parametrize("raa,forventet", [(9278.4, 967), (9230.4, 962)])
    def test_halve_kroner_flyttall_bommet_paa(self, raa, forventet):
        """Etna og Fjellnett: eksakt en halv krone, som flyttall regnet litt under."""
        assert int(Decimal(raa / 12 * 1.25).quantize(Decimal(1), ROUND_HALF_UP)) == forventet - 1
        assert sjekk.kr_mnd(raa, 1.25) == forventet

    def test_forslaget_har_ore_ikke_hele_kroner(self):
        """1560 kr/år eks. mva er 162,50 kr/mnd, som Nettselskapets prisliste."""
        assert satsforslag.ny_verdi(_fastleddverdi(1560), 0.25) == 162.5
        assert satsforslag.ny_verdi(_fastleddverdi(750), 0.25) == 78.13
        assert satsforslag.ny_verdi(_fastleddverdi(1488), 0.25) == 155
        assert isinstance(satsforslag.ny_verdi(_fastleddverdi(1488), 0.25), int)

    @pytest.mark.parametrize(
        "dso_id,trinn",
        [(dso_id, t) for dso_id, data in DESIMALTRINN.items() for t in data["trinn"]],
        ids=lambda v: str(v.get("indeks")) if isinstance(v, dict) else v,
    )
    def test_desimaltrinnene_i_katalogen_blir_staende(self, dso_id, trinn):
        """De sju nettselskapene med øre i trinnene skal ikke få forslag om å runde dem.

        Katalogverdien er prislistens tall, rundet til tiøre, øre eller ikke
        rundet. Forskjellen mot eksakt omregning er avrunding, ikke en ny pris.
        """
        faktor = DESIMALTRINN[dso_id]["mva_faktor"]
        eksakt = sjekk.mnd_inkl_mva(trinn["raa"], faktor)
        assert eksakt != int(eksakt) or trinn["katalog"] == int(eksakt)
        assert satsforslag.bare_avrunding(trinn["katalog"], eksakt)
        ny = satsforslag.ny_verdi(_fastleddverdi(trinn["raa"]), faktor - 1)
        assert abs(Fraction(str(ny)) - eksakt) <= Fraction(1, 200)

    def test_alle_sju_er_med(self):
        assert sorted(DESIMALTRINN) == [
            "etna_nett",
            "foie",
            "glitre",
            "ke_nett",
            "modalen_kraftlag",
            "nettselskapet",
            "norgesnett",
        ]

    @pytest.mark.parametrize(
        "gammel,eksakt,svar",
        [
            (162.5, Fraction(325, 2), True),
            (163, Fraction(325, 2), True),
            (162, Fraction(325, 2), True),
            (623.7, Fraction("623.625"), True),
            (78.13, Fraction("78.125"), True),
            (161.9, Fraction(325, 2), False),
            (164, Fraction(325, 2), False),
            (150, Fraction(325, 2), False),
            (78.14, Fraction("78.125"), False),
        ],
    )
    def test_bare_avrunding(self, gammel, eksakt, svar):
        assert satsforslag.bare_avrunding(gammel, eksakt) is svar


class TestPresisjonIForslaget:
    """Nettselskapets utsnitt: 1560 kr/år eks. mva gir 162,50 kr/mnd."""

    def test_feil_trinn_faar_orepresis_ny_verdi(self, katalog):
        katalog["nettselskapet"]["kapasitetstrinn"][0] = (2, 150)
        (forslag,) = _forslag(filter_ids={"nettselskapet"})["forslag"]
        (felt,) = forslag["felt"]
        assert (felt["sti"], felt["gammel"], felt["ny"], felt["raaverdi"]) == (
            ["kapasitetstrinn", 0, 1],
            150,
            162.5,
            1560,
        )

    @pytest.mark.parametrize("gammel", [162.5, 163, 162])
    def test_avrundet_trinn_gir_ikke_forslag(self, katalog, gammel):
        """162,50 er riktig, og 162 og 163 er det samme tallet rundet."""
        katalog["nettselskapet"]["kapasitetstrinn"][0] = (2, gammel)
        # Vakten gir bare videre trinn som avviker mer enn én krone, så det er
        # slingringen der som holder trinn 1 ute. Trinn 2 er satt langt unna for
        # at det skal bli et forslag å lese feltene fra.
        katalog["nettselskapet"]["kapasitetstrinn"][1] = (5, 250)
        (forslag,) = _forslag(filter_ids={"nettselskapet"})["forslag"]
        assert [f["sti"] for f in forslag["felt"]] == [["kapasitetstrinn", 1, 1]]


class TestFastleddUtenMetode:
    """Uten oppgitt metode vet vi ikke hvilken modell prisene gjelder."""

    def _uten_metode(self, tmp_path: Path, slug: str) -> Path:
        return _kopier_utsnitt(
            tmp_path, slug, lambda t: "\n".join(linje for linje in t.split("\n") if "metode:" not in linje)
        )

    def test_sikringstrinn(self, katalog, tmp_path):
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 425
        resultat = _forslag(self._uten_metode(tmp_path, "alut"), filter_ids={"alut"})
        assert resultat["forslag"] == []
        assert [(r["felt"], r["grunn"]) for r in resultat["ufullstendig"]] == [
            ("fastledd", "fri-nettleie oppgir ingen fastledd-metode")
        ]

    def test_lineaer(self, katalog, tmp_path):
        katalog["fjellnett"]["fastledd_lineaer"]["sats_kw_aar_eks_mva"] = 534
        resultat = _forslag(self._uten_metode(tmp_path, "fjellnett"), filter_ids={"fjellnett"})
        assert resultat["forslag"] == []
        assert [(r["felt"], r["grunn"]) for r in resultat["ufullstendig"]] == [
            ("fastledd", "fri-nettleie oppgir ingen fastledd-metode")
        ]

    def test_energileddet_foreslaas_fortsatt(self, katalog, tmp_path):
        katalog["alut"]["energiledd_dag_eks_mva"] = 0.13
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 425
        resultat = _forslag(self._uten_metode(tmp_path, "alut"), filter_ids={"alut"})
        (forslag,) = resultat["forslag"]
        assert [f["sti"] for f in forslag["felt"]] == [["energiledd_dag_eks_mva"]]


class TestEttNettselskapStopperIkkeResten:
    def test_sti_som_ikke_treffer_gir_ufullstendig(self, katalog):
        """Dictformat der min i neste trinn ikke er lik max: grensen står ulikt to steder."""
        katalog["bkk"]["kapasitetstrinn"] = [
            {"min": 0, "max": 3, "pris": 155},
            {"min": 3.01, "max": 999, "pris": 250},
        ]
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 380
        resultat = _forslag(filter_ids={"alut", "bkk"})
        assert [f["dso_id"] for f in resultat["forslag"]] == ["alut"]
        (rad,) = resultat["ufullstendig"]
        assert (rad["dso_id"], rad["felt"]) == ("bkk", "forslag")
        assert rad["grunn"] == "stien ['kapasitetstrinn', 1, 'min'] peker på 3.01, vakten leste 3"

    def test_exit_koden_viser_det(self, katalog):
        katalog["bkk"]["kapasitetstrinn"] = [
            {"min": 0, "max": 3, "pris": 155},
            {"min": 3.01, "max": 999, "pris": 250},
        ]
        assert satsforslag.main(["--mappe", str(UTSNITT), "--dso", "bkk", "--dato", "2026-12-05"]) == 2


class TestKommendeTariff:
    """En tariff fri-nettleie har lagt inn før den gjelder, blir forslag med en gang."""

    def test_uten_versjon_blir_det_forslag_om_ny_versjon(self, katalog):
        del katalog["bkk"]["tariffversjoner"]
        resultat = _forslag(filter_ids={"bkk"})
        (forslag,) = resultat["forslag"]
        assert (forslag["gyldig_fra"], forslag["gyldig_til"], forslag["endring"], forslag["tariff_sti"]) == (
            "2027-01-01",
            None,
            "ny_versjon",
            [],
        )
        felt = {tuple(f["sti"]): f for f in forslag["felt"]}
        assert (felt[("energiledd_dag_eks_mva",)]["gammel"], felt[("energiledd_dag_eks_mva",)]["ny"]) == (
            0.2877,
            0.3968,
        )
        assert (felt[("kapasitetstrinn", 0, 1)]["gammel"], felt[("kapasitetstrinn", 0, 1)]["ny"]) == (
            155,
            200,
        )
        assert len(forslag["felt"]) == 14
        assert resultat["ufullstendig"] == []

    def test_med_samme_versjon_er_det_ingen_forslag(self, katalog):
        assert _forslag(filter_ids={"bkk"})["forslag"] == []

    def test_versjon_som_avviker_rettes_der_den_staar(self, katalog):
        katalog["bkk"]["tariffversjoner"][0]["energiledd_natt_eks_mva"] = 0.16
        (forslag,) = _forslag(filter_ids={"bkk"})["forslag"]
        assert (forslag["gyldig_fra"], forslag["endring"], forslag["tariff_sti"]) == (
            "2027-01-01",
            "retting",
            ["tariffversjoner", 0],
        )
        (felt,) = forslag["felt"]
        assert (felt["sti"], felt["gammel"], felt["ny"]) == (
            ["tariffversjoner", 0, "energiledd_natt_eks_mva"],
            0.16,
            0.1568,
        )

    def test_dagens_tariff_og_kommende_blir_to_forslag(self, katalog):
        del katalog["bkk"]["tariffversjoner"]
        katalog["bkk"]["energiledd_dag_eks_mva"] = 0.29
        forslag = _forslag(filter_ids={"bkk"})["forslag"]
        assert [(f["gyldig_fra"], f["endring"]) for f in forslag] == [
            ("2026-01-01", "retting"),
            ("2027-01-01", "ny_versjon"),
        ]

    def test_metodebytte_i_kommende_tariff_stopper_ikke_dagens_forslag(self, katalog, tmp_path):
        """Metoden byttes fra 2027. Fastleddet for 2026 er fortsatt et forslag."""
        del katalog["bkk"]["tariffversjoner"]
        katalog["bkk"]["kapasitetstrinn"][0] = (2, 150)

        def ny_metode_fra_2027(tekst: str) -> str:
            forst, sist = tekst.rsplit("metode: TRE_DØGNMAX_MND", 1)
            return f"{forst}metode: MND_MAX{sist}"

        resultat = _forslag(_kopier_utsnitt(tmp_path, "bkk", ny_metode_fra_2027), filter_ids={"bkk"})
        dagens = [f for f in resultat["forslag"] if f["gyldig_fra"] == "2026-01-01"]
        assert [felt["sti"] for f in dagens for felt in f["felt"]] == [["kapasitetstrinn", 0, 1]]
        assert ("fastledd", "fastledd-metoden avviker, prisene hører til en annen modell") in [
            (r["felt"], r["grunn"]) for r in resultat["ikke_forslag"]
        ]


class TestEndringstype:
    """Ny versjon når perioden er nyere enn alt vi har, ellers retting."""

    PAA = date(2026, 12, 5)

    def _entry(self, *datoer: str) -> dict:
        return {"tariffversjoner": [{"gyldig_fra": d} for d in datoer]}

    @pytest.mark.parametrize(
        "versjoner,periode_fra,svar",
        [
            ((), date(2027, 1, 1), "ny_versjon"),
            ((), date(2026, 11, 1), "ny_versjon"),
            ((), date(2026, 10, 31), "retting"),
            ((), date(2026, 1, 1), "retting"),
            (("2026-11-15",), date(2026, 11, 15), "retting"),
            (("2026-11-15",), date(2026, 12, 1), "ny_versjon"),
            (("2027-01-01",), date(2027, 1, 1), "retting"),
            (("2026-07-01",), date(2026, 9, 1), "retting"),
        ],
    )
    def test_regelen(self, versjoner, periode_fra, svar):
        assert satsforslag.endringstype(self._entry(*versjoner), periode_fra, self.PAA) == svar


class TestMerknadOmAvrunding:
    """Øre der katalogen har hele kroner skal merkes, så prislisten får siste ord."""

    def test_hele_kroner_i_katalogen(self):
        tekst = satsforslag.merknad(_fastleddverdi(7365), 614, 613.75)
        assert tekst is not None and "hele kroner" in tekst and "Prislisten avgjør" in tekst

    def test_tiore_i_katalogen(self):
        assert "tiøre" in satsforslag.merknad(_fastleddverdi(1), 623.7, 640.63)

    def test_halve_kroner_der_katalogen_har_hele(self):
        assert "hele kroner" in satsforslag.merknad(_fastleddverdi(1560), 150, 162.5)

    @pytest.mark.parametrize("gammel,ny", [(614, 620), (162.5, 170.5), (162.55, 170.25), (623.7, 640.6)])
    def test_ingen_merknad_uten_flere_desimaler(self, gammel, ny):
        assert satsforslag.merknad(_fastleddverdi(1), gammel, ny) is None

    def test_energiledd_merkes_ikke(self):
        verdi = sjekk.Feltverdi(("energiledd_dag_eks_mva",), 0.2877, 29.775, "øre/kWh", sjekk.OMREGNING_ORE)
        assert satsforslag.merknad(verdi, 0.2877, 0.29775) is None

    def test_merknaden_staar_i_forslaget(self, katalog):
        katalog["nettselskapet"]["kapasitetstrinn"][0] = (2, 150)
        (forslag,) = _forslag(filter_ids={"nettselskapet"})["forslag"]
        (felt,) = forslag["felt"]
        assert felt["ny"] == 162.5
        assert "hele kroner" in felt["merknad"]


class TestTidsvinduIForslaget:
    def test_versjon_med_vindu_faar_forslag_om_begge_timene(self, katalog):
        katalog["bkk"]["tariffversjoner"][0] |= {"dag_start_time": 6, "dag_slutt_time": 22}
        (forslag,) = _forslag(filter_ids={"bkk"})["forslag"]
        assert [
            (f["sti"][-1], f["gammel"], f["ny"], f["raaverdi"], f["omregnet"]) for f in forslag["felt"]
        ] == [
            ("dag_slutt_time", 22, 20, 19, True),
            ("dag_start_time", 6, 8, 8, False),
        ]
        assert isinstance(forslag["felt"][0]["ny"], int)


class TestKatalogSomIkkeKanLeses:
    def test_gir_rad_under_ufullstendig_og_resten_fortsetter(self, katalog):
        del katalog["bkk"]["energiledd_dag_eks_mva"]
        katalog["alut"]["fastledd_sikringstrinn"][1]["kr_mnd"] = 380
        resultat = _forslag(filter_ids={"alut", "bkk"})
        assert [f["dso_id"] for f in resultat["forslag"]] == ["alut"]
        (rad,) = resultat["ufullstendig"]
        assert (rad["dso_id"], rad["felt"], rad["grunn"]) == (
            "bkk",
            sjekk.FELT_KATALOG,
            "oppføringen i dso.py kan ikke leses",
        )

    def test_exit_koden_viser_det(self, katalog):
        del katalog["bkk"]["kapasitetstrinn"]
        assert satsforslag.main(["--mappe", str(UTSNITT), "--dso", "bkk", "--dato", "2026-12-05"]) == 2


class TestTidsregel:
    """Et forslag om ny versjon tar med dagvinduet og helgeregelen, ikke bare prisene."""

    def _bkk_2027_uten_versjon(self, katalog) -> dict:
        del katalog["bkk"]["tariffversjoner"]
        (forslag,) = _forslag(filter_ids={"bkk"})["forslag"]
        return forslag

    def test_vinduet_er_med_som_felt_med_standardverdien_som_gammel(self, katalog):
        felt = {tuple(f["sti"]): f for f in self._bkk_2027_uten_versjon(katalog)["felt"]}
        start, slutt = felt[("dag_start_time",)], felt[("dag_slutt_time",)]
        assert (start["gammel"], start["ny"], start["raaverdi"], start["gammel_er_standard"]) == (
            6,
            8,
            8,
            True,
        )
        assert (slutt["gammel"], slutt["ny"], slutt["raaverdi"], slutt["gammel_er_standard"]) == (
            22,
            20,
            19,
            True,
        )
        assert slutt["omregning"] == sjekk.OMREGNING_SISTE_TIME

    def test_tidsregel_for_bkk_2027(self, katalog):
        regel = self._bkk_2027_uten_versjon(katalog)["tidsregel"]
        assert regel == {
            "timer": "8-19",
            "dager": [{"slag": "dag", "dager": ["virkedag"]}],
            "dag_start_time": 8,
            "dag_slutt_time": 20,
            "helg_som_natt": True,
            "entydig": True,
            "forklaring": (
                "fri-nettleie skriver timene 8-19, som etter deres beskrivelse betyr fra og med første til "
                "og med siste time, altså dagpris fra 08:00 til 20:00. Dagunntaket 8-19 gjelder "
                "virkedager, så helg og helligdager er natt."
            ),
        }

    def test_helgeregel_lik_var_er_ikke_et_felt(self, katalog):
        """BKK har helg som natt i dag, og virkedag i 2027 betyr det samme."""
        felt = self._bkk_2027_uten_versjon(katalog)["felt"]
        assert "helg_som_natt" not in [f["sti"][-1] for f in felt]

    def test_helgeregel_som_endres_er_et_felt(self, katalog):
        del katalog["bkk"]["tariffversjoner"]
        katalog["bkk"]["helg_som_natt"] = False
        (forslag,) = _forslag(filter_ids={"bkk"})["forslag"]
        (helg,) = [f for f in forslag["felt"] if f["sti"] == ["helg_som_natt"]]
        assert (helg["gammel"], helg["ny"], helg["raaverdi"], helg["gammel_er_standard"]) == (
            False,
            True,
            "virkedag",
            False,
        )

    def test_dager_som_ikke_kan_oversettes_sies_i_klartekst(self, katalog, tmp_path):
        """«ukedag» gir dagpris på helligdager midt i uka. Det kan ikke helg_som_natt si."""
        del katalog["bkk"]["tariffversjoner"]

        def ukedag_i_2027(tekst: str) -> str:
            forst, sist = tekst.rsplit("dager: [virkedag]", 1)
            return f"{forst}dager: [ukedag]{sist}"

        resultat = _forslag(_kopier_utsnitt(tmp_path, "bkk", ukedag_i_2027), filter_ids={"bkk"})
        (forslag,) = resultat["forslag"]
        regel = forslag["tidsregel"]
        assert (regel["helg_som_natt"], regel["entydig"]) == (None, False)
        assert "ukedag" in regel["forklaring"] and "må leses av prislisten" in regel["forklaring"]
        assert "helg_som_natt" not in [f["sti"][-1] for f in forslag["felt"]]
        assert [f["sti"][-1] for f in forslag["felt"]][:2] == ["dag_slutt_time", "dag_start_time"]

    def test_ukjente_dager_avviser_filen(self, katalog, tmp_path):
        """Dagene havner i forklaringen, så bare verdiene skjemaet kjenner slipper gjennom."""
        mappe = _kopier_utsnitt(
            tmp_path, "bkk", lambda t: t.replace("dager: [virkedag]", "dager: ['@noen']", 1)
        )
        resultat = _forslag(mappe, filter_ids={"bkk"})
        (avvist,) = resultat["avviste_filer"]
        assert avvist["feil"] == ["tariffer[0].energiledd.unntak[0].dager: ukjent dag"]

    def test_vakten_leste_standard_men_feltet_finnes(self, katalog, monkeypatch):
        """Stemmer ikke vaktens lesning med katalogen, blir det ufullstendig, ikke et forslag."""
        del katalog["bkk"]["tariffversjoner"]
        ekte = sjekk.kontroller_dso

        def med_felt(dso_id, entry, *args, **kwargs):
            resultat = ekte(dso_id, entry, *args, **kwargs)
            entry["dag_start_time"] = 6
            return resultat

        monkeypatch.setattr(sjekk, "kontroller_dso", med_felt)
        resultat = _forslag(filter_ids={"bkk"})
        assert resultat["forslag"] == []
        (rad,) = resultat["ufullstendig"]
        assert rad["grunn"] == "stien ['dag_start_time'] finnes, men vakten leste standardverdien"
