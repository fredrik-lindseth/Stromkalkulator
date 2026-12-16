"""Oppgradering av avregningsboken fra 1.20.0 og tidligere."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.replay.harness import OSLO, Hendelseslogg, Replay


def _lagre_som_120(r):
    """Spotbeløpene var de samme. Timegrunnlag og målevinduer manglet."""
    r.unload()
    (lagret,) = r.disk.values()
    del lagret["avtalegrunnlag"]
    for rad in lagret["intervaller"]:
        rad.pop("fra", None)
        rad.pop("til", None)


@pytest.mark.parametrize(
    "pris,kraft,stotte",
    [(0.2, 1, 0), (0.4, 2, 0), (0.6, 3, 0), (1.2, 4.065, 1.935)],
)
def test_uendret_spotavtale(coord_module, pris, kraft, stotte):
    start = datetime(2026, 6, 1, tzinfo=OSLO)
    slutt = start + timedelta(hours=1)
    logg = Hendelseslogg()
    logg.pris(start, pris)
    logg.mal(start, 100)
    logg.mal(slutt, 104)
    r = Replay(coord_module, logg, entry_kwargs={"har_norgespris": False})
    r.start(start)
    try:
        for minutt in (0, 2, 17, 32, 47, 60):
            foer = r.poll(start + timedelta(minutes=minutt))
        assert foer["monthly_accumulated_cost_strom_kr"] == kraft
        assert foer["monthly_stromstotte_kr"] == stotte
        _lagre_som_120(r)
        # Samme tidspunkt holder det tidsvektede fastleddet uendret.
        r.omstart_uten_lagring(slutt)
        etter = r.poll(slutt)
        for felt in (
            "monthly_accumulated_cost_strom_kr",
            "monthly_stromstotte_kr",
            "monthly_norgespris_compensation_kr",
            "monthly_norgespris_diff_kr",
            "daily_cost_kr",
        ):
            assert etter[felt] == foer[felt]
    finally:
        r.lukk()


def test_etterregistrering_i_gammel_time_uten_maalevindu(coord_module):
    start = datetime(2026, 6, 4, tzinfo=OSLO)

    def tid(minutt):
        return start + timedelta(minutes=minutt)

    logg = Hendelseslogg()
    logg.pris(start, 1.2)
    logg.mal(tid(12), 100)
    logg.mal(tid(45), 102)
    logg.mal(tid(60), 104)
    r = Replay(coord_module, logg, entry_kwargs={"har_norgespris": False})
    r.start(tid(12))
    try:
        for minutt in (12, 17, 32, 45):
            r.poll(tid(minutt))
        _lagre_som_120(r)
        r.omstart_uten_lagring(tid(46))
        assert r.poll(tid(46))["monthly_accumulated_cost_strom_kr"] == 2.0325
        r.entry_kwargs = {"extra_data": {"norgespris_avtaler": {"2026": tid(10).isoformat()}}}
        r.restart(tid(48))
        r.poll(tid(48))
        for minutt in (60, 61):
            if minutt == 61:
                r.restart(tid(minutt))
            d = r.poll(tid(minutt))
            assert d["monthly_consumption_total_kwh"] == 4
            assert d["monthly_stromstotte_kr"] is None
            assert d["monthly_accumulated_cost_strom_kr"] is None
            assert d["monthly_norgespris_compensation_kr"] is None
            assert d["monthly_norgespris_diff_kr"] is None
    finally:
        r.lukk()


def test_forsinket_november(coord_module):
    fil = Path("tests/fixtures/lagring_foer_fastleddsegmenter.json")
    lagret = json.loads(fil.read_text())
    tid = datetime(2026, 12, 1, 0, 2, tzinfo=OSLO)
    logg = Hendelseslogg()
    logg.pris(tid, 0.8)
    logg.mal(tid, 105.4)
    r = Replay(coord_module, logg, entry_kwargs={"har_norgespris": False}, energy_sensor="sensor.energy")
    r.start(tid)
    try:
        r.disk["stromkalkulator_test_entry"] = lagret
        r.poll(tid)
        r.restart(tid + timedelta(minutes=1))
        d = r.poll(tid + timedelta(minutes=1))
        r.unload()
        ny = r.disk["stromkalkulator_test_entry"]
        assert d["previous_month_consumption_total_kwh"] == 5.2
        # 10 av 12 minutter gir 1 kWh mer i november. Litt under 3,4 øre i støtte.
        assert ny["previous_month_stromstotte_kr"] == pytest.approx(0.14175 + 0.03375)
        assert ny["previous_month_cost"] == pytest.approx(421.23545)
    finally:
        r.lukk()


def test_omstart_etter_tellerfall(coord_module):
    start = datetime(2026, 6, 1, tzinfo=OSLO)
    logg = Hendelseslogg()
    logg.pris(start, 1.2)
    tider = [start + timedelta(minutes=10 * i) for i in range(5)]
    for tid, stand in zip(tider, [100, 101, 10, 11, 12], strict=True):
        logg.mal(tid, stand)

    def spill(omstart):
        r = Replay(coord_module, logg)
        r.start(start)
        try:
            for i, tid in enumerate(tider):
                if omstart and i == 3:
                    r.omstart_uten_lagring(tid)
                d = r.poll(tid)
            return d["monthly_consumption_total_kwh"], d["monthly_norgespris_compensation_kr"]
        finally:
            r.lukk()

    assert spill(False) == spill(True) == (3.0, -3.0)


def test_ny_dag_etter_oppgradering(coord_module):
    from tests.replay.harness import logg_fra_timesenergi

    def les(kilde):
        return json.loads(Path(f"tests/fixtures/{kilde}_juni_2026.json").read_text())["hours"]

    def tid(rad):
        return datetime.fromisoformat(rad["start_local"])

    logg = logg_fra_timesenergi(
        [(tid(rad), rad["kwh"]) for rad in les("elhub")],
        {tid(rad): rad["kvarter"] for rad in les("final_pris")},
        maler_sekunder=1800,
    )
    start = datetime(2026, 6, 1, 23, 49, tzinfo=OSLO)
    valg = {"extra_data": {"boligtype": "bolig", "norgespris_avtaler": {"2026": "2026-06-01T02:00:00+02:00"}}}
    r = Replay(coord_module, logg, entry_kwargs=valg)
    r.start(start)
    r.disk.update(json.loads(Path("tests/fixtures/lagring_120_bolig.json").read_text()))
    try:
        for n in range(73):
            d = r.poll(start + timedelta(minutes=n))
        assert d["monthly_consumption_total_kwh"] == 33.919
        assert d["daily_cost_kr"] == 0.59
        assert d["monthly_accumulated_cost_strom_kr"] is None
        r.restart(start + timedelta(minutes=73))
        d = r.poll(start + timedelta(minutes=73))
        assert d["daily_cost_kr"] == 0.59
        assert d["monthly_accumulated_cost_strom_kr"] is None
    finally:
        r.lukk()


@pytest.mark.parametrize("avvik", [False, True])
def test_norgespris_fra_oppsett_i_en_paabegynt_time(coord_module, avvik):
    """1.20.0 fordelte 7 kWh også på de 20 minuttene før oppsett."""
    start = datetime(2026, 12, 16, 10, 20, tzinfo=OSLO)
    naa = start + timedelta(minutes=2)
    senere = naa + timedelta(minutes=3)
    logg = Hendelseslogg()
    logg.mal(naa, 107)
    logg.mal(senere, 108)
    logg.pris(start, 0.8)
    valg = {"extra_data": {"norgespris_avtaler": {"2026": start.isoformat()}}}
    r = Replay(coord_module, logg, entry_kwargs=valg)
    r.start(naa)
    try:
        r.coord.entry.created_at = start + timedelta(milliseconds=1)
        r.disk.update(json.loads(Path("tests/fixtures/lagring_120_oppsettstime.json").read_text()))
        if avvik:
            r.disk["stromkalkulator_test_entry"]["monthly_stromstotte"] += 0.01
        d = r.poll(naa)
        if avvik:
            assert d["monthly_accumulated_cost_strom_kr"] is None
            return
        assert d["monthly_accumulated_cost_strom_kr"] == 3.5
        assert d["monthly_stromstotte_kr"] == 0
        assert d["monthly_norgespris_compensation_kr"] == -3.5
        r.restart(senere)
        d = r.poll(senere)
        assert d["monthly_accumulated_cost_strom_kr"] == 4
        assert d["monthly_stromstotte_kr"] == 0
        assert d["monthly_norgespris_compensation_kr"] == -4
    finally:
        r.lukk()
