"""Forrige måneds verifiseringsgrunnlag: fastleddmetode, topper, satser og datakvalitet.

En faktura kontrolleres linje for linje. Da må arkivet si hvilken metode og
hvilke topper fastleddet ble regnet av, med dato og time, hvilke satser som
gjaldt, og hvor fullstendig bokføringen var da måneden ble lukket.
"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.const import (
    get_enova_avgift_ved,
    get_forbruksavgift_ved,
    get_mva_sats_ved,
    get_norgespris_eks_mva_ved,
    get_stromstotte_terskel_eks_mva_ved,
)
from stromkalkulator.dso import DSO_LIST, hent_fastledd_metode
from stromkalkulator.fastledd import vektet_kw

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update
from tests.test_coordinator_replay import (
    FAKTURA_MAP,
    _load_fixture,
    _make_replay_coordinator,
    _make_replay_state,
)

OSLO = ZoneInfo("Europe/Oslo")

NYE_FELT = (
    "previous_month_fastledd_metode",
    "previous_month_fastledd_grunnlag_kw",
    "previous_month_toppgrunnlag",
    "previous_month_sikringstrinn",
    "previous_month_satser",
    "previous_month_datakvalitet",
)

# Ett nettselskap per fastledd-metode, samme utvalg som diagnostikktestene.
METODER: dict[str, tuple[str, str | None]] = {
    "TRE_DØGNMAX_MND": ("bkk", None),
    "MND_MAX": ("sor_aurdal_energi", None),
    "OV_TREFASE": ("alut", "inntil_3x125a"),
    "FEM_VEKTET_ÅR": ("fjellnett", None),
    "UKJENT": ("tinfos", None),
}


def _oppsett(coord_module, dso="bkk", sikringstrinn=None, **data):
    states = {
        "sensor.power": _make_state(0, "W"),
        "sensor.spot_price": _make_state(1, "NOK/kWh"),
    }
    ekstra = {**data, **({"sikringstrinn": sikringstrinn} if sikringstrinn else {})} or None
    entry = _make_entry(dso_id=dso, energy_sensor="sensor.energy", extra_data=ekstra)
    hass = _make_hass()
    hass.states.get.side_effect = states.get
    coord = coord_module.NettleieCoordinator(hass, entry)
    coord._current_month = "2026-06"
    coord._store_loaded = True
    return coord, states


def _poll(coord_module, coord, states, iso, energy):
    now = datetime.fromisoformat(iso).astimezone(OSLO)
    states["sensor.energy"] = _make_state(energy, "kWh", last_updated=now)
    return _run_update(coord_module, coord, now=now)


def _lukk_juni(coord_module, coord, states):
    """Første poll i juli, uten avlesning, lukker juni."""
    return _poll(coord_module, coord, states, "2026-07-01T00:01:00+02:00", "unavailable")


def _omstart(coord_module, coord):
    """Lagre, gå gjennom JSON slik HA gjør, og bygg en ny coordinator fra filen."""
    asyncio.run(coord._save_stored_data())
    lagret = json.loads(json.dumps(coord._store.async_save.call_args.args[0], allow_nan=False))
    ny = coord_module.NettleieCoordinator(coord.hass, coord.entry)
    ny._store.async_load = AsyncMock(return_value=lagret)
    return ny, lagret


# ---------------------------------------------------------------------------
# (1) En BKK-måned spilt gjennom coordinatoren
# ---------------------------------------------------------------------------


def _fixturens_topper(fixture: dict) -> list[dict]:
    """Døgnmaks per dato rett fra timeverdiene, de tre høyeste, med dato og time."""
    beste: dict[str, tuple[float, int]] = {}
    for time in fixture["hours"]:
        start = datetime.fromisoformat(time["start_local"])
        dato = start.date().isoformat()
        if dato not in beste or time["kwh"] > beste[dato][0]:
            beste[dato] = (time["kwh"], start.hour)
    topper = sorted(beste.items(), key=lambda par: par[1][0], reverse=True)[:3]
    return [{"dato": dato, "time": hour, "kw": kwh} for dato, (kwh, hour) in topper]


def _spill_av_maaned(coord_module, navn: str):
    """Spill en BKK-måned time for time og poll én gang inn i neste måned.

    Samme rytme som fakturareplayen: én poll ved timestart med tellerstanden
    etter forrige time, og én to minutter ut i timen for prisen.
    """
    fixture_navn, _faktura, _ = FAKTURA_MAP[navn]
    fixture = _load_fixture(fixture_navn)
    timer = fixture["hours"]
    teller = fixture["metadata"]["tpi_start_kwh"]
    forste = datetime.fromisoformat(timer[0]["start_local"]).replace(tzinfo=None)
    coord, hass = _make_replay_coordinator(coord_module, init_now=forste)

    def poll(naa, effekt, spot, stand):
        hass.states.get = MagicMock(side_effect=_make_replay_state(effekt, spot, stand))
        coord_module.dt_util.now.return_value = naa
        return asyncio.run(coord._async_update_data())

    poll(forste, 0, timer[0]["spot_nok_kwh_eks_mva"], teller)
    for time in timer:
        start = datetime.fromisoformat(time["start_local"]).replace(tzinfo=None)
        for minutter in (0, 2):
            poll(start + timedelta(minutes=minutter), time["p_max_w"], time["spot_nok_kwh_eks_mva"], teller)
        teller += time["kwh"]
    siste = datetime.fromisoformat(timer[-1]["start_local"]).replace(tzinfo=None)
    neste = datetime(siste.year + (siste.month == 12), siste.month % 12 + 1, 1)
    data = poll(neste, 0, timer[-1]["spot_nok_kwh_eks_mva"], teller)
    return coord, data, fixture


@pytest.mark.full_replay
def test_avspilt_bkk_maaned_arkiverer_toppene_med_dato_og_time(coord_module):
    """Februar 2026: tre døgnmakser med dato og time lik timeverdiene, snitt lik fakturaen."""
    _, data, fixture = _spill_av_maaned(coord_module, "februar_2026")
    faktura = FAKTURA_MAP["februar_2026"][1]

    forventet = _fixturens_topper(fixture)
    topper = data["previous_month_toppgrunnlag"]
    assert [(t["dato"], t["time"]) for t in topper] == [(t["dato"], t["time"]) for t in forventet]
    for topp, fasit in zip(topper, forventet, strict=True):
        assert topp["kw"] == pytest.approx(fasit["kw"], abs=0.001)
        assert set(topp) == {"dato", "time", "kw"}

    assert data["previous_month_fastledd_metode"] == "TRE_DØGNMAX_MND"
    assert data["previous_month_fastledd_grunnlag_kw"] == pytest.approx(
        sum(t["kw"] for t in forventet) / 3, abs=0.001
    )
    # Fakturaen regner fra Elhub, fixturen fra HAN-måleren. Forskjellen er
    # noen watt, og den skal ikke flytte grunnlaget mer enn det.
    assert data["previous_month_fastledd_grunnlag_kw"] == pytest.approx(
        faktura["maks_effekt_snitt"], abs=0.01
    )
    assert data["previous_month_sikringstrinn"] is None

    kvalitet = data["previous_month_datakvalitet"]
    assert kvalitet["timer_i_maaneden"] == 28 * 24
    assert kvalitet["bokforte_intervaller"] == 28 * 24
    assert kvalitet["avregning_ufullstendig"] is False

    satser = data["previous_month_satser"]
    assert satser["energiledd_dag_eks_mva"] == DSO_LIST["bkk"]["energiledd_dag_eks_mva"]
    assert satser["energiledd_natt_eks_mva"] == DSO_LIST["bkk"]["energiledd_natt_eks_mva"]
    assert satser["sats_byttet"] is False


# ---------------------------------------------------------------------------
# (2) Hver fastledd-metode arkiverer toppene den faktisk bruker
# ---------------------------------------------------------------------------


def _fyll_juni(coord_module, coord):
    coord._daily_max_power = {
        "2026-06-03": coord_module.DailyMaxEntry(3.1, 7),
        "2026-06-10": coord_module.DailyMaxEntry(5.4, 18),
        "2026-06-14": coord_module.DailyMaxEntry(4.2, 8),
        "2026-06-21": coord_module.DailyMaxEntry(6.6, 17),
        "2026-06-25": coord_module.DailyMaxEntry(2.0, 12),
    }
    # Seks årsuker med ulik sesongvekt. Den høyeste rå toppen (juli i fjor,
    # vekt 0,25) er ikke blant de fem høyeste vektede.
    coord._weekly_max_power = {
        "2025-07-14": coord_module.WeeklyMaxEntry(9.0, "2025-07-16", 19),
        "2025-12-01": coord_module.WeeklyMaxEntry(7.0, "2025-12-03", 18),
        "2026-01-12": coord_module.WeeklyMaxEntry(6.0, "2026-01-13", 8),
        "2026-02-02": coord_module.WeeklyMaxEntry(5.5, "2026-02-05", 9),
        "2026-03-02": coord_module.WeeklyMaxEntry(5.0, "2026-03-04", 20),
        "2025-11-03": coord_module.WeeklyMaxEntry(5.0, "2025-11-05", 21),
    }


@pytest.mark.parametrize("metode", sorted(METODER))
def test_hver_metode_arkiverer_sitt_eget_toppgrunnlag(coord_module, metode):
    dso, sikring = METODER[metode]
    assert hent_fastledd_metode(DSO_LIST[dso]) == metode
    coord, states = _oppsett(coord_module, dso, sikring)
    _fyll_juni(coord_module, coord)

    data = _lukk_juni(coord_module, coord, states)

    assert data["previous_month_name"] == "juni 2026"
    assert data["previous_month_fastledd_metode"] == metode
    topper = data["previous_month_toppgrunnlag"]
    grunnlag = data["previous_month_fastledd_grunnlag_kw"]

    if metode in ("TRE_DØGNMAX_MND", "UKJENT"):
        assert topper == [
            {"dato": "2026-06-21", "time": 17, "kw": 6.6},
            {"dato": "2026-06-10", "time": 18, "kw": 5.4},
            {"dato": "2026-06-14", "time": 8, "kw": 4.2},
        ]
        assert grunnlag == pytest.approx((6.6 + 5.4 + 4.2) / 3, abs=0.001)
    elif metode == "MND_MAX":
        assert topper == [{"dato": "2026-06-21", "time": 17, "kw": 6.6}]
        assert grunnlag == 6.6
    elif metode == "FEM_VEKTET_ÅR":
        faktor = DSO_LIST[dso]["fastledd_sesongfaktor"]
        assert [t["dato"] for t in topper] == [
            "2025-12-03",
            "2026-01-13",
            "2026-02-05",
            "2026-03-04",
            "2025-11-05",
        ]
        for topp in topper:
            assert topp["vektet_kw"] == pytest.approx(vektet_kw(topp["kw"], topp["dato"], faktor))
        assert topper[0] == {
            "dato": "2025-12-03",
            "time": 18,
            "kw": 7.0,
            "vektet_kw": pytest.approx(7.0 * 0.95),
        }
        assert grunnlag == round(sum(t["vektet_kw"] for t in topper) / 5, 2)
        assert "2025-07-16" not in [t["dato"] for t in topper]
    else:
        assert topper == []
        assert grunnlag is None

    if metode == "OV_TREFASE":
        assert data["previous_month_sikringstrinn"] == {
            "nummer": 1,
            "id": "inntil_3x125a",
            "label": "Inntil 3 x 125 A",
            "kr_mnd": 292,
        }
    else:
        assert data["previous_month_sikringstrinn"] is None


def test_sikringsmaaned_uten_valg_har_ingen_rad(coord_module):
    coord, states = _oppsett(coord_module, "alut", sikringstrinn="finnes_ikke")
    data = _lukk_juni(coord_module, coord, states)
    assert data["previous_month_fastledd_metode"] == "OV_TREFASE"
    assert data["previous_month_toppgrunnlag"] == []
    assert data["previous_month_sikringstrinn"] is None


# ---------------------------------------------------------------------------
# Satser og datakvalitet
# ---------------------------------------------------------------------------


def test_satsene_er_de_som_gjaldt_i_maaneden(coord_module):
    coord, states = _oppsett(coord_module)
    data = _lukk_juni(coord_module, coord, states)
    dag = datetime(2026, 6, 30).date()
    assert data["previous_month_satser"] == {
        "energiledd_dag_eks_mva": DSO_LIST["bkk"]["energiledd_dag_eks_mva"],
        "energiledd_natt_eks_mva": DSO_LIST["bkk"]["energiledd_natt_eks_mva"],
        "forbruksavgift_eks_mva": get_forbruksavgift_ved("standard", dag),
        "enova_eks_mva": get_enova_avgift_ved(dag),
        "mva_sats": get_mva_sats_ved("standard", dag),
        "stromstotte_terskel_eks_mva": get_stromstotte_terskel_eks_mva_ved(dag),
        "norgespris_eks_mva": get_norgespris_eks_mva_ved(dag),
        "tariffmodus": "catalog",
        "sats_byttet": False,
    }


def test_en_sats_som_byttet_i_maaneden_er_merket(coord_module, monkeypatch):
    """Satsen ved månedsslutt står, og byttet underveis er synlig."""
    perioder = [
        {"fra": "06-01", "til": "06-15", "dag_eks_mva": 0.30, "natt_eks_mva": 0.10},
        {"fra": "06-16", "til": "05-31", "dag_eks_mva": 0.40, "natt_eks_mva": 0.12},
    ]
    monkeypatch.setitem(DSO_LIST, "bkk", {**DSO_LIST["bkk"], "energiledd_perioder": perioder})
    coord, states = _oppsett(coord_module)
    satser = _lukk_juni(coord_module, coord, states)["previous_month_satser"]
    assert satser["energiledd_dag_eks_mva"] == 0.40
    assert satser["energiledd_natt_eks_mva"] == 0.12
    assert satser["sats_byttet"] is True


def test_manuell_sats_er_brukerens(coord_module):
    coord, states = _oppsett(coord_module, tariffmodus="manual", energiledd_dag=0.5, energiledd_natt=0.25)
    satser = _lukk_juni(coord_module, coord, states)["previous_month_satser"]
    assert (satser["energiledd_dag_eks_mva"], satser["energiledd_natt_eks_mva"]) == (0.5, 0.25)
    assert satser["tariffmodus"] == "manual"


@pytest.mark.parametrize(("maned", "timer"), [("2026-03", 743), ("2026-06", 720), ("2026-10", 745)])
def test_timene_i_maaneden_regnes_i_absolutt_tid(coord_module, maned, timer):
    coord, _ = _oppsett(coord_module)
    assert coord._datakvalitet(maned)["timer_i_maaneden"] == timer


def test_kvaliteten_er_den_boken_hadde_da_maaneden_ble_lukket(coord_module):
    """Boken arkiverer juni i samme poll som coordinatoren lukker den.

    Boken fjerner migreringsflagget når den arkiverer. Kvaliteten skal
    likevel si at juni manglet intervallhistorikk.
    """
    coord, states = _oppsett(coord_module)
    coord._bok.ufullstendig = True
    _poll(coord_module, coord, states, "2026-06-30T22:00:00+02:00", 100)
    _poll(coord_module, coord, states, "2026-06-30T23:30:00+02:00", 103)
    data = _poll(coord_module, coord, states, "2026-07-01T00:30:00+02:00", 105)

    kvalitet = data["previous_month_datakvalitet"]
    assert kvalitet["avregning_ufullstendig"] is True
    assert kvalitet["bokforte_intervaller"] == 2
    assert kvalitet["timer_i_maaneden"] == 720
    # Den nye måneden er ikke migrert.
    assert data["avregning_ufullstendig"] is False


def _avlest(coord_module, coord, states, poll_iso, observert_iso, energy):
    observert = datetime.fromisoformat(observert_iso).astimezone(OSLO)
    states["sensor.energy"] = _make_state(energy, "kWh", last_updated=observert)
    return _run_update(coord_module, coord, now=datetime.fromisoformat(poll_iso).astimezone(OSLO))


def test_sprang_avvist_mens_boken_forer_juni_staar_i_junis_kvalitet(coord_module):
    """Coordinatoren lukker på klokken, boken på observasjonstid.

    En avlesning som slutter nøyaktig ved midnatt arkiverer ikke juni i
    boken. Et sprang som avvises etterpå, føres i junis bok, og når boken
    endelig arkiverer juni uten noen hale, er det arkiveringen som må
    oppdatere kvaliteten.
    """
    coord, states = _oppsett(coord_module)
    _poll(coord_module, coord, states, "2026-06-30T23:00:00+02:00", 100)
    _poll(coord_module, coord, states, "2026-06-30T23:30:00+02:00", 101)
    foer = _lukk_juni(coord_module, coord, states)
    assert foer["previous_month_datakvalitet"]["avvist_kwh"] == 0
    _avlest(coord_module, coord, states, "2026-07-01T00:02:00+02:00", "2026-07-01T00:00:00+02:00", 102)
    _avlest(coord_module, coord, states, "2026-07-01T00:06:00+02:00", "2026-07-01T00:05:00+02:00", 5000)
    assert coord._bok.aktiv_maned == "2026-06"
    etter = _avlest(
        coord_module, coord, states, "2026-07-01T00:11:00+02:00", "2026-07-01T00:10:00+02:00", 5001
    )
    assert coord._bok.aktiv_maned == "2026-07"
    assert etter["previous_month_datakvalitet"]["avvist_kwh"] == pytest.approx(4898)
    assert etter["previous_month_consumption_total_kwh"] == pytest.approx(2)


def test_flermaanedersgap_arkiverer_ingenting(coord_module):
    coord, states = _oppsett(coord_module)
    coord._current_month = "2026-04"
    data = _lukk_juni(coord_module, coord, states)
    assert data["previous_month_name"] is None
    for felt in NYE_FELT:
        assert data[felt] is None, felt


# ---------------------------------------------------------------------------
# (3) Lagring fra før feltene fantes
# ---------------------------------------------------------------------------


def test_lagringsfil_uten_de_nye_noklene_gir_none(coord_module):
    """En fil fra 1.19.0 har ikke feltene. Det er «ikke arkivert», ikke null."""
    coord, states = _oppsett(coord_module)
    _fyll_juni(coord_module, coord)
    _lukk_juni(coord_module, coord, states)
    ny, lagret = _omstart(coord_module, coord)
    for felt in NYE_FELT:
        assert lagret[felt] is not None or felt == "previous_month_sikringstrinn", felt
        del lagret[felt]

    data = _poll(coord_module, ny, states, "2026-07-01T00:02:00+02:00", "unavailable")

    assert data["previous_month_name"] == "juni 2026"
    assert data["previous_month_kapasitetsledd"] == coord._previous_month_kapasitetsledd
    for felt in NYE_FELT:
        assert data[felt] is None, felt


@pytest.mark.parametrize("restart", [False, True])
def test_grunnlaget_overlever_omstart(coord_module, restart):
    coord, states = _oppsett(coord_module, "fjellnett")
    _fyll_juni(coord_module, coord)
    foer = _lukk_juni(coord_module, coord, states)
    if restart:
        coord, _ = _omstart(coord_module, coord)
    etter = _poll(coord_module, coord, states, "2026-07-01T00:02:00+02:00", "unavailable")
    for felt in NYE_FELT:
        assert etter[felt] == foer[felt], felt


# ---------------------------------------------------------------------------
# (4) En sen hale inn i lukket måned
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("restart", [False, True])
def test_sen_hale_oppdaterer_toppene_grunnlaget_og_kvaliteten(coord_module, restart):
    coord, states = _oppsett(coord_module)
    coord._daily_max_power = {
        "2026-06-10": coord_module.DailyMaxEntry(4.8, 12),
        "2026-06-11": coord_module.DailyMaxEntry(4.8, 13),
    }
    _poll(coord_module, coord, states, "2026-06-30T22:00:00+02:00", 100)
    _poll(coord_module, coord, states, "2026-06-30T22:50:00+02:00", 101)
    foer = _lukk_juni(coord_module, coord, states)
    assert foer["previous_month_toppgrunnlag"] == [
        {"dato": "2026-06-10", "time": 12, "kw": 4.8},
        {"dato": "2026-06-11", "time": 13, "kw": 4.8},
        {"dato": "2026-06-30", "time": 22, "kw": 1.0},
    ]
    assert foer["previous_month_fastledd_grunnlag_kw"] == pytest.approx(3.533, abs=0.001)
    assert foer["previous_month_datakvalitet"]["bokforte_intervaller"] == 1

    if restart:
        coord, _ = _omstart(coord_module, coord)
    # 7,5 kWh fra 22:50 til 00:05: 1,0 i timen fra 22, 6,0 i timen fra 23 og
    # 0,5 i juli.
    etter = _poll(coord_module, coord, states, "2026-07-01T00:05:00+02:00", 108.5)

    assert etter["previous_month_toppgrunnlag"] == [
        {"dato": "2026-06-30", "time": 23, "kw": pytest.approx(6.0)},
        {"dato": "2026-06-10", "time": 12, "kw": 4.8},
        {"dato": "2026-06-11", "time": 13, "kw": 4.8},
    ]
    assert etter["previous_month_fastledd_grunnlag_kw"] == pytest.approx(5.2, abs=0.001)
    assert etter["previous_month_kapasitetsledd"] == 415
    assert etter["previous_month_datakvalitet"]["bokforte_intervaller"] == 2
    assert etter["monthly_consumption_total_kwh"] == pytest.approx(0.5)


def test_hale_observert_ved_midnatt_oppdaterer_kvaliteten(coord_module):
    """En hale som slutter nøyaktig ved månedsgrensen får ikke boken til å arkivere.

    Da er etterbokføringen det eneste som ser at måneden fikk en time til.
    """
    coord, states = _oppsett(coord_module)
    _poll(coord_module, coord, states, "2026-06-30T22:00:00+02:00", 100)
    _poll(coord_module, coord, states, "2026-06-30T22:50:00+02:00", 101)
    foer = _lukk_juni(coord_module, coord, states)
    assert foer["previous_month_datakvalitet"]["bokforte_intervaller"] == 1
    midnatt = datetime.fromisoformat("2026-07-01T00:00:00+02:00").astimezone(OSLO)
    states["sensor.energy"] = _make_state(108, "kWh", last_updated=midnatt)
    etter = _run_update(
        coord_module, coord, now=datetime.fromisoformat("2026-07-01T00:05:00+02:00").astimezone(OSLO)
    )
    assert etter["previous_month_datakvalitet"]["bokforte_intervaller"] == 2
    assert etter["previous_month_toppgrunnlag"][0] == {
        "dato": "2026-06-30",
        "time": 23,
        "kw": pytest.approx(6.0),
    }
