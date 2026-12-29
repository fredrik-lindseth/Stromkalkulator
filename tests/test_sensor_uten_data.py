"""Sensorene før første oppdatering, og eksporten for forrige måned."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest
from stromkalkulator import sensor

from tests.conftest import _make_entry


def _alle(data: dict | None) -> dict[str, sensor.NettleieBaseSensor]:
    """Alle sensorene plattformen legger til, med samme data."""
    entry = _make_entry()
    entry.runtime_data = MagicMock(data=data)
    lagt_til: list[sensor.NettleieBaseSensor] = []
    asyncio.run(sensor.async_setup_entry(MagicMock(), entry, lagt_til.extend))
    return {type(s).__name__: s for s in lagt_til}


# Satsene er de samme for alle og kommer fra const.py, ikke fra målingene.
AVGIFTSSENSORER = {"OffentligeAvgifterSensor", "ForbruksavgiftSensor", "EnovaavgiftSensor"}


@pytest.mark.parametrize("navn", [n for n in _alle(None) if n not in AVGIFTSSENSORER])
def test_uten_data_er_sensoren_ukjent_og_ikke_null(navn: str) -> None:
    """Null kroner er et svar. Uten data finnes det ikke noe svar å vise eller føre i statistikken."""
    s = _alle(None)[navn]
    assert s.native_value is None
    assert getattr(s, "extra_state_attributes", None) is None
    assert s.last_reset is None


EKSPORTSENSORER = (
    "MaanedligEksportKwhSensor",
    "MaanedligEksportInntektSensor",
    "MaanedligNettokostnadSensor",
    "ForrigeMaanedEksportKwhSensor",
    "ForrigeMaanedEksportInntektSensor",
)


@pytest.mark.parametrize(
    ("data", "tilgjengelig"),
    [(None, False), ({"eksport_konfigurert": False}, False), ({"eksport_konfigurert": True}, True)],
)
def test_eksport_er_bare_tilgjengelig_med_eksportmaaler(data: dict | None, tilgjengelig: bool) -> None:
    sensorer = _alle(data)
    assert {navn: sensorer[navn].available for navn in EKSPORTSENSORER} == dict.fromkeys(
        EKSPORTSENSORER, tilgjengelig
    )


FORRIGE = {
    "eksport_konfigurert": True,
    "current_month": "2026-07",
    "previous_month_name": "juni 2026",
    "previous_month_export_kwh": 120.5,
    "previous_month_export_revenue_kr": 84.35,
    "previous_month_net_cost_kr": 915.65,
    "previous_month_export_kwh_uten_pris": 2.5,
    "previous_month_export_price_complete": False,
    # Månedens egne tall skal aldri lekke inn i forrige måned.
    "monthly_export_kwh": 1.0,
    "monthly_export_revenue_kr": 2.0,
    "monthly_net_cost_kr": 3.0,
    "monthly_export_price_complete": True,
}


def test_forrige_maaned_viser_sin_egen_eksport_og_prisdekning() -> None:
    sensorer = _alle(FORRIGE)
    kwh = sensorer["ForrigeMaanedEksportKwhSensor"]
    assert kwh.native_value == 120.5
    assert kwh.extra_state_attributes == {"maaned": "juni 2026"}

    inntekt = sensorer["ForrigeMaanedEksportInntektSensor"]
    assert inntekt.native_value == 84.35
    attrs = inntekt.extra_state_attributes
    assert attrs["maaned"] == "juni 2026"
    assert attrs["nettokostnad_kr"] == 915.65
    assert attrs["kwh_uten_pris"] == 2.5
    assert attrs["prisgrunnlag_komplett"] is False


def test_nettokostnad_er_ukjent_naar_norgesprisen_mangler_for_forrige_maaned() -> None:
    """Uten fastprisen er strømkostnaden ukjent, og da er nettobeløpet det også. Inntekten er kjent."""
    inntekt = _alle({**FORRIGE, "previous_month_kwh_uten_norgespris_sats": 40.0})[
        "ForrigeMaanedEksportInntektSensor"
    ]
    assert inntekt.native_value == 84.35
    assert inntekt.extra_state_attributes["nettokostnad_kr"] is None
