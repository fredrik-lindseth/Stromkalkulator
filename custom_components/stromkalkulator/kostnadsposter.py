"""Vis bokførte kostnader og forbehold for hver beregning i en periode."""

from __future__ import annotations

from typing import Any

from .avregning import OSLO


def _forbehold(
    d: dict[str, Any], poster: dict[str, Any], *, maalehull: bool, byttet: bool, mva_endret: bool
) -> dict[str, list[str]]:
    """Nettleien før støtte er uavhengig av spot. Fast Norgespris er det bare under taket."""
    maaling = []
    if maalehull:
        maaling.append("maalehull")
    # En eldre måned kan ha kjent forbruk, men mangle kildesplitten.
    if poster["kwh"] is None:
        maaling.append("ukjent")
    elif poster["kwh_estimert"] is not None and poster["kwh_estimert"] > 0:
        maaling.append("estimert")

    pris = []
    if poster["aapen_time"]:
        pris.append("aapen_time")
    if mva_endret:
        pris.append("mva_endret")
    # En åpen time er samme time i dagens og månedens tall.
    for felt, lukket, grunn in (
        ("kwh_uten_pris", "lukket_uten_pris", "mangler_pris"),
        ("kwh_delvis_pris", "lukket_delvis_pris", "delvis_pris"),
    ):
        if poster[felt] is not None and poster[felt] - (d[felt] - d[lukket]) > 1e-9:
            pris.append(grunn)

    nett = maaling.copy()
    if not d["avgifter_sats_kjent"]:
        nett.append("mangler_sats")
    if poster["fastledd_kr"] is None:
        nett.append("mangler_fastledd")

    stotte = maaling + pris
    if not d["stromstotte_sats_kjent"]:
        stotte.append("mangler_sats")
    fast = maaling.copy()
    if not d["norgespris_sats_kjent"]:
        fast.append("mangler_sats")
    if not d["har_norgespris"]:
        kraft = stotte.copy() if d["stromstotte_tak"] else maaling + pris
    elif byttet:
        kraft = list(dict.fromkeys(fast + stotte))
    elif d["norgespris_over_tak"]:
        kraft = fast + pris
    else:
        kraft = fast
    norgespris = fast + pris
    if byttet:
        norgespris.append("avtalebytte")
    if poster["kraft_kr"] is None and "ukjent" not in kraft and not poster["kwh_uten_pris"]:
        kraft.append("ukjent")
    return {"kraft": kraft, "nettleie": nett, "stromstotte": stotte, "norgespris": norgespris}


def kostnadsposter(data: dict[str, Any], d: dict[str, Any], *, dag: bool) -> dict[str, Any]:
    """Bruk periodens egne beløp. Verken støtte eller kompensasjon skal trekkes fra en gang til."""
    rapport = data["avregning_grunnlag"]
    byttet = d["byttet_i_maaneden"]
    if dag:
        grunnlag = rapport.get("dagsposter") or {}
        fra = rapport.get("avtale_fra")
        byttet = byttet and (fra is None or fra.astimezone(OSLO).date().isoformat() == data["current_date"])
        mva = d["dagens_spotpris_mva_endret"]
        maalehull = grunnlag.get("maalehull", False)
        til = grunnlag.get("til")
        time = rapport["oppdatert"].astimezone(OSLO).replace(minute=0, second=0, microsecond=0)
        if grunnlag and ((til is None and time.hour > 0) or (til and til.timestamp() < time.timestamp())):
            maalehull = True
        # Manglende fastledd gjør summen ukjent, men kraften kan fortsatt vises.
        kraft = grunnlag.get("kraft_kr") if data["daily_cost_kr"] is not None else None
        stotte = None if rapport.get("dagens_avtale_ukjent") else grunnlag.get("stromstotte_kr")
        energi = grunnlag.get("energiledd_kr")
        fast = rapport.get("dagens_fastledd")
        total = d["daily_cost_kr"]
        kwh = grunnlag.get("kwh")
        estimert = grunnlag.get("kwh_estimert")
        uten = grunnlag.get("kwh_uten_pris")
        delvis = grunnlag.get("kwh_delvis_pris")
    else:
        mva = d["spotpris_mva_endret"]
        maalehull = (
            d["avregning_ufullstendig"]
            or d["avregning_avvist_kwh"] > 0
            or d["opprettet_i_maaneden"]
            or d["avsluttede_timer"] is None
            or d["bokforte_timer"] != d["avsluttede_timer"]
        )
        kraft = d["kraftkostnad"]
        stotte = d["monthly_stromstotte_kr"]
        energi = data["monthly_accumulated_cost_energiledd_kr"]
        fast = data["monthly_accumulated_cost_kapasitetsledd_kr"]
        total = d["kostnad"]
        kwh = d["monthly_consumption_total_kwh"]
        estimert = rapport.get("kwh_estimert")
        uten, delvis = d["kwh_uten_pris"], d["kwh_delvis_pris"]

    if d["fastledd"] is None:
        fast = total = None
    if (
        uten
        and kwh is not None
        and kwh - uten < 0.0005
        and (not d["har_norgespris"] or byttet or d["norgespris_over_tak"])
    ):
        kraft = total = stotte = None
    aapen = (
        d["kwh_uten_pris"] > d["lukket_uten_pris"] + 1e-9
        or d["kwh_delvis_pris"] > d["lukket_delvis_pris"] + 1e-9
    )
    poster = {
        "kraft_kr": kraft,
        "energiledd_kr": energi,
        "fastledd_kr": fast,
        "nettleie_foer_stotte_kr": energi + fast if energi is not None and fast is not None else None,
        "stromstotte_kr": stotte,
        "total_kr": total,
        "kwh": kwh,
        "kwh_uten_pris": uten,
        "kwh_delvis_pris": delvis,
        "kwh_estimert": estimert,
        "aapen_time": aapen,
    }
    poster["forbehold"] = _forbehold(d, poster, maalehull=maalehull, byttet=byttet, mva_endret=bool(mva))
    return poster


def komplett_kostnad(poster: dict[str, Any]) -> bool:
    """Et anslag fra en effektmåler og en åpen time med løpende priser er normal drift."""
    forbehold = poster["forbehold"]
    if "aapen_time" in forbehold["kraft"] and (poster["kwh_uten_pris"] or 0) > 1e-9:
        return False
    feil = set(forbehold["kraft"] + forbehold["nettleie"]) - {"estimert", "aapen_time"}
    return not feil and poster["total_kr"] is not None
