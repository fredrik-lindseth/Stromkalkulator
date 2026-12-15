"""Fastleddet følger tariffversjonen for fakturamåneden.

Nettselskapet i testene er oppdiktet. Tallene sier ingenting om noe ekte
nettselskap; de er valgt så gammel og ny tariff, og hver av de fem
fastledd-modellene, gir hvert sitt beløp. Forventet beløp står som tall her,
ikke regnet av produksjonskoden, så testene kan feile når coordinatoren slår
opp feil versjon.

Bytter tariffen den 1., gjelder den nye versjonen hele måneden. Bytter den
midt i måneden, er beløpet dagvektet: hvert segment gir sitt beløp ganger sin
andel av månedens dager, med samme effekttopper. Det siste er en antakelse uten
faktura som kilde (docs/begrensninger.md).
"""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.dso import DSO_LIST
from stromkalkulator.fastledd import Fastleddtariff

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update

OSLO = ZoneInfo("Europe/Oslo")
DSO = "testnett_fastledd"
INF = float("inf")
MVA = 0.25

# Hver modell med en gammel og en ny tariff. Toppene i testene gir trinn 2
# for de trinnbaserte (snitt 7 kW, høyeste 8 kW) og 4 kW vektet årstopp for
# FEM_VEKTET_ÅR.
TRINN_GAMMEL = [(5, 300), (10, 500), (INF, 900)]
TRINN_NY = [(5, 350), (10, 600), (INF, 1000)]
SESONG = dict.fromkeys(range(1, 13), 1.0)
RADER_GAMMEL = [
    {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300},
    {"id": "over_63a", "label": "Over 3 x 63 A", "kr_mnd": 700},
]
RADER_NY = [
    {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 360},
    {"id": "over_63a", "label": "Over 3 x 63 A", "kr_mnd": 770},
]

MODELLER: dict[str, tuple[dict[str, Any], dict[str, Any], float, float]] = {
    # metode: (gammel tariff, ny tariff, gammelt beløp, nytt beløp)
    "TRE_DØGNMAX_MND": ({"kapasitetstrinn": TRINN_GAMMEL}, {"kapasitetstrinn": TRINN_NY}, 500, 600),
    "MND_MAX": (
        {"kapasitetstrinn": TRINN_GAMMEL, "fastledd_metode": "MND_MAX"},
        {"kapasitetstrinn": TRINN_NY, "fastledd_metode": "MND_MAX"},
        500,
        600,
    ),
    "UKJENT": (
        {"kapasitetstrinn": TRINN_GAMMEL, "fastledd_metode": "UKJENT"},
        {"kapasitetstrinn": TRINN_NY, "fastledd_metode": "UKJENT"},
        500,
        600,
    ),
    # (1200 + 600 * 4) / 12 * 1,25 = 375 og (1800 + 600 * 4) / 12 * 1,25 = 437,5,
    # som nettselskapet runder opp til 438.
    "FEM_VEKTET_ÅR": (
        {
            "kapasitetstrinn": [],
            "fastledd_metode": "FEM_VEKTET_ÅR",
            "fastledd_lineaer": {"grunnbelop_aar_eks_mva": 1200, "sats_kw_aar_eks_mva": 600},
            "fastledd_sesongfaktor": SESONG,
        },
        {
            "kapasitetstrinn": [],
            "fastledd_metode": "FEM_VEKTET_ÅR",
            "fastledd_lineaer": {"grunnbelop_aar_eks_mva": 1800, "sats_kw_aar_eks_mva": 600},
            "fastledd_sesongfaktor": SESONG,
        },
        375,
        438,
    ),
    "OV_TREFASE": (
        {"kapasitetstrinn": [], "fastledd_metode": "OV_TREFASE", "fastledd_sikringstrinn": RADER_GAMMEL},
        {"kapasitetstrinn": [], "fastledd_metode": "OV_TREFASE", "fastledd_sikringstrinn": RADER_NY},
        300,
        360,
    ),
}


def _oppforing(grunn: dict[str, Any], *versjoner: dict[str, Any]) -> dict[str, Any]:
    """Et oppdiktet nettselskap med grunntariff og daterte versjoner."""
    satser = {"energiledd_dag_eks_mva": 0.30, "energiledd_natt_eks_mva": 0.20}
    oppforing: dict[str, Any] = {
        "name": "Testnett for fastledd",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        **satser,
        **grunn,
    }
    if versjoner:
        oppforing["tariffversjoner"] = [
            {"kilde": "https://example.invalid/prisliste", "kontrollert": "2026-12-01", **satser, **v}
            for v in versjoner
        ]
    return oppforing


@pytest.fixture
def katalog(monkeypatch):
    """Legg det oppdiktede nettselskapet inn i katalogen for én test."""

    def legg_inn(grunn: dict[str, Any], *versjoner: dict[str, Any]) -> dict[str, Any]:
        oppforing = _oppforing(grunn, *versjoner)
        monkeypatch.setitem(DSO_LIST, DSO, oppforing)
        return oppforing

    return legg_inn


def _kl(iso: str) -> datetime:
    return datetime.fromisoformat(iso).replace(tzinfo=OSLO)


def _coordinator(coord_module, naa: datetime, *, sikring: str | None = "inntil_63a"):
    """Coordinator uten forbruk. Toppene legges inn av testen."""
    coord_module.dt_util.now.return_value = naa
    entry = _make_entry(dso_id=DSO, extra_data={"sikringstrinn": sikring} if sikring else None)
    coord = coord_module.NettleieCoordinator(_make_hass(power_w=0), entry)
    coord._store_loaded = True
    return coord


def _topper(coord_module, coord, maaned: str) -> None:
    """Døgnmakser 6, 7 og 8 kW i måneden, og fem ukestopper på 4 kW før den."""
    coord._daily_max_power = {
        f"{maaned}-05": coord_module.DailyMaxEntry(6.0, 18),
        f"{maaned}-06": coord_module.DailyMaxEntry(7.0, 18),
        f"{maaned}-07": coord_module.DailyMaxEntry(8.0, 18),
    }
    coord._weekly_max_power = {
        mandag: coord_module.WeeklyMaxEntry(kw=4.0, dato=mandag, hour=18)
        for mandag in ("2026-11-02", "2026-11-09", "2026-11-16", "2026-11-23", "2026-11-30")
    }


def _omstart(coord_module, coord, naa: datetime):
    """Lagre og start en ny coordinator på samme lagringsfil."""
    asyncio.run(coord._save_stored_data())
    lagret = json.loads(json.dumps(coord._store.async_save.call_args.args[0], allow_nan=False))
    coord_module.dt_util.now.return_value = naa
    ny = coord_module.NettleieCoordinator(coord.hass, coord.entry)
    ny._store.async_load = AsyncMock(return_value=lagret)
    return ny


def _vektet(gammel: float, ny: float, dager_gammel: int, dager_i_maaned: int) -> float:
    return gammel * dager_gammel / dager_i_maaned + ny * (dager_i_maaned - dager_gammel) / dager_i_maaned


# ---------------------------------------------------------------------------
# De fem modellene: bytte den 1. og midt i måneden
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("metode", list(MODELLER))
def test_bytte_den_forste_gir_ny_tariff_hele_maaneden(coord_module, katalog, metode):
    """Januar regnes og arkiveres med gammel tariff, februar med ny."""
    gammel, ny, kr_gammel, kr_ny = MODELLER[metode]
    katalog(gammel, {"gyldig_fra": "2027-02-01", **ny})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"))
    _topper(coord_module, coord, "2027-01")

    januar = _run_update(coord_module, coord, now=_kl("2027-01-31T23:58"))
    assert januar["kapasitetsledd"] == kr_gammel
    assert januar["fastledd_metode"] == metode

    februar = _run_update(coord_module, coord, now=_kl("2027-02-01T00:01"))
    assert februar["previous_month_kapasitetsledd"] == kr_gammel
    assert len(coord._previous_month_fastledd_snapshot["segmenter"]) == 1

    _topper(coord_module, coord, "2027-02")
    slutt = _run_update(coord_module, coord, now=_kl("2027-02-28T23:58"))
    assert slutt["kapasitetsledd"] == kr_ny
    mars = _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    assert mars["previous_month_kapasitetsledd"] == kr_ny


@pytest.mark.parametrize("metode", list(MODELLER))
def test_bytte_den_20_gir_dagvektet_beloep(coord_module, katalog, metode):
    """19 av 28 februardager med gammel tariff, 9 med ny, samme effekttopper."""
    gammel, ny, kr_gammel, kr_ny = MODELLER[metode]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-10T12:00"))
    _topper(coord_module, coord, "2027-02")
    forventet = _vektet(kr_gammel, kr_ny, 19, 28)

    foer = _run_update(coord_module, coord, now=_kl("2027-02-10T12:00"))
    assert foer["kapasitetsledd"] == pytest.approx(forventet, abs=1e-9)
    etter = _run_update(coord_module, coord, now=_kl("2027-02-25T12:00"))
    assert etter["kapasitetsledd"] == pytest.approx(forventet, abs=1e-9)

    mars = _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    assert mars["previous_month_kapasitetsledd"] == pytest.approx(forventet, abs=1e-9)
    segmenter = coord._previous_month_fastledd_snapshot["segmenter"]
    assert [(s["fra"], s["til"]) for s in segmenter] == [
        ("2027-02-01", "2027-02-20"),
        ("2027-02-20", "2027-03-01"),
    ]
    # Toppnivået er tariffen ved månedens slutt, i formen 1.19.0 leser.
    assert Fastleddtariff.fra_snapshot(
        coord._previous_month_fastledd_snapshot
    ) == Fastleddtariff.fra_snapshot(segmenter[-1])


@pytest.mark.parametrize("metode", ["TRE_DØGNMAX_MND", "MND_MAX", "UKJENT"])
def test_trinnvisningen_bruker_segmentet_som_gjelder_i_dag(coord_module, katalog, metode):
    """Beløpet er månedens, men trinnet og neste trinnpris er dagens tariffs."""
    gammel, ny, _, _ = MODELLER[metode]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-10T12:00"))
    _topper(coord_module, coord, "2027-02")

    foer = _run_update(coord_module, coord, now=_kl("2027-02-19T12:00"))
    etter = _run_update(coord_module, coord, now=_kl("2027-02-20T12:00"))
    assert foer["kapasitetstrinn_nummer"] == etter["kapasitetstrinn_nummer"] == 2
    assert foer["naavarende_trinn_pris"] == 500
    assert etter["naavarende_trinn_pris"] == 600
    assert foer["trinnforskjell_kr_mnd"] == etter["trinnforskjell_kr_mnd"] == 400
    assert foer["neste_trinn_pris"] == 900
    assert etter["neste_trinn_pris"] == 1000
    assert coord.kapasitetstrinn == TRINN_NY


@pytest.mark.parametrize("metode", list(MODELLER))
@pytest.mark.parametrize(
    ("gyldig_fra", "omstarter"),
    [
        pytest.param("2027-02-01", ("2027-01-31T23:30", "2027-02-01T00:30"), id="den-1"),
        pytest.param("2027-02-20", ("2027-02-19T23:30", "2027-02-20T00:30"), id="den-20"),
    ],
)
def test_omstart_rundt_skiftet_gir_samme_beloep(coord_module, katalog, metode, gyldig_fra, omstarter):
    gammel, ny, kr_gammel, kr_ny = MODELLER[metode]
    katalog(gammel, {"gyldig_fra": gyldig_fra, **ny})
    start = _kl(omstarter[0]) - timedelta(days=1)
    coord = _coordinator(coord_module, start)
    _topper(coord_module, coord, start.strftime("%Y-%m"))
    _run_update(coord_module, coord, now=start)
    for omstart in omstarter:
        coord = _omstart(coord_module, coord, _kl(omstart))
        data = _run_update(coord_module, coord, now=_kl(omstart))
        if data["current_month"] == "2027-02" and not coord._daily_max_power:
            _topper(coord_module, coord, "2027-02")
    data = _run_update(coord_module, coord, now=_kl("2027-02-27T12:00"))
    forventet = kr_ny if gyldig_fra == "2027-02-01" else _vektet(kr_gammel, kr_ny, 19, 28)
    assert data["kapasitetsledd"] == pytest.approx(forventet, abs=1e-9)
    if gyldig_fra == "2027-02-01":
        assert data["previous_month_kapasitetsledd"] == kr_gammel


def test_oppdatering_midt_i_januar_endrer_ikke_januar(coord_module, katalog):
    """Feilen som skal bort: en ny tariff installert i januar flyttet hele januars fastledd.

    Integrasjonen oppdateres 15. januar med en versjon fra 1. februar. Januar
    skal fortsatt regnes og arkiveres med januars tariff, og februar med den
    nye, også om oppdateringen kom før den gjaldt.
    """
    gammel, ny, kr_gammel, kr_ny = MODELLER["TRE_DØGNMAX_MND"]
    katalog(gammel)
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"))
    _topper(coord_module, coord, "2027-01")
    assert _run_update(coord_module, coord, now=_kl("2027-01-14T12:00"))["kapasitetsledd"] == kr_gammel

    katalog(gammel, {"gyldig_fra": "2027-02-01", **ny})
    coord = _omstart(coord_module, coord, _kl("2027-01-15T12:00"))
    midt = _run_update(coord_module, coord, now=_kl("2027-01-15T12:00"))
    assert midt["kapasitetsledd"] == kr_gammel
    assert midt["neste_tariff"]["gyldig_fra"] == "2027-02-01"
    assert midt["neste_tariff"]["fastledd"] == kr_ny

    februar = _run_update(coord_module, coord, now=_kl("2027-02-01T00:01"))
    assert februar["previous_month_kapasitetsledd"] == kr_gammel
    _topper(coord_module, coord, "2027-02")
    assert _run_update(coord_module, coord, now=_kl("2027-02-02T12:00"))["kapasitetsledd"] == kr_ny


# ---------------------------------------------------------------------------
# Lukket måned og lagring
# ---------------------------------------------------------------------------


def _med_teller(coord_module, naa: datetime):
    """Coordinator med energiteller, så en sen hale kan føres inn i lukket måned."""
    states = {"sensor.power": _make_state(0, "W"), "sensor.spot_price": _make_state(1, "NOK/kWh")}
    hass = _make_hass()
    hass.states.get.side_effect = states.get
    coord_module.dt_util.now.return_value = naa
    entry = _make_entry(dso_id=DSO, energy_sensor="sensor.energy")
    coord = coord_module.NettleieCoordinator(hass, entry)
    coord._current_month = naa.strftime("%Y-%m")
    coord._store_loaded = True
    return coord, states


def _tellerpoll(coord_module, coord, states, iso: str, energi):
    naa = _kl(iso)
    states["sensor.energy"] = _make_state(energi, "kWh", last_updated=naa)
    return _run_update(coord_module, coord, now=naa)


def test_lukket_maaned_regnes_ikke_om_naar_katalogen_endres(coord_module, katalog):
    """Snapshotet fra månedsslutt verner måneden, også mot en versjon lagt inn etterpå.

    Februar lukkes med en versjon fra den 20. En oppdatering etter lukkingen
    legger inn en ny versjon som skulle gjelde fra 1. februar. En sen hale inn i
    februar retter toppene, men fastleddet regnes med segmentene februar ble
    lukket med.
    """
    gammel, ny, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord, states = _med_teller(coord_module, _kl("2027-02-28T22:00"))
    coord._daily_max_power = {
        "2027-02-10": coord_module.DailyMaxEntry(4.8, 12),
        "2027-02-11": coord_module.DailyMaxEntry(4.8, 13),
    }
    _tellerpoll(coord_module, coord, states, "2027-02-28T23:00", 100)
    _tellerpoll(coord_module, coord, states, "2027-02-28T23:50", 104.2)
    foer = _tellerpoll(coord_module, coord, states, "2027-03-01T00:01", "unavailable")
    # Snitt (4,8 + 4,8 + 4,2) / 3 = 4,6 kW gir trinn 1 i begge segmentene.
    assert foer["previous_month_kapasitetsledd"] == pytest.approx(_vektet(300, 350, 19, 28), abs=1e-9)

    katalog(
        gammel,
        {"gyldig_fra": "2027-02-01", "kapasitetstrinn": [(5, 9000), (INF, 9999)]},
        {"gyldig_fra": "2027-02-20", **ny},
    )
    coord = _omstart(coord_module, coord, _kl("2027-03-01T00:04"))
    etter = _tellerpoll(coord_module, coord, states, "2027-03-01T00:05", 106.9)

    # Halen gir 6 kW den 28., snitt (6 + 4,8 + 4,8) / 3 = 5,2 kW, trinn 2.
    assert etter["previous_month_top_3"]["2027-02-28"].kw == pytest.approx(6)
    assert etter["previous_month_kapasitetsledd"] == pytest.approx(_vektet(500, 600, 19, 28), abs=1e-9)
    assert etter["previous_month_kapasitetstrinn"] == "5-10 kW"


def test_snapshotet_taaler_lagring_og_innlasting(coord_module, katalog):
    gammel, ny, kr_gammel, kr_ny = MODELLER["OV_TREFASE"]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-27T12:00"))
    _topper(coord_module, coord, "2027-02")
    _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    foer = coord._previous_month_fastledd_snapshot

    coord = _omstart(coord_module, coord, _kl("2027-03-01T00:02"))
    data = _run_update(coord_module, coord, now=_kl("2027-03-01T00:02"))
    etter = coord._previous_month_fastledd_snapshot
    assert etter["segmenter"] == foer["segmenter"]
    assert [s["sikringstrinn"]["kr_mnd"] for s in etter["segmenter"]] == [300, 360]
    assert data["previous_month_kapasitetsledd"] == pytest.approx(_vektet(kr_gammel, kr_ny, 19, 28), abs=1e-9)


def test_skadet_segment_gjor_snapshotet_uleselig(coord_module, katalog):
    """Toppnivået alene er tariffen ved månedsslutt og ville gitt feil beløp i stillhet."""
    gammel, ny, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-27T12:00"))
    _topper(coord_module, coord, "2027-02")
    _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    snapshot = json.loads(json.dumps(coord._previous_month_fastledd_snapshot, allow_nan=False))
    assert coord._les_fastledd_snapshot(snapshot) is not None

    for skade in (
        lambda s: s["segmenter"][1].update(fra="2027-02-21"),
        lambda s: s["segmenter"][0].update(metode="SNITT_AV_ALT"),
        lambda s: s["segmenter"].clear(),
        lambda s: s["segmenter"][1].update(sikringstrinn={"nummer": 0}),
        lambda s: s.update(segmenter="feil"),
    ):
        kopi = json.loads(json.dumps(snapshot))
        skade(kopi)
        assert coord._les_fastledd_snapshot(kopi) is None


# Kopi av lesingen i 1.19.0 (Fastleddtariff.fra_snapshot og de delene av
# _les_fastledd_snapshot den bygger på). En nedgradering skal kunne lese det
# nye snapshotets toppnivå.
def _fra_snapshot_1_19_0(snapshot: dict[str, Any]) -> dict[str, Any]:
    kildegrense = snapshot.get("kjent_fastledd_maks_kw")
    lineaer = snapshot.get("lineaer")
    return {
        "metode": str(snapshot["metode"]),
        "mva_sats": float(snapshot.get("mva_sats", 0.0)),
        "trinn": tuple((math.inf if kw is None else float(kw), float(kr)) for kw, kr in snapshot["trinn"]),
        "terskel_inkludert": bool(snapshot["terskel_inkludert"]),
        "kildegrense_kw": None if kildegrense is None else float(kildegrense),
        "kildegrense_inkludert": bool(snapshot.get("kjent_fastledd_maks_kw_inkludert", True)),
        "lineaer": lineaer if lineaer else None,
        "sesongfaktor": {int(k): float(v) for k, v in snapshot.get("sesongfaktor", {}).items()},
    }


def _les_1_19_0(raw: dict[str, Any]) -> dict[str, Any] | None:
    snapshot = dict(raw)
    if snapshot["metode"] not in {"TRE_DØGNMAX_MND", "MND_MAX", "OV_TREFASE", "FEM_VEKTET_ÅR", "UKJENT"}:
        return None
    snapshot["trinn"] = [[None if kw is None else float(kw), float(kr)] for kw, kr in snapshot["trinn"]]
    snapshot["mva_sats"] = float(snapshot["mva_sats"])
    snapshot["terskel_inkludert"] = bool(snapshot["terskel_inkludert"])
    snapshot["sesongfaktor"] = {str(int(k)): float(v) for k, v in snapshot.get("sesongfaktor", {}).items()}
    return snapshot


@pytest.mark.parametrize("metode", list(MODELLER))
def test_1_19_0_leser_toppnivaaet_i_det_nye_snapshotet(coord_module, katalog, metode):
    gammel, ny, _, _ = MODELLER[metode]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-27T12:00"))
    _topper(coord_module, coord, "2027-02")
    _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    lagret = json.loads(json.dumps(coord._previous_month_fastledd_snapshot, allow_nan=False))

    lest = _les_1_19_0(lagret)
    assert lest is not None
    tariff = _fra_snapshot_1_19_0(lest)
    siste = Fastleddtariff.fra_snapshot(lagret["segmenter"][-1])
    assert tariff["metode"] == siste.metode == metode
    assert tariff["trinn"] == siste.trinn
    assert tariff["lineaer"] == siste.lineaer
    assert tariff["mva_sats"] == siste.mva_sats == MVA


def test_gammelt_snapshot_uten_segmenter_lastes_som_foer(coord_module, katalog):
    """Et snapshot skrevet av 1.19.0 har én tariff, og den gjelder hele måneden."""
    gammel, ny, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    katalog(gammel, {"gyldig_fra": "2027-01-01", **ny})
    coord, _ = _med_teller(coord_module, _kl("2027-03-01T00:04"))
    gammelt = {
        "metode": "TRE_DØGNMAX_MND",
        "kjent_fastledd_maks_kw": None,
        "kjent_fastledd_maks_kw_inkludert": True,
        "trinn": [[5, 300], [10, 500], [None, 900]],
        "terskel_inkludert": True,
        "lineaer": None,
        "sesongfaktor": {},
        "mva_sats": 0.25,
        "daily_max": {
            "2027-02-10": {"kw": 4.8, "hour": 12},
            "2027-02-11": {"kw": 4.8, "hour": 13},
            "2027-02-28": {"kw": 4.2, "hour": 23},
        },
        "weekly_max": {},
    }
    lest = coord._les_fastledd_snapshot(gammelt)
    assert lest is not None
    assert "segmenter" not in lest
    coord._current_month = "2027-03"
    daily = coord._validate_daily_max_power(gammelt["daily_max"])
    # Katalogen sier 350/600/1000 for februar nå. Snapshotet sier 300/500/900.
    assert coord._lukket_fastledd(lest, daily, {}) == (300, "0-5 kW")
    daily["2027-02-28"] = coord_module.DailyMaxEntry(6.0, 23)
    assert coord._lukket_fastledd(lest, daily, {}) == (500, "5-10 kW")


# ---------------------------------------------------------------------------
# Mva, sikringsvalg og ukestopper
# ---------------------------------------------------------------------------


def test_mva_i_fastleddet_er_fakturamaanedens(coord_module, katalog, monkeypatch):
    """Et nytt mva-år slår inn fra januar, ikke fra katalogåret."""
    from stromkalkulator import const
    from stromkalkulator.const import NasjonaleAvgifter

    aar = max(const._NASJONALE_AVGIFTER_PER_AAR)
    i_aar = const._NASJONALE_AVGIFTER_PER_AAR[aar]
    monkeypatch.setitem(
        const._NASJONALE_AVGIFTER_PER_AAR,
        aar + 1,
        NasjonaleAvgifter(forbruksavgift=i_aar.forbruksavgift, enova=i_aar.enova, mva=0.20),
    )
    gammel, _, _, _ = MODELLER["FEM_VEKTET_ÅR"]
    katalog(gammel)
    coord = _coordinator(coord_module, datetime(aar, 12, 10, 12, tzinfo=OSLO))
    _topper(coord_module, coord, f"{aar}-12")
    coord._weekly_max_power = {
        mandag: coord_module.WeeklyMaxEntry(kw=4.0, dato=mandag, hour=18)
        for mandag in (f"{aar}-10-05", f"{aar}-10-12", f"{aar}-10-19", f"{aar}-10-26", f"{aar}-11-02")
    }
    desember = _run_update(coord_module, coord, now=datetime(aar, 12, 10, 12, tzinfo=OSLO))
    januar = _run_update(coord_module, coord, now=datetime(aar + 1, 1, 10, 12, tzinfo=OSLO))
    # 3600 kr/år eks. mva: 300 kr/mnd, med 25 og 20 prosent mva.
    assert desember["kapasitetsledd"] == round(300 * (1 + i_aar.mva))
    assert januar["kapasitetsledd"] == 360


def test_sikringsvalget_gjelder_raden_i_hver_versjon(coord_module, katalog):
    """Samme id, versjonens pris: «over_63a» koster 700 i januar og 770 i februar."""
    gammel, ny, _, _ = MODELLER["OV_TREFASE"]
    katalog(gammel, {"gyldig_fra": "2027-02-01", **ny})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"), sikring="over_63a")
    januar = _run_update(coord_module, coord, now=_kl("2027-01-10T12:00"))
    februar = _run_update(coord_module, coord, now=_kl("2027-02-10T12:00"))
    assert januar["kapasitetsledd"] == 700
    assert februar["kapasitetsledd"] == 770
    assert februar["previous_month_sikringstrinn"] == {
        "nummer": 2,
        "id": "over_63a",
        "label": "Over 3 x 63 A",
        "kr_mnd": 700,
    }


def test_sikringsvalg_som_ikke_finnes_i_maanedens_versjon_gir_ukjent(coord_module, katalog):
    """En versjon som innfører sikringsbasert fastledd, har ingen rad for et tomt valg."""
    gammel, _, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    _, ny, _, _ = MODELLER["OV_TREFASE"]
    katalog(gammel, {"gyldig_fra": "2027-02-01", **ny})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"), sikring=None)
    _topper(coord_module, coord, "2027-01")
    januar = _run_update(coord_module, coord, now=_kl("2027-01-10T12:00"))
    assert januar["fastledd_mangler_sikringsvalg"] is False
    februar = _run_update(coord_module, coord, now=_kl("2027-02-10T12:00"))
    assert februar["fastledd_mangler_sikringsvalg"] is True
    assert februar["previous_month_kapasitetsledd"] == 500


@pytest.mark.parametrize(
    ("gyldig_fra", "trengs"),
    [
        pytest.param("2027-06-01", True, id="om-fem-maaneder"),
        pytest.param("2028-01-10", True, id="om-tolv-maaneder"),
        pytest.param("2028-01-11", False, id="om-mer-enn-tolv-maaneder"),
    ],
)
def test_ukestopper_samles_foran_en_kommende_fem_vektet_versjon(coord_module, katalog, gyldig_fra, trengs):
    """Den nye versjonens første faktura ser tolv måneder bakover, og de toppene må finnes."""
    gammel, _, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    _, fem, _, _ = MODELLER["FEM_VEKTET_ÅR"]
    katalog(gammel, {"gyldig_fra": gyldig_fra, **fem})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"))
    _run_update(coord_module, coord, now=_kl("2027-01-10T12:00"))
    assert coord._trenger_ukesmaks is trengs
    coord._registrer_timesmaks("2027-01-10", 3.5, 17)
    assert bool(coord._weekly_max_power) is trengs


def test_neste_tariff_viser_dagvindu_og_fastledd(coord_module, katalog):
    gammel, ny, kr_gammel, kr_ny = MODELLER["TRE_DØGNMAX_MND"]
    katalog(gammel, {"gyldig_fra": "2027-02-01", "dag_start_time": 8, "dag_slutt_time": 20, **ny})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"))
    _topper(coord_module, coord, "2027-01")
    data = _run_update(coord_module, coord, now=_kl("2027-01-10T12:00"))
    neste = data["neste_tariff"]
    assert neste["gyldig_fra"] == "2027-02-01"
    assert (neste["dag_start_time"], neste["dag_slutt_time"]) == (8, 20)
    assert neste["fastledd_metode"] == "TRE_DØGNMAX_MND"
    assert neste["fastledd"] == kr_ny
    assert data["kapasitetsledd"] == kr_gammel


def test_neste_tariff_med_ukjent_fastledd_sier_det(coord_module, katalog):
    gammel, _, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    _, ov, _, _ = MODELLER["OV_TREFASE"]
    katalog(gammel, {"gyldig_fra": "2027-02-01", **ov})
    coord = _coordinator(coord_module, _kl("2027-01-10T12:00"), sikring=None)
    data = _run_update(coord_module, coord, now=_kl("2027-01-10T12:00"))
    assert data["neste_tariff"]["fastledd_metode"] == "OV_TREFASE"
    assert data["neste_tariff"]["fastledd"] is None


def test_segmentandelen_er_dager_og_ikke_timer():
    """Mars 2027 har 743 timer. Andelene er dager, så et bytte den 28. gir 27 og 4 av 31."""
    from stromkalkulator.fastledd import Fastleddsegment, segmentandeler

    tariff = Fastleddtariff(metode="TRE_DØGNMAX_MND", mva_sats=MVA, trinn=((INF, 100.0),))
    segmenter = (
        Fastleddsegment(date(2027, 3, 1), date(2027, 3, 28), tariff),
        Fastleddsegment(date(2027, 3, 28), date(2027, 4, 1), tariff),
    )
    assert segmentandeler(segmenter) == (27 / 31, 4 / 31)


# ---------------------------------------------------------------------------
# Ukjent segment gjør hele måneden ukjent
# ---------------------------------------------------------------------------

UKJENT_SEGMENT = {
    # Sikringsbasert fastledd fra den 20., og brukeren har ikke valgt rad.
    "manglende-sikringsvalg": (
        {"kapasitetstrinn": [], "fastledd_metode": "OV_TREFASE", "fastledd_sikringstrinn": RADER_NY},
        None,
    ),
    # En tariff uten trinntabell for en trinnbasert metode. Valideringen
    # slipper den ikke inn, men kjøretiden skal likevel ikke regne et delbeløp.
    "tom-trinntabell": ({"kapasitetstrinn": []}, "inntil_63a"),
    # Kilden oppgir bare beløp til og med 5 kW, og grunnlaget er 7 kW.
    "grunnlag-over-kildegrensen": (
        {"kapasitetstrinn": TRINN_NY, "kjent_fastledd_maks_kw": 5},
        "inntil_63a",
    ),
}


@pytest.mark.parametrize("aarsak", list(UKJENT_SEGMENT))
def test_ukjent_segment_gjor_hele_maaneden_ukjent(coord_module, katalog, aarsak):
    """Et kjent delbeløp ser ut som et riktig fastledd og er det ikke.

    Februar har kjent tariff til den 20. og en ukjent etter. Både inneværende
    måned og den arkiverte skal stå som ukjent, ikke som 19/28 av det kjente.
    """
    gammel, _, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    ny, sikring = UKJENT_SEGMENT[aarsak]
    katalog(gammel, {"gyldig_fra": "2027-02-20", **ny})
    coord = _coordinator(coord_module, _kl("2027-02-10T12:00"), sikring=sikring)
    _topper(coord_module, coord, "2027-02")

    for kl in ("2027-02-10T12:00", "2027-02-25T12:00"):
        data = _run_update(coord_module, coord, now=_kl(kl))
        assert data["kapasitetsledd"] == 0, kl
        assert data["monthly_accumulated_cost_kapasitetsledd_kr"] == 0, kl
        assert data["fastledd_ukjent"] or data["fastledd_mangler_sikringsvalg"], kl

    mars = _run_update(coord_module, coord, now=_kl("2027-03-01T00:01"))
    assert mars["previous_month_fastledd_grunnlag_bekreftet"] is False
    assert mars["previous_month_kapasitetsledd"] is None


def test_standardverdiene_for_fastleddet_kommer_fra_tariffoppslaget(coord_module, katalog, monkeypatch):
    """Metoden og flaggene med standardverdi leses fra den normaliserte tariffen, ett sted.

    Oppslaget byttes her mot ett med andre standardverdier. Leser
    coordinatoren sine egne standarder ved siden av, følger den ikke med.
    """
    import dataclasses

    from stromkalkulator import tariff as tariffmodul

    ekte = tariffmodul._normaliser
    monkeypatch.setattr(
        tariffmodul,
        "_normaliser",
        lambda grunnlag: dataclasses.replace(
            ekte(grunnlag), fastledd_metode="MND_MAX", terskel_inkludert=False, kildegrense_inkludert=False
        ),
    )
    gammel, _, _, _ = MODELLER["TRE_DØGNMAX_MND"]
    katalog({**gammel, "kjent_fastledd_maks_kw": 10})
    coord = _coordinator(coord_module, _kl("2027-02-10T12:00"))
    tariff = coord._fastleddtariff()
    assert (tariff.metode, tariff.terskel_inkludert, tariff.kildegrense_inkludert) == (
        "MND_MAX",
        False,
        False,
    )
    # Tallene er katalogens egne, med heltall der katalogen har heltall.
    assert tariff.trinn == tuple(TRINN_GAMMEL)
    assert tariff.kildegrense_kw == 10
