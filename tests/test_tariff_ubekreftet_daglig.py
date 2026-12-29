"""Varselet om ubekreftet tariff følger versjonen som gjelder i dag, også uten omstart.

En tariffversjon tar over ved midnatt på datoen sin. Står Home Assistant i
måneder uten omstart, var oppstarten og innstillingene de eneste stedene
varselet ble vurdert, så en ny versjon med andre satser enn de entryet har
lagret kom og gikk uten at brukeren ble spurt. Den daglige vakten vurderer
derfor varselet mot dagens dato, som den gjør med sikringsvalget.

Nettselskapet er oppdiktet, med en versjon fra 1. mars 2027. Tallene er valgt
for prøven og sier ingenting om hva noe nettselskap tar. Hvert utfall prøves i
begge retninger.
"""

from __future__ import annotations

import importlib
from datetime import datetime
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest

from tests.conftest import _make_entry

OSLO = ZoneInfo("Europe/Oslo")
ENTRY_ID = "01JTARIFFAAAAAAAAAAAAAAAAA"
DSO_ID = "testnett_tariff"

GAMMEL_DAG, GAMMEL_NATT = 0.30, 0.15
NY_DAG, NY_NATT = 0.40, 0.25

FOER = datetime(2027, 2, 28, 0, 5, tzinfo=OSLO)
ETTER = datetime(2027, 3, 1, 0, 5, tzinfo=OSLO)

_TRINN = [(2, 100), (5, 200), (float("inf"), 500)]


@pytest.fixture
def testnett(monkeypatch):
    from stromkalkulator.dso import DSO_LIST

    monkeypatch.setitem(
        DSO_LIST,
        DSO_ID,
        {
            "name": "Testnett",
            "prisomrade": "NO5",
            "supported": True,
            "url": "https://example.invalid/prisliste",
            "energiledd_dag_eks_mva": GAMMEL_DAG,
            "energiledd_natt_eks_mva": GAMMEL_NATT,
            "kapasitetstrinn": _TRINN,
            "tariffversjoner": [
                {
                    "gyldig_fra": "2027-03-01",
                    "kilde": "https://example.invalid/prisliste-2027",
                    "kontrollert": "2026-12-01",
                    "energiledd_dag_eks_mva": NY_DAG,
                    "energiledd_natt_eks_mva": NY_NATT,
                    "kapasitetstrinn": _TRINN,
                }
            ],
        },
    )


@pytest.fixture
def init_module(monkeypatch, testnett):
    """Last __init__ på nytt med rene ir-mocker, som i test_satsvakt.

    Klokken HA ville gitt, står fast før versjonsskiftet. Vakten får sitt eget
    tidspunkt, og bare det skal avgjøre hvilken versjon som gjelder.
    """
    import stromkalkulator.__init__ as init_mod

    importlib.reload(init_mod)
    init_mod.ir.async_create_issue.reset_mock()
    init_mod.ir.async_delete_issue.reset_mock()
    init_mod.ir.async_get.return_value.async_get_issue.return_value = None
    monkeypatch.setattr(init_mod.dt_util, "now", lambda: datetime(2027, 1, 15, 12, tzinfo=OSLO))
    return init_mod


def _hass(entries):
    hass = MagicMock()
    hass.data = {}
    hass.config_entries.async_entries = MagicMock(return_value=list(entries))
    return hass


def _entry(modus: str, dag: float, natt: float):
    return _make_entry(
        entry_id=ENTRY_ID,
        dso_id=DSO_ID,
        extra_data={"tariffmodus": modus, "energiledd_dag": dag, "energiledd_natt": natt},
    )


def _issue_id(init_mod) -> str:
    return f"{init_mod.TARIFF_ISSUE_PREFIX}{ENTRY_ID}"


def _reist(init_mod) -> bool:
    return _issue_id(init_mod) in [call.args[2] for call in init_mod.ir.async_create_issue.call_args_list]


def _slettet(init_mod) -> bool:
    return _issue_id(init_mod) in [call.args[2] for call in init_mod.ir.async_delete_issue.call_args_list]


def test_vakten_reiser_varselet_naar_en_ubekreftet_versjon_tar_over(init_module):
    """Lagret sats lik den gamle versjonen: stille før 1. mars, varsel etter."""
    entry = _entry("legacy_unconfirmed", GAMMEL_DAG, GAMMEL_NATT)

    init_module._sjekk_satsvakt(_hass([entry]), FOER)
    assert not _reist(init_module)
    assert _slettet(init_module)

    init_module.ir.async_create_issue.reset_mock()
    init_module._sjekk_satsvakt(_hass([entry]), ETTER)
    assert _reist(init_module)
    kall = next(
        call
        for call in init_module.ir.async_create_issue.call_args_list
        if call.args[2] == _issue_id(init_module)
    )
    # Katalogtallet i varselet er den nye versjonens, ikke grunnversjonens.
    plassholdere = kall.kwargs["translation_placeholders"]
    forventet = init_module.compute_energiledd_inkl_mva_ved(NY_DAG, "standard", ETTER.date())
    assert plassholdere["katalog_dag"] == init_module._ore(forventet)
    assert kall.kwargs["data"] == {"entry_id": ENTRY_ID}


def test_vakten_fjerner_varselet_naar_versjonen_tar_igjen_satsen(init_module):
    """Motsatt vei: lagret sats lik den nye versjonen forsvinner som avvik 1. mars."""
    entry = _entry("legacy_unconfirmed", NY_DAG, NY_NATT)

    init_module._sjekk_satsvakt(_hass([entry]), FOER)
    assert _reist(init_module)

    init_module.ir.async_create_issue.reset_mock()
    init_module.ir.async_delete_issue.reset_mock()
    init_module._sjekk_satsvakt(_hass([entry]), ETTER)
    assert not _reist(init_module)
    assert _slettet(init_module)


@pytest.mark.parametrize("modus", ["catalog", "manual"])
def test_bekreftet_tariff_gir_ikke_varsel_over_skiftet(init_module, modus):
    """Har brukeren valgt, er det ingenting å spørre om, uansett versjon."""
    entry = _entry(modus, GAMMEL_DAG, GAMMEL_NATT)

    for tidspunkt in (FOER, ETTER):
        init_module._sjekk_satsvakt(_hass([entry]), tidspunkt)
    assert not _reist(init_module)


def test_deaktivert_anlegg_vurderes_ikke(init_module):
    """Et anlegg brukeren har slått av regner ingenting og skal ikke spørres."""
    entry = _entry("legacy_unconfirmed", GAMMEL_DAG, GAMMEL_NATT)
    entry.disabled_by = "user"

    init_module._sjekk_satsvakt(_hass([entry]), ETTER)
    assert not _reist(init_module)
