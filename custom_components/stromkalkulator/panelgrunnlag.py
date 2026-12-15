"""Prisdekning og fakturabeløp fra ett avregningstidspunkt."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from datetime import datetime


def byttet_etter_oppsett(avtale: datetime | None, maaned: datetime, opprettet: datetime | None) -> bool:
    """En avtale som gjaldt ved oppsettet gir ingen blanding av ordninger."""
    if avtale is None or avtale <= maaned:
        return False
    return opprettet is None or avtale.timestamp() > opprettet.timestamp()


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
    belop: float | None, forbruk: float | None, kvalitet: dict[str, Any], *, byttet: bool, sen_start: bool
) -> tuple[float | None, str]:
    """En hypotetisk sum eller et manglende grunnlag kan aldri bekrefte null."""
    if byttet:
        # Eldre summer kan inneholde hypotetiske bidrag fra før avtalestart.
        return None, "avtalebytte"
    uten = kvalitet.get("kwh_uten_pris")
    if belop is None or uten is None or forbruk is None or (uten > 0 and forbruk - uten < 0.0005):
        return None, "ukjent"
    if sen_start or not full_dekning(kvalitet):
        return (belop, "delvis") if forbruk > 0 else (None, "ukjent")
    return belop, "komplett"
