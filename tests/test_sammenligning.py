"""Panelet skal skille mellom manglende, foreløpige og sammenlignbare beløp."""

import pytest
from stromkalkulator.panelgrunnlag import sammenligning

GRUNNLAG = {
    "monthly_consumption_total_kwh": 5,
    "kwh_uten_pris": 0,
    "kwh_delvis_pris": 0,
    "lukket_delvis_pris": 0,
    "byttet_i_maaneden": False,
    "spotpris_mva_endret": None,
    "besparelse": 1.23,
    "kraftkostnad": 2.50,
    "har_norgespris": True,
    "norgespris_sats_kjent": True,
    "stromstotte_sats_kjent": True,
    "avregning_ufullstendig": False,
    "avregning_avvist_kwh": 0,
    "avsluttede_timer": 4,
    "bokforte_timer": 4,
    "opprettet_i_maaneden": False,
}


@pytest.mark.parametrize(
    ("endring", "status"),
    [
        ({"monthly_consumption_total_kwh": 0}, "venter"),
        ({"kwh_uten_pris": 4.99999}, "uten_pris"),
        ({"byttet_i_maaneden": True, "besparelse": 0}, "avtalebytte"),
        ({"spotpris_mva_endret": "2026-06-02T00:00:00+02:00"}, "mva_endret"),
        ({"besparelse": None}, "ukjent"),
        ({"kraftkostnad": None}, "ukjent"),
        ({"kraftkostnad": float("inf")}, "ukjent"),
        ({"norgespris_sats_kjent": False}, "ukjent"),
        ({"stromstotte_sats_kjent": False}, "ukjent"),
        ({"avregning_ufullstendig": True}, "ufullstendig"),
        ({"avregning_avvist_kwh": 0.1}, "ufullstendig"),
    ],
)
def test_uten_sammenligningsgrunnlag(endring, status):
    assert sammenligning({**GRUNNLAG, **endring}) == {"status": status}


@pytest.mark.parametrize(
    ("aktiv", "diff", "billigst", "norgespris", "spot"),
    [
        (True, 1.23, "norgespris", 2.50, 3.73),
        (True, -1.23, "spot", 2.50, 1.27),
        (False, 1.23, "spot", 3.73, 2.50),
        (False, -1.23, "norgespris", 1.27, 2.50),
        (False, 0, "likt", 2.50, 2.50),
    ],
)
def test_valgt_ordning_og_alternativ(aktiv, diff, billigst, norgespris, spot):
    assert sammenligning({**GRUNNLAG, "har_norgespris": aktiv, "besparelse": diff}) == {
        "status": "beregnet",
        "billigst": billigst,
        "norgespris": norgespris,
        "spot": spot,
        "kwh": 5,
        "registrert_periode": False,
    }


@pytest.mark.parametrize(
    "avvik", [{"bokforte_timer": 3}, {"avsluttede_timer": None}, {"opprettet_i_maaneden": True}]
)
def test_kun_registrert_forbruk(avvik):
    assert sammenligning({**GRUNNLAG, **avvik})["registrert_periode"]


def test_prishull_gjelder_kun_forbruk_med_pris():
    d = sammenligning({**GRUNNLAG, "kwh_uten_pris": 0.8})
    assert d["status"] == "utelatt_forbruk"
    assert d["kwh"] == 4.2
    assert d["billigst"] == "norgespris"
    assert d["norgespris"] is d["spot"] is None


def test_midlertidig_null_er_foreloepig_til_siste_kvarter():
    data = {**GRUNNLAG, "besparelse": 0, "kwh_delvis_pris": 1}
    assert sammenligning(data)["status"] == "aapen_time"
    assert sammenligning({**data, "lukket_delvis_pris": 1})["status"] == "delvis_pris"
