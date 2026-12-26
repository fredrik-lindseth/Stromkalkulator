"""Satskontrollen må finne rett kilde også når Area går over til én tariff."""

import importlib
import sys
from datetime import date

import pytest
import yaml

from tests.satser.grunnlag import SCRIPTS, SHA

sys.path.insert(0, str(SCRIPTS))
sjekk = importlib.import_module("sjekk_mot_fri_nettleie")
satsforslag = importlib.import_module("satsforslag")

DESEMBER = date(2026, 12, 31)
JANUAR = date(2027, 1, 1)
FEBRUAR = date(2027, 2, 1)


def _periode(aar, grupper, pris):
    return {
        "gyldig_fra": f"{aar}-01-01",
        **({"gyldig_til": "2027-01-01"} if aar == 2026 else {}),
        "kundegrupper": grupper,
        "energiledd": {"grunnpris": 25},
        "fastledd": {"metode": "TRE_DØGNMAX_MND", "terskler": [{"terskel": 0, "pris": pris * 12}]},
    }


@pytest.fixture
def area(monkeypatch):
    grunnlag = {
        "energiledd_dag_eks_mva": 0.25,
        "energiledd_natt_eks_mva": 0.25,
        "kapasitetstrinn": [(float("inf"), 390)],
    }
    entry = {
        **grunnlag,
        "prisomrade": "NO4",
        "tiltakssone": True,
        "kapasitetstrinn_per_boligtype": {"fritidsbolig": [(float("inf"), 578)]},
        "tariffversjoner": [
            {**grunnlag, "gyldig_fra": "2027-01-01", "kapasitetstrinn": [(float("inf"), 419)]}
        ],
    }
    monkeypatch.setattr(sjekk, "DSO_LIST", {"area_nett_omrade2": entry})
    return {
        "area-luostejok": {"tariffer": [_periode(2026, ["husholdning"], 390)]},
        "area-alle": {
            "tariffer": [_periode(2026, ["fritid"], 578), _periode(2027, ["husholdning", "fritid"], 419)]
        },
    }


def _kontroller(area, dato):
    resultater, _ = sjekk.kontroller_alle(set(area), dato, None, dato, hent=area.get)
    return resultater[0]


@pytest.mark.parametrize("dato", [DESEMBER, JANUAR])
def test_begge_sider_av_nyttaar_sjekkes_uten_unntak(area, dato):
    assert _kontroller(area, dato).funn == []
    for fil in area:
        mangler = _kontroller({fil: area[fil]}, dato)
        assert mangler.utfall == sjekk.Utfall.UFULLSTENDIG


def test_fra_februar_er_bare_fellesfilen_nodvendig(area):
    assert _kontroller({"area-alle": area["area-alle"]}, FEBRUAR).funn == []


@pytest.mark.parametrize(
    "dso,fil",
    [
        ("area_nett", "area-luostejok"),
        ("area_nett_omrade1", "area-nettinord"),
        ("area_nett_omrade2", "area-luostejok"),
        ("area_nett_omrade3", "area-lega"),
    ],
)
def test_omrade_og_felles_tariff(dso, fil):
    assert sjekk.tariffiler(dso, {fil, "area-alle"}, JANUAR) == (fil, "area-alle")
    assert sjekk.tariffiler(dso, {"area-alle"}, FEBRUAR) == ("area-alle",)


@pytest.mark.parametrize(
    "dato,fil,indeks,gruppe",
    [
        (DESEMBER, "area-alle", 1, "husholdning"),
        (JANUAR, "area-luostejok", 0, "husholdning"),
        (JANUAR, "area-alle", 0, "fritid"),
    ],
)
def test_avvik_og_forslag_peker_paa_filen_med_avviket(area, tmp_path, dato, fil, indeks, gruppe):
    periode = area[fil]["tariffer"][indeks]
    periode["fastledd"]["terskler"][0]["pris"] += 120
    resultat = _kontroller(area, dato)
    assert resultat.utfall == sjekk.Utfall.AVVIK
    (funn,) = resultat.funn
    assert funn.slug == fil and fil in funn.tekst
    for navn, data in area.items():
        data.update(sist_oppdatert="2026-12-16", kilder=[f"https://example.org/{navn}"])
        (tmp_path / f"{navn}.yml").write_text(yaml.safe_dump(data))
    svar = satsforslag.lag_forslag(tmp_path, dato, dato, sha=SHA)
    assert svar["ufullstendig"] == []
    (forslag,) = svar["forslag"]
    assert forslag["slug"] == fil
    assert forslag["kilder"] == area[fil]["kilder"]
    assert forslag["gyldig_fra"] == periode["gyldig_fra"]
    assert forslag["felt"][0]["kundegruppe"] == gruppe
