"""Natt-delen av avgiftskronene over månedsskiftet.

Fakturarapporten viser energiledd med avgifter for dag og natt hver for seg.
En måned som startet før delingen fantes, har bare summen. Da skal natt-delen
stå som ukjent, aldri som 0, for 0 gir en deling som ser riktig ut.
"""

import pytest

from tests.test_lukket_maned_fastledd import _lukk_med_hale_som_mangler, _oppsett, _poll, _start_paa_nytt

# Forbruksavgift 7,13 og Enova 1,00 øre/kWh i 2026, med 25 prosent mva.
AVGIFTER_2026 = 0.101625
NATTFELT = ("monthly_avgifter_natt", "previous_month_avgifter_natt_kr")


def _start_fra_fil_uten_deling(coord_module, coord):
    """Start på nytt med en fil fra før natt-delen ble lagret."""
    ny, lagret = _start_paa_nytt(coord_module, coord)
    for felt in NATTFELT:
        del lagret[felt]
    return ny


def test_maaneden_foer_oppgraderingen_er_ukjent_og_den_neste_har_tall(coord_module):
    coord, states = _oppsett(coord_module)
    _poll(coord_module, coord, states, "2026-06-29T23:00:00+02:00", 100)
    _poll(coord_module, coord, states, "2026-06-29T23:30:00+02:00", 101)
    coord = _start_fra_fil_uten_deling(coord_module, coord)
    _poll(coord_module, coord, states, "2026-06-29T23:45:00+02:00", 102)

    juli = _poll(coord_module, coord, states, "2026-07-01T00:00:00+02:00", 102)
    assert juli["previous_month_avgifter_kr"] > 0
    assert juli["previous_month_avgifter_natt_kr"] is None

    # 1 kWh om natten og 2 kWh på dagen, onsdag 1. juli.
    _poll(coord_module, coord, states, "2026-07-01T00:30:00+02:00", 103)
    _poll(coord_module, coord, states, "2026-07-01T12:00:00+02:00", 103)
    _poll(coord_module, coord, states, "2026-07-01T12:30:00+02:00", 105)
    _poll(coord_module, coord, states, "2026-07-31T23:59:00+02:00", 105)
    august = _poll(coord_module, coord, states, "2026-08-01T00:00:00+02:00", 105)
    assert august["previous_month_consumption_total_kwh"] == pytest.approx(3)
    natt_kwh = august["previous_month_consumption_natt_kwh"]
    assert 0 < natt_kwh < 3
    assert august["previous_month_avgifter_natt_kr"] == pytest.approx(natt_kwh * AVGIFTER_2026, abs=1e-4)
    assert august["previous_month_avgifter_kr"] == pytest.approx(3 * AVGIFTER_2026, abs=1e-4)


@pytest.mark.parametrize("uten_deling", [False, True])
def test_sen_maaling_foerer_natt_delen_i_forrige_maaned(coord_module, uten_deling):
    """Halen er siste time 30. juni, altså bare natt."""
    coord, states = _oppsett(coord_module)
    foer = _lukk_med_hale_som_mangler(coord_module, coord, states)
    if uten_deling:
        coord = _start_fra_fil_uten_deling(coord_module, coord)
    etter = _poll(coord_module, coord, states, "2026-07-01T00:05:00+02:00", 106.9)

    kwh = etter["previous_month_consumption_total_kwh"] - foer["previous_month_consumption_total_kwh"]
    assert kwh > 1
    tillegg = etter["previous_month_avgifter_kr"] - foer["previous_month_avgifter_kr"]
    assert tillegg == pytest.approx(kwh * AVGIFTER_2026, abs=1e-3)
    if uten_deling:
        assert etter["previous_month_avgifter_natt_kr"] is None
    else:
        natt = etter["previous_month_avgifter_natt_kr"] - foer["previous_month_avgifter_natt_kr"]
        assert natt == pytest.approx(tillegg, abs=1e-3)
