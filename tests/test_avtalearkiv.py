"""Månedsbeløp lagret før timegrunnlaget fantes. De brukes bare når hele regnestykket går opp."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from custom_components.stromkalkulator.avtalearkiv import les_avtalegrunnlag
from custom_components.stromkalkulator.const import get_norgespris_inkl_mva_ved

MANED = "2026-05"
KWH = 100.0
FASTPRIS = KWH * get_norgespris_inkl_mva_ved("standard", date(2026, 5, 1))
NETTLEIE = {
    "previous_month_kapasitetsledd": 250.0,
    "previous_month_energiledd_dag_kr": 20.0,
    "previous_month_energiledd_natt_kr": 5.0,
    "previous_month_avgifter_kr": 10.0,
}
# Spotkunde uten støtte: strømmen kostet 5 kr mindre enn Norgespris.
FORRIGE = {
    **NETTLEIE,
    "previous_month_bokforte_kroner": True,
    "previous_month_cost": sum(NETTLEIE.values()) + FASTPRIS - 5,
    "previous_month_stromstotte_kr": 0.0,
    "previous_month_norgespris_compensation": 5.0,
    "previous_month_norgespris_diff": 5.0,
}


def _les(data: dict, *, aktiv: bool = False, valgt: datetime | None = None):
    return les_avtalegrunnlag(
        data, MANED, KWH, aktiv=aktiv, valgt=valgt, avgiftssone="standard", boligtype="bolig"
    )


def test_forrige_maaned_er_kjent_naar_totalen_uten_nettleie_stemmer() -> None:
    assert not _les(FORRIGE).ukjent


@pytest.mark.parametrize(
    "endring",
    [
        {"previous_month_cost": None},
        {"previous_month_bokforte_kroner": None},
        *({ledd: None} for ledd in NETTLEIE),
        *({ledd: kr + 1} for ledd, kr in NETTLEIE.items()),
        {"previous_month_avgifter_kr": float("nan")},
        {"previous_month_avgifter_kr": True},
        {"avtalegrunnlag": "skadet"},
    ],
    ids=lambda e: "-".join(f"{k}={v}" for k, v in e.items()),
)
def test_mangler_eller_avvik_i_ett_ledd_gjor_maaneden_ukjent(endring: dict) -> None:
    """Et ledd vi ikke vet, ville havnet i strømkostnaden og gitt feil Norgespris-oppgjør."""
    data = {k: v for k, v in {**FORRIGE, **endring}.items() if v is not None}
    assert _les(data).ukjent


def test_maaned_uten_forbruk_trenger_ingen_rekonstruksjon() -> None:
    grunnlag = les_avtalegrunnlag(
        {},
        MANED,
        0.0,
        aktiv=True,
        valgt=datetime(2026, 5, 1, tzinfo=UTC),
        avgiftssone="standard",
        boligtype="bolig",
    )
    assert not grunnlag.ukjent
