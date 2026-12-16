"""Priser for én ekstra kWh ved dagens tariff og månedens forbruk."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .const import (
    get_enova_avgift_ved,
    get_forbruksavgift_ved,
    get_mva_sats_ved,
    get_norgespris_inkl_mva_ved,
    get_norgespris_max_kwh,
    get_stromstotte_max_kwh,
    get_stromstotte_terskel_ved,
)
from .kostnad import stromstotte_per_kwh

if TYPE_CHECKING:
    from datetime import date


@dataclass(frozen=True, slots=True)
class Visningspris:
    """Uavrundede priser i kr/kWh. Energileddet inneholder allerede avgiftene."""

    spotpris: float
    energiledd: float
    fastledd_per_kwh: float
    forbruksavgift_inkl_mva: float
    enova_inkl_mva: float
    stromstotte_terskel: float
    stromstotte: float
    stromstotte_tak_naadd: bool
    stromstotte_gjenstaaende: float
    spotpris_etter_stotte: float
    har_norgespris: bool
    norgespris: float | None
    norgespris_over_tak: bool
    strompris_norgespris: float | None
    total_pris_norgespris: float | None
    strompris_per_kwh: float | None
    strompris_per_kwh_etter_stotte: float | None
    total_uten_stotte: float | None
    total: float | None
    kroner_spart_per_kwh: float | None

    def med_nettleie(self, leverandorpris: float | None) -> float | None:
        """Legg nettleien til en eventuell separat pris fra strømleverandøren."""
        if leverandorpris is None:
            return None
        return leverandorpris + self.energiledd + self.fastledd_per_kwh


def beregn_visningspris(
    *,
    dato: date,
    avgiftssone: str,
    boligtype: str,
    spotpris: float,
    energiledd: float,
    fastledd_kr_mnd: float,
    forbruk_kwh: float,
    har_norgespris: bool,
) -> Visningspris:
    """Beregn nåpris og alternativ med samme forbruk og nettleie.

    Spotprisen er allerede omregnet til inkl. mva. Coordinatoren holder
    styr på om den er fersk, bufret eller utilgjengelig.
    """
    terskel = get_stromstotte_terskel_ved(avgiftssone, dato)
    tak = get_stromstotte_max_kwh(boligtype)
    tak_naadd = tak == 0 or forbruk_kwh >= tak
    # Også en kunde med Norgespris trenger støttebeløpet for sammenligningen.
    stotte = 0.0 if tak_naadd else stromstotte_per_kwh(spotpris, terskel)
    etter_stotte = spotpris - stotte
    norgespris = get_norgespris_inkl_mva_ved(avgiftssone, dato)
    over_tak = forbruk_kwh >= get_norgespris_max_kwh(boligtype)
    kraft_norgespris = spotpris if over_tak else norgespris

    # Energy Dashboard trenger én visningssats per kWh. Bokføringen
    # bruker periodebeløpet direkte, også i måneder med sommertidsskifte.
    dager = monthrange(dato.year, dato.month)[1]
    fastledd = (fastledd_kr_mnd / dager) / 24
    mva_faktor = 1 + get_mva_sats_ved(avgiftssone, dato)
    med_norgespris = None if kraft_norgespris is None else kraft_norgespris + energiledd
    total_norgespris = None if med_norgespris is None else med_norgespris + fastledd
    total_spot = etter_stotte + energiledd + fastledd
    total = total_norgespris if har_norgespris else total_spot
    alternativ = total_spot if har_norgespris else total_norgespris

    return Visningspris(
        spotpris=spotpris,
        energiledd=energiledd,
        fastledd_per_kwh=fastledd,
        forbruksavgift_inkl_mva=get_forbruksavgift_ved(avgiftssone, dato) * mva_faktor,
        enova_inkl_mva=get_enova_avgift_ved(dato) * mva_faktor,
        stromstotte_terskel=terskel,
        stromstotte=stotte,
        stromstotte_tak_naadd=tak_naadd,
        stromstotte_gjenstaaende=max(0.0, tak - forbruk_kwh),
        spotpris_etter_stotte=etter_stotte,
        har_norgespris=har_norgespris,
        norgespris=norgespris,
        norgespris_over_tak=over_tak,
        strompris_norgespris=kraft_norgespris,
        total_pris_norgespris=total_norgespris,
        strompris_per_kwh=med_norgespris if har_norgespris else spotpris + energiledd,
        strompris_per_kwh_etter_stotte=med_norgespris if har_norgespris else etter_stotte + energiledd,
        total_uten_stotte=total_norgespris if har_norgespris else spotpris + energiledd + fastledd,
        total=total,
        kroner_spart_per_kwh=None if alternativ is None or total is None else alternativ - total,
    )
