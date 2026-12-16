"""Felles priser og beløp fra én coordinator-oppdatering, uten HA-entiteter eller egen klokke."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, cast

from .avregning import OSLO
from .kostnad import andel_for_maanedsestimat

if TYPE_CHECKING:
    from datetime import datetime

Data = Mapping[str, Any]


def tall(data: Data, noekkel: str) -> float:
    """Numerisk verdi med null som standard for manglende ledd i eldre lagringsfiler."""
    verdi = data.get(noekkel)
    return float(verdi) if isinstance(verdi, (int, float)) and not isinstance(verdi, bool) else 0.0


def spotavhengig(data: Data | None, noekkel: str, *, spotfri: bool = False) -> float | None:
    """Uten gyldig spot kan bare en uavhengig pris vises, f.eks. Norgespris under taket."""
    if not data or (not spotfri and not data.get("spot_price_valid", True)):
        return None
    return cast("float | None", data.get(noekkel))


def fastpris_aktiv(data: Data | None) -> bool:
    return bool(data and data.get("har_norgespris") and not data.get("norgespris_over_tak"))


def pris_naa(data: Data | None) -> float | None:
    return spotavhengig(data, "strompris_per_kwh_etter_stotte", spotfri=fastpris_aktiv(data))


def norgespris_naa(data: Data | None) -> float | None:
    return spotavhengig(data, "strompris_norgespris", spotfri=not (data and data.get("norgespris_over_tak")))


def fastledd(data: Data | None) -> float | int | None:
    if not data or data.get("fastledd_mangler_sikringsvalg") or data.get("fastledd_ukjent"):
        return None
    return cast("float | int | None", data.get("kapasitetsledd"))


def bokfort_nettleie(data: Data) -> float:
    """Energileddet inkluderer avgifter. Fastleddet er andelen som er påløpt i perioden."""
    return tall(data, "monthly_accumulated_cost_energiledd_kr") + tall(
        data, "monthly_accumulated_cost_kapasitetsledd_kr"
    )


def nettleie_etter_stotte(data: Data | None) -> float | None:
    if not data or data.get("fastledd_ukjent") or data.get("monthly_stromstotte_kr", 0) is None:
        return None
    return round(bokfort_nettleie(data) - tall(data, "monthly_stromstotte_kr"), 2)


def nettleieposter(data: Data) -> dict[str, Any]:
    return {
        "energiledd_dag_kr": round(tall(data, "monthly_energiledd_dag_kr"), 2),
        "energiledd_natt_kr": round(tall(data, "monthly_energiledd_natt_kr"), 2),
        "avgifter_kr": round(tall(data, "monthly_avgifter_kr"), 2),
        "kapasitetsledd_kr": None
        if data.get("fastledd_ukjent")
        else round(tall(data, "monthly_accumulated_cost_kapasitetsledd_kr"), 2),
    }


def forrige_poster(data: Data) -> dict[str, Any]:
    """Kjente nettleieposter kan vises selv når strømstøtten er ukjent."""
    if not data.get("previous_month_fastledd_grunnlag_bekreftet", True):
        return {"fastledd_grunnlag_bekreftet": False}
    if data.get("previous_month_name") and not data.get("previous_month_bokforte_kroner", False):
        return {"bokforte_kroner": False}
    stotte = data.get("previous_month_stromstotte_kr")
    return {
        "energiledd_dag_kr": round(tall(data, "previous_month_energiledd_dag_kr"), 2),
        "energiledd_natt_kr": round(tall(data, "previous_month_energiledd_natt_kr"), 2),
        "avgifter_kr": round(tall(data, "previous_month_avgifter_kr"), 2),
        "stromstotte_kr": round(stotte, 2) if stotte is not None else None,
        "kapasitetsledd_kr": data.get("previous_month_kapasitetsledd", 0),
        "bokforte_kroner": True,
        "fastledd_grunnlag_bekreftet": True,
    }


def forrige_nettleie(data: Data | None) -> float | None:
    """Rund den bokførte summen, ikke enkeltpostene. Eldre kWh uten kroner er utilstrekkelig."""
    if not data or not data.get("previous_month_fastledd_grunnlag_bekreftet", True):
        return None
    if data.get("previous_month_name") and not data.get("previous_month_bokforte_kroner", False):
        return None
    if data.get("previous_month_stromstotte_kr") is None:
        return None
    return round(
        tall(data, "previous_month_energiledd_dag_kr")
        + tall(data, "previous_month_energiledd_natt_kr")
        + tall(data, "previous_month_avgifter_kr")
        + tall(data, "previous_month_kapasitetsledd")
        - tall(data, "previous_month_stromstotte_kr"),
        2,
    )


def kraftkostnad(data: Data) -> float | None:
    if tall(data, "kwh_uten_norgespris_sats"):
        return None
    return cast("float | None", data.get("monthly_accumulated_cost_strom_kr"))


def akkumulert_kostnad(data: Data | None) -> float | None:
    if not data or data.get("fastledd_ukjent") or tall(data, "kwh_uten_norgespris_sats"):
        return None
    return cast("float | None", data.get("monthly_accumulated_cost_kr"))


def besparelse(data: Data | None) -> float | None:
    if not data or not data.get("norgespris_sats_kjent", True):
        return None
    return cast("float | None", data.get("monthly_norgespris_diff_kr"))


def kompensasjon(data: Data | None, *, forrige: bool = False) -> float | None:
    if not data or not data.get(
        "previous_month_norgespris_sats_kjent" if forrige else "norgespris_sats_kjent", True
    ):
        return None
    key = "previous_month_norgespris_compensation_kr" if forrige else "monthly_norgespris_compensation_kr"
    return cast("float | None", data.get(key))


def estimert_maanedskostnad(data: Data, oppdatert: datetime) -> float | None:
    """Estimer energiledd minus støtte med tidspunktet for bokføringen og legg til fullt fastledd."""
    if data.get("fastledd_ukjent") or data.get("monthly_stromstotte_kr", 0) is None:
        return None
    if oppdatert.tzinfo is None:
        oppdatert = oppdatert.replace(tzinfo=OSLO)
    variabel = tall(data, "monthly_accumulated_cost_energiledd_kr") - tall(data, "monthly_stromstotte_kr")
    return round(variabel / andel_for_maanedsestimat(oppdatert) + tall(data, "kapasitetsledd"), 0)
