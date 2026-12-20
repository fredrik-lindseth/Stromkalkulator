"""Norgespris følger forbrukets dato og avgiftssone."""

from datetime import date

import pytest
from stromkalkulator.const import get_norgespris_inkl_mva_ved, get_stromstotte_terskel_ved


@pytest.mark.parametrize("lokal_dato", [date(2025, 10, 1), date(2025, 12, 31), date(2026, 12, 31)])
@pytest.mark.parametrize("sone, sats", [("standard", 0.50), ("nord_norge", 0.40), ("tiltakssone", 0.40)])
def test_vedtatt_referansepris(lokal_dato, sone, sats):
    assert get_norgespris_inkl_mva_ved(sone, lokal_dato) == pytest.approx(sats)


@pytest.mark.parametrize("lokal_dato", [date(2027, 1, 1), date(2027, 12, 31)])
@pytest.mark.parametrize("sone, sats", [("standard", 0.5625), ("nord_norge", 0.45), ("tiltakssone", 0.45)])
def test_vedtatt_referansepris_2027(lokal_dato, sone, sats):
    assert get_norgespris_inkl_mva_ved(sone, lokal_dato) == pytest.approx(sats)


@pytest.mark.parametrize("lokal_dato", [date(2025, 9, 30), date(2028, 1, 1)])
def test_ingen_sats_utenfor_vedtatt_periode(lokal_dato):
    assert get_norgespris_inkl_mva_ved("standard", lokal_dato) is None


@pytest.mark.parametrize("aar, sats_eks_mva", [(2025, 0.75), (2026, 0.77), (2027, 0.79), (2028, 0.79)])
@pytest.mark.parametrize("sone, mva_faktor", [("standard", 1.25), ("nord_norge", 1.0), ("tiltakssone", 1.0)])
def test_stromstotte_bruker_siste_verifiserte_terskel(aar, sats_eks_mva, sone, mva_faktor):
    assert get_stromstotte_terskel_ved(sone, date(aar, 12, 31)) == pytest.approx(sats_eks_mva * mva_faktor)


@pytest.mark.parametrize("sone, mva_faktor", [("standard", 1.25), ("nord_norge", 1.0), ("tiltakssone", 1.0)])
def test_satsene_skifter_ved_nyttaar_2027(sone, mva_faktor):
    """Desemberforbruk beholder satsene for 2026 også når det måles inn i januar."""
    nyttaarsaften, nyttaarsdag = date(2026, 12, 31), date(2027, 1, 1)
    assert get_stromstotte_terskel_ved(sone, nyttaarsaften) == pytest.approx(0.77 * mva_faktor)
    assert get_stromstotte_terskel_ved(sone, nyttaarsdag) == pytest.approx(0.79 * mva_faktor)
    assert get_norgespris_inkl_mva_ved(sone, nyttaarsaften) == pytest.approx(0.40 * mva_faktor)
    assert get_norgespris_inkl_mva_ved(sone, nyttaarsdag) == pytest.approx(0.45 * mva_faktor)
