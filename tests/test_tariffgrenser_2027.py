"""Tidsvinduer og trinngrenser i prislistene som gjelder fra nyttår."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.avregning import Tariff, Tariffregel
from stromkalkulator.const import (
    AVGIFTSSONE_STANDARD,
    AVGIFTSSONE_TILTAKSSONE,
    compute_energiledd_inkl_mva_ved,
)
from stromkalkulator.dso import DSO_LIST, FASTLEDD_UKJENT, finn_kapasitetstrinn
from stromkalkulator.fastledd import fastledd_ukjent
from stromkalkulator.tariff import tariff_ved

from tests.conftest import _make_entry, _make_hass


@pytest.mark.parametrize(
    "selskap",
    [
        "bomlo_kraftnett",
        "elmea",
        "linja",
        "norefjell_nett",
        "s_nett",
        "tendranett",
        "uvdal_kraftforsyning",
        "vestall",
        "vevig",
        "vissi",
    ],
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
        ("griug", 4.99, 510),
        ("griug", 5, 765),
        ("norefjell_nett", 4.99, 346.25),
        ("norefjell_nett", 5, 550),
        ("norefjell_nett", 100, 6917.50),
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
    [("griug", 2000, 2000.01), ("vang_energiverk", 1999.99, 2000), ("vevig", 1000, 1000.01)],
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


@pytest.mark.parametrize(
    "dato,ore,fastledd",
    [(date(2026, 12, 31), 13.10, [292, 375]), (date(2027, 1, 1), 15.10, [300, 383.33])],
)
def test_alut_enova_en_gang_og_fastledd_per_sikring(dato, ore, fastledd):
    tariff = tariff_ved(DSO_LIST["alut"], dato)
    assert [t.kr_mnd for t in tariff.fastledd_sikringstrinn] == fastledd
    for pris in (tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva):
        assert compute_energiledd_inkl_mva_ved(pris, AVGIFTSSONE_TILTAKSSONE, dato) * 100 == pytest.approx(
            ore
        )


@pytest.mark.parametrize(
    "selskap,desember,januar",
    [
        ("griug", (0.12318, 0.12318), (0.165, 0.165)),
        ("netera", (0.20, 0.20), (0.241, 0.241)),
        ("norefjell_nett", (0.23530, 0.18580), (0.33, 0.26)),
    ],
)
def test_energiledd_ved_aarsskiftet(selskap, desember, januar):
    for dato, satser in [(date(2026, 12, 31), desember), (date(2027, 1, 1), januar)]:
        tariff = tariff_ved(DSO_LIST[selskap], dato)
        assert (tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva) == satser


def test_netera_beholder_sikringsvalget_ved_nyttaar():
    gammel = tariff_ved(DSO_LIST["netera"], date(2026, 12, 31))
    ny = tariff_ved(DSO_LIST["netera"], date(2027, 1, 1))
    assert [t.kr_mnd for t in gammel.fastledd_sikringstrinn] == [167, 333, 667, 333, 667]
    assert {t.id: t.kr_mnd for t in ny.fastledd_sikringstrinn} == {
        "230v_0_10": 229.17,
        "230v_11_63": 458.33,
        "230v_63_125": 916.67,
        "400v_0_40": 458.33,
        "400v_40_80": 916.67,
    }


@pytest.mark.parametrize(
    "selskap,dag,natt", [("holand_setskog", 47.80, 40.18), ("straumen_nett", 42.66, 42.66)]
)
def test_energiledd_med_avgifter_stemmer_med_prislisten(selskap, dag, natt):
    dato = date(2027, 1, 1)
    tariff = tariff_ved(DSO_LIST[selskap], dato)
    priser = [tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva]
    assert [
        compute_energiledd_inkl_mva_ved(p, AVGIFTSSONE_STANDARD, dato) * 100 for p in priser
    ] == pytest.approx([dag, natt])


@pytest.mark.parametrize(
    "dato,energiledd,fastledd",
    [
        (date(2027, 1, 31), (0.27, 0.21), [290, 350, 475, 569, 679, 790, 1250, 1875, 2500, 5000]),
        (date(2027, 2, 1), (0.3192, 0.2310), [290, 350, 510, 750, 937.50, 1225, 1937.50, 3125, 4125, 6250]),
    ],
)
def test_enida_bytter_prisliste_1_februar(dato, energiledd, fastledd):
    tariff = tariff_ved(DSO_LIST["enida"], dato)
    assert (tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva) == energiledd
    assert [pris for _, pris in tariff.kapasitetstrinn] == fastledd
    assert tariff.helg_som_natt


@pytest.mark.parametrize(
    ("dato", "nve_energiledd", "forbruksavgift", "nve_fastledd"),
    [
        (date(2026, 1, 1), 0.19, 0.0713, [339, 534, 728, 922, 1117, 1700, 4856]),
        (date(2026, 12, 31), 0.19, 0.0713, [339, 534, 728, 922, 1117, 1700, 4856]),
        (date(2027, 1, 1), 0.20, 0.0732, [450, 708, 966, 1224, 1483, 2257, 6446]),
    ],
)
def test_tinfos_bruker_nves_tall(dato, nve_energiledd, forbruksavgift, nve_fastledd):
    tariff = tariff_ved(DSO_LIST["tinfos"], dato)
    assert [pris for _, pris in tariff.kapasitetstrinn] == [pris * 1.25 for pris in nve_fastledd]
    assert tariff.fastledd_metode == FASTLEDD_UKJENT
    # NVEs energiledd er med Enova, så avgiften skal ikke legges på en gang til.
    pris = compute_energiledd_inkl_mva_ved(tariff.energiledd_dag_eks_mva, AVGIFTSSONE_STANDARD, dato)
    assert pris == pytest.approx((nve_energiledd + forbruksavgift) * 1.25)
    assert tariff.energiledd_natt_eks_mva == tariff.energiledd_dag_eks_mva


def test_tinfos_beholder_satsene_for_2025():
    tariff = tariff_ved(DSO_LIST["tinfos"], date(2025, 12, 31))
    assert [pris for _, pris in tariff.kapasitetstrinn] == [329, 516, 704, 891, 1079, 1641, 4688]
