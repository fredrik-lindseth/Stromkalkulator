"""Målevinduer, månedskvalitet og tellergrunnlag gjennom strømbrudd."""

from datetime import datetime, timedelta

import pytest

from custom_components.stromkalkulator.avregning import (
    Avlesning,
    Avregningsbok,
    Energikvalitet,
    Intervallkvalitet,
    Utfall,
)
from tests.replay.fasit import OSLO, Hendelseslogg
from tests.replay.harness import Replay

START = datetime(2026, 6, 1, tzinfo=OSLO)


def kl(minutt):
    return START + timedelta(minutes=minutt)


def test_tellerfall_merker_ogsaa_tidligere_leste_timer():
    bok = Avregningsbok()
    for minutt, stand in [(0, 100), (60, 102), (70, 104), (80, 20), (90, 21)]:
        bok.bokfor(Avlesning("teller", stand, kl(minutt)))
        timer = bok.intervaller()
    assert bok.maanedssum().ufullstendig
    assert len(timer) == 2
    assert all(t.kvalitet == Intervallkvalitet.UFULLSTENDIG for t in timer)
    assert timer == Avregningsbok.fra_lagring(bok.til_lagring()).intervaller()


def test_for_langt_vindu_midt_i_en_time_blir_ikke_komplett_etter_omstart(coord_module):
    logg = Hendelseslogg()
    for minutt in range(61):
        logg.mal(kl(minutt), 100 + minutt / 10)
    r = Replay(coord_module, logg, energy_sensor=None)
    r.start(START)
    try:
        for minutt in range(21):
            r.poll(kl(minutt))
        assert r.poll(kl(30))["avregning_ufullstendig"]
        r.omstart_uten_lagring(kl(31))
        for minutt in range(31, 61):
            r.poll(kl(minutt))
        assert r.data["monthly_consumption_total_kwh"] == 5
        assert r.data["bokforte_timer"] == 1
        assert r.data["avregning_ufullstendig"]
    finally:
        r.lukk()


def test_for_langt_vindu_kan_ikke_deles_i_to_gyldige_ved_midnatt(coord_module):
    logg = Hendelseslogg()
    for minutt in [-6, -5, 5, 6]:
        logg.mal(kl(minutt), 100 + minutt / 10)
    r = Replay(coord_module, logg, energy_sensor=None)
    r.start(kl(-6))
    try:
        r.poll(kl(-6))
        r.poll(kl(-5))
        r.poll(kl(5))
        r.omstart_uten_lagring(kl(6))
        d = r.poll(kl(6))
        assert d["previous_month_consumption_total_kwh"] == pytest.approx(0.1)
        assert d["monthly_consumption_total_kwh"] == pytest.approx(0.1)
        assert r.coord._bok.arkiverte_maneder()["2026-05"].ufullstendig
        assert d["avregning_ufullstendig"]
    finally:
        r.lukk()


def test_maalestans_over_nyttaar_smitter_ikke_paa_maaneden_som_starter_ved_slutt():
    bok = Avregningsbok()

    def effekt(tid):
        return Avlesning("effekt", 0, tid, kvalitet=Energikvalitet.ESTIMERT)

    slutt = datetime(2027, 2, 1, tzinfo=OSLO)
    bok.bokfor(effekt(datetime(2026, 12, 31, 23, 45, tzinfo=OSLO)))
    assert bok.bokfor(effekt(slutt)).utfall is Utfall.AVVIST_FOR_LANGT_VINDU
    bok = Avregningsbok.fra_lagring(bok.til_lagring(slutt))
    bok.bokfor(effekt(slutt + timedelta(minutes=1)))
    for mnd in ("2026-12", "2027-01"):
        gammel = bok.arkiverte_maneder()[mnd]
        assert gammel.ufullstendig
        assert gammel.intervaller == 0
    assert bok.aktiv_maned == "2027-02"
    assert not bok.ufullstendig


@pytest.mark.parametrize("bytte", [False, True])
def test_ny_baseline_uten_prisproeve_taaler_stroembrudd(coord_module, bytte):
    logg = Hendelseslogg()
    for minutt, stand in [(0, 100), (1, 100.2), (2, 100.3)]:
        logg.mal(kl(minutt), stand)
    r = Replay(coord_module, logg)
    r.start(START)
    try:
        if bytte:
            r.coord._store_loaded = True
            r.coord._bok.sett_baseline(Avlesning("gammel", 3, kl(-1)))
        r.poll(START)
        (lagret,) = r.disk.values()
        assert lagret["sist_observert"]["value_kwh"] == 100
        r.omstart_uten_lagring(kl(1))
        r.poll(kl(1))
        assert r.poll(kl(2))["monthly_consumption_total_kwh"] == pytest.approx(0.3)
    finally:
        r.lukk()


def test_ny_observasjon_av_samme_stand_bevarer_timefordeling_og_pris(coord_module):
    logg = Hendelseslogg()
    for minutt, stand in [(0, 100), (30, 101), (59, 101), (61, 101.2)]:
        logg.mal(kl(minutt), stand)
    logg.pris(START, 1)
    logg.pris(kl(60), 2)
    r = Replay(coord_module, logg)
    r.start(START)
    try:
        for minutt in [0, 1, 16, 30, 31, 46, 59]:
            r.poll(kl(minutt))
        r.omstart_uten_lagring(kl(61))
        r.poll(kl(61))
        tidlig, sen = r.coord._bok.intervaller()
        assert tidlig.kwh == pytest.approx(1.1)
        assert sen.kwh == pytest.approx(0.1)
        assert tidlig.nok_per_kwh_eks_mva == 1
        assert sen.nok_per_kwh_eks_mva == 2
        assert r.coord._monthly_norgespris_compensation == pytest.approx(-1.025)
    finally:
        r.lukk()


def test_sist_okning_bevares_naar_standen_staar_stille_foer_omstart(coord_module):
    logg = Hendelseslogg()
    for minutt, stand in [(0, 100), (1, 101), (30, 101), (31, 211)]:
        logg.mal(kl(minutt), stand)
    r = Replay(coord_module, logg)
    r.start(START)
    try:
        for minutt in (0, 1, 30):
            r.poll(kl(minutt))
        r.omstart_uten_lagring(kl(31))
        d = r.poll(kl(31))
        assert d["avregning_avvist_kwh"] == 0
        assert d["monthly_consumption_total_kwh"] == 111
    finally:
        r.lukk()
