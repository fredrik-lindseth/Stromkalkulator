"""Visning av pris og kapasitet fra et gitt forbruk og en gitt tariff."""

from datetime import date

import pytest
from stromkalkulator.dso import FASTLEDD_TRE_DOGNMAX_MND
from stromkalkulator.fastledd import Fastleddtariff, trinnvarsel
from stromkalkulator.visningspris import beregn_visningspris


def _pris(*, norgespris=False, forbruk=0, fastledd=144):
    return beregn_visningspris(
        dato=date(2026, 6, 15),
        avgiftssone="standard",
        boligtype="bolig",
        spotpris=1.50,
        energiledd=0.40,
        fastledd_kr_mnd=fastledd,
        forbruk_kwh=forbruk,
        har_norgespris=norgespris,
    )


def test_sammenligning_har_motsatt_fortegn_for_samme_forbruk():
    spot = _pris()
    fast = _pris(norgespris=True)
    assert spot.stromstotte == fast.stromstotte == pytest.approx(0.48375)
    assert spot.total == pytest.approx(1.61625)
    assert fast.total == pytest.approx(1.10)
    assert fast.kroner_spart_per_kwh == pytest.approx(0.51625)
    assert spot.kroner_spart_per_kwh == pytest.approx(-0.51625)
    assert _pris(fastledd=0).kroner_spart_per_kwh == pytest.approx(spot.kroner_spart_per_kwh)


@pytest.mark.parametrize("norgespris", [False, True])
def test_ukjent_sats_berorer_bare_priser_som_trenger_den(norgespris, monkeypatch):
    monkeypatch.setattr("stromkalkulator.visningspris.get_norgespris_inkl_mva_ved", lambda *_: None)
    pris = _pris(norgespris=norgespris)
    assert pris.total_pris_norgespris is None
    assert pris.kroner_spart_per_kwh is None
    assert (pris.total is None) == norgespris
    assert (pris.total_uten_stotte is None) == norgespris
    assert pris.med_nettleie(1.0) == pytest.approx(1.6)

    over = _pris(norgespris=norgespris, forbruk=5000)
    assert over.stromstotte_tak_naadd and over.norgespris_over_tak
    assert over.stromstotte == over.stromstotte_gjenstaaende == 0.0
    assert over.total == over.total_pris_norgespris == pytest.approx(2.1)
    assert over.kroner_spart_per_kwh == 0.0


@pytest.mark.parametrize(
    ("grunnlag", "margin", "varsel"),
    [(1.504, 0.50, False), (1.506, 0.49, True), (2.0, 0, True)],
)
def test_trinnvarsel_bruker_avrundet_margin_og_dagens_pris(grunnlag, margin, varsel):
    tariff = Fastleddtariff(
        FASTLEDD_TRE_DOGNMAX_MND, 0.25, ((2, 155.40), (5, 245.91)), terskel_inkludert=False
    )
    trinn = trinnvarsel(tariff, grunnlag, 0.50)
    assert (trinn.nummer, trinn.intervall) == (1, "0-2 kW")
    assert (trinn.pris, trinn.neste_pris, trinn.forskjell) == (155.40, 245.91, 90.51)
    assert trinn.margin_kw == margin
    assert trinn.varsel is varsel


def test_ingen_prisforskjell_eller_varsel_paa_oeverste_trinn():
    tariff = Fastleddtariff(FASTLEDD_TRE_DOGNMAX_MND, 0.25, ((2, 155), (5, 245)))
    trinn = trinnvarsel(tariff, 4.99, 0.50)
    assert trinn.nummer == 2
    assert trinn.pris == trinn.neste_pris == 245
    assert trinn.forskjell is None
    assert not trinn.varsel
