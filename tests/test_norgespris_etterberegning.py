"""Test felles forbrukstak og et januararkiv som tåler nye forsøk."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from stromkalkulator.avregning import (
    OSLO,
    AvregnetIntervall,
    Energikvalitet,
    Prisintervall,
    Tariff,
    lokal_maned,
    lokal_time,
)
from stromkalkulator.kostnad import Satser
from stromkalkulator.norgespris_etterberegning import Avtalegrunnlag, Januargrunnlag, Kraftpost, med_avtale

PRIS = 0.5  # Syntetisk sats for test.
SATSER = Satser(
    energiledd_inkl_mva=0.3,
    avgifter_inkl_mva=0.05,
    mva_sats=0.0,
    norgespris_inkl_mva=PRIS,
    stromstotte_terskel=0.8,
    stromstotte_max_kwh=5.0,
    norgespris_max_kwh=5.0,
    har_norgespris=False,
)


def _intervall(
    start: datetime, kwh: float, spot: float | None, *, prover: int, estimert: bool = False
) -> AvregnetIntervall:
    slutt = start + timedelta(hours=1)
    pris = Prisintervall(start, slutt, spot, pris_prover=prover)
    return AvregnetIntervall(
        start_utc=start,
        slutt_utc=slutt,
        kwh=kwh,
        lokal_maned=lokal_maned(start),
        lokal_time=lokal_time(start),
        tariff=Tariff.DAG,
        pris=pris,
        regelkilde="test",
        kvalitet=pris.kvalitet,
        apen=False,
        energikvalitet=Energikvalitet.ESTIMERT if estimert else Energikvalitet.MALT,
    )


def test_oppstart_midt_i_timen_bruker_felles_forbrukstak():
    start = datetime(2027, 1, 21, 9, tzinfo=UTC)
    intervall = _intervall(start, 2.0, 1.2, prover=4)
    avtale = datetime(2027, 1, 21, 10, 15, tzinfo=OSLO)

    # 4,25 kWh er brukt fra før. 0,50 kWh før avtalen kan få strømstøtte.
    # Det gjenstår 0,25 kWh til Norgespris, og siste 1,25 kWh koster spot.
    kroner = med_avtale(intervall, SATSER, 4.25, avtale)

    assert kroner.stromstotte_kr == pytest.approx(0.18)
    assert kroner.norgespris_kompensasjon_kr == pytest.approx(-0.175)
    assert kroner.strom_kr == pytest.approx(2.045)
    assert kroner.energiledd_dag_kr == pytest.approx(0.50)
    assert kroner.avgifter_kr == pytest.approx(0.10)
    assert kroner.kwh == 2


def test_januararkiv_taaler_omstart_gjentakelse_og_avbestilling():
    januar = datetime(2027, 1, 1, tzinfo=OSLO).astimezone(UTC)
    tidlig = januar + timedelta(hours=1)
    senere = januar + timedelta(hours=2)
    februar = datetime(2027, 2, 1, tzinfo=OSLO)
    forste = _intervall(tidlig, 2.0, 1.2, prover=2)
    andre = _intervall(senere, 3.0, None, prover=0, estimert=True)
    bok = Januargrunnlag()
    bok.poster[senere] = Kraftpost.fra_intervall(andre, SATSER, med_avtale(andre, SATSER, 3.0, None))
    bok.poster[tidlig] = Kraftpost.fra_intervall(forste, SATSER, med_avtale(forste, SATSER, 1.0, None))

    lagret = json.loads(json.dumps(bok.til_lagring(februar)))
    gjenopprettet = Januargrunnlag.fra_lagring(lagret, februar)
    assert gjenopprettet.poster == bok.poster
    # Eldre januarposter mangler bare starttidspunktet for den delvise timen.
    eldre = [rad[:-1] for rad in lagret]
    assert Januargrunnlag.fra_lagring(eldre, februar).poster == bok.poster
    assert gjenopprettet.dekning(januar + timedelta(hours=3), "2027-01") == {
        "mangler_timer": 1,
        "kwh_uten_spotpris": 3,
        "kwh_delvis_spotpris": 2,
        "kwh_estimert": 3,
    }

    def sats(_post: Kraftpost) -> float:
        return PRIS

    # 1 kWh av månedstotalen ligger før arkivet. Bare 4 av de 5 lagrede
    # kilowattimene får Norgespris. Spotprisen for siste intervall mangler.
    endringer = dict(gjenopprettet.korriger(januar, sats, 6.0))
    assert list(endringer) == [tidlig, senere]
    assert endringer[tidlig].strom_kr == pytest.approx(-0.68)
    assert endringer[tidlig].stromstotte_kr == pytest.approx(-0.72)
    assert endringer[senere].strom_kr == pytest.approx(1.0)
    assert all(diff.energiledd_kr == 0 for diff in endringer.values())
    assert gjenopprettet.korriger(januar, sats, 6.0) == []

    etter_korreksjon = json.loads(json.dumps(gjenopprettet.til_lagring(februar)))
    gjenopprettet = Januargrunnlag.fra_lagring(etter_korreksjon, februar)
    assert gjenopprettet.korriger(januar, sats, 6.0) == []

    avbestilling = dict(gjenopprettet.korriger(None, sats, 6.0))
    assert avbestilling[tidlig].strom_kr == pytest.approx(0.68)
    assert avbestilling[tidlig].stromstotte_kr == pytest.approx(0.72)
    assert avbestilling[senere].strom_kr == pytest.approx(-1.0)
    assert gjenopprettet.poster == bok.poster


def test_avtalebytte_taaler_omstart_og_angring_i_begge_vintertimene():
    foerste = datetime(2026, 10, 25, 0, tzinfo=UTC)
    andre = foerste + timedelta(hours=1)
    grunnlag = Avtalegrunnlag("2026-10", None)
    for tid in (andre, foerste):
        intervall = _intervall(tid, 3.0, 1.2, prover=4)
        kwh_for = 3.0 if tid == andre else 0.0
        post = Kraftpost.fra_intervall(intervall, SATSER, med_avtale(intervall, SATSER, kwh_for, None))
        grunnlag.registrer(post, PRIS)
    endringer = dict(grunnlag.korriger(andre, 6.0))
    # 3 kWh før start teller mot taket på 5 kWh. Bare 2 kWh får Norgespris.
    assert endringer[foerste].norgespris_kompensasjon_kr == pytest.approx(2.1)
    assert endringer[andre].stromstotte_kr == pytest.approx(-0.72)
    lest = Avtalegrunnlag.fra_lagring(json.loads(json.dumps(grunnlag.til_lagring())), "2026-10")
    assert lest.korriger(andre, 6.0) == []
    for tid, diff in lest.korriger(None, 6.0):
        assert diff + endringer[tid] == type(diff)()


def test_avtalebytte_uten_fullt_timegrunnlag_forblir_ukjent_etter_omstart():
    grunnlag = Avtalegrunnlag("2026-06", None)
    assert grunnlag.korriger(datetime(2026, 6, 1, tzinfo=UTC), 1.0) == []
    lest = Avtalegrunnlag.fra_lagring(json.loads(json.dumps(grunnlag.til_lagring())), "2026-06")
    assert lest.ukjent
    assert lest.korriger(None, 1.0) == []


@pytest.mark.parametrize(
    "stotte,komp,diff,spot,norgespris",
    [
        (0, None, 1, False, False),
        (0, 0, 0, True, True),
        (0, -1, -1, True, True),
        (0, 1, 1, True, False),
        (2, -5, -3, True, False),
        (0, -5, 3, False, True),
        (0, 1, -1, False, True),
    ],
)
def test_eldre_maaned_krever_samsvar_med_kraftkostnad(stotte, komp, diff, spot, norgespris):
    start = datetime(2026, 6, 1, tzinfo=OSLO)
    for tid, kjent in ((None, spot), (start, norgespris), (start + timedelta(hours=1), False)):
        grunnlag = Avtalegrunnlag("2026-06", tid)
        kraft = 10 - diff if tid is None else 10
        assert grunnlag.stemmer_med_eldre_belop(stotte, komp, diff, kraft=kraft, fastpris=10) is kjent
        for feil in (None, kraft + 1):
            assert not grunnlag.stemmer_med_eldre_belop(stotte, komp, diff, kraft=feil, fastpris=10)


def test_arkivene_beholder_hvert_sitt_format_og_gir_samme_korreksjon():
    tid = datetime(2027, 1, 1, tzinfo=OSLO).astimezone(UTC)
    januar, vanlig = Januargrunnlag(), Avtalegrunnlag("2027-01", None)
    time = _intervall(tid, 2.0, 1.2, prover=4, estimert=True)
    kr = med_avtale(time, SATSER, 0, None)
    post = Kraftpost.fra_intervall(time, SATSER, kr)
    januar.poster[tid] = post
    vanlig.registrer(post, PRIS)
    bidrag = [kr.strom_kr, kr.stromstotte_kr, kr.norgespris_kompensasjon_kr, kr.norgespris_differanse_kr, 0]
    assert januar.til_lagring(tid) == [
        [int(tid.timestamp()), 2.0, 1.2, 4, True, 0.0, 0.8, 5.0, 5.0, *bidrag, None, None]
    ]
    assert json.loads(json.dumps(vanlig.til_lagring())) == {
        "start": None,
        "ukjent": False,
        "satser": [[0.0, 0.8, 5.0, 5.0, PRIS]],
        "timer": [[2.0, 1.2, *bidrag]],
        "avvik": {},
    }
    for avtale in (tid, None, tid):
        januar = Januargrunnlag.fra_lagring(json.loads(json.dumps(januar.til_lagring(tid))), tid)
        vanlig = Avtalegrunnlag.fra_lagring(json.loads(json.dumps(vanlig.til_lagring())), "2027-01")
        assert januar.korriger(avtale, lambda _: PRIS, 2.0) == vanlig.korriger(avtale, 2.0)
        assert januar.poster[tid].bokfort == vanlig.poster[tid].bokfort
        assert januar.korriger(avtale, lambda _: PRIS, 2.0) == vanlig.korriger(avtale, 2.0) == []
