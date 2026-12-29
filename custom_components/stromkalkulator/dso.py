"""Distribution System Operators (nettselskap) data for Strømkalkulator.

Energileddsatsene lagres som ren nettleie eks. mva og eks. avgifter
(`energiledd_dag_eks_mva`, `energiledd_natt_eks_mva`). Coordinator legger på
forbruksavgift, Enova-avgift og mva basert på avgiftssone. Eksakte
mellomregninger gir mindre avrundingsfeil mot fakturaen enn å lagre
display-avrundede inkl-priser.

Kilder:
- Energileddsatser: nettselskapets prisliste (url-felt)
- Referanse/fasit: kraftsystemet/fri-nettleie (CC-BY-4.0,
  https://github.com/kraftsystemet/fri-nettleie). Satsene kryssjekkes mot
  fri-nettleie med scripts/sjekk_mot_fri_nettleie.py.
- Avgifter: skatteetaten.no (FORBRUKSAVGIFT_ALMINNELIG, ENOVA_AVGIFT i const.py)
- DSO-liste: Elhub (https://elhub.no/nettselskaper/)
- Kapasitetstrinn-struktur: NVE (https://www.nve.no/reguleringsmyndigheten/)

NB: BKK er verifisert mot faktura. Øvrige eks_mva-verdier er konvertert fra
tidligere inkl-mva-verdier (formel: inkl/1.25 - 0.0713 - 0.01 for standard-sone)
og arver ~0,5% avrunding fra display-avrundede kilder. Bør re-verifiseres mot
DSO-prisliste ved oppdatering.

Sist kontrollert: Oktober 2026. Se docs/satsendringer.md for satser og kilder.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, NotRequired, TypedDict

# Type for kapasitetstrinn: tuple of (kW-grense, kr/mnd)
type KapasitetstrinnTuple = tuple[float, float]

# === FASTLEDD-METODER ===
# Hvordan nettselskapet bestemmer fastleddet (kapasitetsleddet). Navnene er
# fri-nettleies (feltet `fastledd.metode` i tariff-YAML-en), slik at
# scripts/sjekk_mot_fri_nettleie.py kan sammenligne dem direkte og fange at et
# nettselskap bytter modell. Se docs/beregninger.md#kapasitetsledd.
#
# Snitt av de tre høyeste døgnmaksene i måneden. NVE-modellen, og den de aller
# fleste bruker. Default når `fastledd_metode` ikke er satt.
FASTLEDD_TRE_DOGNMAX_MND: Final[str] = "TRE_DØGNMAX_MND"
# Månedens enkeltstående høyeste time. Ellers samme trinn-tabell.
FASTLEDD_MND_MAX: Final[str] = "MND_MAX"
# Fastledd etter sikringsstørrelse (overbelastningsvern), ikke målt effekt.
# Kan ikke utledes fra effektsensoren og krever et brukervalg.
FASTLEDD_OV_TREFASE: Final[str] = "OV_TREFASE"
# Grunnbeløp + sats per kW, der kW er snittet av de fem høyeste sesongvektede
# ukestoppene over løpende tolv måneder. Ingen trinn.
FASTLEDD_FEM_VEKTET_AR: Final[str] = "FEM_VEKTET_ÅR"
# Nettselskapet publiserer ikke metoden. Vi regner som NVE-modellen og sier
# tydelig at beløpet er uverifisert, framfor å gjette på en annen modell.
FASTLEDD_UKJENT: Final[str] = "UKJENT"

FASTLEDD_METODER: Final[frozenset[str]] = frozenset(
    {
        FASTLEDD_TRE_DOGNMAX_MND,
        FASTLEDD_MND_MAX,
        FASTLEDD_OV_TREFASE,
        FASTLEDD_FEM_VEKTET_AR,
        FASTLEDD_UKJENT,
    }
)

# Metoder som slår opp i `kapasitetstrinn` med en målt kW-verdi.
FASTLEDD_TRINNBASERTE: Final[frozenset[str]] = frozenset(
    {FASTLEDD_TRE_DOGNMAX_MND, FASTLEDD_MND_MAX, FASTLEDD_UKJENT}
)


class FastleddSikringstrinn(TypedDict):
    """Ett fastledd-trinn for sikringsbasert fastledd (OV_TREFASE).

    Brukeren velger raden selv, så `label` skal gjengi raden ordrett slik
    nettselskapet skriver den i prislisten. Da slipper vi å tolke ampere mot
    systemspenning på brukerens vegne, en tolkning vi ikke har grunnlag for.
    `id` er nøkkelen som lagres i config og må aldri endres etter at den er
    sluppet i en release.

    `kr_mnd` er inkl. mva for nettselskapets egen avgiftssone, samme
    konvensjon som `kapasitetstrinn`.
    """

    id: str
    label: str
    kr_mnd: float


class FastleddLineaer(TypedDict):
    """Fastledd som grunnbeløp + sats per kW, uten trinn (FEM_VEKTET_ÅR).

    Lagres eks. mva i kr/år, som nettselskapet publiserer det. En lineær sats
    kan ikke forhåndsavrundes til kr/mnd inkl. mva uten å miste presisjon, så
    coordinator ganger opp med mva-faktoren for brukerens avgiftssone.
    """

    grunnbelop_aar_eks_mva: float
    sats_kw_aar_eks_mva: float


# Type for kapasitetstrinn dict format (used by some DSOs like Barents Nett)
class KapasitetstrinnDict(TypedDict):
    """Kapasitetstrinn entry in dict format."""

    min: int
    max: int
    pris: float


class EnergileddPeriode(TypedDict):
    """En sesongperiode med egne energileddsatser.

    Format: fra/til som "MM-DD" (begge inkludert). Krysser perioden nyttår
    (fra > til), tolkes det som "fra fra-dato til årsslutt, og fra årets
    start til til-dato". Satser er eks. mva og avgifter, som hovedfeltene
    i DSOEntry. Coordinator legger på forbruksavgift, Enova og mva basert
    på avgiftssone.

    Brukes av nettselskaper som bytter pris mellom sommer og vinter
    (Nettselskapet, De Nett, Sør Aurdal Energi). Disse publiserer nye
    priser uten varsel, så satsene må oppdateres manuelt når DSO-en
    endrer prislisten. Krever bekreftelse fra DSO-prisliste.
    """

    fra: str
    til: str
    dag_eks_mva: float
    natt_eks_mva: float


class Tariffgrunnlag(TypedDict):
    """Feltene som til sammen er én tariff fra et nettselskap.

    Toppnivået i en `DSOEntry` er grunnversjonen, og hver `Tariffversjon` er
    en hel tariff med de samme feltene. Et valgfritt felt som mangler, har
    standardverdien sin. Det arves ikke fra versjonen før, slik at hele
    tariffen alltid står på ett sted og et felt kan fjernes ved å utelate det.
    Oppslaget og normaliseringen ligger i tariff.py.
    """

    energiledd_dag_eks_mva: float  # NOK/kWh, ren nettleie eks. forbruksavgift/Enova/mva
    energiledd_natt_eks_mva: float
    kapasitetstrinn: list[KapasitetstrinnTuple | KapasitetstrinnDict]
    kapasitetstrinn_per_boligtype: NotRequired[dict[str, list[KapasitetstrinnTuple | KapasitetstrinnDict]]]
    kjent_fastledd_maks_kw: NotRequired[float]
    kjent_fastledd_maks_kw_inkludert: NotRequired[bool]
    helg_som_natt: NotRequired[bool]  # Default True. False = kun klokkeslett styrer dag/natt.
    terskel_inkludert: NotRequired[bool]  # Default True. False = eksakt grensetreff hører til lavere trinn.
    # Første time med dagtariff og første time etter den, lokal tid. Default
    # 6 og 22 (DAY_RATE_START_HOUR og DAY_RATE_END_HOUR i const.py).
    dag_start_time: NotRequired[int]
    dag_slutt_time: NotRequired[int]
    # DSO-spesifikke ekstra "helligdager" i tillegg til HELLIGDAGER_FASTE.
    # Format: MM-DD. Brukes for nettselskaper som tar lavtariff på dager som
    # ikke er offisielle helligdager (julaften, nyttårsaften, etc).
    # Krever bekreftelse fra ekte faktura før det legges til.
    helligdager_ekstra: NotRequired[list[str]]
    # Sesongprising. Hvis satt, overstyrer energiledd_dag/natt_eks_mva for
    # dager som ligger innenfor en periode. Periodene må dekke hele året
    # uten overlapp; ellers faller coordinator tilbake til
    # energiledd_*_eks_mva for ukjente datoer.
    energiledd_perioder: NotRequired[list[EnergileddPeriode]]
    # Hvordan fastleddet bestemmes. Default FASTLEDD_TRE_DOGNMAX_MND (NVE).
    # Krever kilde på lik linje med satser: en feil metode gir feil beløp
    # uansett hvor riktige trinnprisene er.
    fastledd_metode: NotRequired[str]
    # Kun OV_TREFASE: radene brukeren kan velge mellom.
    fastledd_sikringstrinn: NotRequired[list[FastleddSikringstrinn]]
    # Kun FEM_VEKTET_ÅR: grunnbeløp og sats per kW.
    fastledd_lineaer: NotRequired[FastleddLineaer]
    # Kun FEM_VEKTET_ÅR: vektfaktor per måned (1-12) som effektene skaleres med
    # før de fem høyeste plukkes ut.
    fastledd_sesongfaktor: NotRequired[dict[int, float]]


class Tariffversjon(Tariffgrunnlag):
    """En hel tariff som gjelder fra og med `gyldig_fra`.

    `gyldig_fra` er lokal dato som `ÅÅÅÅ-MM-DD`. Versjonen gjelder til neste
    versjon i listen tar over, og toppnivået i oppføringen gjelder for alle
    datoer før den første. `kilde` er https-adressen til nettselskapets egen
    prisliste, og `kontrollert` er datoen tariffen ble kontrollert mot den.
    `forslag_fra` er satsjobbens referanse til fri-nettleie
    (`fri-nettleie:<slug>@<sha>`) når versjonen kom som forslag derfra. Den
    viser hvor tallene kom fra og blir stående etter kontrollen, men den er
    ingen kilde: fri-nettleie er en avskrift av prislistene. Kjøretiden leser
    ingen av feltene, men de gjør det mulig å etterprøve hver versjon.
    """

    gyldig_fra: str
    kilde: str
    kontrollert: NotRequired[str]
    forslag_fra: NotRequired[str]


class DSOEntry(Tariffgrunnlag):
    """Type definition for a DSO (Distribution System Operator) entry.

    Identitetsfeltene her er ikke daterte. Tariffeltene arves fra
    `Tariffgrunnlag` og er grunnversjonen av tariffen.
    """

    name: str
    prisomrade: str
    supported: bool
    url: str
    tiltakssone: NotRequired[bool]
    avgiftssone: NotRequired[str]  # Overstyrer default fra prisomrade (f.eks. Nordland-selskap i NO3)
    # Nettselskapet har flere prisområder og er delt i egne oppføringer.
    # Verdien er DSO-IDene brukeren kan velge mellom. Oppføringen beholdes med
    # `supported: False` så eksisterende config-entries ikke knekker, og
    # `_check_delt_dso` ber brukeren velge riktig område. Motsatt av
    # DSO_MIGRATIONS: en fusjon kan migreres automatisk, en splitt kan ikke,
    # fordi bare brukeren vet hvilket område adressen ligger i.
    delt_i: NotRequired[list[str]]
    # Daterte tariffer, stigende på `gyldig_fra`. Nye versjoner legges til
    # nederst, og eldre linjer blir stående, så historikken og fakturaene som
    # er regnet med den kan etterprøves. Se docs/satsvedlikehold.md.
    tariffversjoner: NotRequired[list[Tariffversjon]]


# Feltnavnene i én tariff, for oppslaget i tariff.py og valideringen av
# versjonene. Utledet av typen, så et nytt tariffelt ikke kan glemmes her.
TARIFFELT: Final[frozenset[str]] = Tariffgrunnlag.__required_keys__ | Tariffgrunnlag.__optional_keys__


def trinnboligtype(boligtype: str) -> str:
    """Boligtypen som velger trinntabell i `kapasitetstrinn_per_boligtype`."""
    # Fast bosted endrer støttevilkårene, ikke den oppgitte bygningstypen.
    if boligtype == "fritidsbolig_fast":
        return "fritidsbolig"
    return boligtype


def hent_kapasitetstrinn(dso: DSOEntry, boligtype: str) -> list[KapasitetstrinnTuple | KapasitetstrinnDict]:
    """Velg kildebekreftet kundetariff, ellers nettselskapets standardtabell."""
    return dso.get("kapasitetstrinn_per_boligtype", {}).get(trinnboligtype(boligtype), dso["kapasitetstrinn"])


@dataclass(frozen=True)
class DSOFusjon:
    """Represents a DSO merger: gammel (old key) -> ny (new key)."""

    gammel: str
    ny: str


DSO_MIGRATIONS: Final[list[DSOFusjon]] = [
    DSOFusjon(gammel="skiakernett", ny="vevig"),
]


def hent_fastledd_metode(entry: Mapping[str, Any]) -> str:
    """Fastledd-metoden for et nettselskap, med NVE-modellen som default.

    Oppføringer uten `fastledd_metode` skal oppføre seg som før, så defaulten
    må aldri endres uten at hvert nettselskap får metoden sin eksplisitt satt.
    """
    return str(entry.get("fastledd_metode", FASTLEDD_TRE_DOGNMAX_MND))


def finn_sikringstrinn(
    entry: Mapping[str, Any], trinn_id: str | None
) -> tuple[int, FastleddSikringstrinn] | None:
    """Finn valgt sikringstrinn som (1-basert radnummer, trinn).

    None hvis brukeren ikke har valgt, eller hvis den lagrede id-en ikke finnes
    hos dette nettselskapet (typisk etter et DSO-bytte). Begge tilfellene skal
    behandles som "ikke satt", aldri som trinn 1.
    """
    if not trinn_id:
        return None
    trinnliste: list[FastleddSikringstrinn] = list(entry.get("fastledd_sikringstrinn", []))
    for nummer, trinn in enumerate(trinnliste, 1):
        if trinn["id"] == trinn_id:
            return nummer, trinn
    return None


def grunnlag_i_lavere_trinn(grunnlag_kw: float, terskel: float, terskel_inkludert: bool) -> bool:
    """Om effektgrunnlaget hører til trinnet under denne terskelen.

    De fleste nettselskap legger eksakt grensetreff i trinnet over, altså `<`.
    De med `terskel_inkludert: False` skriver trinnene som "til og med", og
    bruker `<=`.
    """
    if terskel_inkludert:
        return grunnlag_kw < terskel
    return grunnlag_kw <= terskel


def parse_kapasitetstrinn(tekst: str) -> list[KapasitetstrinnTuple]:
    """Les brukerens egne kapasitetstrinn fra ett tekstfelt.

    Formatet er par skilt av komma, med kW-grense og pris skilt av kolon:
    `2:155,5:250,10:415`. Venstre side er trinnets øvre kW-grense, høyre side
    er kr/mnd inkl. mva, samme konvensjon som `kapasitetstrinn` ellers i denne
    filen. Se docs/kontrakter/input-og-konfig.md §9.

    Tom tekst gir tom liste, altså «jeg vet ikke», som ikke er det samme som
    null. Alt annet som ikke lar seg lese hever `ValueError`, og config-flowen
    gjør den om til feilnøkkelen `trinntabell_ugyldig`.
    """
    ryddet = tekst.strip()
    if not ryddet:
        return []

    trinn: list[KapasitetstrinnTuple] = []
    for raa_par in ryddet.split(","):
        par = raa_par.strip()
        if not par:
            raise ValueError(f"Tomt trinn i «{tekst}»")
        if ":" not in par:
            # Et komma med siffer på begge sider og uten kolon etter er et
            # desimaltegn, ikke et skille: «155,5» er én pris. Da hører delen
            # til forrige par.
            if not trinn:
                raise ValueError(f"«{par}» mangler kolon mellom kW-grense og pris")
            forrige_grense, forrige_pris = trinn[-1]
            trinn[-1] = (forrige_grense, _som_tall(f"{forrige_pris:g}.{_bare_siffer(par)}", "pris"))
            continue
        raa_grense, _, raa_pris = par.partition(":")
        grense = _som_tall(raa_grense, "kW-grense")
        pris = _som_tall(raa_pris, "pris")
        if grense <= 0:
            raise ValueError(f"kW-grensen må være over null, fikk «{raa_grense.strip()}»")
        if pris < 0:
            raise ValueError(f"Prisen kan ikke være negativ, fikk «{raa_pris.strip()}»")
        if trinn and grense <= trinn[-1][0]:
            raise ValueError(f"kW-grensene må stige: {grense} kommer etter {trinn[-1][0]}")
        trinn.append((grense, pris))
    return trinn


def _bare_siffer(tekst: str) -> str:
    """Desimaldelen av et tall skrevet med komma, uten annet rusk."""
    del_ = tekst.strip()
    if not del_.isdigit():
        raise ValueError(f"«{tekst.strip()}» er verken et trinn eller en desimaldel")
    return del_


def _som_tall(raa: str, hva: str) -> float:
    """Tolk ett tall fra brukerens trinntabell. Punktum og komma er samme tegn."""
    tekst = raa.strip().replace(",", ".")
    if not tekst:
        raise ValueError(f"Mangler {hva}")
    try:
        return float(tekst)
    except ValueError as feil:
        raise ValueError(f"«{raa.strip()}» er ikke et tall ({hva})") from feil


def finn_kapasitetstrinn(
    trinn: list[KapasitetstrinnTuple], grunnlag_kw: float, terskel_inkludert: bool = True
) -> tuple[float, int, str]:
    """Slå opp fastledd for et effektgrunnlag: (kr/mnd, trinnummer, beskrivelse).

    Én definisjon av grenseoppslaget, brukt av både coordinator og tester. En
    lokal kopi i testene brukte `<=` for alle nettselskap og bekreftet dermed
    motsatt oppførsel av produksjonskoden ved eksakt grensetreff.
    """
    for i, (terskel, pris) in enumerate(trinn, 1):
        if grunnlag_i_lavere_trinn(grunnlag_kw, terskel, terskel_inkludert):
            forrige = trinn[i - 2][0] if i > 1 else 0.0
            if terskel == float("inf"):
                return pris, i, f">{forrige:.0f} kW"
            return pris, i, f"{forrige:.0f}-{terskel:.0f} kW"
    siste = len(trinn)
    forrige = trinn[-2][0] if siste > 1 else 0.0
    return trinn[-1][1], siste, f">{forrige:.0f} kW"


def finn_aktiv_periode(perioder: list[EnergileddPeriode], mm_dd: str) -> EnergileddPeriode | None:
    """Finn perioden som dekker `mm_dd` ("MM-DD"). None hvis ingen treffer.

    Krysser en periode nyttår (fra > til), tolkes det som union av
    [fra, 12-31] og [01-01, til].
    """
    for periode in perioder:
        fra, til = periode["fra"], periode["til"]
        if fra <= til:
            if fra <= mm_dd <= til:
                return periode
        elif mm_dd >= fra or mm_dd <= til:
            return periode
    return None


# Distribution System Operators (DSO) with default values
# Format: {dso_id: {name, prisomrade, supported, energiledd_dag_eks_mva,
#                   energiledd_natt_eks_mva, url, kapasitetstrinn}}
#
# supported: True = har priser, False = mangler priser (trenger bidrag)
# For å legge til priser for et nettselskap:
# 1. Finn nettleiepriser på nettselskapets nettside (url-feltet)
# 2. Sett energiledd_*_eks_mva i NOK/kWh: kun nettleieleddet, eks. mva og
#    eks. forbruksavgift/Enova. Coordinator legger på avgifter og mva basert
#    på avgiftssone.
# 3. Legg til kapasitetstrinn som liste med tupler: (kW-grense, kr/mnd)
# 4. Sett supported til True
DSO_LIST: Final[dict[str, DSOEntry]] = {
    "bkk": {
        "name": "BKK",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.2877,
        "energiledd_natt_eks_mva": 0.105,
        "url": "https://www.bkk.no/alt-om-nettleie/nettleiepriser/priser-privatkunder",
        # Verifisert mot BKK-fakturaer okt 2025 til apr 2026: hele 24.12 og 31.12
        # behandles som lavtariff (helg-tariff).
        "helligdager_ekstra": ["12-24", "12-31"],
        "kapasitetstrinn": [
            (2, 155),
            (5, 250),
            (10, 415),
            (15, 600),
            (20, 770),
            (25, 940),
            (50, 1800),
            (75, 2650),
            (100, 3500),
            (float("inf"), 6900),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.bkk.no/alt-om-nettleie/nettleiepriser/priser-privatkunder",
                "kontrollert": "2026-12-07",
                "forslag_fra": "fri-nettleie:bkk@42d18e8dc4bda4c38faf2ecff1ba6129c7712363",
                "energiledd_dag_eks_mva": 0.3968,
                "energiledd_natt_eks_mva": 0.1568,
                "helligdager_ekstra": ["12-24", "12-31"],
                "kapasitetstrinn": [
                    (2, 200),
                    (5, 325),
                    (10, 550),
                    (15, 1000),
                    (20, 1350),
                    (25, 1700),
                    (50, 2050),
                    (75, 3975),
                    (100, 5950),
                    (float("inf"), 9000),
                ],
                "dag_start_time": 8,
                "dag_slutt_time": 20,
            },
        ],
    },
    "elvia": {
        "name": "Elvia",
        "prisomrade": "NO1",
        "supported": True,
        "energiledd_dag_eks_mva": 0.2899,  # 28,99 øre/kWh ren energiledd (per 01.07.2026, elvia.no 46,40 inkl.)
        "energiledd_natt_eks_mva": 0.1699,  # 16,99 øre/kWh ren energiledd (per 01.07.2026, elvia.no 31,40 inkl.)
        "url": "https://www.elvia.no/nettleie/alt-om-nettleiepriser/nettleie-pris/",
        # Kilde: tariffblad_1_0_standard-tariff_privat_20260701.pdf (verifisert 2026-07-28)
        "kapasitetstrinn": [
            (2, 150),
            (5, 250),
            (10, 420),
            (15, 585),
            (20, 755),
            (25, 925),
            (50, 1760),
            (75, 2600),
            (100, 3440),
            (float("inf"), 6800),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.elvia.no/siteassets/dokumenter/priser/2027/tariffblad-1_0-privat-standard-2027.pdf",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:elvia@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.3288,
                "energiledd_natt_eks_mva": 0.1944,
                "kapasitetstrinn": [
                    (2, 175),
                    (5, 290),
                    (10, 480),
                    (15, 670),
                    (20, 865),
                    (25, 1060),
                    (50, 2010),
                    (75, 2975),
                    (100, 3940),
                    (float("inf"), 7790),
                ],
            },
        ],
    },
    "glitre": {
        "name": "Glitre Nett",
        "prisomrade": "NO1",
        "supported": True,
        # Kilde: https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.2787,
        "energiledd_natt_eks_mva": 0.1587,
        "url": "https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde",
        "helg_som_natt": False,
        "kapasitetstrinn": [
            (2, 165),
            (5, 270),
            (10, 455),
            (15, 765),
            (20, 1025),
            (25, 1275),
            (50, 2062.50),
            (75, 3075),
            (100, 4105),
            (float("inf"), 7190),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:glitre@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.3008,
                "energiledd_natt_eks_mva": 0.1808,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 185),
                    (5, 312.5),
                    (10, 525),
                    (15, 890),
                    (20, 1190),
                    (25, 1475),
                    (50, 2380),
                    (75, 3550),
                    (100, 4730),
                    (float("inf"), 8290),
                ],
            },
        ],
    },
    "norgesnett": {
        "name": "Norgesnett (Glitre Nett)",
        "prisomrade": "NO1",
        "supported": True,
        # Kilde: https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde
        # Tariff fra 2026-10-01, verifisert 2026-10-27, nå samme priser som Glitre.
        # Næringssiden oppgir rent energiledd 27,87/15,87; privat 45/30 inkl. alt.
        "energiledd_dag_eks_mva": 0.2787,
        "energiledd_natt_eks_mva": 0.1587,
        # Felles Glitre-tariff: redusert pris mellom 22 og 06.
        "helg_som_natt": False,
        "url": "https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde",
        "kapasitetstrinn": [
            (2, 165),
            (5, 270),
            (10, 455),
            (15, 765),
            (20, 1025),
            (25, 1275),
            (50, 2062.50),
            (75, 3075),
            (100, 4105),
            (float("inf"), 7190),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.glitrenett.no/kunde/nettleie-og-priser/nettleiepriser-privatkunde",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:glitre@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.3008,
                "energiledd_natt_eks_mva": 0.1808,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 185),
                    (5, 312.5),
                    (10, 525),
                    (15, 890),
                    (20, 1190),
                    (25, 1475),
                    (50, 2380),
                    (75, 3550),
                    (100, 4730),
                    (float("inf"), 8290),
                ],
            },
        ],
    },
    "tensio_tn": {
        "name": "Tensio TN",
        "prisomrade": "NO3",
        "supported": True,
        # Tidligere NTE Nett - Nord-Trøndelag
        "energiledd_dag_eks_mva": 0.27198,  # 27,20 øre/kWh ren energiledd (per 01.07.2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.13702,  # 13,70 øre/kWh ren energiledd (per 01.07.2026, natt 22-06)
        "url": "https://www.tensio.no/no/kunde/nettleie/nettleiepriser-for-privat",
        "helg_som_natt": False,
        # Kapasitetstrinn: fri-nettleie tensio-tn.yml, tariff gyldig fra 2026-07-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 141),
            (5, 284),
            (10, 512),
            (15, 776),
            (20, 1041),
            (25, 1305),
            (50, 2274),
            (75, 3598),
            (100, 4921),
            (150, 7123),
            (200, 9770),
            (300, 14175),
            (400, 19467),
            (500, 24759),
            (float("inf"), 30046),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.tensio.no/no/kunde/nettleie/nettleiepriser-for-privat",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:tensio-tn@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.316,
                "energiledd_natt_eks_mva": 0.159,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 169),
                    (5, 341),
                    (10, 614),
                    (15, 931),
                    (20, 1249),
                    (25, 1566),
                    (50, 2729),
                    (75, 4318),
                    (100, 5905),
                    (150, 8548),
                    (200, 11724),
                    (300, 17010),
                    (400, 23360),
                    (500, 29711),
                    (float("inf"), 36055),
                ],
            },
        ],
    },
    "tensio_ts": {
        "name": "Tensio TS",
        "prisomrade": "NO3",
        "supported": True,
        # Tidligere Trønderenergi Nett - Sør-Trøndelag
        "energiledd_dag_eks_mva": 0.22102,  # 22,10 øre/kWh ren energiledd (per 01.07.2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.10902,  # 10,90 øre/kWh ren energiledd (per 01.07.2026, natt 22-06)
        "url": "https://www.tensio.no/no/kunde/nettleie/nettleiepriser-for-privat",
        "helg_som_natt": False,
        # Kapasitetstrinn: fri-nettleie tensio-ts.yml, tariff gyldig fra 2026-07-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 131),
            (5, 233),
            (10, 397),
            (15, 585),
            (20, 775),
            (25, 964),
            (50, 1655),
            (75, 2599),
            (100, 3544),
            (150, 5117),
            (200, 7003),
            (300, 10147),
            (400, 13925),
            (500, 17697),
            (float("inf"), 21473),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.tensio.no/no/kunde/nettleie/nettleiepriser-for-privat",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:tensio-ts@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.265,
                "energiledd_natt_eks_mva": 0.131,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 162),
                    (5, 289),
                    (10, 492),
                    (15, 725),
                    (20, 961),
                    (25, 1195),
                    (50, 2052),
                    (75, 3223),
                    (100, 4395),
                    (150, 6345),
                    (200, 8684),
                    (300, 12582),
                    (400, 17267),
                    (500, 21944),
                    (float("inf"), 26627),
                ],
            },
        ],
    },
    "lede": {
        "name": "Lede",
        "prisomrade": "NO2",
        "supported": True,
        # Kilde: lede.no/priser/nettleie-privatkunder + kraftsystemet.no/lede (verifisert 2026-05-23).
        # Flat sats - ingen dag/natt-forskjell. 24,42 øre/kWh inkl. alle avgifter = 11,41 eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.1141,  # 11,41 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.1141,  # Flat sats - ingen dag/natt-forskjell
        "url": "https://lede.no/priser/nettleie-privatkunder/",
        "kapasitetstrinn": [
            (5, 269),  # 0-5 kW: 268,75 kr/mnd inkl. mva
            (10, 459),  # 5-10 kW: 458,75 kr/mnd inkl. mva
            (15, 648),  # 10-15 kW: 647,50 kr/mnd inkl. mva
            (20, 838),  # 15-20 kW: 837,50 kr/mnd inkl. mva
            (25, 1028),  # 20-25 kW: 1027,50 kr/mnd inkl. mva
            (50, 1596),  # 25-50 kW: 1596,25 kr/mnd inkl. mva
            (75, 2545),  # 50-75 kW: 30540/12 kr/mnd inkl. mva
            (100, 3493),  # 75-100 kW: 41910/12 kr/mnd inkl. mva
            (150, 4915),  # 100-150 kW: 58980/12 kr/mnd inkl. mva
            (200, 6810),  # 150-200 kW: 81720/12 kr/mnd inkl. mva
            (float("inf"), 9655),  # 200+ kW: 115860/12 kr/mnd inkl. mva
        ],
    },
    "lnett": {
        "name": "Lnett",
        "prisomrade": "NO2",
        "supported": True,
        # Kilde: Lnett tariffhefte 2026 PDF (verifisert 2026-05-23).
        "energiledd_dag_eks_mva": 0.256,  # 25,60 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.136,  # 13,60 øre/kWh ren energiledd (2026)
        "url": "https://www.l-nett.no/nettleie/priser-og-vilkar-privat/",
        "kapasitetstrinn": [
            (2, 150),  # 0-2 kW: 150 kr/mnd inkl. mva
            (5, 250),  # 2-5 kW: 250 kr/mnd inkl. mva
            (10, 400),  # 5-10 kW: 400 kr/mnd inkl. mva
            (15, 650),  # 10-15 kW: 650 kr/mnd inkl. mva
            (20, 900),  # 15-20 kW: 900 kr/mnd inkl. mva
            (25, 1150),  # 20-25 kW: 1150 kr/mnd inkl. mva
            (50, 2150),  # 25-50 kW: 2150 kr/mnd inkl. mva
            (75, 3150),  # 50-75 kW: 3150 kr/mnd inkl. mva
            (100, 4150),  # 75-100 kW: 4150 kr/mnd inkl. mva
            (float("inf"), 7000),  # 100+ kW: 7000 kr/mnd inkl. mva
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.l-nett.no/getfile.php/131580868-1796104684/Tariffhefte%20fra%201.%20januar%202027.pdf",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:lnett@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.276,
                "energiledd_natt_eks_mva": 0.156,
                "kapasitetstrinn": [
                    (2, 165),
                    (5, 275),
                    (10, 440),
                    (15, 715),
                    (20, 990),
                    (25, 1265),
                    (50, 2365),
                    (75, 3465),
                    (100, 4565),
                    (150, 7865),
                    (200, 11165),
                    (300, 15455),
                    (400, 19745),
                    (500, 24035),
                    (float("inf"), 31545),
                ],
            },
        ],
    },
    "arva": {
        "name": "Arva",
        "prisomrade": "NO4",
        "supported": True,
        # Korrigert 2026-05-25: tidligere tall trakk forbruksavgift+Enova dobbelt.
        # NO4 har ikke mva, så "u/ avgifter" hos kraftsystemet = ren netteierandel.
        #
        # Verifisert 2026-09-13 mot Arvas egen prisside (arva.no/ny-nettleie/Priser,
        # tabellen "Kunder med strømforbruk < 100 000 kWh per år"). Siden rendrer
        # tabellen med JavaScript, men artikkelen ligger åpent i JSON-en bak den,
        # på /Api/v2/template/rendered-article?pageId=484888468&Article=305, og der
        # står hele prislisten som ren HTML. Ingressen samme sted: "Arva holder
        # nettleia stabil fra 1. januar 2026", altså uendret tariff, som er grunnen
        # til at fri-nettleies arva.yml fra 2024-10-22 fortsatt stemmer.
        #
        # Ingen sesongprising for husholdning. Arva har sesong bare på tariffen
        # for kunder over 100 000 kWh/år (okt-mars mot april-september), en
        # kundegruppe vi ikke dekker. Den gamle påstanden om vinter 1.9-30.4 og
        # sommer 1.5-31.8 gjaldt altså aldri husholdning.
        #
        # Energileddet er oppgitt uten avgifter: siden sier uttrykkelig at mva,
        # forbruksavgift og Enova-avgift kommer i tillegg.
        "energiledd_dag_eks_mva": 0.231,  # 23,1 øre/kWh ren energiledd, dag 06-22
        "energiledd_natt_eks_mva": 0.116,  # 11,6 øre/kWh ren energiledd, natt 22-06
        "url": "https://arva.no/ny-nettleie/Priser",
        # Kapasitetstrinn i kr/mnd, ordrett fra prisidens kolonne "Fastledd
        # måned" (NO4, ingen mva). Arva trykker også en årskolonne som ikke er
        # månedsbeløpet ganget med tolv: 1019, 2415, 4781, 7145, 9508, 11872,
        # 23666, 35463, 47261, 71334 kr/år. Vi fakturerer per måned, så det er
        # månedskolonnen som gjelder; å regne 1019/12 ville gitt 84,92.
        # Fastleddet slås opp med snittet av de tre høyeste timene på tre ulike
        # dager i måneden, altså TRE_DØGNMAX_MND som er default her.
        "kapasitetstrinn": [
            (2, 85),  # under 2 kW: 85 kr/mnd
            (5, 201),  # 2-5 kW: 201 kr/mnd
            (10, 398),  # 5-10 kW: 398 kr/mnd
            (15, 595),  # 10-15 kW: 595 kr/mnd
            (20, 792),  # 15-20 kW: 792 kr/mnd
            (25, 989),  # 20-25 kW: 989 kr/mnd
            (50, 1972),  # 25-50 kW: 1972 kr/mnd
            (75, 2955),  # 50-75 kW: 2955 kr/mnd
            (100, 3938),  # 75-100 kW: 3938 kr/mnd
            (float("inf"), 5945),  # 100 kW og større: 5945 kr/mnd
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://arva.no/ny-nettleie/Priser",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:arva@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.24024,
                "energiledd_natt_eks_mva": 0.12064,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 88),
                    (5, 209),
                    (10, 414),
                    (15, 619),
                    (20, 824),
                    (25, 1029),
                    (50, 2051),
                    (75, 3073),
                    (100, 4096),
                    (float("inf"), 6183),
                ],
            },
        ],
    },
    "fagne": {
        "name": "Fagne",
        "prisomrade": "NO2",
        "supported": True,
        "energiledd_dag_eks_mva": 0.27998,  # 28,00 øre/kWh ren energiledd (2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.19998,  # 20,00 øre/kWh ren energiledd (2026, natt 22-06)
        "url": "https://fagne.no/kunde-og-nettleie/nettleie-priser-og-vilkar/priser-privatkunder/",
        "kapasitetstrinn": [
            (5, 360),  # 0-5 kW: 360 kr/mnd
            (10, 460),  # 5-10 kW: 460 kr/mnd
            (15, 560),  # 10-15 kW: 560 kr/mnd
            (20, 660),  # 15-20 kW: 660 kr/mnd
            (25, 760),  # 20-25 kW: 760 kr/mnd
            (50, 2200),  # 25-50 kW: 2200 kr/mnd
            (75, 3200),  # 50-75 kW: 3200 kr/mnd
            (100, 4200),  # 75-100 kW: 4200 kr/mnd
            (float("inf"), 5200),  # >100 kW: 5200 kr/mnd
        ],
    },
    "foie": {
        "name": "Føie",
        "prisomrade": "NO1",
        "supported": True,
        # Kilde: https://www.foie.no/nettleie/priser-fra-1.-november
        # Tariff fra 2026-11-01, verifisert 2026-11-04; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.21,  # 21,00 øre/kWh ren energiledd (dag 06-22)
        "energiledd_natt_eks_mva": 0.135,  # 13,50 øre/kWh ren energiledd (natt 22-06)
        "url": "https://www.foie.no/nettleie/priser",
        # Kr/mnd inkl. mva, ordrett fra samme side.
        "kapasitetstrinn": [
            (2, 300),
            (5, 387.50),
            (10, 550),
            (15, 862.50),
            (20, 1087.50),
            (25, 1393.80),
            (50, 1856.30),
            (75, 3062.50),
            (float("inf"), 3625),
        ],
    },
    "linea": {
        "name": "Linea",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak: coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        # Verifisert 2026-12-01 mot Lineas prisliste "Nettleiepriser fra
        # 01.12.2026" (lenket fra prissiden). Energiledd eks. avgifter. Dag er
        # hverdag 06-22, natt 22-06 og helg/bevegelige helligdager.
        "energiledd_dag_eks_mva": 0.294,  # 29,40 øre/kWh (01.12.2026)
        "energiledd_natt_eks_mva": 0.194,  # 19,40 øre/kWh natt og helg (01.12.2026)
        "url": "https://www.linea.no/no/kunde/nettleie/nettleiepriser",
        # Kapasitetstrinn i kr/mnd, ordrett fra samme prisliste. Stemmer med
        # fri-nettleie linea.yml.
        "kapasitetstrinn": [
            (2, 281),  # 0-2 kW
            (5, 281),  # 2-5 kW
            (10, 436),
            (15, 614),
            (20, 791),
            (25, 970),
            (50, 1621),
            (75, 2510),
            (100, 3399),
            (150, 4881),
            (200, 6658),
            (300, 9616),
            (400, 13176),
            (500, 16729),
            (float("inf"), 20285),
        ],
    },
    "noranett": {
        "name": "Noranett",
        "prisomrade": "NO4",
        "supported": True,
        # Hålogaland (NO4) - mva-fritak for husholdninger
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.008,  # 0,80 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.008,  # 0,80 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://www.noranett.no/nettleiepriser/category2415.html",
        "kapasitetstrinn": [
            (2, 310),  # 0-2 kW: 310 kr/mnd
            (4, 440),  # 2-4 kW: 440 kr/mnd
            (6, 530),  # 4-6 kW: 530 kr/mnd
            (8, 610),  # 6-8 kW: 610 kr/mnd
            (10, 680),  # 8-10 kW: 680 kr/mnd
            (15, 750),  # 10-15 kW: 750 kr/mnd
            (20, 890),  # 15-20 kW: 890 kr/mnd
            (25, 1200),  # 20-25 kW: 1200 kr/mnd
            (30, 1400),  # 25-30 kW: 1400 kr/mnd
            (35, 1700),  # 30-35 kW: 1700 kr/mnd
            (40, 1900),  # 35-40 kW: 1900 kr/mnd
            (45, 2100),  # 40-45 kW: 2100 kr/mnd
            (50, 2400),  # 45-50 kW: 2400 kr/mnd
            (75, 3600),  # 50-75 kW: 3600 kr/mnd
            (100, 5300),  # 75-100 kW: 5300 kr/mnd
            (125, 7100),  # 100-125 kW: 7100 kr/mnd
            (150, 8900),  # 125-150 kW: 8900 kr/mnd
            (175, 10700),  # 150-175 kW: 10700 kr/mnd
            (200, 12500),  # 175-200 kW: 12500 kr/mnd
            (float("inf"), 17800),  # 200+ kW: 17800 kr/mnd
        ],
    },
    "elinett": {
        "name": "Elinett",
        "prisomrade": "NO3",
        "supported": True,
        # Molde-området (Møre og Romsdal) - HAR 25% mva
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Oppdatert 2026-09-12 til tariffen fra 01.08.2026. Kilde:
        # elinett.no/kunde/nettleie-2/nettleie, som oppgir dag 42,04 og
        # natt/helg/helligdag 32,04 øre/kWh inkl. alle avgifter, og selv gjengir
        # eks-avgift-tallene 31,88/21,88 (fortsatt inkl. mva). Delt på 1,25.
        "energiledd_dag_eks_mva": 0.25502,  # 25,50 øre/kWh ren energiledd (01.08.2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.17502,  # 17,50 øre/kWh ren energiledd (01.08.2026, natt 22-06)
        "url": "https://www.elinett.no/kunde/nettleie-2/nettleie",
        # Kapasitetsledd i kr/mnd inkl. mva, ordrett fra elinett.no sin egen
        # tabell gjeldende 01.08.2026. Identisk med fri-nettleie elinett.yml
        # omregnet fra kr/år eks. mva.
        "kapasitetstrinn": [
            (2, 281),  # 0-2 kW: 281 kr/mnd
            (5, 350),  # 2-5 kW: 350 kr/mnd
            (10, 419),  # 5-10 kW: 419 kr/mnd
            (15, 688),  # 10-15 kW: 688 kr/mnd
            (20, 831),  # 15-20 kW: 831 kr/mnd
            (25, 969),  # 20-25 kW: 969 kr/mnd
            (50, 1381),  # 25-50 kW: 1381 kr/mnd
            (75, 1519),  # 50-75 kW: 1519 kr/mnd
            (100, 1656),  # 75-100 kW: 1656 kr/mnd
            (float("inf"), 2069),  # >100 kW: 2069 kr/mnd
        ],
    },
    "mellom": {
        "name": "Mellom",
        "prisomrade": "NO3",
        "supported": True,
        # Verifisert 2026-05-30 mot fri-nettleie (NVE-referansedata): mellom.no
        # publiserer energiledd inkl. mva, men eks. forbruksavgift/Enova (de kommer
        # i tillegg). 37,21/29,34 inkl. mva ÷1,25 = 29,77/23,47 ren netteierandel.
        "energiledd_dag_eks_mva": 0.2977,  # 29,77 øre/kWh ren energiledd (2026, dag)
        "energiledd_natt_eks_mva": 0.2347,  # 23,47 øre/kWh ren energiledd (2026, natt)
        "url": "https://mellom.no/nettleie/nettleiepriser/",
        # Kapasitetsledd i kr/mnd inkl. mva, ordrett fra mellom.no/nettleie/
        # nettleiepriser/ (gjeldende 20.08.2026). Tabellen har tolv trinn der vi
        # hadde åtte, og alle satsene er hevet. Energileddet vårt sto riktig.
        # Identisk med fri-nettleie mellom.yml omregnet fra kr/år eks. mva.
        "kapasitetstrinn": [
            (2, 281),  # 0-2 kW: 281 kr/mnd
            (5, 418),  # 2-5 kW: 418 kr/mnd
            (10, 694),  # 5-10 kW: 694 kr/mnd
            (15, 919),  # 10-15 kW: 919 kr/mnd
            (20, 1162),  # 15-20 kW: 1162 kr/mnd
            (25, 1455),  # 20-25 kW: 1455 kr/mnd
            (50, 1833),  # 25-50 kW: 1833 kr/mnd
            (75, 2449),  # 50-75 kW: 2449 kr/mnd
            (100, 3272),  # 75-100 kW: 3272 kr/mnd
            (150, 4372),  # 100-150 kW: 4372 kr/mnd
            (200, 5841),  # 150-200 kW: 5841 kr/mnd
            (float("inf"), 7804),  # >200 kW: 7804 kr/mnd
        ],
    },
    "linja": {
        "name": "Linja",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.22808,  # 22,81 øre/kWh ren energiledd (per 01.07.2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.14808,  # 14,81 øre/kWh ren energiledd (per 01.07.2026, natt 22-06)
        "url": "https://www.linja.no/nettleige",
        # Kapasitetstrinn: fri-nettleie linja.yml, tariff gyldig fra 2026-07-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 299),
            (5, 373),
            (10, 448),
            (15, 745),
            (20, 895),
            (25, 1044),
            (50, 1491),
            (75, 1640),
            (100, 1790),
            (float("inf"), 2236),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.linja.no/nettleige",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:linja@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.25368,
                "energiledd_natt_eks_mva": 0.17368,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 348),
                    (5, 435),
                    (10, 522),
                    (15, 871),
                    (20, 1045),
                    (25, 1219),
                    (50, 1741),
                    (75, 1915),
                    (100, 2089),
                    (float("inf"), 2612),
                ],
            },
        ],
    },
    "nettselskapet": {
        "name": "Nettselskapet",
        "prisomrade": "NO3",
        "supported": True,
        # Privatprislisten ender på «50-75 kW», uten avklart inklusjon
        # av grensen. Fra og med 75 er fastleddet derfor ukjent.
        "kjent_fastledd_maks_kw": 75,
        "kjent_fastledd_maks_kw_inkludert": False,
        # Namdal (Trøndelag) - HAR 25% mva (ikke mva-fritak)
        # Sesongpriser, verifisert 2026-07-28 mot nettselskapet.as og fri-nettleie:
        # vinter (nov-apr) 12,7/2,7, sommer (mai-okt) 11,6/1,6. Base = vinter (fallback).
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        "energiledd_dag_eks_mva": 0.127,  # 12,70 øre/kWh ren energiledd (vinter dag)
        "energiledd_natt_eks_mva": 0.027,  # 2,70 øre/kWh ren energiledd (vinter natt)
        "energiledd_perioder": [
            {"fra": "11-01", "til": "04-30", "dag_eks_mva": 0.127, "natt_eks_mva": 0.027},
            {"fra": "05-01", "til": "10-31", "dag_eks_mva": 0.116, "natt_eks_mva": 0.016},
        ],
        # Prislisten skiller kun på klokkeslett (dag 06-22, natt 22-06), ingen
        # helgetariff. Bekreftet av kunde i GitHub-issue #11.
        "helg_som_natt": False,
        "url": "https://nettselskapet.as/strompris",
        # Kilde: nettselskapet.as/strompris per 01.07.2026 (verifisert 2026-10-09)
        "kapasitetstrinn": [
            (2, 162.50),  # 0-2 kW: 162,50 kr/mnd
            (5, 300),  # 2-5 kW: 300 kr/mnd
            (10, 512.50),  # 5-10 kW: 512,50 kr/mnd
            (15, 762.50),  # 10-15 kW: 762,50 kr/mnd
            (20, 987.50),  # 15-20 kW: 987,50 kr/mnd
            (25, 1237.50),  # 20-25 kW: 1237,50 kr/mnd
            (50, 2125),  # 25-50 kW: 2125 kr/mnd
            (float("inf"), 3325),  # 50-75 kW: 3325 kr/mnd
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://nettselskapet.as/strompris",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:nettselskapet@c794b712818139d8592a4ab8687f966fd77acc03",
                "kjent_fastledd_maks_kw": 75,
                "kjent_fastledd_maks_kw_inkludert": False,
                "energiledd_dag_eks_mva": 0.145,
                "energiledd_natt_eks_mva": 0.045,
                "energiledd_perioder": [
                    {"fra": "11-01", "til": "04-30", "dag_eks_mva": 0.145, "natt_eks_mva": 0.045},
                    {"fra": "05-01", "til": "10-31", "dag_eks_mva": 0.12, "natt_eks_mva": 0.02},
                ],
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 212.5),
                    (5, 375),
                    (10, 637.50),
                    (15, 937.5),
                    (20, 1225),
                    (25, 1550),
                    (50, 2637.5),
                    (float("inf"), 4150),
                ],
            },
        ],
    },
    "custom": {
        "name": "Egendefinert",
        "prisomrade": "NO1",  # Default til NO1, kan overstyres i config
        "supported": True,
        "energiledd_dag_eks_mva": 0.2387,
        "energiledd_natt_eks_mva": 0.0787,
        "url": "",
        # Tom med vilje. Egendefinert har ingen prisliste vi kan lese, så de ti
        # trinnene som sto her var en mal, ikke priser, akkurat den feilen
        # incident 006 handler om. Brukeren oppgir sine egne trinn i
        # oppsettet (`CONF_EGENDEFINERT_KAPASITETSTRINN`), og uten dem er
        # kapasitetsleddet ukjent framfor plausibelt.
        "kapasitetstrinn": [],
    },
    # =========================================================================
    # Nettselskaper som mangler priser (supported: False)
    # Bidra gjerne med priser! Se README.md for instruksjoner.
    # =========================================================================
    "alut": {
        "name": "Alut",
        "prisomrade": "NO4",
        # Alut leverer til Alta, Loppa og Kvænangen (alut.no/om-alut/, verifisert
        # 2026-07-28). Alta og Loppa er Finnmark, Kvænangen er en av Nord-Troms-
        # kommunene, så hele området ligger i tiltakssonen med fritak for både
        # forbruksavgift og mva. Uten dette la vi på 7,13 øre/kWh som ikke skal
        # betales, altså 54% for høyt energiledd.
        "tiltakssone": True,
        "supported": True,
        # Korrigert 2026-05-25: Alut publiserer 13,10 inkl. Enova (vanlig norsk konvensjon).
        # Ren netteierandel: 13,10 - 1,00 = 12,10. Tidligere lagret 13,10 dobbelt-tellet Enova.
        # At prislisten deres viser 13,10 og ikke 20,23 bekrefter tiltakssonen:
        # 12,10 + Enova 1,00 uten forbruksavgift. Gyldig fra 01.07.2025.
        "energiledd_dag_eks_mva": 0.121,  # 12,10 øre/kWh ren energiledd
        "energiledd_natt_eks_mva": 0.121,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://alut.no/nettleie/",
        # Fastleddet følger overbelastningsvernet, ikke målt effekt.
        # Kilde: alut.no/nettleie/ tabell "Nettleie for 2026", kundegruppe
        # "Husholdning og hytter": inntil 3 x 125 A 3 500 kr/år, over 3 x 125 A
        # 4 500 kr/år. Kryssjekket mot fri-nettleie alut.yml (tariff 2025-07-01,
        # metode OV_TREFASE, terskel 0 -> 3500 og 125 -> 4500 kr/år eks. mva).
        # NO4-husholdninger har mva-fritak, så kr/mnd = kr/år / 12.
        "fastledd_metode": FASTLEDD_OV_TREFASE,
        "fastledd_sikringstrinn": [
            {"id": "inntil_3x125a", "label": "Inntil 3 x 125 A", "kr_mnd": 292},
            {"id": "over_3x125a", "label": "Over 3 x 125 A", "kr_mnd": 375},
        ],
        "kapasitetstrinn": [],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.alut.no/om-nettleie",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:alut@33c3301ad3b27896bebd610d250c5c651bb571ac",
                # Alut øker energileddet med 2 øre. Som i 2026 er Enova med i tabellen.
                # https://www.alut.no/aktuelt/nettleien-oker-fra-1-januar-2027
                "energiledd_dag_eks_mva": 0.141,
                "energiledd_natt_eks_mva": 0.141,
                "fastledd_metode": FASTLEDD_OV_TREFASE,
                "fastledd_sikringstrinn": [
                    {"id": "inntil_3x125a", "label": "Inntil 3 x 125 A", "kr_mnd": 300},
                    {"id": "over_3x125a", "label": "Over 3 x 125 A", "kr_mnd": 383.33},
                ],
                "kapasitetstrinn": [],
            },
        ],
    },
    # =========================================================================
    # Area Nett har fra 2027 én tariff for husholdninger og hytter. Energileddene
    # er hentet fra prisbladet minus 1 øre Enova. Områdenøklene bevarer historikken.
    # https://www.area.no/om-oss/nyheter/ny-nettleie-fra-1-januar-2027
    # I 2026 hadde Area tre prisområder. Kilde for alle tre:
    # area.no "Nettleietariffer 2026 inkl enovavgift"
    # (getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf,
    # verifisert 2026-07-28), kryssjekket mot fri-nettleie area-nettinord.yml,
    # area-luostejok.yml og area-lega.yml. Prisbladet er oppgitt inkl. Enova,
    # og hele området ligger i tiltakssonen uten mva og forbruksavgift, så ren
    # energiledd = publisert sats minus 1,00 øre. Alle tolv sesong- og
    # døgnkombinasjonene stemmer med fri-nettleie.
    # =========================================================================
    "area_nett_omrade1": {
        "name": "Area Nett Område 1 (Nordkapp, Måsøy)",
        "prisomrade": "NO4",
        "tiltakssone": True,
        "supported": True,
        # Nordkapp, Måsøy, vestsiden av Porsangerfjorden, samt Kokelv og
        # Refsnes i Hammerfest.
        "energiledd_dag_eks_mva": 0.2989,  # vinter dag (30,89 publisert)
        "energiledd_natt_eks_mva": 0.2689,  # vinter natt (27,89 publisert)
        "energiledd_perioder": [
            {"fra": "01-01", "til": "03-31", "dag_eks_mva": 0.2989, "natt_eks_mva": 0.2689},
            {"fra": "04-01", "til": "12-31", "dag_eks_mva": 0.2689, "natt_eks_mva": 0.2489},
        ],
        "url": "https://www.area.no/kunde-og-nettleie/priser-og-nettleie/",
        "kapasitetstrinn": [
            (2, 525),
            (5, 551),
            (10, 604),
            (15, 840),
            (20, 945),
            (25, 1103),
            (float("inf"), 1365),
        ],
        # Hytter, område 1-3: offisiell månedskolonne (2026), uten mva.
        # https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (2, 578),
                (5, 667),
                (10, 731),
                (15, 1016),
                (20, 1143),
                (25, 1143),
                (float("inf"), 1143),
            ],
        },
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.area.no/getfile.php/133651-1797406645/Dokumenter/2027%20Prisliste%20inkl%20enovaavgift-V3.pdf",
                "kontrollert": "2026-12-16",
                "energiledd_dag_eks_mva": 0.31,
                "energiledd_natt_eks_mva": 0.28,
                "energiledd_perioder": [
                    {"fra": "10-01", "til": "04-30", "dag_eks_mva": 0.31, "natt_eks_mva": 0.28},
                    {"fra": "05-01", "til": "09-30", "dag_eks_mva": 0.28, "natt_eks_mva": 0.25},
                ],
                "dag_start_time": 6,
                "dag_slutt_time": 22,
                "helg_som_natt": False,
                "kjent_fastledd_maks_kw": 100,
                "kapasitetstrinn": [
                    (2, 419),
                    (5, 597),
                    (10, 724),
                    (15, 909),
                    (20, 1022),
                    (25, 1194),
                    (float("inf"), 1477),
                ],
            },
        ],
    },
    "area_nett_omrade2": {
        "name": "Area Nett Område 2 (Karasjok, Porsanger)",
        "prisomrade": "NO4",
        "tiltakssone": True,
        "supported": True,
        # Karasjok og Porsanger, unntatt vestsiden av Porsangerfjorden.
        "energiledd_dag_eks_mva": 0.2989,
        "energiledd_natt_eks_mva": 0.2689,
        "energiledd_perioder": [
            {"fra": "01-01", "til": "03-31", "dag_eks_mva": 0.2989, "natt_eks_mva": 0.2689},
            {"fra": "04-01", "til": "12-31", "dag_eks_mva": 0.2689, "natt_eks_mva": 0.2489},
        ],
        "url": "https://www.area.no/kunde-og-nettleie/priser-og-nettleie/",
        "kapasitetstrinn": [
            (2, 390),
            (5, 527),
            (10, 585),
            (15, 840),
            (20, 945),
            (25, 1102),
            (float("inf"), 1365),
        ],
        # Hytter, område 1-3: offisiell månedskolonne (2026), uten mva.
        # https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (2, 578),
                (5, 667),
                (10, 731),
                (15, 1016),
                (20, 1143),
                (25, 1143),
                (float("inf"), 1143),
            ],
        },
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.area.no/getfile.php/133651-1797406645/Dokumenter/2027%20Prisliste%20inkl%20enovaavgift-V3.pdf",
                "kontrollert": "2026-12-16",
                "energiledd_dag_eks_mva": 0.31,
                "energiledd_natt_eks_mva": 0.28,
                "energiledd_perioder": [
                    {"fra": "10-01", "til": "04-30", "dag_eks_mva": 0.31, "natt_eks_mva": 0.28},
                    {"fra": "05-01", "til": "09-30", "dag_eks_mva": 0.28, "natt_eks_mva": 0.25},
                ],
                "dag_start_time": 6,
                "dag_slutt_time": 22,
                "helg_som_natt": False,
                "kjent_fastledd_maks_kw": 100,
                "kapasitetstrinn": [
                    (2, 419),
                    (5, 597),
                    (10, 724),
                    (15, 909),
                    (20, 1022),
                    (25, 1194),
                    (float("inf"), 1477),
                ],
            },
        ],
    },
    "area_nett_omrade3": {
        "name": "Area Nett Område 3 (Gamvik, Lebesby)",
        "prisomrade": "NO4",
        "tiltakssone": True,
        "supported": True,
        "energiledd_dag_eks_mva": 0.269,  # vinter dag (27,90 publisert)
        "energiledd_natt_eks_mva": 0.239,  # vinter natt (24,90 publisert)
        "energiledd_perioder": [
            {"fra": "01-01", "til": "03-31", "dag_eks_mva": 0.269, "natt_eks_mva": 0.239},
            {"fra": "04-01", "til": "12-31", "dag_eks_mva": 0.239, "natt_eks_mva": 0.219},
        ],
        "url": "https://www.area.no/kunde-og-nettleie/priser-og-nettleie/",
        "kapasitetstrinn": [
            (2, 358),
            (5, 465),
            (10, 572),
            (15, 840),
            (20, 945),
            (25, 1102),
            (float("inf"), 1365),
        ],
        # Hytter, område 1-3: offisiell månedskolonne (2026), uten mva.
        # https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (2, 578),
                (5, 667),
                (10, 731),
                (15, 1016),
                (20, 1143),
                (25, 1143),
                (float("inf"), 1143),
            ],
        },
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.area.no/getfile.php/133651-1797406645/Dokumenter/2027%20Prisliste%20inkl%20enovaavgift-V3.pdf",
                "kontrollert": "2026-12-16",
                "energiledd_dag_eks_mva": 0.31,
                "energiledd_natt_eks_mva": 0.28,
                "energiledd_perioder": [
                    {"fra": "10-01", "til": "04-30", "dag_eks_mva": 0.31, "natt_eks_mva": 0.28},
                    {"fra": "05-01", "til": "09-30", "dag_eks_mva": 0.28, "natt_eks_mva": 0.25},
                ],
                "dag_start_time": 6,
                "dag_slutt_time": 22,
                "helg_som_natt": False,
                "kjent_fastledd_maks_kw": 100,
                "kapasitetstrinn": [
                    (2, 419),
                    (5, 597),
                    (10, 724),
                    (15, 909),
                    (20, 1022),
                    (25, 1194),
                    (float("inf"), 1477),
                ],
            },
        ],
    },
    "area_nett": {
        "name": "Area Nett (velg område)",
        "prisomrade": "NO4",
        "tiltakssone": True,
        # Utfaset: én oppføring kan ikke dekke tre prisområder med ulik pris.
        # Skjult for nye oppsett, og `delt_i` gir eksisterende brukere et
        # repair-varsel som ber dem velge område.
        "supported": False,
        "delt_i": ["area_nett_omrade1", "area_nett_omrade2", "area_nett_omrade3"],
        # Interim inntil brukeren velger: område 2, det midterste av de tre.
        # Tidligere lå her 250/350/500/... kr/mnd, tall som ikke finnes i noen
        # av områdene og som bommet med 108 til 275 kr/mnd for alle. Område 2
        # er feil for to av tre, men nærmere for alle enn det som sto her.
        "energiledd_dag_eks_mva": 0.2989,
        "energiledd_natt_eks_mva": 0.2689,
        "energiledd_perioder": [
            {"fra": "01-01", "til": "03-31", "dag_eks_mva": 0.2989, "natt_eks_mva": 0.2689},
            {"fra": "04-01", "til": "12-31", "dag_eks_mva": 0.2689, "natt_eks_mva": 0.2489},
        ],
        "url": "https://www.area.no/kunde-og-nettleie/priser-og-nettleie/",
        "kapasitetstrinn": [
            (2, 390),
            (5, 527),
            (10, 585),
            (15, 840),
            (20, 945),
            (25, 1102),
            (float("inf"), 1365),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.area.no/getfile.php/133651-1797406645/Dokumenter/2027%20Prisliste%20inkl%20enovaavgift-V3.pdf",
                "kontrollert": "2026-12-16",
                "energiledd_dag_eks_mva": 0.31,
                "energiledd_natt_eks_mva": 0.28,
                "energiledd_perioder": [
                    {"fra": "10-01", "til": "04-30", "dag_eks_mva": 0.31, "natt_eks_mva": 0.28},
                    {"fra": "05-01", "til": "09-30", "dag_eks_mva": 0.28, "natt_eks_mva": 0.25},
                ],
                "dag_start_time": 6,
                "dag_slutt_time": 22,
                "helg_som_natt": False,
                "kjent_fastledd_maks_kw": 100,
                "kapasitetstrinn": [
                    (2, 419),
                    (5, 597),
                    (10, 724),
                    (15, 909),
                    (20, 1022),
                    (25, 1194),
                    (float("inf"), 1477),
                ],
            },
        ],
    },
    "asker_nett": {
        "name": "Asker Nett",
        "prisomrade": "NO1",
        "supported": True,
        # Kilde: https://askernett.no/prisliste-for-privatkunder-okt-2026/
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.2987,
        "energiledd_natt_eks_mva": 0.1987,
        "url": "https://askernett.no/prisliste-for-privatkunder-okt-2026/",
        # Prislisten definerer bare dag 06-22 og natt 22-06, uten helgeunntak.
        "helg_som_natt": False,
        "kapasitetstrinn": [
            (2, 225),
            (5, 320),
            (10, 500),
            (15, 850),
            (20, 1090),
            (25, 1350),
            (50, 2130),
            (75, 3150),
            (100, 4200),
            (float("inf"), 7300),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://askernett.no/prisliste-privatkunder-2027/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:asker@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.3248,
                "energiledd_natt_eks_mva": 0.2128,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 250),
                    (5, 370),
                    (10, 570),
                    (15, 950),
                    (20, 1250),
                    (25, 1550),
                    (50, 2450),
                    (75, 3500),
                    (100, 4830),
                    (float("inf"), 8400),
                ],
            },
        ],
    },
    "barents_nett": {
        "name": "Barents Nett",
        "prisomrade": "NO4",
        "tiltakssone": True,  # Finnmark - fritatt for mva og forbruksavgift
        "supported": True,
        # Tiltakssone: ren energiledd 10,75 øre + Enova 1,0 = 11,75 øre/kWh sluttpris.
        # Kilde: https://www.barents-nett.no/getfile.php/1315602-1790233965/Bilder/Nett/Nettleiebrosjyre%2001.10.2026.pdf
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.1075,
        "energiledd_natt_eks_mva": 0.1075,
        "url": "https://www.barents-nett.no/kundeservice/nett-og-nettleie/",
        "kapasitetstrinn": [
            {"min": 0, "max": 2, "pris": 491},
            {"min": 2, "max": 5, "pris": 541},
            {"min": 5, "max": 10, "pris": 589},
            {"min": 10, "max": 15, "pris": 639},
            {"min": 15, "max": 20, "pris": 737},
            {"min": 20, "max": 999, "pris": 884},
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.barents-nett.no/getfile.php/1315964-1797325691/Dokumenter/Nett/Nettleie/Nettleiebrosjyre%2001.01.2027.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:barentsnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.1188,
                "energiledd_natt_eks_mva": 0.1188,
                "kapasitetstrinn": [
                    {"min": 0, "max": 2, "pris": 542},
                    {"min": 2, "max": 5, "pris": 598},
                    {"min": 5, "max": 10, "pris": 651},
                    {"min": 10, "max": 15, "pris": 706},
                    {"min": 15, "max": 20, "pris": 814},
                    {"min": 20, "max": 999, "pris": 977},
                ],
            },
        ],
    },
    "bindal_kraftnett": {
        "terskel_inkludert": False,
        "name": "Bindal Kraftnett",
        "prisomrade": "NO3",
        "avgiftssone": "nord_norge",  # Bindal er i Nordland (mva-fritak), men NO3 prisomrade
        "supported": True,
        # Nordland (mva-fritak). Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        # NB: Kun 2025-tariffer tilgjengelig. 2026-priser ikke publisert.
        "energiledd_dag_eks_mva": 0.263,  # 26,30 øre/kWh ren energiledd (2025, nord_norge)
        "energiledd_natt_eks_mva": 0.213,  # 21,30 øre/kWh ren energiledd (2025, nord_norge)
        "url": "https://bindalkraftlag.no/tariffer",
        # Kapasitetstrinn: fri-nettleie bindalkraftlag.yml, tariff gyldig fra 2025-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (5, 264),
            (10, 395),
            (15, 580),
            (20, 738),
            (25, 896),
            (30, 1055),
            (50, 1318),
            (75, 2109),
            (100, 3164),
            (float("inf"), 3954),
        ],
    },
    "breheim_nett": {
        "name": "Breheim Nett",
        "prisomrade": "NO5",
        "supported": True,
        # (tidligere Luster Energiverk)
        # Verifisert 2026-09-13 mot Breheim Nett sin egen prisside
        # (breheimnett.no/nettleige-for-kundar-under-100-000-kwh-i-arsforbruk2026,
        # tariff 2026). Siden oppgir "Alle prisar er inklusiv forbruksavgift,
        # avgift til energifondet og 25% mva": dag 28,29 og natt 18,29 øre/kWh.
        # (28,29 - 8,9125 - 1,25) / 1,25 = 14,5016, natt tilsvarende 6,5016.
        "energiledd_dag_eks_mva": 0.14502,  # 14,50 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.06502,  # 6,50 øre/kWh ren energiledd (2026)
        "url": "https://www.breheimnett.no/nettleige-for-kundar-under-100-000-kwh-i-arsforbruk2026",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme prisside
        # (verifisert 2026-09-13). Fastleddet slås opp med "snittet av dei 3
        # timane de brukar mest straum i månaden", frå tre ulike dagar.
        "kapasitetstrinn": [
            (5, 225),
            (10, 450),
            (15, 675),
            (20, 900),
            (25, 1138),
            (50, 2263),
            (75, 3400),
            (100, 4538),
            (150, 6800),
            (200, 9075),
            (float("inf"), 13613),
        ],
    },
    "bomlo_kraftnett": {
        "name": "Bømlo Kraftnett",
        "prisomrade": "NO5",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        "energiledd_dag_eks_mva": 0.35502,  # 35,50 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.28998,  # 29,00 øre/kWh ren energiledd (2026)
        "url": "https://bomlo-kraftnett.no/nettleige",
        # Kapasitetstrinn: fri-nettleie bomlokraftnett.yml, tariff gyldig fra 2026-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 210),
            (5, 300),
            (10, 400),
            (15, 525),
            (20, 700),
            (25, 875),
            (50, 2000),
            (75, 3000),
            (100, 4000),
            (float("inf"), 5000),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://bomlo-kraftnett.no/uploads/Tariffar-B%C3%B8mlo-Kraftnett-AS-gjeldande-fr%C3%A5-01.01.27_2026-12-21-075353_lcyo.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:bomlokraftnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.306,
                "energiledd_natt_eks_mva": 0.259,
                # Tariffheftet angir dag 06-22 og natt 22-06 uten helgeunntak.
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 230),
                    (5, 360),
                    (10, 515),
                    (15, 750),
                    (20, 980),
                    (25, 1250),
                    (50, 2000),
                    (75, 3250),
                    (100, 4375),
                    (float("inf"), 6250),
                ],
            },
        ],
    },
    "de_nett": {
        "name": "De Nett",
        "prisomrade": "NO2",
        "supported": True,
        # Verifisert 2026-09-13 mot DE Nett sin egen PDF "NETTLEIETARIFFER FRA
        # 01.01.2026" (denett.no/uploads/Nettleietariffer-fra-01.01.2026_2026-01-05-091824_kcoc.pdf).
        # Vinter (okt-mars): dag 31,40 / natt 28,40 øre/kWh ren energiledd.
        # Sommer (apr-sep): dag 26,60 / natt 23,60 øre/kWh ren energiledd.
        # PDF-en oppgir base + "Reduksjon energiledd natt" 3,00 øre/kWh (eks. mva).
        "energiledd_dag_eks_mva": 0.314,
        "energiledd_natt_eks_mva": 0.284,
        "energiledd_perioder": [
            {"fra": "10-01", "til": "03-31", "dag_eks_mva": 0.314, "natt_eks_mva": 0.284},
            {"fra": "04-01", "til": "09-30", "dag_eks_mva": 0.266, "natt_eks_mva": 0.236},
        ],
        "url": "https://denett.no/priser-tariffer/",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme PDF (verifisert
        # 2026-09-13). "Månedsmaks er gjennomsnittet av dine 3 høyeste
        # døgnmakser innenfor en måned", altså NVE-modellen.
        "kapasitetstrinn": [
            (2, 358),
            (5, 461),
            (10, 564),
            (15, 778),
            (20, 984),
            (25, 1196),
            (50, 1815),
            (75, 2860),
            (100, 3905),
            (150, 5500),
            (200, 7563),
            (float("inf"), 10690),
        ],
    },
    "elmea": {
        "name": "Elmea",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.379,  # 37,90 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.256,  # 25,60 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://www.elmea.no/nettleiepriser/",
        "kapasitetstrinn": [
            (2, 327),
            (5, 489),
            (10, 747),
            (15, 1070),
            (20, 1392),
            (25, 1715),
            (50, 2683),
            (75, 4297),
            (100, 5911),
            (200, 11558),
            (float("inf"), 24468),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.elmea.no/nettleiepriser/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:elmea@33c3301ad3b27896bebd610d250c5c651bb571ac",
                "energiledd_dag_eks_mva": 0.409,
                "energiledd_natt_eks_mva": 0.276,
                # Samme klokkeslett alle ukedager, se https://www.elmea.no/nettleie/
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 353),
                    (5, 527),
                    (10, 805),
                    (15, 1154),
                    (20, 1501),
                    (25, 1849),
                    (50, 2893),
                    (75, 4633),
                    (100, 6373),
                    (200, 12461),
                    (float("inf"), 26380),
                ],
            },
        ],
    },
    "enida": {
        "name": "Enida",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Verifisert 2026-09-13 mot Enida sitt eget tariffhefte "NETTLEIE PRISER
        # fra 01.01.2026" (enida.no/uploads/Tariffhefte-Enida-01.01.2026.pdf).
        # Heftet har egen "Ekskl. mva"-kolonne, og avgiftene står i egen tabell,
        # så tallene er ren nettleie: 27,00 dag og 21,00 natt/helg øre/kWh.
        # Sto 26,998/20,998, som var regnet bakover fra en inkl-alt-pris.
        "energiledd_dag_eks_mva": 0.27,  # 27,00 øre/kWh ren energiledd (01.01.2026)
        "energiledd_natt_eks_mva": 0.21,  # 21,00 øre/kWh natt og helg (01.01.2026)
        "url": "https://enida.no/strompris",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme tariffhefte
        # (verifisert 2026-09-13). "Snittet av de 3 høyeste timene i løpet av
        # måneden. De 3 timene ... hentes fra 3 forskjellige dager."
        "kapasitetstrinn": [
            (2, 290),
            (5, 350),
            (10, 475),
            (15, 569),
            (20, 679),
            (25, 790),
            (50, 1250),
            (75, 1875),
            (100, 2500),
            (float("inf"), 5000),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-02-01",
                "kilde": "https://enida.no/uploads/Tariffhefte-01.02.2027.pdf",
                "kontrollert": "2026-12-29",
                "energiledd_dag_eks_mva": 0.3192,
                "energiledd_natt_eks_mva": 0.2310,
                "kapasitetstrinn": [
                    (2, 290),
                    (5, 350),
                    (10, 510),
                    (15, 750),
                    (20, 937.50),
                    (25, 1225),
                    (50, 1937.50),
                    (75, 3125),
                    (100, 4125),
                    (float("inf"), 6250),
                ],
            },
        ],
    },
    "everket": {
        "name": "Everket",
        "prisomrade": "NO1",
        "supported": True,
        # Korrigert 2026-05-25: feil prisomrade (sto NO2, Everket er Notodden = NO1).
        # Også feil tall: tidligere kopiert fra Midtnett. Riktig flat 19,20 fra 01.10.2025.
        # Verifisert 2026-09-13 mot Everket sin egen prisliste
        # (everket-notodden.no/uploads/260617-Nettleiepriser-Everket.pdf,
        # "PRISER HOS EVERKET (gyldig fra 1.Oktober 2025)"). Prislisten har egen
        # "Eks.mva"-kolonne, og avgiftene kommer i tillegg, så 19,20 er ren
        # nettleie. Everket holdt nettleien uendret inn i 2026.
        "energiledd_dag_eks_mva": 0.192,
        "energiledd_natt_eks_mva": 0.192,
        "url": "https://everket-notodden.no/nettleiepriser",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme prisliste
        # (verifisert 2026-09-13). "Kapasitetsledd bestemmes av gjennomsnittet
        # av de tre høyeste døgnmaksene dine i løpet av en måned."
        "kapasitetstrinn": [
            (2, 310),
            (5, 380),
            (10, 480),
            (15, 630),
            (20, 780),
            (25, 1000),
            (50, 1350),
            (75, 1850),
            (100, 2500),
            (150, 3400),
            (200, 4500),
            (float("inf"), 6000),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2026-11-01",
                "kilde": "https://everket-notodden.no/uploads/261101-Nettleiepriser-Everket.pdf",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:everket@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.252,
                "energiledd_natt_eks_mva": 0.252,
                "kapasitetstrinn": [
                    (2, 310),
                    (5, 380),
                    (10, 480),
                    (15, 630),
                    (20, 780),
                    (25, 1000),
                    (50, 1350),
                    (75, 1850),
                    (100, 2500),
                    (150, 3400),
                    (200, 4500),
                    (float("inf"), 6000),
                ],
            },
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://everket-notodden.no/uploads/2701-Nettleiepriser-Everket-6af40229ce5256fa.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:everket@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.288,
                "energiledd_natt_eks_mva": 0.288,
                "kapasitetstrinn": [
                    (2, 310),
                    (5, 380),
                    (10, 480),
                    (15, 630),
                    (20, 780),
                    (25, 1000),
                    (50, 1350),
                    (75, 1850),
                    (100, 2500),
                    (150, 3400),
                    (200, 4500),
                    (float("inf"), 6000),
                ],
            },
        ],
    },
    "fjellnett": {
        "name": "Fjellnett",
        "prisomrade": "NO3",
        "supported": True,
        # Kilde: fjellnett.no/nettleie/nettleiepriser/ "Privatkunder fra
        # 1.7.2026". Siden oppgir selv eks-avgift-tallene: energiledd 14,80
        # øre/kWh, grunnbeløp 2 000 kr/år, fastledd effekt 589 kr/kW/år.
        # fri-nettleie fjellnett.yml har samme tariff fra 2026-07-01 (hentet
        # 2026-09-12).
        "energiledd_dag_eks_mva": 0.148,  # 14,80 øre/kWh ren energiledd (01.07.2026)
        "energiledd_natt_eks_mva": 0.148,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.fjellnett.no/nettleie/nettleiepriser/",
        # Fjellnett har ingen trinn: fastleddet er grunnbeløp + sats per kW, der
        # kW er snittet av de fem høyeste sesongvektede ukestoppene over
        # løpende tolv måneder. Sesongfaktorene står i samme tabell på siden.
        # Modellen i detalj står i "Nettleieforklaring og fellesbestemmelser
        # 2026" (fjellnett.no/nettleie/avtaler-og-vilkar/fellesbestemmelser/,
        # lest 2026-09-12), som er kilden for tre ting prislisten ikke sier:
        # kun én effekt per uke teller, hele uken vektes med mandagens måned
        # også når uken krysser et månedsskifte, og en ny kunde regnes "fra
        # oppstart av kontrakt" framfor å vente på tolv måneders historikk.
        "fastledd_metode": FASTLEDD_FEM_VEKTET_AR,
        "fastledd_lineaer": {
            "grunnbelop_aar_eks_mva": 2000,
            "sats_kw_aar_eks_mva": 589,
        },
        "fastledd_sesongfaktor": {
            1: 1.00,
            2: 1.00,
            3: 0.85,
            4: 0.50,
            5: 0.30,
            6: 0.25,
            7: 0.25,
            8: 0.25,
            9: 0.30,
            10: 0.45,
            11: 0.70,
            12: 0.95,
        },
        "kapasitetstrinn": [],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.fjellnett.no/nettleie/nettleiepriser/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:fjellnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.1718,
                "energiledd_natt_eks_mva": 0.1718,
                "fastledd_metode": FASTLEDD_FEM_VEKTET_AR,
                "fastledd_lineaer": {
                    "grunnbelop_aar_eks_mva": 2000,
                    "sats_kw_aar_eks_mva": 645,
                },
                "fastledd_sesongfaktor": {
                    1: 1.00,
                    2: 1.00,
                    3: 0.85,
                    4: 0.50,
                    5: 0.30,
                    6: 0.25,
                    7: 0.25,
                    8: 0.25,
                    9: 0.30,
                    10: 0.45,
                    11: 0.70,
                    12: 0.95,
                },
                "kapasitetstrinn": [],
            },
        ],
    },
    "fore": {
        "terskel_inkludert": False,
        "name": "Føre",
        "prisomrade": "NO2",
        "supported": True,
        # Korrigert 2026-05-25: tidligere 11,16 hadde trukket avgifter dobbelt.
        # Riktig flat 19,29 ren energiledd. Føre publiserer "Energiledd eks. mva" + avgifter separat.
        # Kapasitetsbasert modell, ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.1929,
        "energiledd_natt_eks_mva": 0.1929,
        "url": "https://foere.net/nettleie/",
        # Verifisert 2026-09-13 mot Føre sin egen prisside (foere.net/nettleie,
        # "Dette er prisen på nettleie fra 1.1.2026"): energiledd 19,29 øre/kWh
        # eks. mva, avgiftene i egen tabell under. Uendret fra 2025-tariffen.
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme side. Spranget
        # 723,8 -> 1381,3 mellom 20 og 25 kW er ekte, ikke en tastefeil.
        # "Månedsmaks er gjennomsnitt av dine 3 høyeste døgnmakser innenfor en
        # kalendermåned."
        "kapasitetstrinn": [
            (2, 329),
            (5, 428),
            (10, 526),
            (15, 625),
            (20, 724),
            (25, 1381),
            (50, 2039),
            (75, 2696),
            (100, 3354),
            (150, 4011),
            (200, 4669),
            (float("inf"), 5326),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://foere.net/nettleie/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:foere@7d646bf53ae768449a27832322214d51f6e0e473",
                # Første trinn er under 2 kW, neste er 2 til 4,99 kW.
                "terskel_inkludert": True,
                "energiledd_dag_eks_mva": 0.2193,
                "energiledd_natt_eks_mva": 0.2193,
                "kapasitetstrinn": [
                    (2, 372.5),
                    (5, 483.75),
                    (10, 595),
                    (15, 706.25),
                    (20, 818.75),
                    (25, 1562.5),
                    (50, 2306.25),
                    (75, 3050),
                    (100, 3795),
                    (150, 4538.75),
                    (200, 5283.75),
                    (float("inf"), 6027.5),
                ],
            },
        ],
    },
    "griug": {
        "name": "Griug",
        "prisomrade": "NO1",
        "supported": True,
        # Griug har ikke dag/natt-differensiering, bruker samme sats for begge.
        "energiledd_dag_eks_mva": 0.12318,  # 12,32 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.12318,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.griug.no/nettleie/priser-nettleie",
        "kapasitetstrinn": [
            (2, 250),
            (5, 380),
            (10, 570),
            (15, 730),
            (20, 920),
            (25, 1115),
            (50, 2085),
            (75, 3060),
            (100, 4110),
            (float("inf"), 8150),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.griug.no/nettleie/priser-nettleie/nettleiepriser-2027/nettleie-for-husholdning-og-fritidsbolig/",
                "kontrollert": "2026-12-26",
                "energiledd_dag_eks_mva": 0.165,
                "energiledd_natt_eks_mva": 0.165,
                "kjent_fastledd_maks_kw": 2000,
                "kjent_fastledd_maks_kw_inkludert": True,
                "kapasitetstrinn": [
                    (2, 335),
                    (5, 510),
                    (10, 765),
                    (15, 1065),
                    (20, 1360),
                    (25, 1625),
                    (50, 2565),
                    (75, 4100),
                    (100, 5505),
                    (float("inf"), 10915),
                ],
            },
        ],
    },
    "haringnett": {
        "name": "Haringnett",
        "prisomrade": "NO5",
        "supported": True,
        # Fra 2026-01-01: https://www.haringnett.no/s/Hn-nettleigeprisar-privat-og-nring-01012026.pdf
        "energiledd_dag_eks_mva": 0.245,
        "energiledd_natt_eks_mva": 0.165,
        "url": "https://www.haringnett.no/nettleigeprisar",
        # Privatprisen stopper ved 25 kW. Trinn 7-10 gjelder kun næringskunder.
        "kjent_fastledd_maks_kw": 25,
        "kjent_fastledd_maks_kw_inkludert": True,
        "kapasitetstrinn": [
            (2, 275),
            (5, 375),
            (10, 575),
            (15, 875),
            (20, 1050),
            (float("inf"), 1250),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2026-08-01",
                "kilde": "https://www.haringnett.no/s/Nett_Tariffhefte_01_08_2026_Haringnett.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:haringnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.3,
                "energiledd_natt_eks_mva": 0.22,
                "kjent_fastledd_maks_kw": 25,
                "kjent_fastledd_maks_kw_inkludert": True,
                "kapasitetstrinn": [
                    (2, 275),
                    (5, 375),
                    (10, 575),
                    (15, 875),
                    (20, 1050),
                    (float("inf"), 1250),
                ],
            },
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.haringnett.no/s/Nett_Tariffhefte_01_01_2027_Haringnett.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:haringnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.34,
                "energiledd_natt_eks_mva": 0.26,
                "kjent_fastledd_maks_kw": 25,
                "kjent_fastledd_maks_kw_inkludert": True,
                "kapasitetstrinn": [
                    (2, 275),
                    (5, 375),
                    (10, 575),
                    (15, 875),
                    (20, 1050),
                    (float("inf"), 1250),
                ],
            },
        ],
    },
    "havnett": {
        "name": "Havnett",
        "prisomrade": "NO5",
        "supported": True,
        # (Austevoll Kraftlag SA). Flat sats - ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.29718,  # 29,72 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.29718,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://havnett.as/priser/nettleigetariff/",
        # Kapasitetstrinn: fri-nettleie havnett.yml, tariff gyldig fra 2024-08-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (5, 250),
            (10, 320),
            (15, 563),
            (20, 788),
            (float("inf"), 863),
        ],
    },
    "holand_setskog": {
        "name": "Høland og Setskog Elverk",
        "prisomrade": "NO1",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Oppdatert 2026-09-12 til tariffen fra 01.08.2026. Kilde: HSEV sin
        # prisliste hsev.no/uploads/2026-07-06-HSEV-nettleie-privatkunder-
        # 2026-08-01-1.pdf, som oppgir dag 44,54 og natt/helg 39,54 øre/kWh
        # inkl. alle avgifter.
        "energiledd_dag_eks_mva": 0.27502,  # 27,50 øre/kWh ren energiledd (01.08.2026)
        "energiledd_natt_eks_mva": 0.23502,  # 23,50 øre/kWh ren energiledd (01.08.2026)
        "url": "https://hsev.no/nettleie",
        # Kapasitetsledd i kr/mnd, ordrett fra HSEV sin prisliste gjeldende
        # 01.08.2026 (samme PDF som energileddet over). Identisk med fri-nettleie
        # holandogsetskogelverk.yml omregnet fra kr/år eks. mva.
        "kapasitetstrinn": [
            (2, 265),  # 0-2 kW: 265 kr/mnd
            (5, 300),  # 2-5 kW: 300 kr/mnd
            (10, 470),  # 5-10 kW: 470 kr/mnd
            (15, 590),  # 10-15 kW: 590 kr/mnd
            (20, 760),  # 15-20 kW: 760 kr/mnd
            (25, 925),  # 20-25 kW: 925 kr/mnd
            (50, 1800),  # 25-50 kW: 1800 kr/mnd
            (75, 2700),  # 50-75 kW: 2700 kr/mnd
            (100, 3500),  # 75-100 kW: 3500 kr/mnd
            (float("inf"), 7000),  # >100 kW: 7000 kr/mnd
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://hsev.no/uploads/2027-01-01-HSEV-nettleie-privatkunder_2026-12-18-063215_twpd.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:holandogsetskogelverk@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.2992,
                "energiledd_natt_eks_mva": 0.23824,
                "kapasitetstrinn": [
                    (2, 263),
                    (5, 363),
                    (10, 553),
                    (15, 732),
                    (20, 900),
                    (25, 1200),
                    (50, 2100),
                    (75, 3000),
                    (100, 4000),
                    (float("inf"), 8000),
                ],
            },
        ],
    },
    "indre_hordaland": {
        "name": "Indre Hordaland Kraftnett",
        "prisomrade": "NO5",
        "supported": True,
        # Flat sats - ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.29,  # 29,00 øre/kWh ren energiledd (per 01.06.2026)
        "energiledd_natt_eks_mva": 0.29,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://ihk.no/prisar/nettleige",
        # Verifisert 2026-09-13 mot IHK sin egen prisside (ihk.no/prisar/nettleige,
        # "gjeldande frå 01.06.2026"). Privat oppgis inkl. alle avgifter, 46,41
        # øre/kWh: (46,41 - 8,9125 - 1,25) / 1,25 = 28,998. Næringstariffen på
        # samme side står som 29 øre "utan mva", som bekrefter 29,0.
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme side; hvert trinn
        # er nøyaktig næringstrinnet * 1,25. "Gjennomsnittet av dei tre timane med
        # høgast forbruk, på tre ulike dagar i førre månad."
        "kapasitetstrinn": [
            (2, 265),
            (5, 340),
            (10, 465),
            (15, 725),
            (20, 1000),
            (25, 1250),
            (50, 2000),
            (75, 3250),
            (100, 4500),
            (float("inf"), 7500),
        ],
    },
    "jaren_everk": {
        "name": "Jæren Everk",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        "energiledd_dag_eks_mva": 0.15998,  # 16,00 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.09998,  # 10,00 øre/kWh ren energiledd (2026)
        "url": "https://jev.no/nettleie-for-kunder-med-forbruk-under-100-000-kwh-2-2-2-2-2-2-2-2",
        # Kapasitetstrinn: fri-nettleie jaereneverk.yml, tariff gyldig fra 2025-09-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 198),
            (5, 319),
            (10, 510),
            (15, 750),
            (20, 991),
            (25, 1231),
            (50, 1951),
            (75, 3153),
            (100, 4354),
            (150, 6156),
            (200, 8555),
            (float("inf"), 10954),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://jev.no/nettleie-for-kunder-med-forbruk-under-100-000-kwh-2-2-2-2-2-2-2-2-2",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:jaereneverk@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.214,
                "energiledd_natt_eks_mva": 0.154,
                "kapasitetstrinn": [
                    (2, 197.5),
                    (5, 318.75),
                    (10, 510),
                    (15, 750),
                    (20, 991.2),
                    (25, 1231.25),
                    (50, 1951.25),
                    (75, 3152.5),
                    (100, 4353.75),
                    (150, 6156.25),
                    (200, 8555),
                    (float("inf"), 10953.75),
                ],
            },
        ],
    },
    "ke_nett": {
        "name": "KE Nett",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Verifisert 2026-11-16 mot KE Netts egen prisside, "Gjeldende priser
        # fra 1. oktober 2026". Siden har egen kolonne eks. avgifter, så
        # tallene er ren nettleie. Dag er hverdag 06-22, natt 22-06 og helg.
        "energiledd_dag_eks_mva": 0.24,  # 24,00 øre/kWh (01.10.2026)
        "energiledd_natt_eks_mva": 0.13,  # 13,00 øre/kWh natt og helg (01.10.2026)
        "url": "https://ke-nett.no/kunde-og-nettleie/priser-og-vilkar/nettleiepriser/",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme side. Stemmer
        # med fri-nettleie kenett.yml.
        "kapasitetstrinn": [
            (5, 262.50),
            (10, 387.50),
            (15, 575),
            (20, 850),
            (25, 1025),
            (50, 2075),
            (75, 2637.50),
            (100, 3512.50),
            (float("inf"), 6750),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://ke-nett.no/kunde-og-nettleie/priser-og-vilkar/nettleiepriser/",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:kenett@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.26,
                "energiledd_natt_eks_mva": 0.15,
                "kapasitetstrinn": [
                    (5, 268.75),
                    (10, 437.5),
                    (15, 650),
                    (20, 962.5),
                    (25, 1162.5),
                    (50, 2325),
                    (75, 2962.5),
                    (100, 3937.5),
                    (float("inf"), 7487.5),
                ],
            },
        ],
    },
    "klive": {
        "name": "Klive",
        "prisomrade": "NO3",
        "supported": True,
        # Kapasitetsbasert modell, ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.1763,  # 17,63 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.1763,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://klive.no/har-strom/nettleiepriser/",
        # Kapasitetstrinn: fri-nettleie klive.yml, tariff gyldig fra 2024-11-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (5, 481),
            (10, 597),
            (15, 792),
            (20, 1057),
            (25, 1321),
            (50, 2642),
            (75, 3963),
            (100, 5284),
            (150, 7926),
            (200, 10568),
            (300, 15852),
            (500, 26419),
            (float("inf"), 36987),
        ],
    },
    "kystnett": {
        "name": "Kystnett",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        # Kilde: https://kystnett.no/Nettleie/?Article=68
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.17,
        "energiledd_natt_eks_mva": 0.17,
        "url": "https://kystnett.no/nettleie",
        "kapasitetstrinn": [
            (5, 508),
            (10, 916),
            (15, 1324),
            (20, 1733),
            (25, 2141),
            (50, 3366),
            (75, 5407),
            (100, 7448),
            (150, 10510),
            (float("inf"), 14593),
        ],
    },
    "lucerna": {
        "name": "Lucerna",
        "prisomrade": "NO4",
        "tiltakssone": True,  # Hammerfest (Finnmark) - fritak for mva og forbruksavgift
        "supported": True,
        # Tiltakssone: ingen forbruksavgift, ingen mva, kun Enova 1,0 øre/kWh.
        # Coordinator legger på Enova: dag 19,32 + 1,0 = 20,32 øre, natt 13,32 + 1,0 = 14,32 øre.
        "energiledd_dag_eks_mva": 0.1932,  # 19,32 øre/kWh ren energiledd (2026, tiltakssone)
        "energiledd_natt_eks_mva": 0.1332,  # 13,32 øre/kWh ren energiledd (2026, tiltakssone)
        "url": "https://www.lucerna.no/priser",
        # Verifisert 2026-09-13 mot Lucerna sin egen prisside (lucerna.no/priser):
        # dagsats 19,32 og nattsats 13,32 øre/kWh, "fritak for forbruksavgift og
        # mva til husholdninger", Enova 1,0 øre kommer i tillegg. Siden oppgir
        # ingen "gjeldende fra"-dato, bare "f.t", så tariffdatoen er ubelagt.
        # Kapasitetstrinn i kr/mnd, ordrett fra samme side. De flate spranga over
        # 25 kW (649/713/778) er ekte. Kilden stopper på 75-100 kW; at alt over
        # 100 kW også betaler 778 er vår egen ekstrapolering.
        "kapasitetstrinn": [
            (2, 259),
            (5, 311),
            (10, 376),
            (15, 415),
            (20, 519),
            (25, 584),
            (50, 649),
            (75, 713),
            (float("inf"), 778),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.lucerna.no/priser",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:lucerna@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.21,
                "energiledd_natt_eks_mva": 0.145,
                "kapasitetstrinn": [
                    (2, 270),
                    (5, 350),
                    (10, 490),
                    (15, 640),
                    (20, 850),
                    (25, 1090),
                    (50, 1600),
                    (75, 2400),
                    (100, 3000),
                    (float("inf"), 5200),
                ],
            },
        ],
    },
    "lysna": {
        "name": "Lysna",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.3203,  # 32,03 øre/kWh ren energiledd (2026)
        # Natt oppdatert 2026-09-12 til tariffen fra 01.08.2026. Kilde:
        # lysna.no/prisar-for-private-kundar, som oppgir dag kl. 06-22 til 50,2
        # og natt til 42,7 øre/kWh inkl. alle avgifter. Dagsatsen vår på 32,03
        # stemte alt; natten lå 2 øre for lavt.
        "energiledd_natt_eks_mva": 0.2603,  # 26,03 øre/kWh ren energiledd (01.08.2026)
        "url": "https://lysna.no/prisar-for-private-kundar",
        # Kapasitetsledd i kr/mnd inkl. mva, ordrett fra lysna.no sin egen tabell
        # gjeldende 01.08.2026. Tabellen har fått et trinn til (25-50 kW), og siste
        # trinn dekker alt over 25 kW slik fri-nettleie lysna.yml modellerer det.
        "kapasitetstrinn": [
            (2, 375),  # 0-2 kW: 375 kr/mnd
            (5, 456),  # 2-5 kW: 456 kr/mnd
            (10, 550),  # 5-10 kW: 550 kr/mnd
            (15, 725),  # 10-15 kW: 725 kr/mnd
            (20, 944),  # 15-20 kW: 944 kr/mnd
            (25, 1225),  # 20-25 kW: 1225 kr/mnd
            (float("inf"), 1875),  # >25 kW: 1875 kr/mnd
        ],
    },
    "meloy_energi": {
        "name": "Meløy Energi",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.274,  # 27,40 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.174,  # 17,40 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://www.meloyenergi.no/ac/nettleie-avregning",
        # Kapasitetstrinn: fri-nettleie meloy.yml, tariff gyldig fra 2026-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 305),
            (5, 366),
            (10, 396),
            (15, 427),
            (20, 457),
            (25, 533),
            (50, 579),
            (75, 640),
            (100, 701),
            (float("inf"), 762),
        ],
    },
    "midtnett": {
        "name": "Midtnett",
        "prisomrade": "NO1",
        "supported": True,
        # Kilde: https://midtnett.no/wp-content/uploads/2026/09/Pris-fra-1.okt-2026.pdf
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.31,
        "energiledd_natt_eks_mva": 0.26,
        "url": "https://midtnett.no/nettleie-informasjon-og-priser/",
        # Prislisten definerer bare dag 06-22 og natt 22-06, uten helgeunntak.
        "helg_som_natt": False,
        "kapasitetstrinn": [
            (5, 275),
            (10, 413),
            (15, 625),
            (20, 938),
            (25, 1250),
            (50, 1746),
            (75, 2620),
            (100, 3250),
            (float("inf"), 3750),
        ],
        # FB22 fra samme offisielle prisliste, inkl. mva som standardtabellen.
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (5, 330),
                (10, 495),
                (15, 750),
                (20, 1125),
                (25, 1500),
                (50, 2096),
                (75, 3144),
                (100, 3900),
                (float("inf"), 4500),
            ],
        },
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://midtnett.no/nettleie-informasjon-og-priser/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:midtnett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.36,
                "energiledd_natt_eks_mva": 0.31,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (5, 313),
                    (10, 500),
                    (15, 750),
                    (20, 1125),
                    (25, 1500),
                    (50, 2250),
                    (75, 3500),
                    (100, 4375),
                    (float("inf"), 6250),
                ],
                "kapasitetstrinn_per_boligtype": {
                    "fritidsbolig": [
                        (5, 375),
                        (10, 600),
                        (15, 900),
                        (20, 1350),
                        (25, 1800),
                        (50, 2700),
                        (75, 4200),
                        (100, 5250),
                        (float("inf"), 7500),
                    ],
                },
            },
        ],
    },
    "modalen_kraftlag": {
        "name": "Modalen Kraftlag",
        "prisomrade": "NO5",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Verifisert 2026-11-16 mot Mostraums egen side: overføring 39 øre/kWh
        # eks. mva, avgiftene i egne linjer.
        "energiledd_dag_eks_mva": 0.39,  # 39,00 øre/kWh (2026)
        "energiledd_natt_eks_mva": 0.39,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.mostraumnett.no/nettprisar",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme side. Overskriften
        # sier fortsatt "frå 01.11.2025", men tallene er de fri-nettleie fører
        # som gyldige fra 2026-11-01.
        "kapasitetstrinn": [
            (2, 78.13),
            (5, 128.75),
            (10, 218.75),
            (15, 308.75),
            (20, 398.75),
            (25, 488.13),
            (50, 900),
            (75, 2650),
            (100, 3500),
            (float("inf"), 6900),
        ],
    },
    "netera": {
        "name": "Netera",
        "prisomrade": "NO3",
        "supported": True,
        # Standardavtalen fra 2026 har flat 20,0 hele året. Netera tilbyr også
        # en valgfri sommer-/vinteravtale; den varianten er ikke modellert her.
        # Kilde: netera.no/nettleie/avtaler/privat/, kontrollert 2026-10-09.
        "energiledd_dag_eks_mva": 0.20,  # 20,0 øre/kWh ren energiledd (2026, flat)
        "energiledd_natt_eks_mva": 0.20,
        "url": "https://www.netera.no/nettleie/avtaler/privat/",
        # Fastleddet følger sikringsstørrelse, og satsen avhenger av
        # systemspenningen (3x230 V IT eller 3x400 V TN). Derfor er radene
        # gjengitt ordrett fra prislisten i stedet for å bli utledet fra ampere.
        # Kilde: netera.no/nettleie/avtaler/privat/ prisliste gyldig fra
        # 01.01.2026 ("Alle priser er inkl. mva"): 0-10 A 230 V 2 000 kr/år,
        # 11-63 A 230 V 4 000, 63-125 A 230 V 8 000, 0-40 A 400 V 4 000,
        # 40-80 A 400 V 8 000. Kryssjekket mot fri-nettleie netera.yml (tariff
        # 2026-01-01, metode OV_TREFASE, 1600/3200/6400 kr/år eks. mva).
        "fastledd_metode": FASTLEDD_OV_TREFASE,
        "fastledd_sikringstrinn": [
            {"id": "230v_0_10", "label": "0-10 A (230 V)", "kr_mnd": 167},
            {"id": "230v_11_63", "label": "11-63 A (230 V)", "kr_mnd": 333},
            {"id": "230v_63_125", "label": "63-125 A (230 V)", "kr_mnd": 667},
            {"id": "400v_0_40", "label": "0-40 A (400 V)", "kr_mnd": 333},
            {"id": "400v_40_80", "label": "40-80 A (400 V)", "kr_mnd": 667},
        ],
        "kapasitetstrinn": [],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://netera.no/nettleie/avtaler/privat/",
                "kontrollert": "2026-12-26",
                # Standardtariffen. 24,1 øre eks. avgifter gir 40,5 øre med avgifter
                # ved prislistens presisjon. Fastbeløpene er 2750, 5500 og 11000 kr/år.
                "energiledd_dag_eks_mva": 0.241,
                "energiledd_natt_eks_mva": 0.241,
                "fastledd_metode": FASTLEDD_OV_TREFASE,
                "fastledd_sikringstrinn": [
                    {"id": "230v_0_10", "label": "0-10 A (230 V)", "kr_mnd": 229.17},
                    {"id": "230v_11_63", "label": "11-63 A (230 V)", "kr_mnd": 458.33},
                    {"id": "230v_63_125", "label": "63-125 A (230 V)", "kr_mnd": 916.67},
                    {"id": "400v_0_40", "label": "0-40 A (400 V)", "kr_mnd": 458.33},
                    {"id": "400v_40_80", "label": "40-80 A (400 V)", "kr_mnd": 916.67},
                ],
                "kapasitetstrinn": [],
            },
        ],
    },
    "noranett_andoy": {
        "name": "Noranett Andøy",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.164,  # 16,40 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.164,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.noranett.no/nettleiepriser/nettleiepriser-andoy-fra-1-1-2026-article4140-2415.html",
        # Verifisert 2026-09-13 mot Noranett sin egen prisside for Andøy fra
        # 1.1.2026: "Alle priser oppgitt eks mva ... Offentlige avgifter kommer i
        # tillegg", altså ren nettleie. Kapasitetstrinn i kr/mnd, ordrett derfra.
        # Noranett skriver "gjennomsnittet av de tre timene med høyest forbruk i
        # måneden" uten å si "tre ulike dager", så at det er NVE-modellen er
        # antatt, ikke belagt av kilden.
        "kapasitetstrinn": [
            (2, 310),
            (4, 410),
            (6, 520),
            (8, 630),
            (10, 730),
            (15, 920),
            (20, 1180),
            (25, 1450),
            (30, 1700),
            (35, 1980),
            (40, 2260),
            (45, 2540),
            (50, 2830),
            (75, 3600),
            (100, 4950),
            (125, 6340),
            (150, 7730),
            (175, 9120),
            (200, 10520),
            (float("inf"), 11910),
        ],
    },
    "noranett_hadsel": {
        "name": "Noranett Hadsel",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.14,  # 14,00 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.09,  # 9,00 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://www.noranett.no/nettleiepriser/nettleiepriser-hadsel-fra-1-1-2026-article4141-2415.html",
        # Verifisert 2026-09-13 mot Noranett sin egen prisside for Hadsel fra
        # 1.1.2026: "Alle priser oppgitt eks mva ... Offentlige avgifter kommer i
        # tillegg", altså ren nettleie. Dag kl. 06-22, natt kl. 22-06.
        # Kapasitetstrinn i kr/mnd, ordrett derfra. Samme forbehold om
        # fastledd-metoden som for Andøy.
        "kapasitetstrinn": [
            (2, 270),
            (4, 350),
            (6, 420),
            (8, 490),
            (10, 560),
            (15, 650),
            (20, 820),
            (25, 980),
            (30, 1170),
            (35, 1330),
            (40, 1490),
            (45, 1650),
            (50, 1820),
            (75, 2280),
            (100, 3090),
            (125, 3940),
            (150, 4810),
            (175, 5690),
            (200, 6560),
            (float("inf"), 7430),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.noranett.no/nettleiepriser/nettleiepriser-hadsel-fra-1-1-2027-article4239-2415.html",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:noranett-hadsel@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.14,
                "energiledd_natt_eks_mva": 0.09,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 290),
                    (4, 370),
                    (6, 450),
                    (8, 530),
                    (10, 600),
                    (15, 700),
                    (20, 880),
                    (25, 1050),
                    (30, 1250),
                    (35, 1430),
                    (40, 1600),
                    (45, 1770),
                    (50, 1950),
                    (75, 2450),
                    (100, 3320),
                    (125, 4230),
                    (150, 5170),
                    (175, 6100),
                    (200, 7040),
                    (float("inf"), 7980),
                ],
            },
        ],
    },
    "nordvest_nett": {
        "name": "Nordvest Nett",
        "prisomrade": "NO3",
        "supported": True,
        # Oppdatert 2026-09-12 til tariffen som gjelder fra 01.07.2026. Kilde:
        # nvn.no/nettleige/nettleie-privatkunder, som oppgir energiledd dag
        # 49,20 og natt 41,70 øre/kWh inkl. alle avgifter. Trukket fra
        # forbruksavgift 8,9125 og Enova 1,25 øre inkl. mva og delt på 1,25 gir
        # ren energiledd eks. mva. Kryssjekket mot fri-nettleie nordvest.yml,
        # som gir nøyaktig samme 31,23/25,23 øre.
        "energiledd_dag_eks_mva": 0.3123,  # 31,23 øre/kWh ren energiledd (01.07.2026)
        "energiledd_natt_eks_mva": 0.2523,  # 25,23 øre/kWh ren energiledd (01.07.2026)
        "url": "https://www.nvn.no/nettleige/nettleie-privatkunder",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra nvn.no sin egen
        # tabell (01.07.2026). Identisk med fri-nettleie nordvest.yml omregnet
        # fra kr/år eks. mva.
        "kapasitetstrinn": [
            (2, 190),
            (5, 466),
            (10, 573),
            (15, 871),
            (20, 1033),
            (25, 1205),
            (50, 2311),
            (75, 3420),
            (100, 4528),
            (float("inf"), 8904),
        ],
    },
    "norefjell_nett": {
        "name": "Norefjell Nett",
        "prisomrade": "NO1",
        "supported": True,
        # Oppdatert 2026-09-12 til tariffen fra 01.08.2026. Kilde: Norefjell
        # Nett sin prisliste norefjell-nett.no/uploads/Nettleiepriser-01.08.2026.pdf,
        # tariff N100 (forbruk under 100 000 kWh/år). Den oppgir energiledd
        # eks. mva direkte, altså i vår egen konvensjon.
        "energiledd_dag_eks_mva": 0.23530,  # 23,53 øre/kWh ren energiledd (01.08.2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.18580,  # 18,58 øre/kWh ren energiledd (01.08.2026, natt 22-06)
        "url": "https://norefjell-nett.no/nettleiepriser",
        # Kapasitetsledd i kr/mnd inkl. mva, ordrett fra Norefjell Nett sin
        # prisliste fra 01.08.2026 (samme PDF som energileddet over), avrundet til
        # hele kroner fra 266,25 / 346,25 / 478,75 og så videre. Identisk med
        # fri-nettleie norefjell.yml omregnet fra kr/år eks. mva.
        "kapasitetstrinn": [
            (2, 266),  # 0-2 kW: 266 kr/mnd
            (5, 346),  # 2-5 kW: 346 kr/mnd
            (10, 479),  # 5-10 kW: 479 kr/mnd
            (15, 719),  # 10-15 kW: 719 kr/mnd
            (20, 931),  # 15-20 kW: 931 kr/mnd
            (25, 1144),  # 20-25 kW: 1144 kr/mnd
            (50, 1863),  # 25-50 kW: 1863 kr/mnd
            (75, 2794),  # 50-75 kW: 2794 kr/mnd
            (100, 3725),  # 75-100 kW: 3725 kr/mnd
            (float("inf"), 5321),  # >100 kW: 5321 kr/mnd
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://norefjell-nett.no/uploads/Nettleiepriser-01.01.2027.pdf",
                "kontrollert": "2026-12-26",
                "energiledd_dag_eks_mva": 0.33,
                "energiledd_natt_eks_mva": 0.26,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 266.25),
                    (5, 346.25),
                    (10, 550),
                    (15, 862.50),
                    (20, 1210),
                    (25, 1487.50),
                    (50, 2421.25),
                    (75, 3631.25),
                    (100, 4842.50),
                    (float("inf"), 6917.50),
                ],
            },
        ],
    },
    "r_nett": {
        "name": "R-Nett",
        "prisomrade": "NO1",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Verifisert 2026-12-01 mot R-Netts prisliste "Nett-tariffer for
        # R-Nett AS, gjeldende fra 01.12.2026". Energiledd eks. alle avgifter,
        # dag 06-22 alle dager.
        "energiledd_dag_eks_mva": 0.3127,  # 31,27 øre/kWh (01.12.2026)
        "energiledd_natt_eks_mva": 0.2167,  # 21,67 øre/kWh (01.12.2026)
        "url": "https://r-nett.no/overforingspriser/",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme prisliste.
        # Stemmer med fri-nettleie rnett.yml.
        "kapasitetstrinn": [
            (5, 393),
            (10, 590),
            (15, 865),
            (20, 1690),
            (25, 2398),
            (50, 3381),
            (75, 5032),
            (100, 7076),
            (float("inf"), 9828),
        ],
    },
    "rakkestad_energi": {
        "name": "Rakkestad Energi",
        "prisomrade": "NO1",
        "supported": True,
        # Nå del av Elvia - bruker Elvia-priser fra sept 2025.
        "energiledd_dag_eks_mva": 0.2899,  # 28,99 øre/kWh ren energiledd (Elvia-priser, jf. fri-nettleie #248, per 01.07.2026)
        "energiledd_natt_eks_mva": 0.1699,  # 16,99 øre/kWh ren energiledd (per 01.07.2026)
        # Rakkestad Energi er na del av Elvia
        "url": "https://www.elvia.no/nettleie/alt-om-nettleiepriser/nettleie-pris/",
        # Samme trinn som Elvia (tariffblad_1_0_standard-tariff_privat_20260701.pdf)
        "kapasitetstrinn": [
            (2, 150),
            (5, 250),
            (10, 420),
            (15, 585),
            (20, 755),
            (25, 925),
            (50, 1760),
            (75, 2600),
            (100, 3440),
            (float("inf"), 6800),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.elvia.no/siteassets/dokumenter/priser/2027/tariffblad-1_0-privat-standard-2027.pdf",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:elvia@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.3288,
                "energiledd_natt_eks_mva": 0.1944,
                "kapasitetstrinn": [
                    (2, 175),
                    (5, 290),
                    (10, 480),
                    (15, 670),
                    (20, 865),
                    (25, 1060),
                    (50, 2010),
                    (75, 2975),
                    (100, 3940),
                    (float("inf"), 7790),
                ],
            },
        ],
    },
    "rk_nett": {
        "name": "RK Nett",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Oppdatert 2026-09-13 til tariffen fra 01.08.2026. Kilde: RK Nett sin
        # egen prisside rauland-nett.no/nettleige, "Prisar nettleige frå
        # 01.08.2026". Tabellen har egen "Eksl. mva"-kolonne og lister
        # forbruksavgift og Energifondet som egne rader, så 23,02 er ren
        # nettleie. Dag og natt er samme sats. Sto 20,134, som var
        # 01.01.2026-tariffen (20,14) regnet bakover fra inkl-mva-tallet.
        "energiledd_dag_eks_mva": 0.2302,  # 23,02 øre/kWh ren energiledd (01.08.2026)
        "energiledd_natt_eks_mva": 0.2302,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.rauland-nett.no/nettleige",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme prisside
        # (01.08.2026). "Kapasitetsleddet vert fastsett utifrå gjennomsnittet av
        # dine tre høgste døgnmaksar i løpet av ein månad."
        "kapasitetstrinn": [
            (2, 305),
            (5, 396),
            (10, 549),
            (15, 701),
            (20, 854),
            (25, 1006),
            (50, 1768),
            (75, 2531),
            (100, 3293),
            (150, 4817),
            (200, 6342),
            (float("inf"), 9147),
        ],
    },
    "romsdalsnett": {
        "name": "Romsdalsnett",
        "prisomrade": "NO3",
        "supported": True,
        # Kilde: https://www.romsdalsnettas.no/s/Tariff-01112026.pdf ("Nettleiepriser
        # gjeldende fra 01.11.2026"), verifisert 2026-11-04. Tariff N100: ukedager
        # dagtid 32,29, helg dagtid og natt kl. 22-06 21,78 øre/kWh ekskl. mva, med
        # avgiftene i egen rad under.
        "energiledd_dag_eks_mva": 0.3229,  # 32,29 øre/kWh ren energiledd (dag)
        "energiledd_natt_eks_mva": 0.2178,  # 21,78 øre/kWh ren energiledd (natt og helg)
        "url": "https://www.romsdalsnettas.no/nettleie/",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme PDF. Spranget
        # mellom 10 og 15 kW er ekte. "Gjennomsnittet av de tre timene du brukte
        # mest strøm måneden før, fordelt på tre ulike dager", altså etterskuddsvis.
        "kapasitetstrinn": [
            (2, 305),
            (5, 381),
            (10, 459),
            (15, 762),
            (20, 1067),
            (25, 1219),
            (50, 1675),
            (75, 2285),
            (100, 2590),
            (float("inf"), 3047),
        ],
    },
    "s_nett": {
        "name": "S-Nett",
        "prisomrade": "NO3",
        "supported": True,
        # Verifisert 2026-05-30 mot fri-nettleie (NVE-referansedata): snett.no
        # oppgir eks. mva, og forbruksavgift/Enova kommer i tillegg. Ikke trekk dem fra.
        "energiledd_dag_eks_mva": 0.264,  # 26,40 øre/kWh ren energiledd (2026, dag)
        "energiledd_natt_eks_mva": 0.2141,  # 21,41 øre/kWh ren energiledd (2026, natt)
        "url": "https://snett.no/nettleie-forbruk-under-100-000-kwh",
        # Kapasitetstrinn: fri-nettleie snett.yml, tariff gyldig fra 2025-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 263),
            (5, 364),
            (10, 526),
            (15, 728),
            (20, 930),
            (25, 1133),
            (50, 1740),
            (75, 2751),
            (100, 3763),
            (150, 5281),
            (200, 7304),
            (float("inf"), 10340),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://snett.no/nettleie-forbruk-under-100-000-kwh",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:snett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.301,
                "energiledd_natt_eks_mva": 0.251,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 299),
                    (5, 415),
                    (10, 598),
                    (15, 829),
                    (20, 1060),
                    (25, 1291),
                    (50, 1984),
                    (75, 3136),
                    (100, 4289),
                    (150, 6021),
                    (200, 8326),
                    (float("inf"), 11788),
                ],
            },
        ],
    },
    "stannum": {
        "name": "Stannum",
        "prisomrade": "NO2",
        "supported": True,
        # Verifisert 2026-05-30 mot fri-nettleie (Stannum PDF 01.10.25): prisen falt
        # 2025-10-01 fra 28,33/25,33 til 25,01/22,01. Helg har ingen reduksjon.
        "energiledd_dag_eks_mva": 0.2501,  # 25,01 øre/kWh ren energiledd (fra 01.10.2025)
        "energiledd_natt_eks_mva": 0.2201,  # 22,01 øre/kWh ren energiledd (fra 01.10.2025)
        "url": "https://stannum.no/nettleiepriser",
        "helg_som_natt": False,
        # Kapasitetstrinn: fri-nettleie stannum.yml, tariff gyldig fra 2025-10-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 316),
            (5, 379),
            (10, 411),
            (15, 474),
            (20, 537),
            (25, 553),
            (50, 600),
            (75, 664),
            (100, 727),
            (float("inf"), 790),
        ],
    },
    "stram": {
        "terskel_inkludert": False,
        "name": "Stram",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.1411,  # 14,11 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.0411,  # 4,11 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://www.stram.no/nettleiepris",
        # Kapasitetstrinn: fri-nettleie stram.yml, tariff gyldig fra 2024-10-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 110),
            (5, 330),
            (10, 441),
            (15, 551),
            (20, 661),
            (25, 771),
            (50, 1982),
            (75, 3194),
            (100, 4405),
            (float("inf"), 6828),
        ],
    },
    "straumen_nett": {
        "name": "Straumen Nett",
        "prisomrade": "NO3",
        "supported": True,
        # Flat sats - ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.18302,  # 18,30 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.18302,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://straumen-nett.no/nettleige/nettleige-private-2026",
        "kapasitetstrinn": [
            (5, 290),
            (10, 334),
            (15, 495),
            (20, 582),
            (25, 873),
            (float("inf"), 1163),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.straumen-nett.no/nettleige/nettleige-private-2027",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:straumen@33c3301ad3b27896bebd610d250c5c651bb571ac",
                # 33,51 øre/kWh inkl. mva og Enova gir (33,51 - 1,25) / 1,25 = 25,808 øre/kWh.
                "energiledd_dag_eks_mva": 0.25808,
                "energiledd_natt_eks_mva": 0.25808,
                "kapasitetstrinn": [
                    (5, 374),
                    (10, 430),
                    (15, 635),
                    (20, 747),
                    (25, 1028),
                    (float("inf"), 1326),
                ],
            },
        ],
    },
    "straumnett": {
        "name": "Straumnett",
        "prisomrade": "NO5",
        "supported": True,
        # Verifisert 2026-05-30 mot fri-nettleie (NVE-referansedata): straumnett.no
        # oppgir energiledd inkl. mva, men forbruksavgift/Enova kommer i tillegg.
        # Tidligere trakk vi feilaktig fra 8,13 øre (forbruksavgift+Enova).
        # 2026: grunnpris 15,96 (natt) / høylast 20,96 (dag), eks. avgifter.
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        "energiledd_dag_eks_mva": 0.2096,  # 20,96 øre/kWh ren energiledd (2026, dag)
        "energiledd_natt_eks_mva": 0.1596,  # 15,96 øre/kWh ren energiledd (2026, natt)
        "url": "https://straumnett.no/prisar-for-nettleige",
        # Kapasitetstrinn: fri-nettleie straumnett.yml, tariff gyldig fra 2026-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 438),
            (5, 526),
            (10, 570),
            (15, 614),
            (20, 658),
            (25, 766),
            (50, 833),
            (75, 920),
            (100, 1008),
            (float("inf"), 1095),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://straumnett.no/prisar-for-nettleige-1",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:straumnett@c794b712818139d8592a4ab8687f966fd77acc03",
                "energiledd_dag_eks_mva": 0.2096,
                "energiledd_natt_eks_mva": 0.1596,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 447.5),
                    (5, 537.5),
                    (10, 582.5),
                    (15, 627.5),
                    (20, 671.25),
                    (25, 783.75),
                    (50, 851.25),
                    (75, 940),
                    (100, 1030),
                    (float("inf"), 1120),
                ],
            },
        ],
    },
    # Svabo Industrinett (NO4) - Kun industrikunder, ikke relevant for husholdninger
    # "svabo_industrinett": {
    #     "name": "Svabo Industrinett",
    #     "prisomrade": "NO4",
    #     "supported": False,
    #     "energiledd_dag_eks_mva": 0,
    #     "energiledd_natt_eks_mva": 0,
    #     "url": "",
    #     "kapasitetstrinn": [],
    # },
    "sygnir": {
        "name": "Sygnir",
        "prisomrade": "NO5",
        "supported": True,
        # Flat sats - ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.22054,  # 22,05 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.22054,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.sygnir.no/s/Nettleigeprisar-1-januar-2026.pdf",
        # Kapasitetstrinn: fri-nettleie sygnir.yml, tariff gyldig fra 2026-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (1, 240),
            (2, 288),
            (3, 338),
            (4, 384),
            (5, 431),
            (6, 504),
            (7, 575),
            (8, 648),
            (9, 720),
            (10, 791),
            (12, 938),
            (14, 1081),
            (16, 1225),
            (18, 1369),
            (20, 1519),
            (40, 2713),
            (float("inf"), 3913),
        ],
    },
    "tendranett": {
        "name": "Tendranett",
        "prisomrade": "NO5",
        "supported": True,
        # Kilde: kraftsystemet 2026.
        "energiledd_dag_eks_mva": 0.2587,  # 25,87 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.2035,  # 20,35 øre/kWh ren energiledd (2026)
        "url": "https://www.tendranett.no/",
        # Kapasitetstrinn: fri-nettleie tendranett.yml, tariff gyldig fra 2026-01-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 230),
            (5, 299),
            (10, 368),
            (15, 506),
            (20, 644),
            (25, 782),
            (50, 966),
            (75, 1151),
            (100, 1335),
            (float("inf"), 1381),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.tendranett.no/filer/Privat.png",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:tendranett@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.2976,
                "energiledd_natt_eks_mva": 0.2344,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 265),
                    (5, 344),
                    (10, 423),
                    (15, 582),
                    (20, 741),
                    (25, 900),
                    (50, 1111),
                    (75, 1323),
                    (100, 1535),
                    (float("inf"), 1588),
                ],
            },
        ],
    },
    "telemark_nett": {
        "name": "TNett (tidligere Telemark Nett)",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Selskapet heter nå TNett AS og har flyttet til tnett.no. Vi fant ingen
        # fusjon, bare navne- og domeneskifte, så id-en står uendret og dette
        # hører ikke hjemme i DSO_MIGRATIONS. Nøyaktig dato for navnebyttet er
        # ikke belagt.
        # Oppdatert 2026-09-13 til tariffen fra 01.09.2026. Kilde: TNett sin egen
        # prisside tnett.no/prisar/nettleige-1, "Nettleigeprisar frå 01.09.2026",
        # tariff NH01. Tabellen har egen "Ekskl. mva"-kolonne med avgiftene i
        # egne rader, og raden "Energiledd inkl. off.avgifter 45,16 øre/kWh"
        # bekrefter konvensjonen: (28,0 + 7,13 + 1,0) * 1,25 = 45,1625.
        # Sto 24,998, som var 01.01.2026-tariffen (25,0) regnet bakover.
        "energiledd_dag_eks_mva": 0.28,  # 28,00 øre/kWh ren energiledd (01.09.2026)
        "energiledd_natt_eks_mva": 0.28,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.tnett.no/prisar/nettleige-1/",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme prisside.
        # Første trinn er 0-5 kW; TNett har ingen 0-2-deling.
        # "Kapasitetleddet blir sett til middelverdien av dei 3 høgaste
        # timeverdiane siste månad. (plukka ut frå 3 ulike dagar)."
        "kapasitetstrinn": [
            (5, 398),
            (10, 506),
            (15, 948),
            (20, 1275),
            (25, 1571),
            (50, 2716),
            (75, 4273),
            (float("inf"), 5958),
        ],
    },
    "uvdal_kraftforsyning": {
        "name": "Uvdal Kraftforsyning",
        "prisomrade": "NO1",
        "supported": True,
        "energiledd_dag_eks_mva": 0.23118,  # 23,12 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.15118,  # 15,12 øre/kWh ren energiledd (2026)
        "url": "https://www.uvdalkraft.no/contact/nett/",
        # PDF 2026 inkl. mva
        "kapasitetstrinn": [
            (5, 347),
            (10, 521),
            (15, 764),
            (20, 1458),
            (25, 2153),
            (50, 3194),
            (75, 4930),
            (100, 7014),
            (float("inf"), 9791),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://uvdalkraft.no/pdf/Tariffhefte20270101.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:uvdal@7d646bf53ae768449a27832322214d51f6e0e473",
                # Uvdal oppgir energileddene uten avgifter i en egen kolonne.
                "energiledd_dag_eks_mva": 0.2469,
                "energiledd_natt_eks_mva": 0.1669,
                "helg_som_natt": False,
                "terskel_inkludert": False,  # Trinnene gjelder til og med øvre grense.
                "kapasitetstrinn": [
                    (5, 358),
                    (10, 537),
                    (15, 788),
                    (20, 1504),
                    (25, 2220),
                    (50, 3294),
                    (75, 5084),
                    (100, 7232),
                    (float("inf"), 10097),
                ],
            },
        ],
    },
    "vang_energiverk": {
        "name": "Vang Energiverk",
        "prisomrade": "NO1",
        "supported": True,
        # Verifisert 2026-05-30 mot fri-nettleie + vangenergi.no: nettsiden oppgir
        # 21,13 øre/kWh eks. mva INKL. forbruksavgift+Enova. Ren netteierandel =
        # 21,13 - 8,13 = 13,00. Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + mva.
        "energiledd_dag_eks_mva": 0.13,  # 13,00 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.13,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://vangenergi.no/forbrukarkundar",
        # Verifisert 2026-09-13 mot vangenergi.no/forbrukarkundar. Siden skriver
        # ingen "gjeldande frå"-dato, bare "Avgifter til staten pr. 01.01.26", så
        # tariffdatoen er utledet. Kapasitetstrinn i kr/mnd inkl. mva, ordrett
        # derfra. Trinngrensene 2/5/8/12/18/25 og det høye laveste trinnet er
        # ekte: Vang har høyt fastledd og lavt energiledd. "Gjennomsnittet av dei
        # tre høgaste døgnmaksane i månaden."
        "kapasitetstrinn": [
            (2, 563),
            (5, 688),
            (8, 819),
            (12, 950),
            (18, 1106),
            (25, 1269),
            (float("inf"), 1456),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://vangenergi.no/uploads/Tariffbrev-Kunder-2027.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:vang@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.16,
                "energiledd_natt_eks_mva": 0.16,
                "kjent_fastledd_maks_kw": 2000,
                "kjent_fastledd_maks_kw_inkludert": False,
                "kapasitetstrinn": [
                    (2, 625),
                    (5, 762.5),
                    (8, 907.5),
                    (12, 1051.25),
                    (18, 1223.75),
                    (25, 1402.25),  # Månedsprisen inkl. mva i tariffbrevet.
                    (float("inf"), 1608.75),
                ],
            },
        ],
    },
    "vestall": {
        "name": "Vestall",
        "prisomrade": "NO4",
        "supported": True,
        # NO4 mva-fritak. Coordinator legger på forbruksavgift 7,13 + Enova 1,0.
        "energiledd_dag_eks_mva": 0.06,  # 6,00 øre/kWh ren energiledd (2026, nord_norge)
        "energiledd_natt_eks_mva": 0.03,  # 3,00 øre/kWh ren energiledd (2026, nord_norge)
        "url": "https://vestall.no/nettleiepriser-fra-01-01-2026/",
        # Verifisert 2026-09-13 mot Vestall sin egen prisside "Priser gjeldende
        # fra 1. januar 2026". Energiledd dag kl. 06-22 og natt kl. 22-06 er
        # 6 og 3 øre/kWh, "Alle priser er eksl. MVA", og forbruksavgift og Enova
        # "kommer i tillegg til nettleie". Det lave energileddet er ekte og
        # motsvares av et høyt kapasitetsledd. Trinn i kr/mnd, ordrett derfra;
        # 0-2 kW-trinnet er nytt fra 2026, og det slake hoppet 2630 -> 2970
        # mellom 50 og 75 kW står slik i kilden.
        "kapasitetstrinn": [
            (2, 306),
            (5, 457),
            (10, 763),
            (15, 1078),
            (20, 1394),
            (25, 1696),
            (50, 2630),
            (75, 2970),
            (100, 4062),
            (float("inf"), 5879),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://vestall.no/nettleiepriser-fra-01-01-2027/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:vestall@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.07,
                "energiledd_natt_eks_mva": 0.035,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (2, 355),
                    (5, 530),
                    (10, 886),
                    (15, 1251),
                    (20, 1618),
                    (25, 1968),
                    (50, 3052),
                    (75, 3447),
                    (100, 4715),
                    (float("inf"), 6820),
                ],
            },
        ],
    },
    "vestmar_nett": {
        "name": "Vestmar Nett",
        "prisomrade": "NO2",
        "supported": True,
        # Coordinator legger på forbruksavgift 7,13 + Enova 1,0 + 25% mva.
        # Verifisert 2026-09-13 mot Vestmar sin egen PDF "NETTLEIEPRISER
        # 01.01.2026". Den har egen "Ekskl. mva"-kolonne med avgiftene i egne
        # rader, så 17,10 er ren nettleie. Sto 17,102, som var 21,38/1,25.
        "energiledd_dag_eks_mva": 0.171,  # 17,10 øre/kWh ren energiledd (01.01.2026)
        "energiledd_natt_eks_mva": 0.171,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://vestmar-nett.no/wp-content/uploads/2026/01/Tariffer-01.01.2026.pdf",
        # Kapasitetstrinn i kr/mnd inkl. mva, ordrett fra samme PDF (verifisert
        # 2026-09-13). Sto 1495 på 20-25 kW; PDF-en skriver 1 493,75. fri-nettleie
        # har 14349,6 kr/år der Vestmar skriver 1 195,00 kr/mnd eks. mva, og
        # avviket på 0,75 kr/mnd stammer derfra. "Månedsmaks er gjennomsnitt av
        # dine 3 høyeste døgnmakser innenfor en kalendermåned."
        "kapasitetstrinn": [
            (5, 364),
            (10, 643),
            (15, 931),
            (20, 1213),
            (25, 1494),
            (50, 2338),
            (75, 3750),
            (100, 5125),
            (150, 7250),
            (200, 10063),
            (float("inf"), 14250),
        ],
    },
    "vevig": {
        "name": "Vevig",
        "prisomrade": "NO3",
        "supported": True,
        "energiledd_dag_eks_mva": 0.25198,  # 25,20 øre/kWh ren energiledd (2026)
        "energiledd_natt_eks_mva": 0.15798,  # 15,80 øre/kWh ren energiledd (2026)
        "url": "https://www.vevig.no/nettleie-og-vilkar/nettleie-privat",
        # Kapasitetstrinn: fri-nettleie vevig.yml, tariff gyldig fra 2025-07-01 (hentet 2026-07-28)
        "kapasitetstrinn": [
            (2, 251),
            (5, 326),
            (10, 454),
            (15, 581),
            (20, 710),
            (25, 835),
            (30, 963),
            (40, 1218),
            (50, 1556),
            (75, 2104),
            (100, 2739),
            (125, 3371),
            (150, 4008),
            (200, 5275),
            (300, 7301),
            (400, 10206),
            (float("inf"), 20488),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://vevig.no/nettleie-og-vilkar/nettleie-privat/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:vevig@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.292,
                "energiledd_natt_eks_mva": 0.183,
                "helg_som_natt": False,
                "terskel_inkludert": False,
                "kjent_fastledd_maks_kw": 1000,
                # Privatlisten viser til https://vevig.no/nettleie-og-vilkar/nettleie-nering/
                # for trinn over 30 kW. Den oppgir også energileddene uten avgifter.
                "kapasitetstrinn": [
                    (2, 291.25),
                    (5, 378.75),
                    (10, 526.25),
                    (15, 673.75),
                    (20, 823.75),
                    (25, 968.75),
                    (30, 1116.25),
                    (40, 1412.5),
                    (50, 1805),
                    (75, 2440),
                    (100, 3177.5),
                    (125, 3911.25),
                    (150, 4648.75),
                    (200, 6118.75),
                    (300, 8470),
                    (400, 11838.75),
                    (float("inf"), 23765),
                ],
            },
        ],
    },
    "viermie": {
        "name": "Viermie",
        "prisomrade": "NO3",
        "supported": True,
        # Kilde: kraftsystemet 2026 (tidligere Røros E-verk Nett).
        "energiledd_dag_eks_mva": 0.22798,  # 22,80 øre/kWh ren energiledd (2026, dag 06-22)
        "energiledd_natt_eks_mva": 0.16398,  # 16,40 øre/kWh ren energiledd (2026, natt 22-06)
        "url": "https://viermie.no/nettleiepriser/priser-for-kunder-med-forbruk-under-100-000-kwh-ar/",
        "kapasitetstrinn": [
            (5, 355),  # 4260/12
            (10, 515),  # 6180/12
            (15, 721),  # 8652/12
            (20, 1001),  # 12012/12
            (25, 1299),  # 15588/12
            (50, 2469),  # 29628/12
            (100, 4528),  # 54336/12
            (200, 8173),  # 98076/12
            (float("inf"), 12578),  # 150936/12
        ],
    },
    "vissi": {
        "name": "Vissi",
        "prisomrade": "NO4",
        "tiltakssone": True,  # Finnmark og Nord-Troms - fritak for mva og forbruksavgift
        "supported": True,
        # Tiltakssonen - ingen mva, ingen forbruksavgift, kun Enova 1,0 øre/kWh.
        # Coordinator legger på Enova: dag 29 + 1 = 30 øre, natt 13 + 1 = 14 øre.
        "energiledd_dag_eks_mva": 0.29,  # 29,00 øre/kWh ren energiledd (2026, tiltakssone)
        "energiledd_natt_eks_mva": 0.13,  # 13,00 øre/kWh ren energiledd (2026, tiltakssone)
        "url": "https://www.vissi.no/priser-og-vilkar/nettleie-privat/",
        # Verifisert 2026-09-13 mot Vissi sin egen prisside: "Prisene gjelder fra
        # 1.1.2026 og er oppgitt inklusive alle avgifter", dag 30 og natt 14
        # øre/kWh. I tiltakssonen er husholdninger fritatt både mva og
        # forbruksavgift, så "alle avgifter" er bare Enova 1,0 øre: 30 - 1 = 29
        # og 14 - 1 = 13. Tallene er uendret fra 2025-tariffen, bare datoen er ny.
        # Kapasitetstrinn i kr/mnd, ordrett derfra.
        "kapasitetstrinn": [
            (5, 280),
            (10, 480),
            (15, 650),
            (20, 820),
            (25, 990),
            (50, 1550),
            (75, 2075),
            (100, 2550),
            (150, 3050),
            (200, 3450),
            (float("inf"), 3950),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://www.vissi.no/priser-og-vilkar/nettleie-privat/",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:vissi@7d646bf53ae768449a27832322214d51f6e0e473",
                # 32 og 16 øre/kWh inkluderer 1 øre til Enova i tiltakssonen.
                "energiledd_dag_eks_mva": 0.31,
                "energiledd_natt_eks_mva": 0.15,
                "helg_som_natt": False,
                "kapasitetstrinn": [
                    (5, 300),
                    (10, 500),
                    (15, 700),
                    (20, 900),
                    (25, 1100),
                    (50, 1600),
                    (75, 2100),
                    (100, 2600),
                    (150, 3100),
                    (200, 3600),
                    (float("inf"), 4100),
                ],
            },
        ],
    },
    "elvenett": {
        "name": "Elvenett",
        "prisomrade": "NO1",
        "supported": True,
        # Dagvinduet følger tariffen på datoen, med 06-22
        # (DAY_RATE_START_HOUR/END_HOUR) som standard når dag_start_time og
        # dag_slutt_time ikke er satt. En tidligere kommentar her om at natten
        # slutter 05:00 hadde ingen virkning.
        # fri-nettleie oppgir høylast 6-21 for Elvenett, altså dag fra 06 som hos
        # de andre, så det var ikke noe å implementere. Fjernet 2026-07-28.
        # Oppdatert 2026-09-12 til tariffen fra 01.09.2026. Kilde: elvenett.no
        # sin prisliste "Nettleiepriser for privatkunder og mindre næring pr
        # 01.09.2026", som oppgir energiledd dag kl. 06-22 til 20,00 øre/kWh
        # eks. mva og avgifter, med nattreduksjon kl. 22-06 på 15,00 øre. Natten
        # er altså 5,00, ikke 11,00 som vi hadde.
        "energiledd_dag_eks_mva": 0.20000,  # 20,00 øre/kWh ren energiledd (01.09.2026)
        "energiledd_natt_eks_mva": 0.05000,  # 5,00 øre/kWh ren energiledd (01.09.2026)
        "url": "https://www.elvenett.no/priser-og-avtaler/",
        # Kapasitetsledd i kr/mnd inkl. mva, ordrett fra elvenett.no sin prisliste
        # pr 01.09.2026. De tre laveste trinnene hadde drevet fra hverandre hos oss
        # (194/275/380 mot 160/233/331); resten sto riktig. Elvenett har i tillegg
        # en nattreduksjon av kapasitetsleddet (kW x 0,7 kl. 22-06) som modellen
        # vår ikke kjenner. Den er ikke ny.
        "kapasitetstrinn": [
            (2, 160),  # 0-2 kW: 160 kr/mnd
            (5, 233),  # 2-5 kW: 233 kr/mnd
            (10, 331),  # 5-10 kW: 331 kr/mnd
            (15, 496),  # 10-15 kW: 496 kr/mnd
            (20, 638),  # 15-20 kW: 638 kr/mnd
            (25, 803),  # 20-25 kW: 803 kr/mnd
            (50, 1133),  # 25-50 kW: 1133 kr/mnd
            (75, 1511),  # 50-75 kW: 1511 kr/mnd
            (100, 1894),  # 75-100 kW: 1894 kr/mnd
            (float("inf"), 2275),  # >100 kW: 2275 kr/mnd
        ],
    },
    "etna_nett": {
        "name": "Etna Nett",
        "prisomrade": "NO1",
        "supported": True,
        # Husholdningstabellen gjelder til og med 25 kW; over dette viser
        # prislisten til næring uten entydig fastledd for husholdninger.
        "kjent_fastledd_maks_kw": 25,
        # Kilde: https://etna.no/uploads/Etna-Nett-NETTLEIEPRISER-GJELDENE-FRA-1-OKTOBER-2026.pdf
        # Tariff fra 2026-10-01, verifisert 2026-10-27; energiledd eks. mva og avgifter.
        "energiledd_dag_eks_mva": 0.2755,
        "energiledd_natt_eks_mva": 0.2059,
        "url": "https://etna.no/om-nettleie",
        "kapasitetstrinn": [
            (2, 350),
            (5, 525),
            (10, 623.70),
            (15, 768.80),
            (20, 1015.30),
            (float("inf"), 1269.20),
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://etna.no/uploads/Etna-Nett-NETTLEIEPRISER-GJELDENE-FRA-1-JANUAR-2027.pdf",
                "kontrollert": "2026-12-15",
                "forslag_fra": "fri-nettleie:etna@c794b712818139d8592a4ab8687f966fd77acc03",
                "kjent_fastledd_maks_kw": 25,
                "energiledd_dag_eks_mva": 0.2896,
                "energiledd_natt_eks_mva": 0.2496,
                "kapasitetstrinn": [
                    (2, 455),
                    (5, 543.80),
                    (10, 701.30),
                    (15, 956.30),
                    (20, 1298.80),
                    (float("inf"), 1575),
                ],
            },
        ],
    },
    "tinfos": {
        "name": "Tinfos",
        "prisomrade": "NO2",
        "supported": True,
        # Flat sats - ingen dag/natt-differensiering.
        "energiledd_dag_eks_mva": 0.18998,  # 19,00 øre/kWh ren energiledd (2024)
        "energiledd_natt_eks_mva": 0.18998,  # Flat sats - ingen dag/natt-differensiering
        "url": "https://www.tinfos.no/tinfos-nett/",
        # Tinfos publiserer ikke tariffen sin. Trinnprisene under er fri-nettleies
        # kr/år eks. mva delt på 12 med 25 % mva. De er de samme som Tinfos har
        # rapportert til NVE for 2024 og 2025. Fra 2026 brukes NVEs data direkte.
        # Ingen av kildene sier hvilken kW-verdi trinnene slås opp med. Vi regner
        # som NVE-modellen, og sensoren sier at metoden er uverifisert.
        "fastledd_metode": FASTLEDD_UKJENT,
        "kapasitetstrinn": [
            (5, 329),  # 3945/12
            (10, 516),  # 6195/12
            (15, 704),  # 8445/12
            (20, 891),  # 10695/12
            (25, 1079),  # 12945/12
            (50, 1641),  # 19695/12
            (float("inf"), 4688),  # 56250/12
        ],
        "tariffversjoner": [
            {
                # NVEs data, rapportert av Tinfos selv. Fastledd er fastleddEks * 1,25.
                # energileddEks er 19 øre og regnes her som inkl. 1 øre Enova: NVEs
                # energileddInk legger bare til forbruksavgift og mva, og for 17 av
                # 19 kontrollerte nettselskap ligger feltet nøyaktig 1 øre over
                # prislisten. Tinfos har ikke bekreftet det.
                "gyldig_fra": "2026-01-01",
                "kilde": "https://nettleietariffer.dataplattform.nve.no/v1/NettleiePerOmradePrTimeHusholdningFritidEffekttariffer?ValgtDato=2026-01-01&Tariffgruppe=Husholdning&FylkeNr=40&OrganisasjonsNr=916763476",
                "kontrollert": "2026-12-29",
                "energiledd_dag_eks_mva": 0.18,
                "energiledd_natt_eks_mva": 0.18,
                "fastledd_metode": FASTLEDD_UKJENT,
                "kapasitetstrinn": [
                    (5, 423.75),
                    (10, 667.50),
                    (15, 910),
                    (20, 1152.50),
                    (25, 1396.25),
                    (50, 2125),
                    (float("inf"), 6070),
                ],
            },
            {
                # Samme kilde og samme lesning. energileddEks er 20 øre.
                "gyldig_fra": "2027-01-01",
                "kilde": "https://nettleietariffer.dataplattform.nve.no/v1/NettleiePerOmradePrTimeHusholdningFritidEffekttariffer?ValgtDato=2027-01-01&Tariffgruppe=Husholdning&FylkeNr=40&OrganisasjonsNr=916763476",
                "kontrollert": "2026-12-29",
                "energiledd_dag_eks_mva": 0.19,
                "energiledd_natt_eks_mva": 0.19,
                "fastledd_metode": FASTLEDD_UKJENT,
                "kapasitetstrinn": [
                    (5, 562.50),
                    (10, 885),
                    (15, 1207.50),
                    (20, 1530),
                    (25, 1853.75),
                    (50, 2821.25),
                    (float("inf"), 8057.50),
                ],
            },
        ],
    },
    "sor_aurdal_energi": {
        "name": "Sør Aurdal Energi",
        "prisomrade": "NO1",
        "supported": True,
        # Sesongprising, flat sats, ingen dag/natt. Oppdatert 2026-09-12 til
        # satsene fra 01.09.2026: vinter (okt-mar) 29,52 / sommer (apr-sep)
        # 25,52 øre/kWh eks. mva. Kilde: sae.no/uploads/Kundeinformasjon/
        # 2026_09_Kundeinformasjon_tariffer.pdf, tariffgruppe N100-H. Begge
        # satsene er hevet 4,00 øre eks. mva, som er de 5,00 øre inkl. mva SAE
        # varsler i samme brev. Fastleddet er uendret.
        "energiledd_dag_eks_mva": 0.2952,
        "energiledd_natt_eks_mva": 0.2952,
        "energiledd_perioder": [
            {"fra": "10-01", "til": "03-31", "dag_eks_mva": 0.2952, "natt_eks_mva": 0.2952},
            {"fra": "04-01", "til": "09-30", "dag_eks_mva": 0.2552, "natt_eks_mva": 0.2552},
        ],
        "url": "https://sae.no/tariffer",
        # Fastleddet bestemmes av månedens enkeltstående høyeste time, ikke
        # snittet av tre døgnmakser. Kilde: sae.no/uploads/Kundeinformasjon/
        # 2026_01_Kundeinformasjon_tariffer.pdf, gyldig fra 01.01.2026:
        # "Fastledd fastsettes på bakgrunn av den timen i måneden du har høyest
        # gjennomsnittlig forbruk (månedsmaksimal)". Samme PDF gir trinnene som
        # kr/mnd inkl. mva, og skriver dem som "fra [kW] - til og med [kW]", så
        # eksakt grensetreff hører til det lavere trinnet (terskel_inkludert
        # False). Kryssjekket mot fri-nettleie soraurdalenergi.yml (MND_MAX).
        "fastledd_metode": FASTLEDD_MND_MAX,
        "terskel_inkludert": False,
        "kapasitetstrinn": [
            (5, 563),  # 562,50 kr/mnd inkl. mva (450,00 eks.)
            (8, 650),  # 650,00 (520,00)
            (15, 775),  # 775,00 (620,00)
            (30, 900),  # 900,00 (720,00)
            (50, 1013),  # 1 012,50 (810,00)
            (float("inf"), 1375),  # 1 375,00 (1 100,00)
        ],
        "tariffversjoner": [
            {
                "gyldig_fra": "2027-01-01",
                "kilde": "https://sae.no/uploads/Kundeinformasjon/2027_01_Kundeinformasjon_tariffer.pdf",
                "kontrollert": "2026-12-25",
                "forslag_fra": "fri-nettleie:soraurdalenergi@7d646bf53ae768449a27832322214d51f6e0e473",
                "energiledd_dag_eks_mva": 0.3352,
                "energiledd_natt_eks_mva": 0.3352,
                "energiledd_perioder": [
                    {"fra": "10-01", "til": "03-31", "dag_eks_mva": 0.3352, "natt_eks_mva": 0.3352},
                    {"fra": "04-01", "til": "09-30", "dag_eks_mva": 0.2952, "natt_eks_mva": 0.2952},
                ],
                "fastledd_metode": FASTLEDD_MND_MAX,
                "terskel_inkludert": False,
                "kapasitetstrinn": [
                    (5, 875),
                    (8, 962.5),
                    (15, 1087.5),
                    (30, 1212.5),
                    (50, 1325),
                    (float("inf"), 1687.5),
                ],
            },
        ],
    },
    # Skiakernett (Skjåk) - Fusjonert med Vevig AS fra 01.01.2025
    # Kunder i Skjåk bruker nå Vevig sine tariffer
}
