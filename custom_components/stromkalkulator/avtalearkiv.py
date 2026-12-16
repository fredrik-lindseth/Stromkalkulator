"""Les lagret avtalehistorikk og kontroller eldre månedsbeløp uten Home Assistant.

I eldre filer mangler både timegrunnlag og avtalehistorikk. En eldre
oppsettstime kan rettes når samtlige gamle beløp lar seg gjenskape.
En skadet nyere fil gir ukjent resultat uten slik rekonstruksjon.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from .const import get_norgespris_inkl_mva_ved, get_norgespris_max_kwh
from .norgespris_etterberegning import Avtalegrunnlag, Kraftpost, kraftdeler, med_avtale

if TYPE_CHECKING:
    from .avregning import AvregnetIntervall
    from .kostnad import Kroner, Satser


def endelig_tall(verdi: object) -> float | None:
    """Et endelig tall, eller None. En bool er ikke et tall i lagringen."""
    if isinstance(verdi, bool) or not isinstance(verdi, (int, float)):
        return None
    tall = float(verdi)
    return tall if math.isfinite(tall) else None


def _eldre_kraftkostnad(data: dict[str, Any], aktiv: bool) -> float | None:
    """Forrige måned har bare en totalsum med nettleie og kraft."""
    if aktiv:
        return endelig_tall(data.get("monthly_accumulated_cost_strom"))
    belop = endelig_tall(data.get("previous_month_cost"))
    if belop is None or data.get("previous_month_bokforte_kroner") is not True:
        return None
    for ledd in ("kapasitetsledd", "energiledd_dag_kr", "energiledd_natt_kr", "avgifter_kr"):
        kr = endelig_tall(data.get(f"previous_month_{ledd}"))
        if kr is None:
            return None
        belop -= kr
    return belop


def les_avtalegrunnlag(
    data: dict[str, Any],
    maned: str,
    total: float,
    *,
    aktiv: bool,
    valgt: datetime | None,
    avgiftssone: str,
    boligtype: str,
) -> Avtalegrunnlag:
    arkiv = data.get("avtalegrunnlag")
    if isinstance(arkiv, dict):
        try:
            return Avtalegrunnlag.fra_lagring(arkiv[maned], maned)
        except (ValueError, TypeError, KeyError, OverflowError, OSError):
            pass
    grunnlag = Avtalegrunnlag(maned, valgt)
    if total <= 0:
        return grunnlag
    prefiks = "monthly" if aktiv else "previous_month"
    sats = get_norgespris_inkl_mva_ved(avgiftssone, date.fromisoformat(f"{maned}-01"))
    stotte = endelig_tall(data.get("monthly_stromstotte" if aktiv else "previous_month_stromstotte_kr"))
    grunnlag.ukjent = (
        "avtalegrunnlag" in data
        or sats is None
        or stotte is None
        or total > get_norgespris_max_kwh(boligtype)
        or not grunnlag.stemmer_med_eldre_belop(
            stotte,
            endelig_tall(data.get(f"{prefiks}_norgespris_compensation")),
            endelig_tall(data.get(f"{prefiks}_norgespris_diff")),
            kraft=_eldre_kraftkostnad(data, aktiv),
            fastpris=total * sats,
        )
    )
    return grunnlag


def korrigert_oppsettstime(
    time: AvregnetIntervall,
    satser: Satser,
    *,
    start: datetime,
    fra: datetime,
    til: datetime,
    bokfort: Kroner,
    dagskostnad: float,
) -> tuple[Kraftpost, Kroner] | None:
    """Godta nytt målevindu bare når hele den gamle fordelingen stemmer."""
    if satser.norgespris_inkl_mva is None:
        return None
    gammel = med_avtale(replace(time, observert_til=til), satser, 0, start)
    if any(
        abs(a - b) > 1e-6
        for a, b in (
            (gammel.strom_kr, bokfort.strom_kr),
            (gammel.stromstotte_kr, bokfort.stromstotte_kr),
            (gammel.norgespris_kompensasjon_kr, bokfort.norgespris_kompensasjon_kr),
            (gammel.norgespris_differanse_kr, bokfort.norgespris_differanse_kr),
            (gammel.energi_kr, dagskostnad),
        )
    ):
        return None
    korrigert = replace(time, observert_fra=fra, observert_til=til)
    ny = med_avtale(korrigert, satser, 0, start)
    return Kraftpost.fra_intervall(korrigert, satser, ny), kraftdeler(ny - gammel)
