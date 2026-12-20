"""Overgang, lagring og forsinket bekreftelse av Norgespris fra januar 2027."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from stromkalkulator import const
from stromkalkulator.avregning import OSLO
from stromkalkulator.dso import DSO_LIST
from stromkalkulator.norgespris_avtale import CONF_NORGESPRIS_AVTALER

from tests.conftest import _make_entry as _conftest_entry
from tests.conftest import _make_hass, _run_update

NYTTAAR = datetime(2027, 1, 1, tzinfo=OSLO)
BEKREFTET = datetime(2027, 1, 16, 10, tzinfo=OSLO)
FEBRUAR = datetime(2027, 2, 1, 1, tzinfo=OSLO)

# Testene går over nyttår 2027 og skal ikke avhenge av hvilken tariff et ekte
# nettselskap har da. Satsene er valgt for testen og finnes ikke hos noe
# nettselskap.
TESTNETT = "testnett_januar"
TESTNETT_OPPFORING = {
    "name": "Testnett Januar",
    "prisomrade": "NO5",
    "supported": True,
    "energiledd_dag_eks_mva": 0.30,
    "energiledd_natt_eks_mva": 0.20,
    "url": "",
    "kapasitetstrinn": [(2, 100), (5, 200), (10, 300), (float("inf"), 500)],
}


# Terskelen for strømstøtte er også valgt for testen, så beløpene under ikke
# flytter seg når et nytt år får sin egen sats.
TESTTERSKEL_EKS_MVA = 0.77


@pytest.fixture(autouse=True)
def _testnett(monkeypatch):
    monkeypatch.setitem(DSO_LIST, TESTNETT, TESTNETT_OPPFORING)
    monkeypatch.setitem(const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR, 2027, TESTTERSKEL_EKS_MVA)


def _make_entry(**kwargs):
    return _conftest_entry(dso_id=TESTNETT, **kwargs)


@pytest.fixture
def lagring(coord_module):
    lagret = {}

    def store(_hass, _version, key, **kwargs):
        async def last():
            return lagret.get(key)

        async def skriv(data):
            lagret[key] = data

        return MagicMock(async_load=AsyncMock(side_effect=last), async_save=AsyncMock(side_effect=skriv))

    coord_module.Store.side_effect = store
    return lagret


@pytest.fixture
def prissats(monkeypatch):
    """La bokføring, etterberegning og visning lese samme syntetiske årstabell."""
    satser = dict(const._NORGESPRIS_EKS_MVA_PER_AAR)
    satser.pop(2027, None)
    monkeypatch.setattr(const, "_NORGESPRIS_EKS_MVA_PER_AAR", satser)
    return satser


def _lag(coord, entry, naa=NYTTAAR, spot=2.0):
    coord.dt_util.now.return_value = naa
    coordinator = coord.NettleieCoordinator(_make_hass(power_w=6000, spot_price=spot), entry)
    # Et ukjent nettselskap faller stille tilbake til standardnettet, og da
    # ville testene lest et ekte nettselskap igjen.
    assert coordinator.dso is TESTNETT_OPPFORING
    return coordinator


def _avtale(entry, start=NYTTAAR):
    entry.data[CONF_NORGESPRIS_AVTALER] = {"2027": start.isoformat() if start else None}


def _forbruk(coord, coordinator, start=NYTTAAR):
    _run_update(coord, coordinator, now=start)
    _run_update(coord, coordinator, now=start + timedelta(minutes=5))
    return _run_update(coord, coordinator, now=start + timedelta(minutes=10))


def test_2026_valg_utloper_ved_midnatt_norsk_tid(coord_module, lagring, prissats):
    start = NYTTAAR.astimezone(UTC) - timedelta(minutes=10)
    c = _lag(coord_module, _make_entry(har_norgespris=True), naa=start)
    assert _run_update(coord_module, c, now=start)["har_norgespris"] is True
    _run_update(coord_module, c, now=start + timedelta(minutes=5))
    akkurat_nyttaar = _run_update(coord_module, c, now=NYTTAAR.astimezone(UTC))
    assert akkurat_nyttaar["current_month"] == "2027-01"
    assert akkurat_nyttaar["har_norgespris"] is False
    assert akkurat_nyttaar["previous_month_har_norgespris"] is True
    assert akkurat_nyttaar["previous_month_norgespris_compensation_kr"] == -1.5
    _run_update(coord_module, c, now=NYTTAAR + timedelta(minutes=5))
    januar = _run_update(coord_module, c, now=NYTTAAR + timedelta(minutes=10))
    assert januar["monthly_stromstotte_kr"] == pytest.approx(0.9338)
    assert januar["norgespris"] is None


def test_bekreftelse_etter_omstart_og_avbestilling(coord_module, lagring, prissats):
    prissats[2027] = 0.60
    entry = _make_entry()
    before = _forbruk(coord_module, _lag(coord_module, entry))
    key = f"stromkalkulator_{entry.entry_id}"
    assert lagring[key]["norgespris_januargrunnlag"]

    # Lagringsvinduet er passert. En ny instans for samme entry leser knaggen.
    _avtale(entry)
    for _ in range(2):
        after = _run_update(coord_module, _lag(coord_module, entry, BEKREFTET), now=BEKREFTET)
        assert after["monthly_accumulated_cost_strom_kr"] == 0.75
        assert after["monthly_stromstotte_kr"] == 0.0
        assert after["monthly_norgespris_compensation_kr"] == -1.25
        assert after["monthly_consumption_total_kwh"] == 1.0
        assert (
            after["monthly_accumulated_cost_energiledd_kr"]
            == before["monthly_accumulated_cost_energiledd_kr"]
        )
        assert after["norgespris_januargrunnlag"]["mangler_timer"] > 0

    _avtale(entry, None)
    after = _run_update(coord_module, _lag(coord_module, entry, BEKREFTET), now=BEKREFTET)
    assert after["monthly_accumulated_cost_strom_kr"] == before["monthly_accumulated_cost_strom_kr"]
    assert after["monthly_stromstotte_kr"] == before["monthly_stromstotte_kr"]
    assert after["monthly_norgespris_diff_kr"] == before["monthly_norgespris_diff_kr"]


def test_arkivert_januar_korrigeres_i_februar(coord_module, lagring, prissats):
    prissats[2027] = 0.60
    entry = _make_entry()
    c = _lag(coord_module, entry)
    _forbruk(coord_module, c)
    before = _run_update(coord_module, c, now=FEBRUAR)
    _avtale(entry)
    for _ in range(2):
        result = _run_update(coord_module, _lag(coord_module, entry, FEBRUAR), now=FEBRUAR)
        assert result["current_month"] == "2027-02"
        assert result["monthly_consumption_total_kwh"] == 0.0
        assert result["previous_month_consumption_total_kwh"] == 1.0
        assert result["previous_month_stromstotte_kr"] == 0.0
        assert result["previous_month_norgespris_compensation_kr"] == -1.25
        assert result["previous_month_har_norgespris"] is True
        assert result["previous_month_avgifter_kr"] == before["previous_month_avgifter_kr"]
        assert result["previous_month_kapasitetsledd"] == before["previous_month_kapasitetsledd"]
        assert result["previous_month_cost_kr"] == pytest.approx(before["previous_month_cost_kr"] - 0.32)


def test_ukjent_sats_blir_bokfort_etter_oppdatering(coord_module, lagring, prissats):
    entry = _make_entry()
    _avtale(entry)
    before = _forbruk(coord_module, _lag(coord_module, entry, spot=None))
    assert before["har_norgespris"] is True
    assert before["daily_cost_kr"] is None
    assert before["kwh_uten_norgespris_sats"] == 1.0
    assert before["norgespris"] is None
    assert before["norgespris_januargrunnlag"]["kwh_uten_spotpris"] == 1.0

    prissats[2027] = 0.60
    after = _run_update(coord_module, _lag(coord_module, entry, BEKREFTET), now=BEKREFTET)
    assert after["monthly_accumulated_cost_strom_kr"] == 0.75
    assert after["kwh_uten_norgespris_sats"] == 0.0
    assert after["norgespris_januargrunnlag"]["kwh_uten_spotpris"] == 1.0


def test_januargrunnlaget_er_isolert_per_anlegg(coord_module, lagring, prissats):
    prissats[2027] = 0.60
    a = _make_entry(entry_id="a")
    b = _make_entry(entry_id="b")
    _forbruk(coord_module, _lag(coord_module, a))
    _forbruk(coord_module, _lag(coord_module, b))
    _avtale(a)
    korrigert = _run_update(coord_module, _lag(coord_module, a, BEKREFTET), now=BEKREFTET)
    uendret = _run_update(coord_module, _lag(coord_module, b, BEKREFTET), now=BEKREFTET)
    assert korrigert["monthly_accumulated_cost_strom_kr"] == 0.75
    assert uendret["monthly_accumulated_cost_strom_kr"] == 1.0662


def test_bekreftet_start_midti_apen_time(coord_module, lagring, prissats):
    prissats[2027] = 0.60
    start = datetime(2027, 1, 21, 10, tzinfo=OSLO)
    entry = _make_entry()
    c = _lag(coord_module, entry, start)
    _forbruk(coord_module, c, start)
    _run_update(coord_module, c, now=start + timedelta(minutes=15))
    before = _run_update(coord_module, c, now=start + timedelta(minutes=20))
    _avtale(entry, start + timedelta(minutes=15))
    c = _lag(coord_module, entry, start + timedelta(minutes=20))
    after = _run_update(coord_module, c, now=start + timedelta(minutes=20))

    assert after["monthly_consumption_total_kwh"] == 2.0
    assert after["monthly_accumulated_cost_energiledd_kr"] == before["monthly_accumulated_cost_energiledd_kr"]
    assert after["monthly_accumulated_cost_strom_kr"] == pytest.approx(1.5 * 1.06625 + 0.5 * 0.75, abs=0.0001)
    assert after["monthly_norgespris_compensation_kr"] == pytest.approx(-0.62, abs=0.01)
