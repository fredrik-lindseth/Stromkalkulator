"""Tester for tariffversjoner og oppslaget på dato i tariff.py.

Den gylne testen er vernet mens coordinatoren kobles over til oppslaget: hver
oppføring i `DSO_LIST` skal gi nøyaktig den tariffen coordinatoren leste fra
toppnivået før versjonene fantes. Fasiten i `fixtures/tariff_gylden.json` ble
laget fra katalogen før endringen, med `_slik_coordinatoren_leste` under, som
gjengir feltlesningen i `NettleieCoordinator.__init__` og fastleddkallet.

Endrer du toppnivået i en oppføring med vilje, lages fasiten på nytt med

    STROMKALKULATOR_LAG_TARIFF_GYLDEN=1 just test-unit tests/test_tariffversjoner.py -k gylden

En ny sats skal ellers inn som en tariffversjon nederst i listen, og da står
toppnivået og fasiten urørt.
"""

from __future__ import annotations

import ast
import dataclasses
import json
import math
import os
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from stromkalkulator.const import BOLIGTYPE_OPTIONS, DAY_RATE_END_HOUR, DAY_RATE_START_HOUR
from stromkalkulator.dso import DSO_LIST, TARIFFELT, hent_fastledd_metode, hent_kapasitetstrinn
from stromkalkulator.tariff import (
    AVTRYKK_LENGDE,
    Lineaersats,
    Sesongperiode,
    Sikringstrinn,
    Tariff,
    katalogavtrykk,
    tariff_ved,
    tariffsegmenter,
    versjonsdatoer,
)

GYLDEN_FIL = Path(__file__).parent / "fixtures" / "tariff_gylden.json"
TARIFF_PY = Path(__file__).parent.parent / "custom_components" / "stromkalkulator" / "tariff.py"
GYLDNE_DATOER = (date(2025, 6, 15), date.today(), date(2030, 6, 15))
LAG_GYLDEN_PA_NYTT = (
    "STROMKALKULATOR_LAG_TARIFF_GYLDEN=1 just test-unit tests/test_tariffversjoner.py -k gylden"
)


# ---------------------------------------------------------------------------
# Gylden nøytralitet


def _trinn_som_coordinatoren(raa: list[Any]) -> list[list[Any]]:
    """Coordinatorens normalisering: dict-trinn blir (max, pris), tupler står."""
    if raa and isinstance(raa[0], dict):
        return [[t["max"], t["pris"]] for t in raa]
    return [[kw, kr] for kw, kr in raa]


def _uten_inf(trinn: list[list[Any]]) -> list[list[Any]]:
    return [[None if isinstance(kw, float) and math.isinf(kw) else kw, kr] for kw, kr in trinn]


def _slik_coordinatoren_leste(dso: dict[str, Any]) -> dict[str, Any]:
    """Tariffen slik coordinatoren leste den fra toppnivået, i JSON-form.

    Standardverdiene er de samme som i `NettleieCoordinator.__init__`,
    `Tariffregel` og kallet til `Fastleddtariff`. Det åpne topptrinnet er null.
    """
    return {
        "energiledd_dag_eks_mva": dso["energiledd_dag_eks_mva"],
        "energiledd_natt_eks_mva": dso["energiledd_natt_eks_mva"],
        "energiledd_perioder": [
            [p["fra"], p["til"], p["dag_eks_mva"], p["natt_eks_mva"]]
            for p in dso.get("energiledd_perioder", [])
        ],
        "kapasitetstrinn": _uten_inf(_trinn_som_coordinatoren(dso["kapasitetstrinn"])),
        "kapasitetstrinn_per_boligtype": {
            boligtype: _uten_inf(_trinn_som_coordinatoren(trinn))
            for boligtype, trinn in dso.get("kapasitetstrinn_per_boligtype", {}).items()
        },
        "terskel_inkludert": dso.get("terskel_inkludert", True),
        "kildegrense_kw": dso.get("kjent_fastledd_maks_kw"),
        "kildegrense_inkludert": dso.get("kjent_fastledd_maks_kw_inkludert", True),
        "helg_som_natt": dso.get("helg_som_natt", True),
        "helligdager_ekstra": list(dso.get("helligdager_ekstra", [])),
        "dag_start_time": DAY_RATE_START_HOUR,
        "dag_slutt_time": DAY_RATE_END_HOUR,
        "fastledd_metode": hent_fastledd_metode(dso),
        "fastledd_sikringstrinn": [
            [t["id"], t["label"], t["kr_mnd"]] for t in dso.get("fastledd_sikringstrinn", [])
        ],
        "fastledd_lineaer": dict(dso["fastledd_lineaer"]) if dso.get("fastledd_lineaer") else None,
        "fastledd_sesongfaktor": {str(m): f for m, f in dso.get("fastledd_sesongfaktor", {}).items()},
    }


def _tariff_fra_fasit(fasit: dict[str, Any]) -> Tariff:
    """Bygg forventet `Tariff` fra fasiten, uavhengig av normaliseringen i tariff.py."""

    def trinn(rader: list[list[Any]]) -> tuple[tuple[float, float], ...]:
        return tuple((math.inf if kw is None else kw, kr) for kw, kr in rader)

    lineaer = fasit["fastledd_lineaer"]
    return Tariff(
        energiledd_dag_eks_mva=fasit["energiledd_dag_eks_mva"],
        energiledd_natt_eks_mva=fasit["energiledd_natt_eks_mva"],
        energiledd_perioder=tuple(Sesongperiode(*p) for p in fasit["energiledd_perioder"]),
        kapasitetstrinn=trinn(fasit["kapasitetstrinn"]),
        kapasitetstrinn_per_boligtype=tuple(
            sorted((b, trinn(t)) for b, t in fasit["kapasitetstrinn_per_boligtype"].items())
        ),
        terskel_inkludert=fasit["terskel_inkludert"],
        kildegrense_kw=fasit["kildegrense_kw"],
        kildegrense_inkludert=fasit["kildegrense_inkludert"],
        helg_som_natt=fasit["helg_som_natt"],
        helligdager_ekstra=tuple(sorted(fasit["helligdager_ekstra"])),
        dag_start_time=fasit["dag_start_time"],
        dag_slutt_time=fasit["dag_slutt_time"],
        fastledd_metode=fasit["fastledd_metode"],
        fastledd_sikringstrinn=tuple(Sikringstrinn(*t) for t in fasit["fastledd_sikringstrinn"]),
        fastledd_lineaer=Lineaersats(**lineaer) if lineaer else None,
        fastledd_sesongfaktor=tuple(sorted((int(m), f) for m, f in fasit["fastledd_sesongfaktor"].items())),
    )


def _les_gylden() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(GYLDEN_FIL.read_text(encoding="utf-8"))
    return data


def _skriv_gylden(fasit: dict[str, dict[str, Any]]) -> None:
    """Én linje per felt, så en endret sats viser seg som én linje i diffen."""
    linjer = ["{"]
    for i, (dso_id, tariff) in enumerate(fasit.items()):
        linjer.append(f"  {json.dumps(dso_id)}: {{")
        felt = [
            f"    {json.dumps(navn)}: {json.dumps(verdi, ensure_ascii=False)}"
            for navn, verdi in tariff.items()
        ]
        linjer.append(",\n".join(felt))
        linjer.append("  }," if i < len(fasit) - 1 else "  }")
    linjer.append("}")
    GYLDEN_FIL.write_text("\n".join(linjer) + "\n", encoding="utf-8")


class TestGyldenNoytralitet:
    """Alle oppføringer gir samme tariff som coordinatoren leste før versjonene."""

    def test_gylden_fasit_dekker_hele_katalogen(self):
        if os.environ.get("STROMKALKULATOR_LAG_TARIFF_GYLDEN"):
            _skriv_gylden({dso_id: _slik_coordinatoren_leste(dict(dso)) for dso_id, dso in DSO_LIST.items()})
            pytest.skip(f"Skrev {GYLDEN_FIL.name} på nytt fra katalogen")
        assert set(_les_gylden()) == set(DSO_LIST)

    @pytest.mark.parametrize("dso_id", list(DSO_LIST))
    def test_gylden_tariff_pa_tre_datoer(self, dso_id):
        fasit = _les_gylden()[dso_id]
        oppforing = DSO_LIST[dso_id]
        forventet = _tariff_fra_fasit(fasit)
        forste_versjon = next(iter(versjonsdatoer(oppforing)), None)
        for dato in GYLDNE_DATOER:
            if forste_versjon is not None and dato >= forste_versjon:
                # Fasiten er toppnivået. Etter første versjon gjelder versjonen,
                # og den er dekket av valideringen i test_dso_data_validation.py.
                continue
            assert tariff_ved(oppforing, dato) == forventet, (
                f"{dso_id} {dato}: tariffen avviker fra det coordinatoren leste før. "
                f"Er toppnivået endret med vilje, lag fasiten på nytt med `{LAG_GYLDEN_PA_NYTT}` "
                "og les diffen før du committer den."
            )

    def test_avviket_sier_hvordan_fasiten_lages_paa_nytt(self, monkeypatch):
        """Den som endrer toppnivået med vilje, skal få kommandoen i feilmeldingen."""
        endret = {
            **DSO_LIST["bkk"],
            "energiledd_dag_eks_mva": DSO_LIST["bkk"]["energiledd_dag_eks_mva"] + 0.01,
        }
        monkeypatch.setitem(DSO_LIST, "bkk", endret)
        with pytest.raises(AssertionError) as avvik:
            self.test_gylden_tariff_pa_tre_datoer("bkk")
        assert "STROMKALKULATOR_LAG_TARIFF_GYLDEN=1" in str(avvik.value)
        assert "test_tariffversjoner.py -k gylden" in str(avvik.value)

    @pytest.mark.parametrize("dso_id", list(DSO_LIST))
    def test_trinn_per_boligtype_som_coordinatoren(self, dso_id):
        """`kapasitetstrinn_for` velger samme tabell som `hent_kapasitetstrinn`."""
        oppforing = DSO_LIST[dso_id]
        tariff = tariff_ved(oppforing, date(2026, 6, 15))
        for boligtype in BOLIGTYPE_OPTIONS:
            forventet = tuple(
                (kw, kr) for kw, kr in _trinn_som_coordinatoren(hent_kapasitetstrinn(oppforing, boligtype))
            )
            assert tariff.kapasitetstrinn_for(boligtype) == forventet, f"{dso_id} {boligtype}"


# ---------------------------------------------------------------------------
# Syntetisk katalog


def _grunn(**ekstra: Any) -> dict[str, Any]:
    """Tariffelt for en syntetisk tariff. Tallene er oppdiktet og brukes bare her."""
    return {
        "energiledd_dag_eks_mva": 0.30,
        "energiledd_natt_eks_mva": 0.20,
        "kapasitetstrinn": [(5, 100), (10, 200), (float("inf"), 400)],
        **ekstra,
    }


def _versjon(gyldig_fra: str, **felt: Any) -> dict[str, Any]:
    return {"gyldig_fra": gyldig_fra, "kilde": "https://example.invalid/prisliste", **_grunn(**felt)}


def _oppforing(*versjoner: dict[str, Any], **toppniva: Any) -> dict[str, Any]:
    oppforing: dict[str, Any] = {
        "name": "Testnett",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        **_grunn(**toppniva),
    }
    if versjoner:
        oppforing["tariffversjoner"] = list(versjoner)
    return oppforing


@pytest.fixture
def to_versjoner() -> dict[str, Any]:
    """Grunntariff med helg som dagtid, og to daterte versjoner etter den."""
    return _oppforing(
        _versjon("2027-01-01", energiledd_dag_eks_mva=0.35, dag_start_time=8, dag_slutt_time=20),
        _versjon("2027-07-01", energiledd_dag_eks_mva=0.40, kapasitetstrinn=[(5, 150), (float("inf"), 500)]),
        helg_som_natt=False,
        helligdager_ekstra=["12-31", "12-24"],
    )


class TestTariffVed:
    def test_dagen_for_pa_og_etter_gyldig_fra(self, to_versjoner):
        for_, pa, etter = date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2)
        assert tariff_ved(to_versjoner, for_).energiledd_dag_eks_mva == 0.30
        assert tariff_ved(to_versjoner, pa).energiledd_dag_eks_mva == 0.35
        assert tariff_ved(to_versjoner, etter).energiledd_dag_eks_mva == 0.35
        assert tariff_ved(to_versjoner, date(2027, 6, 30)).energiledd_dag_eks_mva == 0.35
        assert tariff_ved(to_versjoner, date(2027, 7, 1)).energiledd_dag_eks_mva == 0.40

    def test_versjon_er_hel_tariff_uten_arv(self, to_versjoner):
        """Et felt versjonen ikke har, får standardverdien, ikke forrige versjons verdi."""
        grunn = tariff_ved(to_versjoner, date(2026, 12, 31))
        forste = tariff_ved(to_versjoner, date(2027, 1, 1))
        andre = tariff_ved(to_versjoner, date(2027, 7, 1))

        assert grunn.helg_som_natt is False
        assert grunn.helligdager_ekstra == ("12-24", "12-31")
        assert (grunn.dag_start_time, grunn.dag_slutt_time) == (DAY_RATE_START_HOUR, DAY_RATE_END_HOUR)

        assert forste.helg_som_natt is True
        assert forste.helligdager_ekstra == ()
        assert (forste.dag_start_time, forste.dag_slutt_time) == (8, 20)

        assert (andre.dag_start_time, andre.dag_slutt_time) == (DAY_RATE_START_HOUR, DAY_RATE_END_HOUR)
        assert andre.kapasitetstrinn == ((5.0, 150.0), (math.inf, 500.0))

    def test_uten_versjoner_gjelder_toppnivaet_alltid(self):
        oppforing = _oppforing()
        tariffer = {tariff_ved(oppforing, date(aar, 1, 1)) for aar in (1990, 2026, 2100)}
        assert len(tariffer) == 1
        assert versjonsdatoer(oppforing) == ()

    def test_usortert_kilde_gir_likevel_riktig_versjon(self):
        """Valideringen avviser rekkefølgen, men kjøretiden skal ikke gi feil tariff av den."""
        oppforing = _oppforing(
            _versjon("2027-07-01", energiledd_dag_eks_mva=0.40),
            _versjon("2027-01-01", energiledd_dag_eks_mva=0.35),
        )
        assert tariff_ved(oppforing, date(2027, 3, 1)).energiledd_dag_eks_mva == 0.35
        assert tariff_ved(oppforing, date(2027, 8, 1)).energiledd_dag_eks_mva == 0.40
        assert versjonsdatoer(oppforing) == (date(2027, 1, 1), date(2027, 7, 1))

    def test_dict_trinn_leses_som_tupler(self):
        """Barents-formatet gir samme tariff som tupler med `max` som grense."""
        som_dict = _oppforing(
            kapasitetstrinn=[{"min": 0, "max": 5, "pris": 100}, {"min": 5, "max": 999, "pris": 300}]
        )
        som_tuple = _oppforing(kapasitetstrinn=[(5, 100), (999, 300)])
        assert tariff_ved(som_dict, date(2026, 1, 1)) == tariff_ved(som_tuple, date(2026, 1, 1))

    def test_trinn_per_boligtype_og_fast_bosted(self):
        oppforing = _oppforing(
            kapasitetstrinn_per_boligtype={"fritidsbolig": [(10, 250), (float("inf"), 600)]}
        )
        tariff = tariff_ved(oppforing, date(2026, 1, 1))
        fritid = ((10.0, 250.0), (math.inf, 600.0))
        assert tariff.kapasitetstrinn_for("fritidsbolig") == fritid
        assert tariff.kapasitetstrinn_for("fritidsbolig_fast") == fritid
        assert tariff.kapasitetstrinn_for("bolig") == tariff.kapasitetstrinn

    def test_fastledd_modellene_folger_versjonen(self):
        oppforing = _oppforing(
            _versjon(
                "2027-01-01",
                kapasitetstrinn=[],
                fastledd_metode="FEM_VEKTET_ÅR",
                fastledd_lineaer={"grunnbelop_aar_eks_mva": 1000, "sats_kw_aar_eks_mva": 500},
                fastledd_sesongfaktor={12: 0.9, 1: 1.0},
            ),
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[{"id": "a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}],
        )
        for_ = tariff_ved(oppforing, date(2026, 12, 31))
        etter = tariff_ved(oppforing, date(2027, 1, 1))
        assert for_.fastledd_metode == "OV_TREFASE"
        assert for_.fastledd_sikringstrinn == (Sikringstrinn(id="a", label="Inntil 3 x 63 A", kr_mnd=300.0),)
        assert for_.fastledd_lineaer is None
        assert etter.fastledd_metode == "FEM_VEKTET_ÅR"
        assert etter.fastledd_sikringstrinn == ()
        assert etter.fastledd_lineaer == Lineaersats(grunnbelop_aar_eks_mva=1000.0, sats_kw_aar_eks_mva=500.0)
        assert etter.fastledd_sesongfaktor == ((1, 1.0), (12, 0.9))

    def test_tariffen_er_frossen_og_kan_hashes(self, to_versjoner):
        tariff = tariff_ved(to_versjoner, date(2027, 1, 1))
        with pytest.raises(dataclasses.FrozenInstanceError):
            tariff.energiledd_dag_eks_mva = 0.0  # type: ignore[misc]
        assert hash(tariff) == hash(tariff_ved(to_versjoner, date(2027, 2, 1)))

    def test_toppnivaet_og_versjonen_har_samme_felt(self):
        """Tariff dekker hvert tariffelt i dso.py, så ingen felt glemmes i oppslaget."""
        kildenavn = {
            "kjent_fastledd_maks_kw": "kildegrense_kw",
            "kjent_fastledd_maks_kw_inkludert": "kildegrense_inkludert",
        }
        assert {kildenavn.get(felt, felt) for felt in TARIFFELT} == {
            f.name for f in dataclasses.fields(Tariff)
        }


class TestTariffsegmenter:
    def test_bytte_midt_i_maneden_gir_to_segmenter(self):
        oppforing = _oppforing(_versjon("2026-08-20", energiledd_dag_eks_mva=0.35))
        segmenter = tariffsegmenter(oppforing, date(2026, 8, 1), date(2026, 9, 1))
        assert [(s.fra, s.til, s.dager) for s in segmenter] == [
            (date(2026, 8, 1), date(2026, 8, 20), 19),
            (date(2026, 8, 20), date(2026, 9, 1), 12),
        ]
        assert [s.tariff.energiledd_dag_eks_mva for s in segmenter] == [0.30, 0.35]

    def test_bytte_den_forste_gir_ett_segment(self, to_versjoner):
        segmenter = tariffsegmenter(to_versjoner, date(2027, 1, 1), date(2027, 2, 1))
        assert len(segmenter) == 1
        assert segmenter[0].dager == 31
        assert segmenter[0].tariff == tariff_ved(to_versjoner, date(2027, 1, 1))

    def test_uten_versjoner_ett_segment(self):
        segmenter = tariffsegmenter(_oppforing(), date(2026, 2, 1), date(2026, 3, 1))
        assert [(s.fra, s.til, s.dager) for s in segmenter] == [(date(2026, 2, 1), date(2026, 3, 1), 28)]

    def test_segmentene_dekker_vinduet_uten_hull(self, to_versjoner):
        segmenter = tariffsegmenter(to_versjoner, date(2026, 12, 15), date(2027, 7, 15))
        assert segmenter[0].fra == date(2026, 12, 15)
        assert segmenter[-1].til == date(2027, 7, 15)
        for forrige, neste in pairwise(segmenter):
            assert forrige.til == neste.fra
        assert sum(s.dager for s in segmenter) == (date(2027, 7, 15) - date(2026, 12, 15)).days
        assert [s.fra for s in segmenter] == [date(2026, 12, 15), date(2027, 1, 1), date(2027, 7, 1)]

    def test_tomt_vindu_avvises(self):
        with pytest.raises(ValueError, match="Tomt datovindu"):
            tariffsegmenter(_oppforing(), date(2026, 8, 1), date(2026, 8, 1))


class TestKatalogavtrykk:
    def test_samme_tariff_samme_avtrykk(self, to_versjoner):
        assert katalogavtrykk(to_versjoner, date(2027, 1, 1)) == katalogavtrykk(
            to_versjoner, date(2027, 6, 30)
        )
        assert len(katalogavtrykk(to_versjoner, date(2027, 1, 1))) == AVTRYKK_LENGDE

    def test_ny_versjon_nytt_avtrykk(self, to_versjoner):
        avtrykk = {
            katalogavtrykk(to_versjoner, d) for d in (date(2026, 12, 31), date(2027, 1, 1), date(2027, 7, 1))
        }
        assert len(avtrykk) == 3

    def test_skrivematen_i_kilden_endrer_ikke_avtrykket(self):
        som_tall = _oppforing(
            kapasitetstrinn=[(5, 100), (float("inf"), 400)], helligdager_ekstra=["12-24", "12-31"]
        )
        som_desimal = _oppforing(
            kapasitetstrinn=[(5.0, 100.0), (float("inf"), 400.0)], helligdager_ekstra=["12-31", "12-24"]
        )
        assert katalogavtrykk(som_tall, date(2026, 1, 1)) == katalogavtrykk(som_desimal, date(2026, 1, 1))

    def test_avtrykket_er_stabilt(self):
        """Avtrykket er lagret sammen med beregnede måneder og må ikke endres ved et uhell.

        Endres `Tariff` med vilje, endres også denne verdien.
        """
        assert katalogavtrykk(_oppforing(), date(2026, 1, 1)) == "183705e7c95e4377"

    def test_ekte_katalog_gir_avtrykk_for_alle(self):
        avtrykk = {dso_id: katalogavtrykk(dso, date(2026, 6, 15)) for dso_id, dso in DSO_LIST.items()}
        assert all(len(a) == AVTRYKK_LENGDE for a in avtrykk.values())


def test_tariff_py_er_ren():
    """tariff.py skal kunne brukes og testes uten Home Assistant, som kostnad.py og fastledd.py."""
    tre = ast.parse(TARIFF_PY.read_text(encoding="utf-8"))
    moduler = [node.module or "" for node in ast.walk(tre) if isinstance(node, ast.ImportFrom)] + [
        alias.name for node in ast.walk(tre) if isinstance(node, ast.Import) for alias in node.names
    ]
    assert not [m for m in moduler if m.startswith("homeassistant")]
