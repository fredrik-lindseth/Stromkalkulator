"""Energiledd og dag/natt-regel følger tariffversjonen på intervallets lokale dato.

Nettselskapet i testene er oppdiktet. Tallene sier ingenting om noe ekte
nettselskap, de er valgt så hver versjon og hvert døgn gir et eget beløp.
Forventet beløp regnes her av timene og satsene, uten å spørre coordinatoren,
så testen kan feile når coordinatoren slår opp på feil dato.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest
from stromkalkulator import const
from stromkalkulator.avregning import Tariff, Tariffkalender, Tariffregel
from stromkalkulator.const import NasjonaleAvgifter
from stromkalkulator.dso import DSO_LIST
from stromkalkulator.tariff import tariff_ved

from tests.conftest import _make_entry, _make_hass, _run_update
from tests.replay.fasit import OSLO
from tests.replay.harness import Replay, logg_fra_timesenergi, pollplan

DSO = "testnett_versjoner"
GAMMEL = {"energiledd_dag_eks_mva": 0.30, "energiledd_natt_eks_mva": 0.20}
NY = {"energiledd_dag_eks_mva": 0.40, "energiledd_natt_eks_mva": 0.25}
TRINN = [(5, 100), (float("inf"), 400)]


def _oppforing(*versjoner: dict) -> dict:
    """Et oppdiktet nettselskap med grunntariff og daterte versjoner."""
    return {
        "name": "Testnett med versjoner",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        **GAMMEL,
        "kapasitetstrinn": TRINN,
        "tariffversjoner": [
            {
                "kilde": "https://example.invalid/prisliste",
                "kontrollert": "2026-12-01",
                "kapasitetstrinn": TRINN,
                **versjon,
            }
            for versjon in versjoner
        ],
    }


@pytest.fixture
def nettselskap(monkeypatch):
    """Legg det oppdiktede nettselskapet inn i katalogen for én test."""

    def legg_inn(*versjoner: dict) -> dict:
        oppforing = _oppforing(*versjoner)
        monkeypatch.setitem(DSO_LIST, DSO, oppforing)
        return oppforing

    return legg_inn


def _timer_utc(fra_lokal: datetime, antall: int) -> list[datetime]:
    """Timestarter i UTC, så høstens doble time kommer med to ganger."""
    start = fra_lokal.astimezone(UTC)
    return [(start + timedelta(hours=n)).astimezone(OSLO) for n in range(antall)]


def _spill(
    coord_module, timer: list[tuple[datetime, float]], *, maler_sekunder=3600, restarter=(), borte=None
):
    """Spill timene gjennom en ekte coordinator og poll fem minutter inn i neste time."""
    logg = logg_fra_timesenergi(timer, {t: [1.0] * 4 for t, _ in timer}, maler_sekunder=maler_sekunder)
    replay = Replay(coord_module, logg, entry_kwargs={"dso_id": DSO, "har_norgespris": False})
    start = timer[0][0]
    slutt = timer[-1][0] + timedelta(hours=1, minutes=5)
    replay.start(start)
    if borte is not None:
        replay.teller_borte(*borte)
    try:
        grenser = [*restarter, slutt]
        fra = start
        for grense in grenser:
            replay.kjor(pollplan(fra, grense))
            if grense is not slutt:
                replay.restart(grense)
            fra = grense
        return replay.data
    finally:
        replay.lukk()


def _er_dag(kl: datetime, start_time: int = 6, slutt_time: int = 22) -> bool:
    """Dag/natt for testdøgnene, som ikke er helligdager: hverdag i dagvinduet."""
    lokal = kl.astimezone(OSLO)
    return lokal.weekday() < 5 and start_time <= lokal.hour < slutt_time


def _forventet_energiledd(timer, sats_for, er_dag=_er_dag) -> tuple[float, float]:
    """(dag, natt) i kroner: kWh ganger satsen for timens lokale dato, med mva."""
    dag = natt = 0.0
    for kl, kwh in timer:
        dato = kl.astimezone(OSLO).date()
        satser = sats_for(dato)
        mva = const.get_mva_sats_ved("standard", dato)
        if er_dag(kl):
            dag += kwh * satser["energiledd_dag_eks_mva"] * (1 + mva)
        else:
            natt += kwh * satser["energiledd_natt_eks_mva"] * (1 + mva)
    return dag, natt


# ---------------------------------------------------------------------------
# Energileddet i kroner
# ---------------------------------------------------------------------------


def test_ny_versjon_midt_i_maaneden_gjelder_fra_lokal_midnatt(coord_module, nettselskap):
    """Timen 23:00 den 14. har gammel sats, timen 00:00 den 15. har ny."""
    nettselskap({"gyldig_fra": "2027-04-15", **NY})
    timer = [(kl, 1.0 + n / 10) for n, kl in enumerate(_timer_utc(datetime(2027, 4, 14, 20, tzinfo=OSLO), 8))]
    data = _spill(coord_module, timer)

    sats_for = lambda dato: NY if dato >= date(2027, 4, 15) else GAMMEL  # noqa: E731
    dag, natt = _forventet_energiledd(timer, sats_for)
    assert data["monthly_energiledd_dag_kr"] == pytest.approx(dag, abs=1e-4)
    assert data["monthly_energiledd_natt_kr"] == pytest.approx(natt, abs=1e-4)


def test_ny_versjon_ved_nyttaar_med_nye_nasjonale_avgifter(coord_module, nettselskap, monkeypatch):
    """Desember regnes med gammel tariff og gamle avgifter, januar med nye av begge."""
    aar = max(const._NASJONALE_AVGIFTER_PER_AAR)
    i_aar = const._NASJONALE_AVGIFTER_PER_AAR[aar]
    neste = NasjonaleAvgifter(forbruksavgift=0.2, enova=0.02, mva=0.25)
    monkeypatch.setitem(const._NASJONALE_AVGIFTER_PER_AAR, aar + 1, neste)
    nettselskap({"gyldig_fra": f"{aar + 1}-01-01", **NY})
    timer = [(kl, 2.0 + n / 10) for n, kl in enumerate(_timer_utc(datetime(aar, 12, 31, 20, tzinfo=OSLO), 6))]
    data = _spill(coord_module, timer)

    desember = [(kl, kwh) for kl, kwh in timer if kl.astimezone(OSLO).year == aar]
    januar = [(kl, kwh) for kl, kwh in timer if kl.astimezone(OSLO).year == aar + 1]
    gammel_dag, gammel_natt = _forventet_energiledd(desember, lambda _dato: GAMMEL)
    ny_dag, ny_natt = _forventet_energiledd(januar, lambda _dato: NY)
    assert data["previous_month_energiledd_dag_kr"] == pytest.approx(gammel_dag, abs=1e-4)
    assert data["previous_month_energiledd_natt_kr"] == pytest.approx(gammel_natt, abs=1e-4)
    assert data["monthly_energiledd_dag_kr"] == pytest.approx(ny_dag, abs=1e-4)
    assert data["monthly_energiledd_natt_kr"] == pytest.approx(ny_natt, abs=1e-4)

    def avgifter(timer_, satser):
        return sum(kwh for _, kwh in timer_) * (satser.forbruksavgift + satser.enova) * (1 + satser.mva)

    assert data["previous_month_avgifter_kr"] == pytest.approx(avgifter(desember, i_aar), abs=1e-4)
    assert data["monthly_avgifter_kr"] == pytest.approx(avgifter(januar, neste), abs=1e-4)


def test_ny_versjon_paa_vintertidsdoegnet(coord_module, nettselskap):
    """Døgnet med 25 timer har ny sats i alle timene, også begge timene med 02.

    Timene sendes inn i UTC. Harnessen legger tiden til timestarten slik den
    får den, og med lokal tid ville de to 02-timene fått avlesningene sine på
    samme veggklokke og blitt bokført som én. Hver av dem har sin egen kWh,
    og kronene sjekkes time for time, så en feil i bare den ene synes.
    """
    nettselskap({"gyldig_fra": "2026-10-25", **NY})
    start = datetime(2026, 10, 24, 21, tzinfo=OSLO).astimezone(UTC)
    timer = [(start + timedelta(hours=n), 1.0 + n / 10) for n in range(9)]
    to_ganger_to = [kl for kl, _ in timer if kl.astimezone(OSLO).hour == 2]
    assert len(to_ganger_to) == 2, "testen skal dekke den doble timen"

    logg = logg_fra_timesenergi(timer, {kl: [1.0] * 4 for kl, _ in timer})
    replay = Replay(coord_module, logg, entry_kwargs={"dso_id": DSO, "har_norgespris": False})
    replay.start(timer[0][0])
    try:
        replay.kjor(pollplan(timer[0][0], timer[-1][0] + timedelta(hours=1, minutes=5)))
        data = replay.data
        bokfort = {kl: replay.coord._kr_bokfort[kl] for kl, _ in timer}
    finally:
        replay.lukk()

    mva = const.get_mva_sats_ved("standard", date(2026, 10, 25))
    for kl, kwh in timer:
        sats = NY if kl.astimezone(OSLO).date() >= date(2026, 10, 25) else GAMMEL
        assert bokfort[kl].energiledd_natt_kr == pytest.approx(
            kwh * sats["energiledd_natt_eks_mva"] * (1 + mva), abs=1e-6
        ), f"timen {kl.astimezone(OSLO):%d. %H} ({kl:%H} UTC)"
    sats_for = lambda dato: NY if dato >= date(2026, 10, 25) else GAMMEL  # noqa: E731
    dag, natt = _forventet_energiledd(timer, sats_for)
    assert dag == 0.0, "lørdag kveld og søndag natt er natt"
    assert data["monthly_energiledd_dag_kr"] == pytest.approx(0.0, abs=1e-9)
    assert data["monthly_energiledd_natt_kr"] == pytest.approx(natt, abs=1e-4)


def test_sen_hale_inn_i_forrige_maaned_har_halens_versjon(coord_module, nettselskap):
    """Energi fra 30. april som kommer inn etter at mai er åpnet, får aprils sats.

    Telleren melder hvert kvarter, men er borte rundt midnatt. Første poll i
    mai ser ingen avlesning og ruller måneden. Avlesningen etterpå dekker
    23:45 til 00:15 og deles ved midnatt: halvparten er en hale inn i april.
    """
    nettselskap({"gyldig_fra": "2027-05-01", **NY})
    # Timene på hver side av midnatt har like mye energi. Avlesningen over
    # hullet fordeles jevnt i tid, og da lander nøyaktig timens egen energi
    # på hver side.
    timer = list(
        zip(_timer_utc(datetime(2027, 4, 30, 22, tzinfo=OSLO), 4), (2.0, 3.0, 3.0, 4.0), strict=True)
    )
    borte = (datetime(2027, 4, 30, 23, 50, tzinfo=OSLO), datetime(2027, 5, 1, 0, 20, tzinfo=OSLO))
    data = _spill(coord_module, timer, maler_sekunder=900, borte=borte)

    april = [(kl, kwh) for kl, kwh in timer if kl.astimezone(OSLO).month == 4]
    mai = [(kl, kwh) for kl, kwh in timer if kl.astimezone(OSLO).month == 5]
    _, april_natt = _forventet_energiledd(april, lambda _dato: GAMMEL)
    _, mai_natt = _forventet_energiledd(mai, lambda _dato: NY)
    assert data["previous_month_consumption_total_kwh"] == pytest.approx(sum(k for _, k in april), abs=1e-3)
    assert data["previous_month_energiledd_natt_kr"] == pytest.approx(april_natt, abs=1e-4)
    assert data["monthly_energiledd_natt_kr"] == pytest.approx(mai_natt, abs=1e-4)


@pytest.mark.parametrize(
    "restarter",
    [
        pytest.param((datetime(2027, 4, 14, 23, 30, tzinfo=OSLO),), id="før-grensen"),
        pytest.param((datetime(2027, 4, 15, 0, 30, tzinfo=OSLO),), id="etter-grensen"),
        pytest.param(
            (datetime(2027, 4, 14, 23, 30, tzinfo=OSLO), datetime(2027, 4, 15, 0, 30, tzinfo=OSLO)),
            id="begge",
        ),
    ],
)
def test_omstart_rundt_versjonsgrensen_forer_ingenting_to_ganger(coord_module, nettselskap, restarter):
    """Omstart midt i timen før og etter grensen gir samme kroner som uten omstart."""
    nettselskap({"gyldig_fra": "2027-04-15", **NY})
    timer = [(kl, 1.5 + n / 10) for n, kl in enumerate(_timer_utc(datetime(2027, 4, 14, 22, tzinfo=OSLO), 4))]
    # Telleren melder hvert kvarter, så omstarten skjer mens timen har energi.
    med_omstart = _spill(coord_module, timer, maler_sekunder=900, restarter=restarter)
    uten_omstart = _spill(coord_module, timer, maler_sekunder=900)

    sats_for = lambda dato: NY if dato >= date(2027, 4, 15) else GAMMEL  # noqa: E731
    _, natt = _forventet_energiledd(timer, sats_for)
    for data in (med_omstart, uten_omstart):
        assert data["monthly_consumption_total_kwh"] == pytest.approx(sum(k for _, k in timer), abs=1e-3)
        assert data["monthly_energiledd_natt_kr"] == pytest.approx(natt, abs=1e-4)
    for felt in ("monthly_energiledd_dag_kr", "monthly_energiledd_natt_kr", "monthly_avgifter_kr"):
        assert med_omstart[felt] == pytest.approx(uten_omstart[felt], abs=1e-9)


# ---------------------------------------------------------------------------
# Dag/natt-regelen
# ---------------------------------------------------------------------------


def test_nytt_tidsvindu_fra_en_dato_flytter_timene_mellom_dag_og_natt(coord_module, nettselskap):
    """Fra 15. april er dagen 08-20. Timen 06-08 er dag før og natt etter."""
    nettselskap({"gyldig_fra": "2027-04-15", **GAMMEL, "dag_start_time": 8, "dag_slutt_time": 20})
    timer = []
    for dag in (14, 15):
        for time in (5, 6, 7, 8, 19, 20, 21, 22):
            kl = datetime(2027, 4, dag, time, tzinfo=OSLO)
            timer.append((kl, 1.0 + time / 100 + dag / 1000))
    timer.sort()
    # Timene er ikke sammenhengende. Hullene fylles med null forbruk, så
    # telleren står stille der og alle timene får nøyaktig sin egen energi.
    alle = _timer_utc(timer[0][0], int((timer[-1][0] - timer[0][0]).total_seconds() // 3600) + 1)
    forbruk = dict(timer)
    sammenhengende = [(kl, forbruk.get(kl, 0.0)) for kl in alle]
    data = _spill(coord_module, sammenhengende)

    def er_dag(kl: datetime) -> bool:
        if kl.astimezone(OSLO).date() >= date(2027, 4, 15):
            return _er_dag(kl, 8, 20)
        return _er_dag(kl)

    dag_kwh = sum(kwh for kl, kwh in timer if er_dag(kl))
    natt_kwh = sum(kwh for kl, kwh in timer if not er_dag(kl))
    assert data["monthly_consumption_dag_kwh"] == pytest.approx(dag_kwh, abs=1e-3)
    assert data["monthly_consumption_natt_kwh"] == pytest.approx(natt_kwh, abs=1e-3)
    dag_kr, natt_kr = _forventet_energiledd(sammenhengende, lambda _dato: GAMMEL, er_dag)
    assert data["monthly_energiledd_dag_kr"] == pytest.approx(dag_kr, abs=1e-4)
    assert data["monthly_energiledd_natt_kr"] == pytest.approx(natt_kr, abs=1e-4)


def test_visningen_bruker_dagens_tidsvindu(coord_module, nettselskap):
    nettselskap({"gyldig_fra": "2027-04-15", **GAMMEL, "dag_start_time": 8, "dag_slutt_time": 20})
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id=DSO))
    for dag, forventet in ((14, True), (15, False)):
        data = _run_update(coord_module, coordinator, now=datetime(2027, 4, dag, 7, 0, tzinfo=OSLO))
        assert data["is_day_rate"] is forventet, f"07:00 den {dag}."


def test_tariffkalenderen_merker_etter_lokal_dato():
    """23:00 UTC 31. desember er 1. januar lokalt og får den nye regelen."""
    kalender = Tariffkalender(
        grunnregel=Tariffregel(),
        bytter=((date(2027, 1, 1), Tariffregel(helg_som_natt=False, dag_start_time=0, dag_slutt_time=24)),),
    )
    # Torsdag 31. desember 2026 kl. 22 lokalt er natt i grunnregelen.
    assert kalender.tariff(datetime(2026, 12, 31, 21, tzinfo=UTC)) is Tariff.NATT
    # Fredag 1. januar 2027 kl. 00 lokalt er helligdag, men den nye regelen
    # har dag hele døgnet og ingen helgeregel.
    assert kalender.tariff(datetime(2026, 12, 31, 23, tzinfo=UTC)) is Tariff.DAG
    assert kalender.regel_ved(date(2026, 12, 31)) == Tariffregel()


def test_tariffkalenderen_krever_stigende_datoer():
    regel = Tariffregel(dag_start_time=8)
    with pytest.raises(ValueError, match="stigende"):
        Tariffkalender(bytter=((date(2027, 2, 1), regel), (date(2027, 1, 1), regel)))


# ---------------------------------------------------------------------------
# Manual, sesongperioder og attributtene
# ---------------------------------------------------------------------------


def test_manual_gjelder_alle_datoer_men_ikke_der_versjonen_har_sesong(coord_module, nettselskap):
    """Brukerens tall gjelder før og etter grensen, men ikke i en versjon med sesongperioder."""
    perioder = [
        {"fra": "01-01", "til": "06-30", "dag_eks_mva": 0.50, "natt_eks_mva": 0.35},
        {"fra": "07-01", "til": "12-31", "dag_eks_mva": 0.45, "natt_eks_mva": 0.30},
    ]
    nettselskap(
        {"gyldig_fra": "2027-04-15", **NY},
        {"gyldig_fra": "2027-05-01", **NY, "energiledd_perioder": perioder},
    )
    entry = _make_entry(
        dso_id=DSO, extra_data={"tariffmodus": "manual", "energiledd_dag": 0.11, "energiledd_natt": 0.07}
    )
    coordinator = coord_module.NettleieCoordinator(_make_hass(), entry)

    for dato in (date(2027, 4, 14), date(2027, 4, 15)):
        assert coordinator._energiledd_eks_ved(dato) == (0.11, 0.07)
    assert coordinator._energiledd_eks_ved(date(2027, 5, 2)) == (0.50, 0.35)

    data = _run_update(coord_module, coordinator, now=datetime(2027, 4, 20, 12, tzinfo=OSLO))
    assert data["tarifforigin"]["manual_ignorert"] is False
    assert data["tarifforigin"]["sesongperioder_styrer"] is False
    data = _run_update(coord_module, coordinator, now=datetime(2027, 5, 2, 12, tzinfo=OSLO))
    assert data["tarifforigin"]["manual_ignorert"] is True
    assert data["tarifforigin"]["sesongperioder_styrer"] is True
    assert data["aktiv_energiledd_periode"] == "01-01 til 06-30"


def test_attributtene_viser_gjeldende_og_neste_versjon(coord_module, nettselskap):
    nettselskap({"gyldig_fra": "2027-04-15", **NY}, {"gyldig_fra": "2027-07-01", **GAMMEL})
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id=DSO))

    foer = _run_update(coord_module, coordinator, now=datetime(2027, 4, 14, 12, tzinfo=OSLO))
    assert foer["tariff_gjelder_fra"] is None
    assert foer["tarifforigin"]["gyldig_fra"] is None
    mva = const.get_mva_sats_ved("standard", date(2027, 4, 15))
    avgift = const.get_forbruksavgift_ved("standard", date(2027, 4, 15)) + const.get_enova_avgift_ved(
        date(2027, 4, 15)
    )
    assert foer["neste_tariff"] == {
        "gyldig_fra": "2027-04-15",
        "energiledd_dag": pytest.approx((NY["energiledd_dag_eks_mva"] + avgift) * (1 + mva), abs=1e-4),
        "energiledd_natt": pytest.approx((NY["energiledd_natt_eks_mva"] + avgift) * (1 + mva), abs=1e-4),
        "dag_start_time": 6,
        "dag_slutt_time": 22,
        "fastledd_metode": "TRE_DØGNMAX_MND",
        "fastledd": 100,
    }

    etter = _run_update(coord_module, coordinator, now=datetime(2027, 4, 15, 12, tzinfo=OSLO))
    assert etter["tariff_gjelder_fra"] == "2027-04-15"
    assert etter["tarifforigin"]["gyldig_fra"] == "2027-04-15"
    assert etter["tarifforigin"]["energiledd_dag_eks_mva"] == NY["energiledd_dag_eks_mva"]
    assert etter["neste_tariff"]["gyldig_fra"] == "2027-07-01"

    sist = _run_update(coord_module, coordinator, now=datetime(2027, 7, 1, 12, tzinfo=OSLO))
    assert sist["neste_tariff"] is None
    assert sist["tariff_gjelder_fra"] == "2027-07-01"


def test_koordinatorens_satser_er_dagens_og_ikke_oppstartens(coord_module, nettselskap):
    nettselskap({"gyldig_fra": "2027-04-15", **NY})
    coord_module.dt_util.now.return_value = datetime(2027, 4, 14, 12, tzinfo=OSLO)
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id=DSO))
    assert coordinator.energiledd_dag_eks_mva == GAMMEL["energiledd_dag_eks_mva"]

    coord_module.dt_util.now.return_value = datetime(2027, 4, 15, 12, tzinfo=OSLO)
    assert coordinator.energiledd_dag_eks_mva == NY["energiledd_dag_eks_mva"]
    assert coordinator.energiledd_natt_eks_mva == NY["energiledd_natt_eks_mva"]
    dato = date(2027, 4, 15)
    assert coordinator.energiledd_dag == pytest.approx(
        const.compute_energiledd_inkl_mva_ved(NY["energiledd_dag_eks_mva"], "standard", dato)
    )


def test_maanedens_satser_viser_byttet_midt_i_maaneden(coord_module, nettselskap):
    nettselskap({"gyldig_fra": "2027-04-15", **NY})
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id=DSO))
    satser = coordinator._maanedens_satser("2027-04")
    assert satser["energiledd_dag_eks_mva"] == NY["energiledd_dag_eks_mva"]
    assert satser["sats_byttet"] is True


# ---------------------------------------------------------------------------
# Rester og vern
# ---------------------------------------------------------------------------


def test_stromstotte_har_ingen_udatert_standardterskel(coord_module):
    """Terskelen hører til datoen. Et kall uten den skal feile, ikke gi fjorårets."""
    with pytest.raises(TypeError):
        coord_module.NettleieCoordinator._calculate_stromstotte(2.0, 0.0, "bolig")  # type: ignore[call-arg]


def test_tariff_ved_avviser_et_tidspunkt():
    with pytest.raises(TypeError, match="lokal dato"):
        tariff_ved(DSO_LIST["bkk"], datetime(2027, 1, 1, 12, tzinfo=OSLO))
    with pytest.raises(TypeError, match="lokal dato"):
        tariff_ved(_oppforing({"gyldig_fra": "2027-01-01", **NY}), datetime(2027, 1, 1, 12, tzinfo=OSLO))
