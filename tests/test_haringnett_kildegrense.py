"""Haringnett oppgir bare seks kapasitetstrinn for privatkunder."""

from datetime import date

import pytest
from stromkalkulator.dso import DSO_LIST
from stromkalkulator.fastledd import fastledd_for_grunnlag, fastledd_ukjent
from stromkalkulator.tariff import tariff_ved

from tests.conftest import _make_entry, _make_hass


@pytest.mark.parametrize(
    "dato,dag,natt",
    [
        (date(2026, 7, 31), 0.245, 0.165),
        (date(2026, 8, 1), 0.30, 0.22),
        (date(2026, 12, 31), 0.30, 0.22),
        (date(2027, 1, 1), 0.34, 0.26),
    ],
)
def test_haringnett_privatpriser_og_kildegrense(coord_module, dato, dag, natt):
    tariff = tariff_ved(DSO_LIST["haringnett"], dato)
    assert (tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva) == (dag, natt)
    assert tariff.helg_som_natt
    coord = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id="haringnett"))
    fastledd = coord._fastleddtariff_ved(dato)
    assert [kr for _, kr in fastledd.trinn] == [275, 375, 575, 875, 1050, 1250]
    assert not fastledd_ukjent(fastledd, 25)
    assert fastledd_for_grunnlag(fastledd, 25)[:2] == (1250, 6)
    for effekt in (25.001, 40, 105):
        assert fastledd_ukjent(fastledd, effekt)
        assert fastledd_for_grunnlag(fastledd, effekt)[1] is None
