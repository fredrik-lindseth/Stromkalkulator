"""Kostnadsposter, prisdekning og estimert energi gjennom omstart."""

from datetime import UTC, datetime, timedelta

import pytest
from stromkalkulator.avregning import Avlesning, Avregningsbok, Energikvalitet
from stromkalkulator.dagsposter import Dagsposter
from stromkalkulator.kostnad import Kroner


def test_estimert_bidrag_avgrenses_til_maaned_og_dag():
    bok = Avregningsbok()
    dag = Dagsposter()
    start = datetime(2026, 6, 30, 21, 56, tzinfo=UTC)
    for minutt in (0, 2, 6):
        avlesning = Avlesning(
            "effekt", minutt / 10, start + timedelta(minutes=minutt), kvalitet=Energikvalitet.ESTIMERT
        )
        dag.maaling("2026-07-01", bok.bokfor(avlesning), avlesning)
        bok = Avregningsbok.fra_lagring(bok.til_lagring())
    juni = bok.arkiverte_maneder()["2026-06"]
    assert juni.foerste_maaling == start
    assert juni.kwh_estimert == pytest.approx(0.5)
    assert dag.kwh_estimert == pytest.approx(0.3)
    assert bok.maanedssum().kwh_estimert == pytest.approx(0.3)
    assert not dag.maalehull

    tidligere = bok.til_lagring()
    del tidligere["kwh_estimert"]
    del tidligere["arkiv"]["2026-06"]["kwh_estimert"]
    eldre = Avregningsbok.fra_lagring(tidligere)
    assert eldre.maanedssum().kwh_estimert is None
    assert eldre.arkiverte_maneder()["2026-06"].kwh_estimert is None


def test_dagskostnad_etter_stoette_og_prisrettelse():
    dag = Dagsposter()
    dag.bokfoer(Kroner(kwh=2, energiledd_dag_kr=0.5, avgifter_kr=0.1, kwh_uten_pris=2))
    dag.bokfoer(Kroner(strom_kr=2.03, stromstotte_kr=0.97, kwh_uten_pris=-2))
    lagret = dag.til_lagring()
    assert Dagsposter.fra_lagring(lagret, 2.63) == dag
    assert Dagsposter.fra_lagring(lagret, 3.60) is None
    assert Dagsposter.fra_lagring(None, 2.63) is None
    assert Dagsposter.fra_lagring({**lagret, "kwh": float("nan")}, 2.63) is None


@pytest.mark.parametrize(
    "skade",
    [
        {"delvis": ["2026-06-15T10:00:00+00:00"]},
        {"delvis": {str(i): 0.1 for i in range(26)}},
        {"maalehull": 1},
        {"til": "i går"},
        {"til": "2026-06-15T10:00:00"},
        {"kwh": "2"},
        {"kwh": None},
    ],
    ids=["liste", "flere_timer_enn_doegnet", "maalehull", "tekst", "uten_tidssone", "tall_som_tekst", "null"],
)
def test_skadet_oppdeling_forkastes_i_stedet_for_aa_gjettes(skade):
    dag = Dagsposter()
    dag.bokfoer(Kroner(kwh=2, strom_kr=2.0, energiledd_dag_kr=0.6))
    lagret = dag.til_lagring()
    assert Dagsposter.fra_lagring(lagret, 2.6) == dag
    assert Dagsposter.fra_lagring({**lagret, **skade}, 2.6) is None
    del lagret["kwh_estimert"]
    assert Dagsposter.fra_lagring(lagret, 2.6) is None


def test_avlesning_fra_foer_midnatt_roerer_ikke_dagens_maalevindu():
    """En forsinket avlesning hører til i går. Den skal verken åpne et hull eller telle i dag."""
    bok = Avregningsbok()
    dag = Dagsposter()
    midnatt = datetime(2026, 6, 14, 22, tzinfo=UTC)
    for minutt, stand in ((-10, 100.0), (-5, 100.2)):
        avlesning = Avlesning(
            "effekt", stand, midnatt + timedelta(minutes=minutt), kvalitet=Energikvalitet.ESTIMERT
        )
        dag.maaling("2026-06-15", bok.bokfor(avlesning), avlesning)
    assert dag == Dagsposter()
