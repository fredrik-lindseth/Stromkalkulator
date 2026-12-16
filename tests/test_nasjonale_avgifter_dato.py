"""Forbruksavgift, Enova og mva slås opp på forbruksdatoen.

Scenariet som må virke: en release med neste års avgifter installeres i
desember. Desemberforbruket skal fortsatt regnes med årets avgifter, og
januarforbruket med de nye. Satsene under for året etter er oppdiktet for
prøven og sier ingenting om hva som blir vedtatt.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest
from stromkalkulator import const
from stromkalkulator.const import NasjonaleAvgifter
from stromkalkulator.sensor import ForbruksavgiftSensor, MaanedligAvgifterSensor

from tests.conftest import _make_entry, _make_hass, _run_update
from tests.replay.fasit import OSLO
from tests.replay.harness import Replay, logg_fra_timesenergi, pollplan

AAR = max(const._NASJONALE_AVGIFTER_PER_AAR)
NESTE_AAR = AAR + 1
I_AAR = const._NASJONALE_AVGIFTER_PER_AAR[AAR]
PROVESATS = NasjonaleAvgifter(forbruksavgift=0.2, enova=0.02, mva=0.25)


def _inkl_mva(avgifter: NasjonaleAvgifter) -> float:
    return (avgifter.forbruksavgift + avgifter.enova) * (1 + avgifter.mva)


@pytest.fixture
def neste_aar_lagt_inn(monkeypatch):
    monkeypatch.setitem(const._NASJONALE_AVGIFTER_PER_AAR, NESTE_AAR, PROVESATS)


def test_oppslaget_folger_datoen(neste_aar_lagt_inn):
    assert const.nasjonale_avgifter_ved(date(AAR, 12, 31)) == I_AAR
    assert const.nasjonale_avgifter_ved(date(NESTE_AAR, 1, 1)) == PROVESATS


def test_aar_uten_oppforing_faar_siste_verifiserte_og_flagg():
    dato = date(AAR + 1, 1, 15)

    assert const.nasjonale_avgifter_ved(dato) == I_AAR
    assert const.nasjonale_avgifter_kjent(dato) is False
    assert const.nasjonale_avgifter_kjent(date(AAR, 6, 1)) is True


def test_avgiftssonene_beholder_fritakene():
    dato = date(AAR, 6, 1)

    assert const.get_forbruksavgift_ved(const.AVGIFTSSONE_TILTAKSSONE, dato) == 0.0
    assert const.get_mva_sats_ved(const.AVGIFTSSONE_NORD_NORGE, dato) == 0.0
    assert const.get_enova_avgift_ved(dato) == I_AAR.enova


def test_desemberforbruket_regnes_med_aarets_avgifter(coord_module, neste_aar_lagt_inn):
    """To timer i desember og én i januar, 4 kWh hver, målt på hel time."""
    start = datetime(AAR, 12, 31, 22, tzinfo=OSLO)
    timer = [(start + timedelta(hours=n), 4.0) for n in range(3)]
    logg = logg_fra_timesenergi(timer, {t: [1.0] * 4 for t, _ in timer}, maler_sekunder=3600)
    replay = Replay(coord_module, logg, entry_kwargs={"har_norgespris": False})
    replay.start(start)
    try:
        data = replay.kjor(pollplan(start, start + timedelta(hours=3, minutes=5)))

        assert data["previous_month_avgifter_kr"] == pytest.approx(8.0 * _inkl_mva(I_AAR), abs=1e-6)
        assert data["monthly_avgifter_kr"] == pytest.approx(4.0 * _inkl_mva(PROVESATS), abs=1e-6)
    finally:
        replay.lukk()


def test_visningen_bruker_dagens_avgifter(coord_module, neste_aar_lagt_inn):
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry())

    desember = _run_update(coord_module, coordinator, now=datetime(AAR, 12, 31, 12, tzinfo=OSLO))
    assert desember["forbruksavgift_inkl_mva"] == pytest.approx(I_AAR.forbruksavgift * 1.25, abs=1e-4)

    januar = _run_update(coord_module, coordinator, now=datetime(NESTE_AAR, 1, 1, 12, tzinfo=OSLO))
    assert januar["forbruksavgift_inkl_mva"] == pytest.approx(PROVESATS.forbruksavgift * 1.25, abs=1e-4)
    assert januar["energiledd_dag"] == pytest.approx(
        (coordinator.energiledd_dag_eks_mva + PROVESATS.forbruksavgift + PROVESATS.enova) * 1.25, abs=1e-6
    )


def test_avgiftsflagget_folger_med_til_sensorene(coord_module):
    """Et år uten avgifter i tabellen: tallet regnes, flagget sier fra."""
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry())
    naa = datetime(AAR + 1, 1, 15, 12, tzinfo=OSLO)
    coordinator.data = _run_update(coord_module, coordinator, now=naa)

    assert coordinator.data["avgifter_sats_kjent"] is False
    assert coordinator.data["previous_month_avgifter_sats_kjent"] is True
    assert (
        MaanedligAvgifterSensor(coordinator, _make_entry()).extra_state_attributes["avgifter_sats_kjent"]
        is False
    )

    sensor = ForbruksavgiftSensor(coordinator, _make_entry())
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("stromkalkulator.sensor.dt_util.now", lambda: naa)
        assert sensor.extra_state_attributes["avgifter_sats_kjent"] is False


@pytest.mark.parametrize(
    ("sone", "desember", "januar"),
    [
        (const.AVGIFTSSONE_STANDARD, 0.101625, 0.104),
        (const.AVGIFTSSONE_NORD_NORGE, 0.0813, 0.0832),
        (const.AVGIFTSSONE_TILTAKSSONE, 0.01, 0.01),
    ],
)
def test_vedtatte_avgifter_fra_nyttaar_2027(sone, desember, januar):
    assert const.get_avgifter_inkl_mva_ved(sone, date(2026, 12, 31)) == pytest.approx(desember)
    for dag in (date(2027, 1, 1), date(2027, 12, 31)):
        assert const.nasjonale_avgifter_kjent(dag)
        assert const.nasjonale_avgifter_ved(dag) == NasjonaleAvgifter(0.0732, 0.01, 0.25)
        assert const.get_avgifter_inkl_mva_ved(sone, dag) == pytest.approx(januar)


def test_bkk_2027_energiledd_med_vedtatte_avgifter(coord_module):
    coordinator = coord_module.NettleieCoordinator(_make_hass(), _make_entry(dso_id="bkk"))
    januar = _run_update(coord_module, coordinator, now=datetime(2027, 1, 1, 12, tzinfo=OSLO))
    assert januar["avgifter_sats_kjent"]
    assert januar["energiledd_dag"] == pytest.approx(0.60)
    assert januar["energiledd_natt"] == pytest.approx(0.30)
