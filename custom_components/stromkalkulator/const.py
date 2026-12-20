"""Constants for Strømkalkulator integration."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, cast

from .dso import DSO_LIST

__all__ = ["DSO_LIST"]

DOMAIN: Final[str] = "stromkalkulator"

# Config keys
CONF_POWER_SENSOR: Final[str] = "power_sensor"
CONF_SPOT_PRICE_SENSOR: Final[str] = "spot_price_sensor"
CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: Final[str] = "electricity_provider_price_sensor"
# NOTE: The string value remains "tso" for backward compatibility with
# existing Home Assistant config entries stored on disk.
CONF_DSO: Final[str] = "tso"
CONF_ENERGILEDD_DAG: Final[str] = "energiledd_dag"
CONF_ENERGILEDD_NATT: Final[str] = "energiledd_natt"
CONF_AVGIFTSSONE: Final[str] = "avgiftssone"
CONF_KAPASITET_VARSEL_TERSKEL: Final[str] = "kapasitet_varsel_terskel"
CONF_BOLIGTYPE: Final[str] = "boligtype"
CONF_EXPORT_POWER_SENSOR: Final[str] = "export_power_sensor"
CONF_ENERGY_SENSOR: Final[str] = "energy_sensor"
CONF_SPOTPRIS_INKL_MVA: Final[str] = "spotpris_inkl_mva"
# Sikringsstørrelse (overbelastningsvern) for nettselskap som fakturerer
# fastledd etter sikring i stedet for målt effekt. Verdien er `id`-en til en rad
# i DSO-ens `fastledd_sikringstrinn`. Fravær betyr "ikke valgt", og skal aldri
# tolkes som laveste trinn. Se docs/beregninger.md#kapasitetsledd.
CONF_SIKRINGSTRINN: Final[str] = "sikringstrinn"
# Hvor lenge energitelleren kan stå stille før vaktholdet melder den frossen.
# Konfigurerbar fordi en hytte med hovedbryteren av står stille i dagevis helt
# lovlig, mens en bolig som ikke har økt på tre timer er et reelt utfall.
CONF_ENERGI_FROSSEN_TIMER: Final[str] = "energi_frossen_timer"
# Egendefinert nettselskap: brukeren har bekreftet at energiledd-satsen er
# sjekket mot prislisten. Til og med 1.16.0 sto feltet merket "inkl. avgifter" i
# nb og en, mens koden regner det eks. mva og avgifter og legger dem på selv, så
# alle som fulgte teksten la inn en for høy sats. Vi kan ikke se hvem som gjorde
# det, bare be dem sjekke, og flagget er det som gjør at varselet lar seg lukke
# for godt. Se docs/incidents/007-energiledd-label-inkl-avgifter.md.
CONF_EGENDEFINERT_SATSER_BEKREFTET: Final[str] = "egendefinert_satser_bekreftet"
# Egendefinert nettselskap: brukerens egen kapasitetstrinn-tabell, som ett
# tekstfelt på formen "2:155,5:250,10:415" (kW-grense:kr/mnd inkl. mva). Feltet
# finnes bare for Egendefinert, som ikke har noen prisliste vi kan lese.
# Mangler det, er kapasitetsleddet ukjent, ikke null. Se kontrakt §9 og
# docs/incidents/006-kapasitetstrinn-uten-kilde.md.
CONF_EGENDEFINERT_KAPASITETSTRINN: Final[str] = "egendefinert_kapasitetstrinn"
# Rollene der brukeren har bekreftet at en prissensor uten enhet er NOK/kWh.
# Per rolle og ikke ett ja/nei for hele entryet: den som bekreftet spotprisen og
# senere la til en leverandørprissensor uten enhet skal få spørsmålet om den òg.
CONF_PRISENHET_BEKREFTET: Final[str] = "prisenhet_bekreftet"
# DSO-id-en som betyr "ikke i listen, brukeren taster satsene selv".
DSO_EGENDEFINERT: Final[str] = "custom"
# Hvor energiledd-satsene til en entry kommer fra (kontrakt §6).
#
#   catalog             dso.py gjelder, løpende. Ingen sats lagres på entryet.
#   manual              brukerens egne tall gjelder, og skal ikke overskrives.
#   legacy_unconfirmed  entryet har en lagret sats fra før 1.17, og vi vet ikke
#                       om den var et bevisst valg. Katalogen regnes med mens vi
#                       venter på svaret, for det var nettopp den utdaterte
#                       lagrede satsen som var feilen.
CONF_TARIFFMODUS: Final[str] = "tariffmodus"
TARIFFMODUS_CATALOG: Final[str] = "catalog"
TARIFFMODUS_MANUAL: Final[str] = "manual"
TARIFFMODUS_LEGACY: Final[str] = "legacy_unconfirmed"
TARIFFMODUS_ALLE: Final[tuple[str, ...]] = (
    TARIFFMODUS_CATALOG,
    TARIFFMODUS_MANUAL,
    TARIFFMODUS_LEGACY,
)
# Prefiks på repair-issuen som ber brukeren velge mellom katalogen og sin egen
# sats. Ligger her av samme grunn som EGENDEFINERT_ISSUE_PREFIX: __init__.py
# reiser issuen og skal ikke dra inn repairs-plattformen for en streng.
TARIFF_ISSUE_PREFIX: Final[str] = "tariff_ubekreftet_"
# Minste forskjell mellom lagret og katalogført energiledd som skal vekke
# brukeren, i NOK/kWh inkl. mva. Terskelen ligger mellom to kjente tall:
#
#   under den:  støyen fra v1-migreringen, som regnet inkl-mva-satser tilbake
#               til eks. mva og rundet til fem desimaler. En BKK-entry har
#               0,28774 lagret der dso.py sier 0,2877, altså 0,005 øre/kWh.
#   over den:   0,01 øre/kWh, minste kvantum på en norsk prisliste, altså den
#               minste ekte tariffendringen som finnes.
#
# Terskelen er 0,0075 øre/kWh. Den kan ikke settes til nøyaktig 0,01 øre, for
# 0.4614 - 0.4613 er 9.9999e-05 i flyttall og ville falt utenfor et `>= 1e-4`.
TARIFF_AVVIK_TERSKEL: Final[float] = 7.5e-05
# Prefiks på repair-issuen som ber om at satsen sjekkes. Ligger her og ikke i
# repairs.py fordi __init__.py reiser issuen og ikke skal dra inn
# homeassistant.components.repairs bare for en streng.
EGENDEFINERT_ISSUE_PREFIX: Final[str] = "egendefinert_energiledd_"

# Avgiftssoner for forbruksavgift og mva
# Kilde: merverdiavgiftsloven § 6-6 (mva-fritak for Nordland, Troms, Finnmark)
# - standard: Full forbruksavgift + 25% mva (NO1, NO2, NO5, og NO3 utenom Nordland)
# - nord_norge: Samme forbruksavgift som standard (fra 2026) + mva-fritak (Nordland, Troms utenom tiltakssonen)
# - tiltakssone: Forbruksavgift-fritak + mva-fritak (Finnmark + 7 kommuner i Nord-Troms)
AVGIFTSSONE_STANDARD: Final[str] = "standard"
AVGIFTSSONE_NORD_NORGE: Final[str] = "nord_norge"
AVGIFTSSONE_TILTAKSSONE: Final[str] = "tiltakssone"

# Boligtype: bestemmer kWh-tak for strømstøtte og Norgespris
# Kilde: Forskrift om strømstønad (lovdata.no/dokument/SF/forskrift/2025-09-08-1791)
# - Bolig (§ 5): 5000 kWh/mnd strømstøtte, 5000 kWh/mnd Norgespris
# - Fritidsbolig (§ 3): Ingen strømstøtte, 1000 kWh/mnd Norgespris
# - Fritidsbolig fast bosted (§ 11): Samme som bolig (5000 kWh/mnd begge)
BOLIGTYPE_BOLIG: Final[str] = "bolig"
BOLIGTYPE_FRITIDSBOLIG: Final[str] = "fritidsbolig"
BOLIGTYPE_FRITIDSBOLIG_FAST: Final[str] = "fritidsbolig_fast"

BOLIGTYPE_OPTIONS: Final[dict[str, str]] = {
    BOLIGTYPE_BOLIG: "Bolig",
    BOLIGTYPE_FRITIDSBOLIG: "Fritidsbolig",
    BOLIGTYPE_FRITIDSBOLIG_FAST: "Fritidsbolig (fast bosted)",
}

AVGIFTSSONE_OPTIONS: Final[dict[str, str]] = {
    AVGIFTSSONE_STANDARD: "Standard: full avgift + 25% mva",
    AVGIFTSSONE_NORD_NORGE: "Nord-Norge: Nordland, Troms (mva-fritak)",
    AVGIFTSSONE_TILTAKSSONE: "Tiltakssonen: Finnmark/Nord-Troms (avgiftsfritak, mva-fritak)",
}


# Default values (BKK), eks. mva og eks. forbruksavgift/Enova
DEFAULT_ENERGILEDD_DAG: Final[float] = 0.28770  # 35,963 øre/kWh inkl. mva → eks-mva
DEFAULT_ENERGILEDD_NATT: Final[float] = 0.10500  # 13,125 øre/kWh inkl. mva → eks-mva
DEFAULT_DSO: Final[str] = "bkk"
DEFAULT_KAPASITET_VARSEL_TERSKEL: Final[float] = 2.0

# === STRØMSTØTTE ===
# Primærkilde: Forskrift om strømstønad § 5
# https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791
#
# Sekundærkilde: Regjeringens strømtiltak (oppsummering)
# https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/id2900232/
#
# Historikk terskelverdi (eks. mva → inkl. 25% mva):
# - 2021 (des): 70 øre → 87,50 øre, 55% kompensasjon
# - 2022 (jan-aug): 70 øre → 87,50 øre, 80% kompensasjon
# - 2022 (sep) - 2023 (aug): 70 øre → 87,50 øre, 90% (unntak apr-mai 2023: 80%)
# - 2023 (sep-des): 70 øre → 87,50 øre, 90%, time-for-time
# - 2024: 73 øre → 91,25 øre, 90%
# - 2025: 75 øre → 93,75 øre, 90%
# - 2026: 77 øre → 96,25 øre, 90% (GJELDENDE - Forskrift § 5)
#
# Ordningen gjelder til 31. desember 2029 (Forskrift § 2).
# Maks 5000 kWh/mnd per målepunkt (Forskrift § 5).
#
# Terskelen er 77 øre/kWh EKS. mva (Forskrift § 5). mva-kompensasjonen (x1,25)
# legges KUN på der mva faktisk betales. I standard-sonen blir terskelen derfor
# 96,25 øre inkl. mva; i mva-frie soner (nord_norge, tiltakssonen) forblir den
# 77 øre. Spotprisen normaliseres til samme enhet i coordinator (se
# CONF_SPOTPRIS_INKL_MVA og incident 004/005). Default-antagelsen er at
# spotpris-sensoren leverer eks. mva (HA-core nordpool-integrasjon).
STROMSTOTTE_TERSKEL_EKS_MVA: Final[float] = 0.77  # 77 øre/kWh eks. mva (2026)
# STROMSTOTTE_LEVEL er standard-sonens terskel (77 øre x 1,25). Beholdt som
# navngitt konstant; sonebevisst verdi hentes via get_stromstotte_terskel.
STROMSTOTTE_LEVEL: Final[float] = 0.9625  # 77 øre * 1.25 = 96,25 øre inkl. mva (2026, standard)
STROMSTOTTE_RATE: Final[float] = 0.90  # 90% kompensasjon over terskel
STROMSTOTTE_MAX_KWH: Final[int] = 5000  # Maks 5000 kWh/mnd per målepunkt
_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR: Final[dict[int, float]] = {
    2025: 0.75,
    2026: STROMSTOTTE_TERSKEL_EKS_MVA,
    # Fra 1. januar 2027: 79 øre/kWh eks. mva, stønadsgrad 90 prosent og tak på
    # 5000 kWh per måned. Endringsforskrift 15. desember 2026 nr. 2909, § 5:
    # https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2909
    2027: 0.79,
}


def get_stromstotte_terskel(avgiftssone: str) -> float:
    """Returnerer strømstøtte-terskel i NOK/kWh basert på avgiftssone.

    Forskrift § 5: 90 % av spotpris over 77 øre/kWh eks. mva. Terskelen
    sammenlignes mot spotpris normalisert til samme enhet (inkl. mva der mva
    betales, se incident 004). mva-kompensasjonen legges kun på i soner med mva:

    - standard: 77 øre x 1,25 = 96,25 øre inkl. mva
    - nord_norge / tiltakssone: 77 øre (mva-fritak)

    Args:
        avgiftssone: One of 'standard', 'nord_norge', 'tiltakssone'

    Returns:
        Strømstøtte-terskel i NOK/kWh, sonebevisst.
    """
    return STROMSTOTTE_TERSKEL_EKS_MVA * (1 + get_mva_sats(avgiftssone))


def get_stromstotte_terskel_eks_mva_ved(lokal_dato: date) -> float:
    """Terskelen på datoen i Europe/Oslo, med siste verifiserte år som reserve.

    For et år uten oppføring regnes støtten videre med siste verifiserte
    terskel, og `stromstotte_terskel_kjent` sier at den ikke er bekreftet for
    året. Støtten kan da fortsatt følges, med et synlig forbehold, i ukene
    før neste års terskel er lagt inn. Norgespris er annerledes: uten vedtatt
    sats finnes det ingen pris å regne med, så den blir ukjent.
    """
    return _STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR[
        _naermeste_aar(_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR, lokal_dato.year)
    ]


def stromstotte_terskel_kjent(lokal_dato: date) -> bool:
    """Om terskelen for forbruksdatoens år står i tabellen."""
    return lokal_dato.year in _STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR


def get_stromstotte_terskel_ved(avgiftssone: str, lokal_dato: date) -> float:
    """Returnerer datostyrt terskel i NOK/kWh inkl. avgiftssonens mva."""
    return get_stromstotte_terskel_eks_mva_ved(lokal_dato) * (1 + get_mva_sats_ved(avgiftssone, lokal_dato))


# === NORGESPRIS ===
# Kilde: Regjeringens strømtiltak
# https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/id2900232/
#
# Norgespris er en valgfri ordning der husholdninger får strøm til fast pris.
# Gjelder: 1. oktober 2025 - 31. desember 2026
# Pris: 40 øre/kWh eks. mva
# - Sør-Norge (standard): 40 øre + 25% mva = 50 øre/kWh inkl. mva
# - Nord-Norge/Tiltakssonen: 40 øre (mva-fritak)
#
# Grenser:
# - Bolig: 5000 kWh/mnd (støttet)
# - Fritidsbolig: 1000 kWh/mnd
#
# Regler:
# - Norgespris er et alternativ til strømstøtte - kan IKKE kombineres
# - Må velges aktivt hos nettselskapet
# - Bindingstid: Ut kalenderåret, må velges på nytt hvert år
#
NORGESPRIS_EKS_MVA: Final[float] = 0.40  # 40 øre/kWh eks. mva
NORGESPRIS_INKL_MVA_STANDARD: Final[float] = 0.50  # 50 øre inkl. 25% mva (Sør-Norge)
NORGESPRIS_INKL_MVA_NORD: Final[float] = 0.40  # 40 øre (Nord-Norge/Tiltakssonen, mva-fritak)
# Forskrift om Norgespris § 10: https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790/KAPITTEL_3
# Nye år føres opp når referanseprisen er fastsatt.
_NORGESPRIS_EKS_MVA_PER_AAR: Final[dict[int, float]] = {
    2025: NORGESPRIS_EKS_MVA,
    2026: NORGESPRIS_EKS_MVA,
    # Fra 1. januar 2027: 45 øre/kWh eks. mva. Endringsforskrift 15. desember 2026
    # nr. 2868, § 10: https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2868
    2027: 0.45,
}
NORGESPRIS_MAX_KWH_BOLIG: Final[int] = 5000  # Maks 5000 kWh/mnd for bolig
NORGESPRIS_MAX_KWH_FRITID: Final[int] = 1000  # Maks 1000 kWh/mnd for fritidsbolig
# Config key for Norgespris
CONF_HAR_NORGESPRIS: Final[str] = "har_norgespris"

# Referanseår for udaterte katalogoppslag. Satsvakten bruker de daterte oppslagene.
SATSER_GJELDER_AAR: Final[int] = 2026


def get_norgespris_inkl_mva(avgiftssone: str) -> float:
    """Returnerer satsen for 2025 og 2026 inkl. mva basert på avgiftssone.

    Sør-Norge (standard): 40 øre + 25% mva = 50 øre/kWh
    Nord-Norge/Tiltakssonen: 40 øre (mva-fritak)

    Args:
        avgiftssone: One of 'standard', 'nord_norge', 'tiltakssone'

    Returns:
        Norgespris in NOK/kWh inkl. mva
    """
    if avgiftssone in (AVGIFTSSONE_NORD_NORGE, AVGIFTSSONE_TILTAKSSONE):
        return NORGESPRIS_INKL_MVA_NORD
    return NORGESPRIS_INKL_MVA_STANDARD


def get_norgespris_eks_mva_ved(lokal_dato: date) -> float | None:
    """Returnerer vedtatt Norgespris på forbrukets dato i Europe/Oslo."""
    if lokal_dato < date(2025, 10, 1):
        return None
    return _NORGESPRIS_EKS_MVA_PER_AAR.get(lokal_dato.year)


def get_norgespris_inkl_mva_ved(avgiftssone: str, lokal_dato: date) -> float | None:
    """Returnerer vedtatt Norgespris med avgiftssonens mva."""
    sats = get_norgespris_eks_mva_ved(lokal_dato)
    return None if sats is None else sats * (1 + get_mva_sats_ved(avgiftssone, lokal_dato))


def get_norgespris_max_kwh(boligtype: str) -> int:
    """Returnerer maks kWh/mnd for Norgespris basert på boligtype.

    Bolig/Fritidsbolig fast bosted: 5000 kWh/mnd
    Fritidsbolig: 1000 kWh/mnd

    Kilde: regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/
    """
    if boligtype == BOLIGTYPE_FRITIDSBOLIG:
        return NORGESPRIS_MAX_KWH_FRITID
    return NORGESPRIS_MAX_KWH_BOLIG


def get_stromstotte_max_kwh(boligtype: str) -> int:
    """Returnerer maks kWh/mnd for strømstøtte basert på boligtype.

    Bolig/Fritidsbolig fast bosted: 5000 kWh/mnd (Forskrift § 5)
    Fritidsbolig: 0 kWh/mnd (ingen rett på strømstøtte, Forskrift § 3)

    Kilde: lovdata.no/dokument/SF/forskrift/2025-09-08-1791
    """
    if boligtype == BOLIGTYPE_FRITIDSBOLIG:
        return 0
    return STROMSTOTTE_MAX_KWH


# Offentlige avgifter (NOK/kWh eks. mva, oppdateres årlig)
# Kilde: https://www.skatteetaten.no/bedrift-og-organisasjon/avgifter/saravgifter/om/elektrisk-kraft/
#
# Forbruksavgift 2026 (NYTT fra 2026 - forenklet struktur):
# - Alminnelig sats: 7,13 øre/kWh hele året (ingen sesongvariasjon)
# - Redusert sats: 0,60 øre/kWh (industri, bergverk, fjernvarme, skip, næringsvirksomhet i tiltakssonen)
# - Fritak: 0 øre/kWh (husholdninger i tiltakssonen, veksthus, tog, solceller m.m.)
#
# For husholdninger:
# - Sør-Norge (NO1, NO2, NO5): 7,13 øre/kWh (alminnelig sats)
# - Nord-Norge (NO3, NO4): 7,13 øre/kWh (alminnelig sats, samme som Sør-Norge fra 2026)
# - Tiltakssonen (Finnmark + 7 kommuner i Nord-Troms): 0 øre/kWh (fritak)
#
# Enova-avgift: 1,0 øre/kWh (alle regioner, hele året, også i tiltakssonen)
# MVA: 25% i Sør-Norge, fritak for husholdninger i Nord-Norge og tiltakssonen

# 2026: Flat sats hele året, ingen sesongvariasjon
FORBRUKSAVGIFT_ALMINNELIG: Final[float] = 0.0713  # 7,13 øre/kWh eks. mva (husholdninger)
ENOVA_AVGIFT: Final[float] = 0.01  # 1,0 øre/kWh eks. mva (fast, alle regioner inkl. tiltakssonen)
MVA_SATS: Final[float] = 0.25  # 25% mva


@dataclass(frozen=True, slots=True)
class NasjonaleAvgifter:
    """Avgiftssatsene for ett kalenderår, eks. mva der det gjelder.

    `forbruksavgift` er den alminnelige satsen for husholdninger. Fritaket i
    tiltakssonen og mva-fritaket i Nord-Norge ligger i oppslagene under, ikke
    her, for de følger avgiftssonen og ikke året.
    """

    forbruksavgift: float
    enova: float
    mva: float


# Satsene slås opp på forbruksdatoen i Europe/Oslo, ikke på klokken pollen står
# på. Da kan en release med neste års satser installeres i desember uten at
# desemberforbruket regnes med dem. Et år føres opp først når satsene er
# vedtatt. 2025 står ikke her: forbruksavgiften det året hadde egen
# vintersats januar-mars, og en sats per år ville gitt feil tall for de
# månedene.
_NASJONALE_AVGIFTER_PER_AAR: Final[dict[int, NasjonaleAvgifter]] = {
    2026: NasjonaleAvgifter(forbruksavgift=FORBRUKSAVGIFT_ALMINNELIG, enova=ENOVA_AVGIFT, mva=MVA_SATS),
    # Fra 1. januar 2027. Stortingets sak 200450, votering 28972, vedtatt 14. desember 2026.
    # https://data.stortinget.no/eksport/voteringer?sakid=200450
    # Forbruksavgift A XXI § 2 og mva A VI § 2 i vedtatt tekst:
    # https://data.stortinget.no/eksport/voteringsforslag?voteringid=28972
    # Enova-påslag for husholdninger, forskrift om Energifondet § 3:
    # https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377
    2027: NasjonaleAvgifter(forbruksavgift=0.0732, enova=0.01, mva=0.25),
}


def _naermeste_aar(tabell: Mapping[int, object], aar: int) -> int:
    """Året i tabellen som gjelder for `aar`, eller nærmeste kjente.

    Et år etter tabellens siste får siste verifiserte år, et år før tabellens
    første får det første. Om året faktisk står i tabellen, sier
    `_sats_kjent`; reserven er der for at beløpene skal kunne regnes, ikke
    for å late som satsen er bekreftet.
    """
    tidligere = [kjent for kjent in tabell if kjent <= aar]
    return max(tidligere) if tidligere else min(tabell)


def nasjonale_avgifter_ved(lokal_dato: date) -> NasjonaleAvgifter:
    """Avgiftene for forbruksdatoen, med siste verifiserte år som reserve."""
    return _NASJONALE_AVGIFTER_PER_AAR[_naermeste_aar(_NASJONALE_AVGIFTER_PER_AAR, lokal_dato.year)]


def nasjonale_avgifter_kjent(lokal_dato: date) -> bool:
    """Om avgiftene for forbruksdatoens år står i tabellen."""
    return lokal_dato.year in _NASJONALE_AVGIFTER_PER_AAR


def _katalogdato() -> date:
    """Datoen de udaterte oppslagene under regner med.

    Oppsett og reparasjoner viser nettselskapets katalogsats med avgifter, og
    katalogen er verifisert for `SATSER_GJELDER_AAR`. Avregningen bruker aldri
    disse, den slår opp på intervallets egen dato.
    """
    return date(SATSER_GJELDER_AAR, 1, 1)


def get_forbruksavgift_ved(avgiftssone: str, lokal_dato: date) -> float:
    """Forbruksavgift i NOK/kWh eks. mva på datoen. Tiltakssonen har fritak."""
    if avgiftssone == AVGIFTSSONE_TILTAKSSONE:
        return 0.0
    return nasjonale_avgifter_ved(lokal_dato).forbruksavgift


def get_enova_avgift_ved(lokal_dato: date) -> float:
    """Enova-avgift i NOK/kWh eks. mva på datoen. Lik i alle avgiftssoner."""
    return nasjonale_avgifter_ved(lokal_dato).enova


def get_mva_sats_ved(avgiftssone: str, lokal_dato: date) -> float:
    """Mva-satsen på datoen. Nord-Norge og tiltakssonen har fritak for husholdninger."""
    if avgiftssone in (AVGIFTSSONE_NORD_NORGE, AVGIFTSSONE_TILTAKSSONE):
        return 0.0
    return nasjonale_avgifter_ved(lokal_dato).mva


def get_avgifter_inkl_mva_ved(avgiftssone: str, lokal_dato: date) -> float:
    """Forbruksavgift og Enova inkl. mva på datoen, i NOK/kWh."""
    return (get_forbruksavgift_ved(avgiftssone, lokal_dato) + get_enova_avgift_ved(lokal_dato)) * (
        1 + get_mva_sats_ved(avgiftssone, lokal_dato)
    )


def compute_energiledd_inkl_mva_ved(energiledd_eks_mva: float, avgiftssone: str, lokal_dato: date) -> float:
    """Energiledd inkl. forbruksavgift, Enova og mva på datoen.

    DSO-tariffer lagres som ren nettleie. Avgiftene og mva legges på her, med
    satsene for datoen, uten avrunding fra visningen.
    """
    forbruksavgift = get_forbruksavgift_ved(avgiftssone, lokal_dato)
    enova = get_enova_avgift_ved(lokal_dato)
    mva_sats = get_mva_sats_ved(avgiftssone, lokal_dato)
    return (energiledd_eks_mva + forbruksavgift + enova) * (1 + mva_sats)


def get_forbruksavgift(avgiftssone: str) -> float:
    """Forbruksavgift i katalogåret, se `_katalogdato`."""
    return get_forbruksavgift_ved(avgiftssone, _katalogdato())


def get_mva_sats(avgiftssone: str) -> float:
    """Mva-satsen i katalogåret, se `_katalogdato`.

    Args:
        avgiftssone: One of 'standard', 'nord_norge', 'tiltakssone'

    Returns:
        MVA rate (0.0 or 0.25)
    """
    return get_mva_sats_ved(avgiftssone, _katalogdato())


def compute_energiledd_inkl_mva(energiledd_eks_mva: float, avgiftssone: str) -> float:
    """Energiledd inkl. avgifter og mva i katalogåret, se `_katalogdato`."""
    return compute_energiledd_inkl_mva_ved(energiledd_eks_mva, avgiftssone, _katalogdato())


def les_tariffmodus(data: Mapping[str, Any]) -> str:
    """Tariffmodusen til en entry, med et forsvarlig svar der feltet mangler.

    Alle entries har feltet etter config v5. En entry uten det har enten ikke
    rukket migreringen ennå eller er en testfikstur, og da er katalogen riktig
    svar: den følger nettselskapets prisliste, som er det entryet ba om.
    Egendefinert har ingen katalog å følge og er alltid manual.
    """
    modus = data.get(CONF_TARIFFMODUS)
    if isinstance(modus, str) and modus in TARIFFMODUS_ALLE:
        return modus
    if data.get(CONF_DSO) == DSO_EGENDEFINERT:
        return TARIFFMODUS_MANUAL
    return TARIFFMODUS_CATALOG


def har_lagret_energiledd(data: Mapping[str, Any]) -> bool:
    """Om entryet bærer en egen energiledd-sats i det hele tatt."""
    return any(data.get(nokkel) is not None for nokkel in (CONF_ENERGILEDD_DAG, CONF_ENERGILEDD_NATT))


def energiledd_avviker(data: Mapping[str, Any], dso: Mapping[str, Any], avgiftssone: str) -> bool:
    """Om entryets lagrede energiledd er en annen sats enn dso.py fører i dag.

    Sammenligningen skjer på tallet brukeren faktisk ser, altså inkl.
    forbruksavgift, Enova og mva for entryets egen avgiftssone, og dag og natt
    hver for seg. Et signifikant avvik i én av dem er nok.

    En sats som ikke lar seg lese som et tall teller ikke som avvik: den blir
    ignorert av rate-oppløsningen uansett, og et varsel om den ville bedt
    brukeren velge mellom katalogen og noe som ikke er en sats.
    """
    for nokkel, katalognokkel in (
        (CONF_ENERGILEDD_DAG, "energiledd_dag_eks_mva"),
        (CONF_ENERGILEDD_NATT, "energiledd_natt_eks_mva"),
    ):
        raa = data.get(nokkel)
        if raa is None:
            continue
        try:
            lagret = compute_energiledd_inkl_mva(float(raa), avgiftssone)
            katalog = compute_energiledd_inkl_mva(float(dso[katalognokkel]), avgiftssone)
        except (TypeError, ValueError, KeyError):
            continue
        if abs(lagret - katalog) >= TARIFF_AVVIK_TERSKEL:
            return True
    return False


def get_default_avgiftssone(prisomrade: str) -> str:
    """Get default avgiftssone based on price area.

    Mva-fritak gjelder Nordland, Troms og Finnmark (mval. § 6-6).
    NO4 dekker disse fylkene og defaults til nord_norge.
    NO3 dekker primært Trøndelag og Møre og Romsdal (med mva),
    og defaults derfor til standard. Unntak (f.eks. Bindal i Nordland)
    styres via avgiftssone-felt i DSOEntry.

    Args:
        prisomrade: Price area (NO1-NO5)

    Returns:
        Default avgiftssone for the price area
    """
    if prisomrade == "NO4":
        return AVGIFTSSONE_NORD_NORGE
    return AVGIFTSSONE_STANDARD


def resolve_avgiftssone(dso: Mapping[str, Any]) -> str:
    """Resolve avgiftssone for a DSO entry.

    Priority: tiltakssone flag > explicit avgiftssone field > default from prisomrade.
    """
    if dso.get("tiltakssone"):
        return AVGIFTSSONE_TILTAKSSONE
    if "avgiftssone" in dso:
        return cast("str", dso["avgiftssone"])
    return get_default_avgiftssone(dso["prisomrade"])


# Helligdager
# Offisielle norske helligdager (MM-DD format).
# Julaften (12-24) og nyttårsaften (12-31) er IKKE offisielle helligdager etter
# helligdagsfredsloven, men flere nettselskaper behandler dem som lavtariff
# hele døgnet. BKK gjør det. Andre DSO-er må eksplisitt opte inn via
# `helligdager_ekstra` i dso.py når faktura-data bekrefter det.
HELLIGDAGER_FASTE: Final[list[str]] = [
    "01-01",  # Nyttårsdag
    "05-01",  # Arbeidernes dag
    "05-17",  # Grunnlovsdag
    "12-25",  # 1. juledag
    "12-26",  # 2. juledag
]


def _easter(year: int) -> date:
    """Beregn påskedag for et gitt år (Anonymous/Meeus-algoritmen).

    Kilde: https://no.wikipedia.org/wiki/P%C3%A5skeformelen
    """
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _bevegelige_helligdager(year: int) -> list[str]:
    """Beregn alle bevegelige helligdager for et gitt år.

    Alle er utledet fra påskedato:
    - Skjærtorsdag: påske - 3
    - Langfredag: påske - 2
    - 1. påskedag: påske
    - 2. påskedag: påske + 1
    - Kristi himmelfartsdag: påske + 39
    - 1. pinsedag: påske + 49
    - 2. pinsedag: påske + 50
    """
    easter = _easter(year)
    offsets = [-3, -2, 0, 1, 39, 49, 50]
    return [(easter + timedelta(days=d)).isoformat() for d in offsets]


# Bevegelige helligdager, beregnes automatisk fra påskeformelen
HELLIGDAGER_BEVEGELIGE: Final[list[str]] = (
    _bevegelige_helligdager(2025)
    + _bevegelige_helligdager(2026)
    + _bevegelige_helligdager(2027)
    + _bevegelige_helligdager(2028)
    + _bevegelige_helligdager(2029)
    + _bevegelige_helligdager(2030)
)

# Coordinator tuning
UPDATE_INTERVAL_MINUTES: Final[int] = 1
MAX_POWER_CLAMP_W: Final[int] = 500_000  # 500 kW - reject obviously bad readings
MAX_ELAPSED_HOURS: Final[float] = 0.1  # 6 min - reject clock jumps in Riemann sum
# Et delta på den kumulative energitelleren er et sprang når det både er større
# enn MAX_ENERGY_DELTA_KWH og krever høyere snitteffekt enn MAX_SNITTEFFEKT_KW,
# målt over tiden siden telleren sist økte. Mindre delta bokføres uansett
# vindu. Snitteffekten er med fordi en ren kWh-grense avviste ekte forbruk etter
# lang nedetid: 150 kWh etter tre uker uten kontakt er forbruk, 150 kWh på ett
# minutt er målerbytte eller sensorhikk. Effektgrensen er den effektsensoren
# har, så energistien avviser ikke noe effektstien slipper gjennom.
MAX_ENERGY_DELTA_KWH: Final[float] = 100.0
MAX_SNITTEFFEKT_KW: Final[float] = MAX_POWER_CLAMP_W / 1000
# Aldersgrensen på baselinen er borte. Den forkastet baselinen til en hytte som
# sto avslått i en uke, uten å si fra, og gjorde at forbruket i mellomtiden
# forsvant. Vernet mot det gigantiske spranget er spranggrensen over og
# energi_delta_forkastet-varselet, som viser brukeren tallet framfor å kaste det
# i stillhet. Se docs/kontrakter/input-og-konfig.md §5.

# === VAKTHOLD PÅ INPUT-SENSORENE ===
# HAN-leseren lå nede 237 timer i strekk sommeren 2026 uten at noe varslet, og
# spotpris-sensoren falt ut fire ganger måneden etter. Vaktholdet i
# coordinator.py ser etter tre ting og eksponerer dem på binary_sensor
# maaledata_problem + repair-issues. Se docs/input-sensorer.md.

# Hvor lenge en input-entitet kan stå unavailable/unknown før det meldes.
# Bevisst en konstant og ikke et valg: 30 minutter dekker HA-restart, oppdatering
# av en integrasjon og en nettverksglipp, og alt lengre er et ekte utfall.
INPUT_UTFALL_GRACE_MINUTTER: Final[float] = 30.0

# Frossen energiteller: default og grenser for options-feltet (timer).
DEFAULT_ENERGI_FROSSEN_TIMER: Final[float] = 3.0
MIN_ENERGI_FROSSEN_TIMER: Final[float] = 1.0
MAX_ENERGI_FROSSEN_TIMER: Final[float] = 48.0

# Problemtyper i data["input_problemer"]. Brukes som attributt-verdier og i
# repair-issue-id-ene, så de skal være stabile strenger.
VAKTHOLD_UTFALL: Final[str] = "utfall"
VAKTHOLD_FROSSEN: Final[str] = "frossen"
VAKTHOLD_SPOT_UTLOPT: Final[str] = "spot_utlopt"
# En input som bytter til en enhet vi ikke kan regne om under drift. Ikke et
# utfall: entiteten svarer, men med noe annet enn den lovte.
VAKTHOLD_ENHET: Final[str] = "enhet"

# Rollenavn for de konfigurerbare inputene. Rollen, ikke entity-id-en, er det
# brukeren kjenner igjen i attributtene.
INPUT_ROLLE_EFFEKT: Final[str] = "effekt"
INPUT_ROLLE_ENERGI: Final[str] = "energi"
INPUT_ROLLE_SPOTPRIS: Final[str] = "spotpris"
INPUT_ROLLE_EKSPORT: Final[str] = "eksport"
INPUT_ROLLE_LEVERANDORPRIS: Final[str] = "leverandorpris"

# Dag/natt-tariff (nettleie energiledd)
DAY_RATE_START_HOUR: Final[int] = 6
DAY_RATE_END_HOUR: Final[int] = 22
WEEKEND_WEEKDAY_START: Final[int] = 5  # lørdag = 5

# Defaults
DEFAULT_NAME: Final[str] = "Strømkalkulator"
MANUFACTURER: Final[str] = "Fredrik Lindseth"
