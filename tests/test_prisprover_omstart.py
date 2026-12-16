"""Prisprøvene skal overleve en omstart midt i timen (C5, C2.7).

Kontrakten sier at prisrutene som alt er godkjent i et åpent intervall ligger i
boken og leses tilbake ved omstart. Det holder bare hvis de faktisk er skrevet
til Store før Home Assistant går ned.

Oppsettet her er en HAN-måler som bare rapporterer på hel time. Da kommer det
ingen energi mellom timegrensene, og prisprøvene for kvarterene i timen er det
eneste som skjer i boken. Omstarten er et strømbrudd eller en krasj:
coordinatoren bygges på nytt mot det som ligger i Store, uten at den gamle får
lagre en siste gang. Da er det pollens egen lagringsregel som må holde.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from tests.replay.fasit import OSLO
from tests.replay.harness import Hendelseslogg, Replay, logg_fra_timesenergi, pollplan

START = datetime(2026, 6, 15, 10, tzinfo=OSLO)
TIME_12 = datetime(2026, 6, 15, 12, tzinfo=OSLO)
OMSTART = datetime(2026, 6, 15, 12, 50, tzinfo=OSLO)
SLUTT = datetime(2026, 6, 15, 14, 5, tzinfo=OSLO)

#: Kvarterprisene i timen 12-13, eks. mva. Snittet er 3,0.
KVARTERPRISER_12 = [1.0, 2.0, 3.0, 6.0]
SNITT_12 = sum(KVARTERPRISER_12) / len(KVARTERPRISER_12)


def _logg():
    """Fire timer med 4 kWh hver, målt på hel time, og flat pris utenom time 12."""
    timer = [(START + timedelta(hours=n), 4.0) for n in range(4)]
    priser = {start: [1.0] * 4 for start, _ in timer}
    priser[TIME_12] = list(KVARTERPRISER_12)
    return logg_fra_timesenergi(timer, priser, maler_sekunder=3600)


def _lagrede_ruter(replay: Replay) -> set[datetime]:
    """Rutestartene som ligger i Store akkurat nå."""
    (data,) = replay.disk.values()
    return {datetime.fromisoformat(rad["rutestart"]).astimezone(UTC) for rad in data["pris"]["ruter"]}


@pytest.fixture
def uten_omstart(coord_module):
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    replay.kjor(pollplan(START, SLUTT))
    yield replay
    replay.lukk()


@pytest.fixture
def med_omstart(coord_module):
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    replay.kjor(pollplan(START, OMSTART))
    yield replay
    replay.lukk()


def test_uten_omstart_faar_timen_snittet_av_kvarterprisene(uten_omstart):
    """Kontrollen: uforstyrret drift gir fire ruter og snittprisen."""
    intervall = uten_omstart.coord._bok.intervall(TIME_12.astimezone(UTC))

    assert intervall is not None
    assert intervall.pris.pris_prover == 4
    assert intervall.nok_per_kwh_eks_mva == pytest.approx(SNITT_12)


def test_godkjente_prisruter_ligger_i_store_foer_omstart(med_omstart):
    """Rutene 12:00, 12:15 og 12:30 er godkjent kl. 12:49 og skal være lagret."""
    ventet = {(TIME_12 + timedelta(minutes=15 * n)).astimezone(UTC) for n in range(3)}

    mangler = ventet - _lagrede_ruter(med_omstart)

    assert not mangler, f"Godkjente prisruter som ikke er skrevet til Store: {sorted(mangler)}"


def test_omstart_midt_i_timen_endrer_ikke_timeprisen(med_omstart):
    """Omstart 12:50 med timesmåler: timen 12-13 skal fortsatt prises til snittet."""
    med_omstart.omstart_uten_lagring(OMSTART)
    med_omstart.kjor(pollplan(OMSTART, SLUTT))

    intervall = med_omstart.coord._bok.intervall(TIME_12.astimezone(UTC))

    assert intervall is not None
    assert intervall.kwh == pytest.approx(4.0)
    assert intervall.nok_per_kwh_eks_mva == pytest.approx(SNITT_12)
    assert intervall.pris.pris_prover == 4


def test_omstart_midt_i_timen_endrer_ikke_norgespriskompensasjonen(uten_omstart, coord_module):
    """C2.7: samme hendelser med og uten omstart gir samme kroner."""
    med = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    med.start(START)
    try:
        med.kjor(pollplan(START, OMSTART))
        med.omstart_uten_lagring(OMSTART)
        med.kjor(pollplan(OMSTART, SLUTT))

        assert med.data["monthly_norgespris_compensation_kr"] == pytest.approx(
            uten_omstart.data["monthly_norgespris_compensation_kr"], abs=0.005
        )
    finally:
        med.lukk()


def _tell_lagringer(replay: Replay) -> list[datetime]:
    """Polltidene der coordinatoren skrev til Store, fra nå av."""
    lagringer: list[datetime] = []
    store = replay.coord._store
    skriv = store.async_save

    async def tellende(data):
        lagringer.append(datetime.fromisoformat(data["last_update"]))
        await skriv(data)

    store.async_save = tellende
    return lagringer


def test_samme_pris_i_samme_rute_skriver_ikke_til_store(coord_module):
    """Gjentatte prøver med samme pris i en rute gir bare én lagring.

    Mellom 12:02 og 12:15 kommer det ingen energi og ingen ny rute, bare en ny
    prøve i ruten 12:00 hvert minutt. Første poll i ruten 12:15 som er godkjent
    (12:16, etter innsvingingstiden) gir én skriving.
    """
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        replay.kjor(pollplan(START, TIME_12 + timedelta(minutes=2)))
        lagringer = _tell_lagringer(replay)

        replay.kjor(pollplan(TIME_12 + timedelta(minutes=2), TIME_12 + timedelta(minutes=17)))

        assert lagringer == [TIME_12 + timedelta(minutes=16)]
    finally:
        replay.lukk()


def test_unload_lagrer_det_pollen_ikke_skrev(med_omstart):
    """`async_shutdown`, som HA kaller ved unload, skriver siste poll til Store."""
    (foer,) = med_omstart.disk.values()
    assert datetime.fromisoformat(foer["last_update"]) < OMSTART - timedelta(minutes=1)

    med_omstart.unload()

    (etter,) = med_omstart.disk.values()
    assert datetime.fromisoformat(etter["last_update"]) == OMSTART - timedelta(minutes=1)


def test_lagring_utenfor_pollen_venter_til_boken_er_lest(coord_module):
    """Før første poll har lest Store, ville en lagring skrevet over boken med tomhet."""
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        replay.disk["stromkalkulator_test_entry"] = {"lagret": "fra før"}

        replay.unload()

        assert replay.disk["stromkalkulator_test_entry"] == {"lagret": "fra før"}
    finally:
        replay.lukk()


def test_omstart_rett_foer_timeskifte_uten_ny_pris_foer_neste_time(coord_module):
    """Etter oppstart er prissensoren borte til neste time. Alle fire priser skal ligge på disk."""
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        stopp = TIME_12 + timedelta(minutes=59)
        ny_time = TIME_12 + timedelta(hours=1)
        replay.kjor(pollplan(START, stopp))
        replay.omstart_uten_lagring(stopp)
        replay.pris_hull(TIME_12 + timedelta(minutes=45))
        replay.poll(stopp + timedelta(seconds=41))
        replay.kjor(pollplan(ny_time, SLUTT))
        time = replay.coord._bok.intervall(TIME_12)
        assert time.pris.pris_prover == 4
        assert time.nok_per_kwh_eks_mva == pytest.approx(SNITT_12)
        assert replay.data["kwh_uten_pris"] == pytest.approx(0)
    finally:
        replay.lukk()


@pytest.mark.parametrize("timer", [6, 8, 24])
def test_omstart_mens_energimaaleren_er_forsinket(coord_module, timer):
    """Spotprisen oppdateres normalt mens vi venter på neste tellerstand."""
    from tests.replay.harness import Hendelseslogg

    logg = Hendelseslogg()
    logg.mal(START, 1000)
    slutt = START + timedelta(hours=timer)
    logg.mal(slutt, 1000 + timer)
    for n in range(4 * timer):
        logg.pris(START + timedelta(minutes=15 * n), 1.0 + n / 100)
    logg.sorter()
    replay = Replay(coord_module, logg, entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        stopp = slutt - timedelta(minutes=1)
        replay.kjor(pollplan(START, stopp))
        replay.omstart_uten_lagring(slutt)
        replay.poll(slutt)
        assert replay.data["monthly_consumption_total_kwh"] == pytest.approx(timer)
        assert replay.data["kwh_uten_pris"] == pytest.approx(0)
        assert replay.data["kwh_delvis_pris"] == pytest.approx(0)
        assert replay.coord._bok.intervall(START).nok_per_kwh_eks_mva == pytest.approx(1.015)
    finally:
        replay.lukk()


def test_forrige_pris_kan_vises_men_fyller_ikke_en_time_uten_pris(coord_module):
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        replay.pris_hull(*(TIME_12 + timedelta(minutes=n) for n in (0, 15, 30, 45)))
        ny_time = TIME_12 + timedelta(hours=1)
        replay.kjor(pollplan(START, ny_time))
        assert replay.data["spot_price_valid"]
        replay.kjor(pollplan(ny_time, SLUTT))
        assert replay.coord._bok.intervall(TIME_12).nok_per_kwh_eks_mva is None
        assert replay.data["kwh_uten_pris"] == pytest.approx(4)
    finally:
        replay.lukk()


@pytest.mark.parametrize("timer", [24, 25, 26, 36])
@pytest.mark.parametrize("delvis", [False, True])
@pytest.mark.parametrize("omstart", [False, True])
def test_priser_i_forrige_maaned(coord_module, timer, delvis, omstart):
    start = datetime(2026, 6, 30, 12, tzinfo=OSLO)
    slutt = start + timedelta(hours=timer)
    logg = Hendelseslogg()
    logg.mal(start, 1000)
    if delvis:
        logg.mal(start + timedelta(minutes=30), 1000.5)
    logg.mal(slutt, 1000 + timer)
    for n in range(timer * 4):
        logg.pris(start + timedelta(minutes=n * 15), 1.2)
    logg.sorter()
    replay = Replay(coord_module, logg, entry_kwargs={"har_norgespris": True})
    replay.start(start)
    try:
        replay.kjor(pollplan(start, slutt - timedelta(minutes=1), intervall_sekunder=300))
        if omstart:
            replay.omstart_uten_lagring(slutt)
        replay.poll(slutt)
        data = replay.data
        juni = data["previous_month_datakvalitet"]
        assert data["previous_month_consumption_total_kwh"] == 12
        assert juni["bokforte_intervaller"] == 12
        assert data["monthly_consumption_total_kwh"] == timer - 12
        assert data["monthly_norgespris_compensation_kr"] == -(timer - 12)
        assert data["kwh_uten_pris"] == 0
        # Siste lagring er i timen før avlesningen. I tillegg til den
        # bevares 24 timer bakover og alltid en delvis bokført første time.
        uten = max(0, timer - 25 - int(delvis)) if omstart else 0
        assert juni["kwh_uten_pris"] == uten
        assert data["previous_month_norgespris_compensation_kr"] == -(12 - uten)
    finally:
        replay.lukk()


@pytest.mark.parametrize("omstart", [False, True])
def test_korrigert_siste_kvarter_overlever_stroembrudd(coord_module, omstart):
    slutt = START + timedelta(hours=1)
    logg = Hendelseslogg()
    logg.mal(START, 1000)
    logg.mal(slutt, 1004)
    logg.pris(START, 1.0)
    rettet = START + timedelta(minutes=54)
    logg.pris(rettet, 5.0)
    logg.sorter()
    replay = Replay(coord_module, logg, entry_kwargs={"har_norgespris": True})
    replay.start(START)
    try:
        replay.kjor(pollplan(START, rettet))
        lagringer = _tell_lagringer(replay)
        replay.kjor(pollplan(rettet, slutt))
        if omstart:
            replay.omstart_uten_lagring(slutt)
        replay.poll(slutt)
        assert replay.data["kwh_uten_pris"] == 0
        assert replay.data["monthly_norgespris_compensation_kr"] == -8
        assert [tid for tid in lagringer if tid < slutt] == [rettet]
    finally:
        replay.lukk()


@pytest.mark.parametrize(
    "skade",
    [
        "eldre_fil",
        "ugyldig_arkiv",
        "ugyldig_maaned",
        {"timer": [], "avvik": {}},
        {"start": "2026-05-01T00:00:00+02:00"},
        {"timer": {}},
        {"timer": [None] * 721},
        {"timer": [[1, 0.5]]},
        {"timer": [[-1, 0.5, 0, 0, 0, 0, 0]]},
        {"avvik": {"999": [0, None, None]}},
        {"timer": [[1, 0.5, 0, 0, 0, 0, 0]], "avvik": {"0": [99, None, None]}},
        {"timer": [[1, 0.5, 0, 0, 0, 0, 0]], "avvik": {"0": [0, 0, None]}},
        {"timer": [[1, 0.5, 0, 0, 0, 0, 0]], "avvik": {"0": [0, None, 0]}},
    ],
)
def test_manglende_timegrunnlag_ved_avtalebytte_gir_ukjente_belop(coord_module, skade):
    replay = Replay(coord_module, _logg(), entry_kwargs={"har_norgespris": False})
    replay.start(START)
    try:
        replay.kjor(pollplan(START, OMSTART))
        (lagret,) = replay.disk.values()
        assert replay.data["monthly_stromstotte_kr"] > 0
        if skade == "eldre_fil":
            del lagret["avtalegrunnlag"]
        elif skade == "ugyldig_arkiv":
            lagret["avtalegrunnlag"] = []
        elif skade == "ugyldig_maaned":
            lagret["avtalegrunnlag"]["2026-06"] = None
        else:
            lagret["avtalegrunnlag"]["2026-06"].update(skade)
        replay.entry_kwargs["har_norgespris"] = True
        replay.omstart_uten_lagring(OMSTART)
        replay.poll(OMSTART)
        for felt in (
            "monthly_stromstotte_kr",
            "monthly_norgespris_compensation_kr",
            "monthly_norgespris_diff_kr",
            "monthly_accumulated_cost_strom_kr",
            "monthly_cost_kr",
        ):
            assert replay.data[felt] is None
        kwh = replay.data["monthly_consumption_total_kwh"]
        assert kwh > 0
        # Bare avtaleavhengige beløp er usikre. Nettleiepostene er fortsatt bokført.
        replay.poll(datetime(2026, 7, 1, tzinfo=OSLO))
        assert replay.data["previous_month_consumption_total_kwh"] >= kwh
        assert replay.data["previous_month_bokforte_kroner"]
        assert replay.data["previous_month_energiledd_dag_kr"] > 0
        assert replay.data["previous_month_cost_kr"] is None
        assert replay.data["previous_month_net_cost_kr"] is None
        assert replay.data["previous_month_stromstotte_kr"] is None
        assert replay.data["previous_month_norgespris_compensation_kr"] is None
    finally:
        replay.lukk()
