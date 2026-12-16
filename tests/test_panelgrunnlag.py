"""Fakturabeløp skal gjenspeile både pris- og måledekning."""

import pytest
from stromkalkulator.panelgrunnlag import fakturakompensasjon, full_dekning, lukkede_prishull

KVALITET = {
    "sluttmaaling": True,
    "timer_i_maaneden": 720,
    "bokforte_intervaller": 720,
    "avvist_kwh": 0,
    "avregning_ufullstendig": False,
    "kwh_uten_pris": 0,
    "kwh_delvis_pris": 0,
}


@pytest.mark.parametrize(
    ("endringer", "belop", "ventet"),
    [
        ({}, 0, (0, "komplett")),
        ({}, -15, (-15, "komplett")),
        ({"kwh_uten_pris": 6}, 0, (None, "ukjent")),
        ({"kwh_uten_pris": 5.99999}, 0, (None, "ukjent")),
        ({"kwh_uten_pris": 0.833}, -15, (-15, "delvis")),
        ({"kwh_delvis_pris": 1}, 0, (0, "delvis")),
        ({"bokforte_intervaller": 719}, 12, (12, "delvis")),
        ({"sluttmaaling": False}, 12, (12, "delvis")),
        ({"sluttmaaling": None}, 12, (12, "delvis")),
        ({"avvist_kwh": 3}, 1, (1, "delvis")),
        ({"avregning_ufullstendig": True}, 1, (1, "delvis")),
        ({"kwh_uten_pris": None}, -1, (None, "ukjent")),
        ({}, None, (None, "ukjent")),
    ],
)
def test_fakturakompensasjon(endringer, belop, ventet):
    kvalitet = {**KVALITET, **endringer}
    assert fakturakompensasjon(belop, 6, kvalitet, byttet=False, sen_start=False) == ventet


def test_aapen_time_skjuler_ikke_tidligere_hull():
    time = {
        "lokal_maned": "2026-06",
        "apen": True,
        "kwh": 0.45,
        "pris": {"pris_prover": 2, "pris_prover_ventet": 4},
    }
    data = {
        "current_month": "2026-06",
        "kwh_uten_pris": 1.45,
        "kwh_delvis_pris": 1.45,
        "avregning_grunnlag": {"intervaller": [time, {**time, "apen": False}]},
    }
    assert lukkede_prishull(data) == (1.45, 1)
    time["pris"] = None
    assert lukkede_prishull(data) == (1, 1.45)
    assert full_dekning(KVALITET)
    assert not full_dekning({k: v for k, v in KVALITET.items() if k != "sluttmaaling"})
    assert not full_dekning({})
