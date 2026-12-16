"""Følg avgiftsbehandlingen av de prisprøvene som faktisk ender i boken."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.stromkalkulator.spotpris_mva import SpotprisMva
from tests.replay.fasit import OSLO, Hendelseslogg
from tests.replay.harness import Replay

START = datetime(2026, 6, 30, 22, tzinfo=OSLO)


def kl(minutter):
    return START + timedelta(minutes=minutter)


@pytest.fixture
def replay(coord_module):
    logg = Hendelseslogg()
    logg.pris(START, 1)
    logg.mal(START, 100)
    logg.mal(kl(60), 101)
    logg.mal(kl(125), 102)
    r = Replay(coord_module, logg)
    r.start(START)
    try:
        yield r
    finally:
        r.lukk()


@pytest.mark.parametrize("ny_kilde", [False, True])
def test_rettelse_merker_grunnlaget_uten_aa_endre_historiske_belop(replay, ny_kilde):
    r = replay
    for i in (0, 1, 16, 31, 46, 60):
        r.poll(kl(i))
    assert r.data["monthly_norgespris_compensation_kr"] == -0.75
    if ny_kilde:
        r.spot_sensor = "sensor.annen_spotpris"
    r.entry_kwargs["spotpris_inkl_mva"] = True
    r.restart(kl(61))
    d = r.poll(kl(61))
    assert d["spotpris_mva_endret"] == d["dagens_spotpris_mva_endret"] == kl(61).isoformat()
    assert d["monthly_norgespris_compensation_kr"] == -0.75
    assert d["previous_month_spotpris_mva_endret"] is None
    assert "annen_spotpris" not in json.dumps(next(iter(r.disk.values()))["spotpris_mva"])
    r.omstart_uten_lagring(kl(76))
    d = r.poll(kl(76))
    assert d["spotpris_mva_endret"] == kl(61).isoformat()
    assert d["monthly_norgespris_compensation_kr"] == -0.75
    # Måleren står fortsatt i juni mens panelet viser juli. Markeringen
    # hører til samme måned også etter at måleren kommer à jour.
    for minutt in [121, 125]:
        r.omstart_uten_lagring(kl(minutt))
        d = r.poll(kl(minutt))
        assert d["previous_month_spotpris_mva_endret"] == kl(61).isoformat()
        assert d["spotpris_mva_endret"] is d["dagens_spotpris_mva_endret"] is None


@pytest.mark.parametrize("sone", ["nord_norge", "tiltakssone"])
def test_mva_fritak_gir_ikke_merknad(replay, sone):
    r = replay
    r.entry_kwargs["avgiftssone"] = sone
    r.restart(kl(1))
    r.poll(kl(1))
    r.entry_kwargs["spotpris_inkl_mva"] = True
    r.restart(kl(16))
    assert r.poll(kl(16))["spotpris_mva_endret"] is None


def test_ny_kilde_samme_valg_og_manglende_pris(replay):
    r = replay
    r.poll(kl(1))
    r.spot_sensor = "sensor.annen_spotpris"
    r.restart(kl(16))
    assert r.poll(kl(16))["spotpris_mva_endret"] is None
    r.entry_kwargs["spotpris_inkl_mva"] = True
    r.pris_hull(kl(31))
    r.restart(kl(31))
    assert r.poll(kl(31))["spotpris_mva_endret"] is None
    assert r.poll(kl(45))["spotpris_mva_endret"] is None  # Før prisen godtas
    assert r.poll(kl(46))["spotpris_mva_endret"] == kl(46).isoformat()


def test_erstatning_av_eneste_prisproeve_og_angret_rettelse(replay):
    r = replay
    for i, inkl, markert in [(1, False, False), (5, True, False), (16, False, True), (17, True, False)]:
        r.entry_kwargs["spotpris_inkl_mva"] = inkl
        r.omstart_uten_lagring(kl(i))
        d = r.poll(kl(i))
        assert d["spotpris_mva_endret"] == (kl(16).isoformat() if markert else None)


def test_endring_ved_midnatt_gjelder_bare_maaneden():
    midnatt = START.replace(hour=0)
    h = SpotprisMva()
    h.registrer(midnatt - timedelta(minutes=10), False)
    h.registrer(midnatt, True)
    assert h.endret("2026-06") == midnatt.isoformat()
    assert h.endret("2026-06-30") is None


def test_nytt_anlegg_staar_alene(replay):
    r = replay
    r.poll(kl(1))
    r.entry_kwargs["spotpris_inkl_mva"] = True
    r.entry_kwargs["entry_id"] = "nytt_anlegg"
    r.restart(kl(16))
    assert r.poll(kl(16))["spotpris_mva_endret"] is None


def test_vintertid_og_begrenset_lagring():
    tid = datetime(2026, 10, 25, 2, 1, tzinfo=OSLO)
    neste = tid.replace(fold=1)
    h = SpotprisMva()
    h.registrer(tid, True)
    h.registrer(neste, False)
    ny = SpotprisMva.fra_lagring(json.loads(json.dumps(h.til_lagring())), neste.astimezone(UTC))
    assert ny.endret("2026-10") == neste.isoformat()
    for maaned in (11, 12):
        ny.registrer(datetime(2026, maaned, 1, 1, tzinfo=OSLO), False)
    assert set(ny.til_lagring()) == {"2026-11", "2026-12", "2026-12-01"}


def test_uten_eldre_spor_eller_med_ugyldig_lagring():
    for p in (None, {}, {"inkl_mva": True}, {"inkl_mva": True, "foerste_rute": "ugyldig"}):
        h = SpotprisMva.fra_lagring({"2026-06": p} if p else p, START)
        assert h.endret("2026-06") is None
