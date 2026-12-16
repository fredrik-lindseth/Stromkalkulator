"""Areas hyttefastledd gjelder alle tre områder uavhengig av støttevilkår."""

from datetime import datetime

import pytest
from stromkalkulator.dso import DSO_LIST, hent_kapasitetstrinn

from tests.conftest import _make_entry, _make_hass

OMRADER = ["area_nett_omrade1", "area_nett_omrade2", "area_nett_omrade3"]
HYTTETRINN = [(2, 578), (5, 667), (10, 731), (15, 1016), (20, 1143), (25, 1143), (float("inf"), 1143)]


@pytest.mark.parametrize("dso", OMRADER)
@pytest.mark.parametrize("boligtype", ["fritidsbolig", "fritidsbolig_fast"])
def test_area_velger_pdfens_hyttefastledd(coord_module, dso, boligtype):
    coord = coord_module.NettleieCoordinator(
        _make_hass(), _make_entry(dso_id=dso, extra_data={"boligtype": boligtype})
    )
    assert coord.kapasitetstrinn == HYTTETRINN
    for kw, pris in [
        (1.9, 578),
        (4.9, 667),
        (9.9, 731),
        (14.9, 1016),
        (19.9, 1143),
        (24.9, 1143),
        (99, 1143),
    ]:
        assert coord._get_kapasitetsledd(kw)[0] == pris


@pytest.mark.parametrize("dso,forste_pris", zip(OMRADER, [525, 390, 358], strict=True))
def test_bolig_og_sesongperioder_beholdes(coord_module, dso, forste_pris):
    entry = _make_entry(dso_id=dso, extra_data={"boligtype": "bolig"})
    bolig = coord_module.NettleieCoordinator(_make_hass(), entry)
    assert bolig._get_kapasitetsledd(1.9)[0] == forste_pris
    entry.data = {**entry.data, "boligtype": "fritidsbolig"}
    hytte = coord_module.NettleieCoordinator(bolig.hass, entry)
    assert hytte._get_kapasitetsledd(1.9)[0] == 578
    # Sesonggrenser og område 3-hytteenergiledd avventer kildeavklaring.
    naa = datetime(2026, 6, 15, 12)
    assert hytte._serialize_perioder(naa) == bolig._serialize_perioder(naa)
    assert bolig._serialize_perioder(naa)
    assert hent_kapasitetstrinn(DSO_LIST[dso], "bolig") == DSO_LIST[dso]["kapasitetstrinn"]


@pytest.mark.parametrize("dso", [*OMRADER, "area_nett"])
@pytest.mark.parametrize("boligtype", ["bolig", "fritidsbolig", "fritidsbolig_fast"])
def test_area_felles_tariff_fra_2027(coord_module, dso, boligtype):
    """Prisbladet for 2027 oppgir energiledd inkl. ett øre Enova."""
    coord = coord_module.NettleieCoordinator(
        _make_hass(), _make_entry(dso_id=dso, extra_data={"boligtype": boligtype})
    )
    start = datetime(2027, 1, 1).date()
    tariff = coord._tariff_ved(start)
    assert tariff.kapasitetstrinn_for(boligtype) == (
        (2, 419),
        (5, 597),
        (10, 724),
        (15, 909),
        (20, 1022),
        (25, 1194),
        (float("inf"), 1477),
    )
    assert tariff.kildegrense_kw == 100
    if dso in OMRADER and boligtype.startswith("fritidsbolig"):
        gammel = coord._tariff_ved(datetime(2026, 12, 31).date())
        assert gammel.kapasitetstrinn_for(boligtype) == tuple(HYTTETRINN)

    for maaned, dag, satser in (
        (1, 1, (0.31, 0.28)),
        (4, 30, (0.31, 0.28)),
        (5, 1, (0.28, 0.25)),
        (9, 30, (0.28, 0.25)),
        (10, 1, (0.31, 0.28)),
        (12, 31, (0.31, 0.28)),
    ):
        assert coord._energiledd_eks_ved(datetime(2027, maaned, dag).date()) == satser
    # 1. mai er både lørdag og helligdag. Dagvinduet gjelder likevel.
    for time, forventet in [(5, False), (6, True), (21, True), (22, False)]:
        assert coord._is_day_rate(datetime(2027, 5, 1, time)) is forventet
