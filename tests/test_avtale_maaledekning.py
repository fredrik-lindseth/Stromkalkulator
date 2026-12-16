"""Etterberegning med målerbytte, delvis time og endrede vilkår."""

import json
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from stromkalkulator.panelgrunnlag import full_dekning

from tests.replay.harness import OSLO, Hendelseslogg, Replay, logg_fra_timesenergi, pollplan


def avtale(start):
    return {"extra_data": {"norgespris_avtaler": {"2026": start}}}


@pytest.mark.parametrize("ny_start", ["2026-06-30T23:30:00", None])
def test_sen_maaling_og_bytte_samme_time(coord_module, ny_start):
    """Etterregistrering og avbestilling må ende som ved kjent avtale."""
    t = datetime(2026, 6, 30, 23, tzinfo=OSLO)

    def tid(m):
        return t + timedelta(minutes=m)

    logg = Hendelseslogg()
    for m, kwh in ((0, 100), (30, 105), (65, 112)):
        logg.mal(tid(m), kwh)
    logg.pris(t, 1.2)
    logg.sorter()

    def spill(start):
        r = Replay(coord_module, logg, entry_kwargs=avtale(start))
        r.start(t)
        try:
            r.kjor(pollplan(t, tid(66)))
            r.entry_kwargs = avtale(ny_start)
            r.restart(tid(67))
            d = r.poll(tid(67))
            assert d["previous_month_consumption_total_kwh"] == 11
            belop = {
                k: d["previous_month_" + k]
                for k in ("stromstotte_kr", "norgespris_compensation_kr", "norgespris_diff_kr", "cost_kr")
            }
            r.restart(tid(68))
            etter = r.poll(tid(68))
            assert belop == {k: etter["previous_month_" + k] for k in belop}
            return belop
        finally:
            r.lukk()

    kjent = spill(ny_start)
    etterregistrert = spill(None if ny_start else "2026-06-30T23:30:00")
    assert etterregistrert == kjent
    # 11 kWh fordeles jevnt over hele den ferdigmålte timen.
    spot_kwh = 5.5 if ny_start else 11
    assert kjent["stromstotte_kr"] == pytest.approx(spot_kwh * (1.2 - 0.77) * 1.25 * 0.9, abs=0.0001)
    if ny_start:
        assert kjent["norgespris_compensation_kr"] == -5.5
        assert kjent["norgespris_diff_kr"] == 0


@pytest.mark.full_replay
def test_sluttmaaling_ved_ny_kilde(coord_module):
    def timer(kilde):
        return json.loads(Path(f"tests/fixtures/{kilde}_juni_2026.json").read_text())["hours"]

    def tid(rad):
        return datetime.fromisoformat(rad["start_local"])

    start = datetime(2026, 6, 1, tzinfo=OSLO)
    slutt = datetime(2026, 7, 1, tzinfo=OSLO)
    energi = [(tid(rad), rad["kwh"]) for rad in timer("elhub")]
    priser = {tid(rad): rad["kvarter"] for rad in timer("final_pris")}
    logg = logg_fra_timesenergi(energi, priser, maler_sekunder=1800)
    r = Replay(coord_module, logg)
    r.start(start)
    try:
        r.poll(start)
        for i in range(2880):
            r.poll(start + timedelta(minutes=15 * i + 3))
        lagret = deepcopy(r.disk)
        r.omstart_uten_lagring(slutt)
        kontroll = r.poll(slutt)
        assert kontroll["previous_month_consumption_total_kwh"] == 1033.628
        assert full_dekning(kontroll["previous_month_datakvalitet"])
        r.disk = lagret
        r.energy_sensor = "sensor.ny_teller"
        r.omstart_uten_lagring(slutt)
        d = r.poll(slutt)
        assert d["previous_month_consumption_total_kwh"] < 1033.628
        assert not full_dekning(d["previous_month_datakvalitet"])
        assert d["previous_month_datakvalitet"]["sluttmaaling"] is False
        # Arkivering ved neste gyldige måling fra den nye telleren må
        # ikke gjøre den gamle måneden komplett, heller ikke etter omstart.
        senere = slutt + timedelta(minutes=30)
        logg.mal(senere, logg.malinger[-1][1] + 1)
        logg.sorter()
        r.restart(senere)
        d = r.poll(senere)
        assert d["monthly_consumption_total_kwh"] == 1
        assert d["previous_month_datakvalitet"]["sluttmaaling"] is False
        assert not full_dekning(d["previous_month_datakvalitet"])
    finally:
        r.lukk()


@pytest.mark.parametrize(
    "start,ny_start,pris", [(None, "2026-06-01T00:00:00", 0.6), ("2026-06-01T00:00:00", None, 1.2)]
)
def test_manglende_avtalearkiv(coord_module, start, ny_start, pris):
    """Et eldre arkiv med null støtte kan være bokført under begge ordninger."""
    t = datetime(2026, 6, 1, tzinfo=OSLO)
    logg = Hendelseslogg()
    logg.mal(t, 100)
    logg.mal(t + timedelta(hours=1), 104)
    logg.pris(t, pris)
    logg.sorter()
    r = Replay(coord_module, logg, entry_kwargs=avtale(start))
    r.start(t)
    try:
        ny_tid = t + timedelta(minutes=61)
        r.kjor(pollplan(t, ny_tid))
        (lagret,) = r.disk.values()
        del lagret["avtalegrunnlag"]
        r.entry_kwargs = avtale(ny_start)
        r.omstart_uten_lagring(ny_tid)
        d = r.poll(ny_tid)
        kraft = d["monthly_accumulated_cost_strom_kr"]
        assert kraft is None or kraft == pytest.approx(2 if ny_start else 4.065)
    finally:
        r.lukk()


def test_avvist_foer_foerste_intervall(coord_module):
    t = datetime(2026, 6, 1, tzinfo=OSLO)
    logg = Hendelseslogg()
    logg.mal(t, 100)
    logg.mal(t + timedelta(minutes=15), 1100)
    logg.pris(t, 1.2)
    logg.sorter()
    r = Replay(coord_module, logg)
    r.start(t)
    try:
        r.poll(t)
        d = r.poll(t + timedelta(minutes=15))
        assert d["avregning_avvist_kwh"] == r.coord._bok.avvist_kwh == 1000
    finally:
        r.lukk()


def test_etterregistrering_etter_boligtypebytte(coord_module):
    """Avtalen dekker alt forbruk, uavhengig av når boligtypen ble rettet."""
    t = datetime(2026, 6, 1, tzinfo=OSLO)
    logg = Hendelseslogg()
    logg.mal(t, 100)
    logg.mal(t + timedelta(minutes=15), 104)
    logg.mal(t + timedelta(hours=1), 108)
    logg.pris(t, 1.2)
    logg.sorter()
    bytte = t + timedelta(minutes=21)
    ferdig = t + timedelta(minutes=61)

    def spill(start):
        r = Replay(coord_module, logg, entry_kwargs=avtale(start))
        r.start(t)
        try:
            r.kjor(pollplan(t, bytte))
            r.entry_kwargs["extra_data"]["boligtype"] = "fritidsbolig"
            r.restart(bytte)
            r.kjor(pollplan(bytte, ferdig))
            r.entry_kwargs["extra_data"]["norgespris_avtaler"] = {"2026": t.isoformat()}
            r.restart(ferdig)
            d = r.poll(ferdig)
            assert d["monthly_consumption_total_kwh"] == 8
            return d["monthly_stromstotte_kr"], d["monthly_accumulated_cost_strom_kr"]
        finally:
            r.lukk()

    assert spill(t.isoformat()) == (0, 4)
    assert spill(None) == (0, 4)
