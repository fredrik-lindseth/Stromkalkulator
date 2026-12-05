"""Strømstøtte for et år uten vedtatt terskel: siste verifiserte, med flagg.

Begge satsene slås opp på forbruksdatoen, i hver sin tabell per år, men de har
ulik reserve. Norgespris uten vedtatt sats finnes ikke som pris, så beløpene
blir ukjente. Strømstøtten regnes videre med siste verifiserte terskel, og
`stromstotte_sats_kjent` sier at terskelen ikke er bekreftet for året. Det er
flagget som skiller et vedtatt tall fra en reserve, både i coordinatoren og på
sensorene.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator import const
from stromkalkulator.sensor import (
    MaanedligStromstotteSensor,
    SpotprisEtterStotteSensor,
    StromstotteSensor,
)

from tests.conftest import _make_entry, _make_hass, _run_update

OSLO = ZoneInfo("Europe/Oslo")
SISTE_AAR = max(const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR)
FORSTE_AAR_UTEN_SATS = SISTE_AAR + 1


def test_terskel_for_aar_uten_oppforing_er_siste_verifiserte():
    """Året etter tabellens siste regnes med siste verifiserte terskel."""
    dato = date(FORSTE_AAR_UTEN_SATS, 1, 15)

    assert (
        const.get_stromstotte_terskel_eks_mva_ved(dato)
        == const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR[SISTE_AAR]
    )
    assert const.stromstotte_terskel_kjent(dato) is False
    assert const.stromstotte_terskel_kjent(date(SISTE_AAR, 12, 31)) is True


def test_norgespris_for_aar_uten_oppforing_er_fortsatt_ukjent():
    """Norgespris har ingen reserve. Den forskjellen er med vilje."""
    assert const.get_norgespris_eks_mva_ved(date(max(const._NORGESPRIS_EKS_MVA_PER_AAR) + 1, 1, 15)) is None


@pytest.fixture
def januar_uten_sats(coord_module):
    """Spot 2,00 kr/kWh inkl. mva 15. januar året etter siste terskel, uten Norgespris."""
    coordinator = coord_module.NettleieCoordinator(_make_hass(power_w=3000, spot_price=2.0), _make_entry())
    data = _run_update(
        coord_module, coordinator, now=datetime(FORSTE_AAR_UTEN_SATS, 1, 15, 12, 0, tzinfo=OSLO)
    )
    return coordinator, data


def test_stotten_regnes_med_siste_verifiserte_terskel(januar_uten_sats):
    _, data = januar_uten_sats
    terskel = const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR[SISTE_AAR] * 1.25

    assert data["stromstotte_terskel"] == pytest.approx(terskel, abs=1e-4)
    assert data["stromstotte"] == pytest.approx((2.0 - terskel) * const.STROMSTOTTE_RATE, abs=1e-4)


def test_flagget_sier_at_terskelen_ikke_er_bekreftet(januar_uten_sats):
    _, data = januar_uten_sats

    assert data["stromstotte_sats_kjent"] is False
    # Forrige måned er desember i siste verifiserte år.
    assert data["previous_month_stromstotte_sats_kjent"] is True


def test_flagget_er_sant_i_et_aar_med_vedtatt_terskel(coord_module):
    coordinator = coord_module.NettleieCoordinator(_make_hass(power_w=3000, spot_price=2.0), _make_entry())
    data = _run_update(coord_module, coordinator, now=datetime(SISTE_AAR, 6, 15, 12, 0, tzinfo=OSLO))

    assert data["stromstotte_sats_kjent"] is True


@pytest.mark.parametrize(
    "sensor_klasse", [StromstotteSensor, SpotprisEtterStotteSensor, MaanedligStromstotteSensor]
)
def test_stromstottesensorene_viser_flagget(januar_uten_sats, sensor_klasse):
    coordinator, data = januar_uten_sats
    coordinator.data = data

    attributter = sensor_klasse(coordinator, _make_entry()).extra_state_attributes

    assert attributter["stromstotte_sats_kjent"] is False
