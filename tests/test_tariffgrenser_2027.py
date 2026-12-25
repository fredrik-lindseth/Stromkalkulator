"""Tidsvinduer og trinngrenser i prislistene som gjelder fra nyttår."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.avregning import Tariff, Tariffregel
from stromkalkulator.dso import DSO_LIST, finn_kapasitetstrinn
from stromkalkulator.fastledd import fastledd_ukjent
from stromkalkulator.tariff import tariff_ved

from tests.conftest import _make_entry, _make_hass


@pytest.mark.parametrize(
    "selskap",
    ["bomlo_kraftnett", "linja", "s_nett", "tendranett", "uvdal_kraftforsyning", "vestall", "vevig", "vissi"],
)
@pytest.mark.parametrize("dag", [1, 2, 3])
@pytest.mark.parametrize(
    "time,pris", [(5, Tariff.NATT), (6, Tariff.DAG), (21, Tariff.DAG), (22, Tariff.NATT)]
)
def test_klokketariff_ogsaa_helligdag_og_helg(selskap, dag, time, pris):
    tidspunkt = datetime(2027, 1, dag, time, tzinfo=ZoneInfo("Europe/Oslo"))
    tariff = tariff_ved(DSO_LIST[selskap], tidspunkt.date())
    regel = Tariffregel(
        helg_som_natt=tariff.helg_som_natt,
        dag_start_time=tariff.dag_start_time,
        dag_slutt_time=tariff.dag_slutt_time,
    )
    assert regel.tariff(tidspunkt) is pris


@pytest.mark.parametrize(
    "selskap,effekt,pris",
    [
        ("fore", 1.99, 372.50),
        ("fore", 2, 483.75),
        ("fore", 4.99, 483.75),
        ("fore", 5, 595),
        ("lucerna", 99.99, 3000),
        ("lucerna", 100, 5200),
        ("uvdal_kraftforsyning", 5, 358),
        ("uvdal_kraftforsyning", 5.01, 537),
        ("vevig", 30, 1116.25),
        ("vevig", 30.01, 1412.50),
    ],
)
def test_trinngrense_fra_nyttaar(selskap, effekt, pris):
    tariff = tariff_ved(DSO_LIST[selskap], date(2027, 1, 1))
    assert finn_kapasitetstrinn(list(tariff.kapasitetstrinn), effekt, tariff.terskel_inkludert)[0] == pris


@pytest.mark.parametrize(
    "selskap,kjent,ukjent",
    [("vang_energiverk", 1999.99, 2000), ("vevig", 1000, 1000.01)],
)
def test_ovre_grense_for_fastledd(coord_module, selskap, kjent, ukjent):
    coord = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id=selskap))
    tariff = coord._fastleddtariff_ved(date(2027, 1, 1))
    assert not fastledd_ukjent(tariff, kjent)
    assert fastledd_ukjent(tariff, ukjent)


@pytest.mark.parametrize(
    "maaned,dag,sats", [(3, 31, 0.3352), (4, 1, 0.2952), (9, 30, 0.2952), (10, 1, 0.3352)]
)
def test_sesongskifte_sor_aurdal(coord_module, maaned, dag, sats):
    coord = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id="sor_aurdal_energi"))
    assert coord._energiledd_eks_ved(date(2027, maaned, dag)) == (sats, sats)
