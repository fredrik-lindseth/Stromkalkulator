"""Bevar hva som var bekreftet da måneden ble lukket, også ved senere satsoppdatering."""

import pytest
from stromkalkulator import const
from stromkalkulator.fakturarapport import lag_fakturarapport

from tests.test_forrige_maaned_grunnlag import _lukk_juni, _omstart, _oppsett, _poll

AVGIFTER = "previous_month_avgifter_sats_kjent"
STOTTE = "previous_month_stromstotte_sats_kjent"


@pytest.mark.parametrize("avgifter,stotte", [(False, False), (False, True), (True, False), (True, True)])
def test_rapporten_bruker_arkiverte_forbehold_etter_oppdatering(coord_module, monkeypatch, avgifter, stotte):
    coord, states = _oppsett(coord_module)
    with monkeypatch.context() as m:
        for navn, kjent in (
            ("_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR", stotte),
            ("_NASJONALE_AVGIFTER_PER_AAR", avgifter),
        ):
            if not kjent:
                m.setattr(const, navn, {2025: getattr(const, navn)[2026]})
        _poll(coord_module, coord, states, "2026-06-30T23:01:00+02:00", 100)
        _poll(coord_module, coord, states, "2026-06-30T23:59:00+02:00", 101)
        juni = _lukk_juni(coord_module, coord, states)
    for _ in range(2):
        coord, lagret = _omstart(coord_module, coord)
        data = _poll(coord_module, coord, states, "2026-07-01T00:02:00+02:00", "unavailable")
        assert lagret[AVGIFTER] is data[AVGIFTER] is avgifter
        assert lagret[STOTTE] is data[STOTTE] is stotte
        assert data["previous_month_cost_kr"] == juni["previous_month_cost_kr"]
        rapport = lag_fakturarapport(data, coord.entry.data, "1.2.3")
        for navn, kjent in (("Forbruksavgift", avgifter), ("Strømstøtteterskel", stotte)):
            rad = next(s for s in rapport.splitlines() if s.startswith(f"| {navn} |"))
            assert ("ikke bekreftet for året" in rad) is not kjent

    # Neste måned har årets vedtatte satser og får sine egne flagg.
    juli = _poll(coord_module, coord, states, "2026-08-01T00:01:00+02:00", "unavailable")
    assert juli[AVGIFTER] is juli[STOTTE] is True


def test_eldre_og_ugyldige_flagg_bruker_aarstabell(coord_module):
    coord, states = _oppsett(coord_module)
    _lukk_juni(coord_module, coord, states)
    ny, lagret = _omstart(coord_module, coord)
    lagret.pop(AVGIFTER)
    lagret[STOTTE] = "false"
    data = _poll(coord_module, ny, states, "2026-07-01T00:02:00+02:00", "unavailable")
    assert data[AVGIFTER] is data[STOTTE] is True
