"""Prisdekning og fakturabeløp fra ett avregningstidspunkt."""

from __future__ import annotations

from math import isfinite
from typing import Any


def lukkede_prishull(data: dict[str, Any]) -> tuple[float, float]:
    """Trekk fra åpne timer i samme måned. Prøver kan fortsatt komme inn."""
    uten = data["kwh_uten_pris"]
    delvis = data["kwh_delvis_pris"]
    for time in data["avregning_grunnlag"]["intervaller"]:
        if not time["apen"] or time["lokal_maned"] != data["current_month"]:
            continue
        pris = time["pris"]
        if not pris or not pris["pris_prover"]:
            uten -= time["kwh"]
        elif pris["pris_prover"] < pris["pris_prover_ventet"]:
            delvis -= time["kwh"]
    # Fjern avrundingsstøy fra bokens løpende summer.
    return max(0.0, round(uten, 9)), max(0.0, round(delvis, 9))


def full_dekning(kvalitet: dict[str, Any]) -> bool:
    """Alle avsluttede timer må være bokført med kjent måle- og prisdekning."""
    return (
        (kvalitet.get("paagaaende") is True or kvalitet.get("sluttmaaling") is True)
        and kvalitet.get("timer_i_maaneden") is not None
        and kvalitet.get("bokforte_intervaller") == kvalitet["timer_i_maaneden"]
        and (kvalitet["timer_i_maaneden"] > 0 or kvalitet.get("forbruk_i_aapen_time", False))
        and kvalitet.get("avregning_ufullstendig") is False
        and kvalitet.get("avvist_kwh") == 0
        and kvalitet.get("kwh_uten_pris") == 0
        and kvalitet.get("kwh_delvis_pris") == 0
    )


def fakturakompensasjon(
    belop: float | None,
    forbruk: float | None,
    kvalitet: dict[str, Any],
    *,
    byttet: bool,
    sen_start: bool,
    mva_endret: bool = False,
) -> tuple[float | None, str]:
    """En hypotetisk sum eller et manglende grunnlag kan aldri bekrefte null."""
    if byttet:
        # Eldre summer kan inneholde hypotetiske bidrag fra før avtalestart.
        return None, "avtalebytte"
    uten = kvalitet.get("kwh_uten_pris")
    if belop is None or uten is None or forbruk is None or (uten > 0 and forbruk - uten < 0.0005):
        return None, "ukjent"
    if sen_start or mva_endret or not full_dekning(kvalitet):
        return (belop, "delvis") if forbruk > 0 else (None, "ukjent")
    return belop, "komplett"


def sammenligning(data: dict[str, Any]) -> dict[str, Any]:
    """Sammenlign bare perioder der differansen gjelder samme ordning og forbruk."""
    total = data["monthly_consumption_total_kwh"]
    uten = data["kwh_uten_pris"]
    if total <= 0:
        return {"status": "venter"}
    if uten > 0 and total - uten < 0.0005:
        return {"status": "uten_pris"}
    if data["byttet_i_maaneden"]:
        return {"status": "avtalebytte"}
    if data["spotpris_mva_endret"]:
        return {"status": "mva_endret"}
    diff = data["besparelse"]
    valgt = data["kraftkostnad"]
    if (
        not data["norgespris_sats_kjent"]
        or not data["stromstotte_sats_kjent"]
        or diff is None
        or not isfinite(diff)
        or valgt is None
        or not isfinite(valgt)
    ):
        return {"status": "ukjent"}
    if data["avregning_ufullstendig"] or data["avregning_avvist_kwh"] > 0:
        return {"status": "ufullstendig"}

    # Positiv differanse betyr at den valgte ordningen var billigst.
    aktiv = data["har_norgespris"]
    billigst = "likt" if diff == 0 else "norgespris" if (diff > 0) == aktiv else "spot"
    alternativ = round(valgt + diff, 4)
    timer = data["avsluttede_timer"]
    resultat = {
        "billigst": billigst,
        "kwh": total - uten,
        "registrert_periode": data["opprettet_i_maaneden"]
        or timer is None
        or data["bokforte_timer"] != timer,
    }
    if uten > 0:
        # Differansen utelater timer uten pris. Fast Norgespris kan fortsatt
        # inngå i kraftkostnaden for de samme timene.
        return {**resultat, "status": "utelatt_forbruk", "norgespris": None, "spot": None}
    status = "beregnet"
    if data["lukket_delvis_pris"] > 0:
        status = "delvis_pris"
    elif data["kwh_delvis_pris"] > 0:
        status = "aapen_time"
    return {
        **resultat,
        "status": status,
        "norgespris": valgt if aktiv else alternativ,
        "spot": alternativ if aktiv else valgt,
    }
