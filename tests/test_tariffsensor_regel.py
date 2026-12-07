"""Tariff-sensoren viser dag/natt-regelen som gjelder på dagens dato.

Live-testen i packages/stromkalkulator_test.yaml regner forventet tariff fra
attributtene på sensor.tariff. Da må attributtene være regelen nettselskapet
faktisk har på datoen: dagvinduet, om helg og helligdag er natt, og
nettselskapets ekstra helligdager. Før sto det faste tekster for 06-22 der,
og testpakken ga FEIL for BKK på dagtid 24. og 31. desember.

Testnett er et oppdiktet nettselskap uten helgeregel som får dagvindu 08-20
fra 1. januar 2027. Satsene er valgt for prøven og betyr ingenting.

Ekte Home Assistant og rendringen av pakkens mal prøves i
tests_ha/test_tariffsensor_regel.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest
from stromkalkulator import sensor as sensor_modul
from stromkalkulator.avregning import OSLO, Tariff, Tariffregel
from stromkalkulator.const import CONF_DSO, DSO_LIST
from stromkalkulator.sensor import TariffSensor

TESTNETT = {
    "name": "Testnett",
    "energiledd_dag_eks_mva": 0.30,
    "energiledd_natt_eks_mva": 0.20,
    "kapasitetstrinn": [(5, 100), (float("inf"), 200)],
    "helg_som_natt": False,
    "tariffversjoner": [
        {
            "gyldig_fra": "2027-01-01",
            "energiledd_dag_eks_mva": 0.30,
            "energiledd_natt_eks_mva": 0.20,
            "kapasitetstrinn": [(5, 100), (float("inf"), 200)],
            "helg_som_natt": False,
            "dag_start_time": 8,
            "dag_slutt_time": 20,
        }
    ],
}


@pytest.fixture(autouse=True)
def testnett(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(DSO_LIST, "testnett", TESTNETT)


def _attributter(monkeypatch: pytest.MonkeyPatch, dso: str, naa: datetime, is_day_rate: bool) -> dict:
    monkeypatch.setattr(sensor_modul.dt_util, "now", lambda: naa)
    coordinator = MagicMock()
    coordinator.data = {"is_day_rate": is_day_rate}
    entry = MagicMock()
    entry.entry_id = "regel"
    entry.data = {CONF_DSO: dso}
    attrs = TariffSensor(coordinator, entry).extra_state_attributes
    assert attrs is not None
    return attrs


def _regel(attrs: dict) -> Tariffregel:
    """Regelen slik en mal leser den ut av attributtene."""
    return Tariffregel(
        helg_som_natt=attrs["helg_som_natt"],
        helligdager_ekstra=tuple(attrs["helligdager_ekstra"]),
        dag_start_time=attrs["dag_start_time"],
        dag_slutt_time=attrs["dag_slutt_time"],
    )


# Dagvinduet 06-22 er BKKs tariff 24. og 31. desember 2026. Får BKK en
# tariffversjon som gjelder før de datoene, er det vinduet her som skal følge
# med. En versjon fra 1. januar 2027 rører ikke testen.
@pytest.mark.parametrize("dag", [24, 31])
def test_bkk_viser_julaften_og_nyttaarsaften_som_natt(monkeypatch: pytest.MonkeyPatch, dag: int) -> None:
    naa = datetime(2026, 12, dag, 10, tzinfo=OSLO)
    attrs = _attributter(monkeypatch, "bkk", naa, is_day_rate=False)

    assert attrs["helg_som_natt"] is True
    assert {"12-24", "12-31"} <= set(attrs["helligdager_ekstra"])
    assert (attrs["dag_start_time"], attrs["dag_slutt_time"]) == (6, 22)
    assert _regel(attrs).tariff(naa) is Tariff.NATT
    assert "24.12" in attrs["natt_periode"]
    assert "31.12" in attrs["natt_periode"]
    assert attrs["natt_periode"].startswith("22:00-06:00, helger, helligdager")


def test_vanlig_hverdag_er_dag_og_helg_er_natt_hos_bkk(monkeypatch: pytest.MonkeyPatch) -> None:
    hverdag = datetime(2026, 12, 9, 10, tzinfo=OSLO)  # onsdag
    helg = datetime(2026, 12, 12, 10, tzinfo=OSLO)  # lørdag
    assert _regel(_attributter(monkeypatch, "bkk", hverdag, is_day_rate=True)).tariff(hverdag) is Tariff.DAG
    assert _regel(_attributter(monkeypatch, "bkk", helg, is_day_rate=False)).tariff(helg) is Tariff.NATT


def test_standardteksten_er_uendret_uten_ekstra_helligdager(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(DSO_LIST, "testnett", {**TESTNETT, "helg_som_natt": True, "tariffversjoner": []})
    attrs = _attributter(monkeypatch, "testnett", datetime(2026, 12, 9, 10, tzinfo=OSLO), is_day_rate=True)
    assert attrs["dag_periode"] == "Hverdager 06:00-22:00 (ikke helligdager)"
    assert attrs["natt_periode"] == "22:00-06:00, helger og helligdager"
    assert attrs["helligdager_ekstra"] == []


@pytest.mark.parametrize(
    ("naa", "ventet"),
    [
        # Før versjonen: 06-22 og ingen helgeregel, så lørdag og 07 er dag.
        (datetime(2026, 12, 30, 7, tzinfo=OSLO), Tariff.DAG),
        (datetime(2026, 12, 19, 10, tzinfo=OSLO), Tariff.DAG),
        # Fra 1. januar 2027 gjelder 08-20, også på lørdag 2. januar.
        (datetime(2027, 1, 2, 7, tzinfo=OSLO), Tariff.NATT),
        (datetime(2027, 1, 2, 10, tzinfo=OSLO), Tariff.DAG),
        (datetime(2027, 1, 2, 21, tzinfo=OSLO), Tariff.NATT),
        (datetime(2027, 1, 4, 7, tzinfo=OSLO), Tariff.NATT),
    ],
)
def test_regelen_folger_tariffversjonen_paa_datoen(
    monkeypatch: pytest.MonkeyPatch, naa: datetime, ventet: Tariff
) -> None:
    attrs = _attributter(monkeypatch, "testnett", naa, is_day_rate=ventet is Tariff.DAG)
    assert attrs["helg_som_natt"] is False
    assert _regel(attrs).tariff(naa) is ventet


def test_tekstene_beskriver_versjonen_paa_datoen(monkeypatch: pytest.MonkeyPatch) -> None:
    foer = _attributter(monkeypatch, "testnett", datetime(2026, 12, 30, 12, tzinfo=OSLO), is_day_rate=True)
    etter = _attributter(monkeypatch, "testnett", datetime(2027, 1, 4, 12, tzinfo=OSLO), is_day_rate=True)
    assert (foer["dag_start_time"], foer["dag_slutt_time"]) == (6, 22)
    assert (foer["dag_periode"], foer["natt_periode"]) == ("Alle dager 06:00-22:00", "22:00-06:00 alle dager")
    assert (etter["dag_start_time"], etter["dag_slutt_time"]) == (8, 20)
    assert (etter["dag_periode"], etter["natt_periode"]) == (
        "Alle dager 08:00-20:00",
        "20:00-08:00 alle dager",
    )


def test_datoen_er_norsk_selv_naar_klokken_staar_i_utc(monkeypatch: pytest.MonkeyPatch) -> None:
    """23:30 UTC 31. desember er 00:30 1. januar i Oslo, og da gjelder den nye versjonen."""
    attrs = _attributter(
        monkeypatch, "testnett", datetime(2026, 12, 31, 23, 30, tzinfo=UTC), is_day_rate=False
    )
    assert (attrs["dag_start_time"], attrs["dag_slutt_time"]) == (8, 20)


def test_ingen_versjonsmetadata_i_attributtene(monkeypatch: pytest.MonkeyPatch) -> None:
    attrs = _attributter(monkeypatch, "bkk", datetime(2026, 12, 9, 10, tzinfo=OSLO), is_day_rate=True)
    assert not {"kilde", "kontrollert", "gyldig_fra"} & set(attrs)
