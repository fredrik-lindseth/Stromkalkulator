"""Data coordinator for Nettleie."""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING, Any, cast

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .avregning import (
    AVREGNINGSINTERVALL,
    OSLO,
    Avlesning,
    Avregningsbok,
    Bokforing,
    Energikvalitet,
    Manedssum,
    Tariff,
    Tariffkalender,
    Tariffregel,
    Utfall,
    intervallstart,
    lokal_dato,
    lokal_maned,
    lokal_time,
    summer_intervaller,
)
from .avtalearkiv import endelig_tall, korrigert_oppsettstime, les_avtalegrunnlag
from .const import (
    AVGIFTSSONE_STANDARD,
    BOLIGTYPE_BOLIG,
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_EGENDEFINERT_KAPASITETSTRINN,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_ENERGI_FROSSEN_TIMER,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_ENERGY_SENSOR,
    CONF_EXPORT_POWER_SENSOR,
    CONF_KAPASITET_VARSEL_TERSKEL,
    CONF_POWER_SENSOR,
    CONF_PRISENHET_BEKREFTET,
    CONF_SIKRINGSTRINN,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    DEFAULT_DSO,
    DEFAULT_ENERGI_FROSSEN_TIMER,
    DEFAULT_KAPASITET_VARSEL_TERSKEL,
    DOMAIN,
    DSO_EGENDEFINERT,
    DSO_LIST,
    INPUT_ROLLE_EFFEKT,
    INPUT_ROLLE_EKSPORT,
    INPUT_ROLLE_ENERGI,
    INPUT_ROLLE_LEVERANDORPRIS,
    INPUT_ROLLE_SPOTPRIS,
    INPUT_UTFALL_GRACE_MINUTTER,
    MAX_ELAPSED_HOURS,
    MAX_ENERGI_FROSSEN_TIMER,
    MAX_POWER_CLAMP_W,
    MAX_SNITTEFFEKT_KW,
    MIN_ENERGI_FROSSEN_TIMER,
    STROMSTOTTE_RATE,
    TARIFFMODUS_ALLE,
    TARIFFMODUS_MANUAL,
    UPDATE_INTERVAL_MINUTES,
    VAKTHOLD_ENHET,
    VAKTHOLD_FROSSEN,
    VAKTHOLD_SPOT_UTLOPT,
    VAKTHOLD_UTFALL,
    compute_energiledd_inkl_mva_ved,
    get_avgifter_inkl_mva_ved,
    get_enova_avgift_ved,
    get_forbruksavgift_ved,
    get_mva_sats_ved,
    get_norgespris_eks_mva_ved,
    get_norgespris_inkl_mva_ved,
    get_norgespris_max_kwh,
    get_stromstotte_max_kwh,
    get_stromstotte_terskel_eks_mva_ved,
    get_stromstotte_terskel_ved,
    les_tariffmodus,
    nasjonale_avgifter_kjent,
    stromstotte_terskel_kjent,
)
from .dagsposter import Dagsposter
from .dso import (
    FASTLEDD_FEM_VEKTET_AR,
    FASTLEDD_METODER,
    FASTLEDD_MND_MAX,
    FASTLEDD_OV_TREFASE,
    FASTLEDD_TRINNBASERTE,
    finn_sikringstrinn,
    hent_kapasitetstrinn,
    parse_kapasitetstrinn,
)
from .eksport import Eksportbok, Eksportsum
from .fastledd import (
    FEM_VEKTET_ANTALL_TOPPER,
    Fastleddsegment,
    Fastleddtariff,
    Maanedsfastledd,
    fastledd_belop_ukjent,
    fastledd_for_grunnlag,
    fastledd_for_maaned,
    fastledd_grunnlag,
    segmentandeler,
    segmenter_fra_snapshot,
    snapshot_med_segmenter,
    snapshottariffer,
    ukestart,
    utenfor_kildegrense,
    vektet_kw,
)
from .inputadapter import (
    BASELINE_NOKKEL,
    ENHETSGRUNNER,
    GRUNN_FINNES_IKKE,
    Baseline,
    Gyldig,
    Inputresultat,
    Ugyldig,
    Utilgjengelig,
    kildeidentitet,
    les_input,
)
from .kostnad import (
    INGEN_KRONER,
    Kroner,
    Satser,
    andel_av_maaned,
    fastledd_belop,
    forlopt_andel_av_maaned,
    kroner_for_intervall,
    sekunder_forlopt_i_dogn,
)
from .norgespris_avtale import har_norgespris_ved, norgespris_start_ved
from .norgespris_etterberegning import (
    Avtalegrunnlag,
    Januargrunnlag,
    Kraftpost,
    avtale_i_maaneden,
    januar,
    kraftdeler,
    med_avtale,
)
from .spotpris_mva import SpotprisMva
from .tariff import Tariffoppslag

if TYPE_CHECKING:
    from collections.abc import Iterable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

    from .avregning import AvregnetIntervall
    from .dso import DSOEntry, KapasitetstrinnDict, KapasitetstrinnTuple
    from .tariff import Sesongperiode
    from .tariff import Tariff as Nettselskapstariff

_LOGGER = logging.getLogger(__name__)

# FEM_VEKTET_ÅR ser tolv måneder bakover. Fjellnett skriver «løpende siste 12
# mnd», ikke 52 uker, så vinduet regnes i kalendermåneder mot toppens egen dato.
FEM_VEKTET_VINDU_MAANEDER = 12


@dataclass
class DailyMaxEntry:
    """One day's maximum hourly average power."""

    kw: float
    hour: int | None = None


@dataclass
class WeeklyMaxEntry:
    """Én ukes høyeste timessnitt, for nettselskap som avregner årstopper.

    `dato` er dagen toppen falt på, og avgjør når toppen faller ut av
    tolvmånedersvinduet. Sesongvekten følger derimot mandagen i uken toppen
    ligger i, ikke toppens egen måned: Fjellnetts fellesbestemmelser sier at en
    uke som krysser et månedsskifte vektes med mandagens måned hele veien.
    Uken identifiseres av mandagens dato, som sorterer kronologisk.
    """

    kw: float
    dato: str
    hour: int | None = None


@dataclass
class ConsumptionData:
    """Day/night energy consumption accumulator."""

    dag: float = 0.0
    natt: float = 0.0

    @property
    def total(self) -> float:
        return self.dag + self.natt

    def copy(self) -> ConsumptionData:
        return ConsumptionData(dag=self.dag, natt=self.natt)


def days_in_month(now: datetime) -> int:
    """Get number of days in the month of the given datetime."""
    next_month = (now.replace(day=1) + timedelta(days=32)).replace(day=1)
    return (next_month - now.replace(day=1)).days


_SPOT_CACHE_MAX_AGE = timedelta(hours=2)


def _tolv_maaneder_tilbake(dag: date) -> date:
    """Samme dato tolv kalendermåneder tidligere.

    29. februar finnes ikke året før, og klemmes til 28. Det gjør vinduet ett
    døgn lengre det ene året, aldri kortere, så ingen topp dør for tidlig.
    """
    aar = dag.year - FEM_VEKTET_VINDU_MAANEDER // 12
    try:
        return dag.replace(year=aar)
    except ValueError:
        return dag.replace(year=aar, day=28)


def _maanedsdatoer(maned: str) -> tuple[date, date]:
    """Første dag i måneden `YYYY-MM` og første dag i måneden etter."""
    start = date.fromisoformat(f"{maned}-01")
    neste = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, neste


def _katalogtrinn(grunnlag: Mapping[str, Any], boligtype: str) -> list[tuple[float, float]]:
    """Trinntabellen for boligtypen som `(kW-grense, kr/mnd)`, med katalogens tall urørt.

    Noen nettselskap (Barents Nett) skriver trinnene som `{"min", "max",
    "pris"}`, og da er `max` grensen.
    """
    raa = hent_kapasitetstrinn(cast("DSOEntry", grunnlag), boligtype)
    if raa and isinstance(raa[0], dict):
        return [(trinn["max"], trinn["pris"]) for trinn in cast("list[KapasitetstrinnDict]", raa)]
    return list(cast("list[KapasitetstrinnTuple]", raa))


def _toppdato(nokkel: str, entry: WeeklyMaxEntry) -> date:
    """Datoen ukestoppen falt på.

    Faller tilbake til ukenøkkelen om `dato` er ubrukelig, og til date.min om
    begge er det. En post ingen kan datere hører ikke hjemme i vinduet.
    """
    for kandidat in (entry.dato, nokkel):
        try:
            return date.fromisoformat(kandidat)
        except ValueError:
            continue
    return date.min


def _som_sats(raa: object, fallback: float) -> float:
    """Lagret energiledd som tall, med katalogens sats for noe uleselig.

    En overstyring som ikke er et tall er ikke en sats, og da er katalogen det
    beste vi har. Alternativet, å la entryet regne med 0, ville gitt en
    nettleie som ser billig og riktig ut.
    """
    try:
        return float(raa)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback


def _tariffregel(tariff: Nettselskapstariff) -> Tariffregel:
    """Dag/natt-regelen i en tariff: tidsvindu, helgeregel og ekstra helligdager."""
    return Tariffregel(
        helg_som_natt=tariff.helg_som_natt,
        helligdager_ekstra=tariff.helligdager_ekstra,
        dag_start_time=tariff.dag_start_time,
        dag_slutt_time=tariff.dag_slutt_time,
    )


def _aktiv_periode(perioder: Iterable[Sesongperiode], dato: date) -> Sesongperiode | None:
    """Sesongperioden datoen faller i, eller None.

    `fra` og `til` er `MM-DD` og begge med. En periode som krysser nyttår har
    `fra` etter `til`, og treffer da alt som ligger på eller etter `fra` eller
    på eller før `til`.
    """
    mm_dd = f"{dato:%m-%d}"
    for periode in perioder:
        if periode.fra <= periode.til:
            if periode.fra <= mm_dd <= periode.til:
                return periode
        elif mm_dd >= periode.fra or mm_dd <= periode.til:
            return periode
    return None


def sekunder_mellom(fra: datetime, til: datetime) -> float:
    """Ekte tid mellom to tidspunkt, i sekunder.

    Python hopper over utcoffset når begge datetimes har samme tzinfo-objekt,
    og dt_util.now() gir nettopp det. En rett subtraksjon måler derfor
    veggklokke: ved sommertidsskiftet blir ett ekte minutt til 61, og to ekte
    timer til tre. timestamp() går veien om UTC og måler tiden som faktisk gikk.
    Alt vaktholdet sammenligner skal gjennom her.
    """
    return til.timestamp() - fra.timestamp()


def trekk_fra_sekunder(tidspunkt: datetime, sekunder: float) -> datetime:
    """Tidspunktet så mange ekte sekunder tidligere.

    Motstykket til sekunder_mellom(). Å trekke fra en timedelta flytter
    veggklokken, så over et sommertidsskifte bommer den med en time. Veien om
    timestamp() treffer øyeblikket som faktisk ligger så mange sekunder tilbake.
    """
    if tidspunkt.tzinfo is None:
        return tidspunkt - timedelta(seconds=sekunder)
    return datetime.fromtimestamp(tidspunkt.timestamp() - sekunder, tz=tidspunkt.tzinfo)


def _aware(tidspunkt: datetime) -> datetime:
    """Tidssoneklar utgave av et tidspunkt, tolket som Europe/Oslo om nødvendig.

    Avregningskjernen krever tidssoneklar tid og kaster ellers (B1), og det er
    riktig av den: en naiv tid er nettopp det som gjør at en time forsvinner
    eller kommer to ganger over sommertidsskiftene. I drift er `dt_util.now()`
    alltid klar. Dette er grensen mot alt som ikke er det, og den gjetter på
    Europe/Oslo framfor å la en avlesning falle ut.
    """
    return tidspunkt if tidspunkt.tzinfo is not None else tidspunkt.replace(tzinfo=OSLO)


def _oslo_dato(tidspunkt: datetime) -> date:
    """Den lokale datoen et tidspunkt faller på, i Europe/Oslo."""
    return _aware(tidspunkt).astimezone(OSLO).date()


def _uten_kildeidentitet(data: Any) -> Any:
    """Store-filen slik den kan stå i en logg (kontrakt §10.1).

    `source_identity` er `unique_id` fra entity-registeret, og hos AMS- og
    Elhub-integrasjoner er det målepunkt-ID eller målerserienummer, altså noe
    som peker på én husstand. Home Assistant har en knapp som slår på DEBUG og
    laster ned loggen for innliming i et offentlig issue, så en debuglinje er
    like offentlig som diagnostikkdumpen. Entity-id-en står igjen: den er et
    navn brukeren har valgt selv, og uten den vet han ikke hvilken sensor
    linjen gjelder.

    Redigeringen er rekursiv fordi nøkkelen ligger både på baselinen og på
    bokens siste observasjon.
    """
    if isinstance(data, Mapping):
        return {
            nokkel: ("<redigert>" if nokkel == "source_identity" else _uten_kildeidentitet(verdi))
            for nokkel, verdi in data.items()
        }
    return data


def _som_lokal(tidspunkt: datetime | None) -> datetime | None:
    """Lagret tidsstempel tilbake til lokal tid.

    _iso_utc() skriver UTC til Store, og fromisoformat gir det tilbake i UTC.
    Alt annet i minnet er lokal tid fra dt_util.now(), og et tidsstempel som
    vises til brukeren eller havner i diagnostikken skal vise klokken på veggen.
    Naive tidsstempel har ingen sone å regne om fra og slippes gjennom.
    """
    if tidspunkt is None or tidspunkt.tzinfo is None:
        return tidspunkt
    lokal: datetime = dt_util.as_local(tidspunkt)
    return lokal


def _iso_utc(tidspunkt: datetime | None) -> str | None:
    """Tidsstempel til lagring, i UTC når det er tidssonebevisst.

    Lagres det med lokal sone, kommer det tilbake med samme ZoneInfo-objekt som
    dt_util.now() og havner i veggklokke-fellen over.
    """
    if tidspunkt is None:
        return None
    if tidspunkt.tzinfo is None:
        return tidspunkt.isoformat()
    return tidspunkt.astimezone(UTC).isoformat()


# Repair-issue-id per problemtype. Id-en suffikses med entry_id (incident 001),
# så to instanser aldri deler varsel.
_VAKTHOLD_ISSUE_PREFIX: dict[str, str] = {
    VAKTHOLD_UTFALL: "input_utfall",
    VAKTHOLD_FROSSEN: "energi_frossen",
    VAKTHOLD_SPOT_UTLOPT: "spot_utfall",
    VAKTHOLD_ENHET: "input_enhet",
}


def _vakthold_varighet(timer: float) -> str:
    """Varigheten slik varselet viser den, kvantisert så teksten ikke blafrer.

    Varselet skrives om hver gang innholdet endrer seg, og polles hvert
    minutt. Et tall med desimal ville skrevet om issuen hvert sjette minutt,
    altså rundt 2400 ganger gjennom et utfall som det på 237 timer i juli.
    Over en time vises derfor hele timer. Under en time beholdes desimalen,
    ellers ville det første varselet (som kommer etter 30 minutters grace)
    meldt null timer.
    """
    if timer < 1:
        return f"{timer:.1f}"
    return f"{float(int(timer)):.1f}"


def _ikke_negativ(verdi: object) -> float | None:
    """Et endelig tall på null eller mer, eller None."""
    tall = endelig_tall(verdi)
    return tall if tall is not None and tall >= 0 else None


def _er_dato(verdi: object) -> bool:
    if not isinstance(verdi, str):
        return False
    try:
        date.fromisoformat(verdi)
    except ValueError:
        return False
    return True


def _les_toppgrunnlag(raa: object) -> list[dict[str, Any]] | None:
    """Lagrede topper for forrige måned. Én skadet rad gjør hele listen ukjent."""
    if not isinstance(raa, list):
        return None
    topper: list[dict[str, Any]] = []
    for rad in raa:
        if not isinstance(rad, Mapping) or not _er_dato(rad.get("dato")):
            return None
        time = rad.get("time")
        kw = _ikke_negativ(rad.get("kw"))
        if kw is None or not (time is None or (type(time) is int and 0 <= time <= 23)):
            return None
        topp: dict[str, Any] = {"dato": rad["dato"], "time": time, "kw": kw}
        if "vektet_kw" in rad:
            vektet = _ikke_negativ(rad["vektet_kw"])
            if vektet is None:
                return None
            topp["vektet_kw"] = vektet
        topper.append(topp)
    return topper


def _les_sikringsrad(raa: object) -> dict[str, Any] | None:
    """Lagret sikringsrad for en OV_TREFASE-måned."""
    if not isinstance(raa, Mapping):
        return None
    nummer, trinn_id, label = raa.get("nummer"), raa.get("id"), raa.get("label")
    kr_mnd = _ikke_negativ(raa.get("kr_mnd"))
    if type(nummer) is not int or nummer < 1 or kr_mnd is None:
        return None
    if not isinstance(trinn_id, str) or not isinstance(label, str):
        return None
    return {"nummer": nummer, "id": trinn_id, "label": label, "kr_mnd": kr_mnd}


# Satsene uten mva som arkiveres for forrige måned. Norgespris står utenfor
# fordi den mangler for år uten vedtatt sats.
_ARKIVERTE_SATSER: tuple[str, ...] = (
    "energiledd_dag_eks_mva",
    "energiledd_natt_eks_mva",
    "forbruksavgift_eks_mva",
    "enova_eks_mva",
    "mva_sats",
    "stromstotte_terskel_eks_mva",
)


def _les_satser(raa: object) -> dict[str, Any] | None:
    """Lagrede satser for forrige måned."""
    if not isinstance(raa, Mapping):
        return None
    satser: dict[str, Any] = {felt: endelig_tall(raa.get(felt)) for felt in _ARKIVERTE_SATSER}
    norgespris = raa.get("norgespris_eks_mva")
    satser["norgespris_eks_mva"] = endelig_tall(norgespris)
    modus, byttet = raa.get("tariffmodus"), raa.get("sats_byttet")
    if (
        any(satser[felt] is None for felt in _ARKIVERTE_SATSER)
        or (norgespris is not None and satser["norgespris_eks_mva"] is None)
        or modus not in TARIFFMODUS_ALLE
        or not isinstance(byttet, bool)
    ):
        return None
    return {**satser, "tariffmodus": modus, "sats_byttet": byttet}


def _les_datakvalitet(raa: object) -> dict[str, Any] | None:
    """Lagret datakvalitet for forrige måned."""
    if not isinstance(raa, Mapping):
        return None
    timer, intervaller = raa.get("timer_i_maaneden"), raa.get("bokforte_intervaller")
    ufullstendig = raa.get("avregning_ufullstendig")
    kwh = {felt: endelig_tall(raa.get(felt)) for felt in ("kwh_uten_pris", "kwh_delvis_pris", "avvist_kwh")}
    if (
        type(timer) is not int
        or timer <= 0
        or type(intervaller) is not int
        or intervaller < 0
        or not isinstance(ufullstendig, bool)
        or any(verdi is None for verdi in kwh.values())
    ):
        return None
    return {
        "timer_i_maaneden": timer,
        "bokforte_intervaller": intervaller,
        **kwh,
        **({"kwh_estimert": endelig_tall(raa["kwh_estimert"])} if "kwh_estimert" in raa else {}),
        "avregning_ufullstendig": ufullstendig,
        **({"sluttmaaling": raa["sluttmaaling"]} if isinstance(raa.get("sluttmaaling"), bool) else {}),
    }


# Resultattypene slik diagnostikken navngir dem.
_RESULTATTYPE: dict[type, str] = {
    Gyldig: "gyldig",
    Utilgjengelig: "utilgjengelig",
    Ugyldig: "ugyldig",
}

# Rollenavnene slik de vises i repair-teksten. Attributtene bruker
# maskinnavnene, varselet leses av et menneske.
_ROLLE_TEKST: dict[str, str] = {
    INPUT_ROLLE_EFFEKT: "effektmåleren",
    INPUT_ROLLE_ENERGI: "energimåleren",
    INPUT_ROLLE_SPOTPRIS: "spotpris-sensoren",
    INPUT_ROLLE_EKSPORT: "eksportmåleren",
    INPUT_ROLLE_LEVERANDORPRIS: "strømleverandør-sensoren",
}


class NettleieCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for Nettleie data."""

    entry: ConfigEntry
    power_sensor: str | None
    spot_price_sensor: str | None
    electricity_company_price_sensor: str | None
    export_power_sensor: str | None
    energy_sensor: str | None
    _baseline: Baseline | None
    _baseline_forkastet: bool
    _input_resultater: dict[str, Inputresultat]
    _input_sist_gyldig_avlest: dict[str, datetime]
    dso: DSOEntry
    _dso_id: str
    avgiftssone: str
    boligtype: str
    tariffmodus: str
    _manuell_dag_eks: object
    _manuell_natt_eks: object
    _tariffkalender: Tariffkalender
    _tariffer: Tariffoppslag
    _egne_trinn: list[tuple[float, float]] | None
    _fastleddtariffer: dict[tuple[date | None, float], Fastleddtariff]
    _fastleddsegmenter_for: tuple[str, tuple[Fastleddsegment, ...]] | None
    _ukesmaks_trengs_for: tuple[date, str, bool] | None
    sikringstrinn_valg: str | None
    kapasitet_varsel_terskel: float
    _daily_max_power: dict[str, DailyMaxEntry]
    _weekly_max_power: dict[str, WeeklyMaxEntry]
    _current_month: str  # "YYYY-MM" format for year-aware month tracking
    _monthly_consumption: ConsumptionData
    _last_update: datetime | None
    _previous_month_consumption: ConsumptionData
    _previous_month_top_3: dict[str, DailyMaxEntry]
    _previous_month_name: str | None
    _monthly_norgespris_diff: float
    _previous_month_norgespris_diff: float
    _monthly_norgespris_compensation: float
    _previous_month_norgespris_compensation: float
    _previous_month_kapasitetsledd: float
    _previous_month_kapasitetstrinn: str
    _previous_month_energiledd_dag: float
    _previous_month_energiledd_natt: float
    _previous_month_energiledd_dag_kr: float
    _previous_month_energiledd_natt_kr: float
    _previous_month_avgifter_kr: float
    _previous_month_stromstotte_kr: float
    _previous_month_bokforte_kroner: bool
    _previous_month_fastledd_metode: str | None
    _previous_month_fastledd_grunnlag_kw: float | None
    _previous_month_toppgrunnlag: list[dict[str, Any]] | None
    _previous_month_sikringstrinn: dict[str, Any] | None
    _previous_month_satser: dict[str, Any] | None
    _previous_month_datakvalitet: dict[str, Any] | None
    _previous_month_cost: float
    _monthly_accumulated_cost_strom: float
    _monthly_stromstotte: float
    _monthly_energiledd_dag: float
    _monthly_energiledd_natt: float
    _monthly_avgifter: float
    _monthly_energiledd_apning: float
    _monthly_accumulated_cost_kapasitetsledd: float
    _store: Store[dict[str, Any]]
    _store_loaded: bool
    energi_frossen_terskel_timer: float
    _input_sist_gyldig: dict[str, datetime]
    _input_utfall_aktiv: set[str]
    _last_energy_increase: datetime | None
    _vakthold_issues: dict[str, dict[str, str]]
    _vakthold_issues_synket: bool

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        # Entryet sendes eksplisitt, slik HA ber om. Det er også det som får
        # HA til å kalle `async_shutdown` når entryet lastes ut.
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=UPDATE_INTERVAL_MINUTES),
        )
        self.entry = entry
        self.power_sensor = entry.data.get(CONF_POWER_SENSOR)
        self.spot_price_sensor = entry.data.get(CONF_SPOT_PRICE_SENSOR)
        self.electricity_company_price_sensor = entry.data.get(CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR)
        self.export_power_sensor = entry.data.get(CONF_EXPORT_POWER_SENSOR)
        # Valgfri kumulativ energi-sensor (kWh, OBIS 1.8.0 fra AMS-måler).
        # Når satt: brukes som primær kilde via delta-akkumulasjon i stedet for
        # p * elapsed-Riemann-sum. Eksakt mot faktura. Tom string -> ingen sensor.
        energy_sensor_raw = entry.data.get(CONF_ENERGY_SENSOR)
        self.energy_sensor = energy_sensor_raw if energy_sensor_raw else None

        # Get DSO config
        dso_id = entry.data.get(CONF_DSO, DEFAULT_DSO)
        self.dso = DSO_LIST.get(dso_id, DSO_LIST[DEFAULT_DSO])
        self._dso_id = dso_id
        # Katalogen ligger fast mens integrasjonen kjører. Tariffene slås opp
        # og normaliseres én gang her, ikke for hvert intervall i hver poll.
        self._tariffer = Tariffoppslag(self.dso)

        # Get avgiftssone from config
        self.avgiftssone = entry.data.get(CONF_AVGIFTSSONE, AVGIFTSSONE_STANDARD)

        # Get boligtype from config (default: bolig for backward compatibility)
        self.boligtype = entry.data.get(CONF_BOLIGTYPE, BOLIGTYPE_BOLIG)

        # Spotpris-sensor leverer eks. mva som default (HA-core nordpool).
        # Eldre konfig ble migrert til True i v3 for å bevare oppførsel.
        self.spotpris_inkl_mva = entry.data.get(CONF_SPOTPRIS_INKL_MVA, False)

        # Energiledd lagres i DSO som ren nettleie eks. mva og avgifter, og
        # hvor satsen kommer fra avgjøres av tariffmodusen (kontrakt §6), ikke
        # av om det tilfeldigvis ligger et tall på entryet. Den gamle regelen,
        # «lagret verdi vinner», var grunnen til at en satsoppdatering i dso.py
        # aldri nådde fram til noen som allerede hadde satt opp anlegget sitt.
        #
        # catalog og legacy_unconfirmed regner begge med katalogen. Bare manual
        # leser entryets egne tall, og heller ikke den på en dato der
        # nettselskapets tariff har sesongperioder: der styrer periodene, og en
        # fast dag- og nattsats gir ikke mening. At den ble ignorert er synlig
        # i attributtet `manual_ignorert` framfor å skje i stillhet.
        #
        # Katalogens energiledd og dag/natt-regel slås opp på intervallets
        # lokale dato (tariff.py), ikke én gang her. Brukerens egne tall i
        # manual gjelder alle datoer, og råverdiene beholdes slik at et
        # uleselig tall faller tilbake til katalogsatsen på datoen det gjelder.
        self.tariffmodus = les_tariffmodus(entry.data)
        self._manuell_dag_eks = entry.data.get(CONF_ENERGILEDD_DAG)
        self._manuell_natt_eks = entry.data.get(CONF_ENERGILEDD_NATT)

        # Egendefinert har ingen prisliste, så trinnene er brukerens egne eller
        # ingen. En ulesbar tabell behandles som ingen: config-flowen avviser
        # den, og et entry som likevel bærer en (håndredigert .storage) skal gi
        # ukjent fastledd, ikke halve trinn. Alle andre leser trinnene fra
        # tariffversjonen for fakturamåneden (`_fastleddtariff_ved`).
        self._egne_trinn = None
        egne_trinn = entry.data.get(CONF_EGENDEFINERT_KAPASITETSTRINN)
        if egne_trinn and dso_id == DSO_EGENDEFINERT:
            try:
                self._egne_trinn = parse_kapasitetstrinn(str(egne_trinn))
            except ValueError:
                _LOGGER.warning(
                    "Kunne ikke lese egendefinerte kapasitetstrinn (%s). Fastleddet står som ukjent.",
                    egne_trinn,
                )
                self._egne_trinn = []
        self._fastleddtariffer = {}
        self._fastleddsegmenter_for = None
        self._ukesmaks_trengs_for = None

        # Sikringsstørrelse er brukerdata og kan ikke leses av effektsensoren.
        # Tom verdi holdes som None, slik at manglende valg blir synlig i stedet
        # for å bli tolket som det billigste trinnet.
        sikring_raw = entry.data.get(CONF_SIKRINGSTRINN)
        self.sikringstrinn_valg = str(sikring_raw) if sikring_raw else None

        try:
            self.kapasitet_varsel_terskel = float(
                entry.data.get(CONF_KAPASITET_VARSEL_TERSKEL, DEFAULT_KAPASITET_VARSEL_TERSKEL)
            )
        except (ValueError, TypeError):
            self.kapasitet_varsel_terskel = float(DEFAULT_KAPASITET_VARSEL_TERSKEL)

        # Track max hourly average power for capacity calculation
        # Nettselskapet bruker maks timesforbruk (kWh/time = snitt-kW per
        # klokke-time), ikke instantan effekt. Timene kommer fra
        # avregningsboken, som er den eneste som vet hvilken time en
        # kilowattime hører til; her ligger bare toppen per dato.
        self._daily_max_power: dict[str, DailyMaxEntry] = {}
        # Ukestopper over løpende tolv måneder. Vedlikeholdes kun for
        # nettselskap som avregner årstopper; ellers ville 72 av 73 brukere
        # lagre data ingen leser.
        self._weekly_max_power: dict[str, WeeklyMaxEntry] = {}
        # Speil av det åpne intervallet, satt ved hver poll. Lagres fordi
        # Store-filen har båret den siden v1, og fordi diagnostikken viser den.
        self._current_hour_energy: float = 0.0
        self._current_hour: int = dt_util.now().hour
        self._current_month = _aware(dt_util.now()).astimezone(OSLO).strftime("%Y-%m")

        # Track energy consumption for monthly utility meter
        self._monthly_consumption = ConsumptionData()
        self._monthly_norgespris_diff = 0.0
        self._monthly_norgespris_compensation = 0.0
        self._last_update = None
        # Baselinen vi måler energidelta fra, bundet til kilden sin.
        # None = ingen avlesning å måle fra ennå.
        self._baseline = None
        # Om den lagrede baselinen ble forkastet ved siste lasting. Eksponeres
        # til diagnostikken, slik at et uventet nullforbruk kan forklares.
        self._baseline_forkastet = False

        # Track previous month's data for invoice verification
        self._previous_month_consumption = ConsumptionData()
        self._previous_month_top_3: dict[str, DailyMaxEntry] = {}
        # Grunnlag og tariff slik de sto da måneden ble lukket. Årsuker i den
        # aktive måneden kan senere ha høyere topper i samme lokale uke.
        self._previous_month_fastledd_snapshot: dict[str, Any] | None = None
        self._previous_month_fastledd_grunnlag_bekreftet = True
        self._previous_month_name = None
        self._previous_month_norgespris_diff = 0.0
        self._previous_month_norgespris_compensation = 0.0
        self._previous_month_kapasitetsledd = 0
        self._previous_month_kapasitetstrinn = ""
        self._previous_month_energiledd_dag = self.energiledd_dag
        self._previous_month_energiledd_natt = self.energiledd_natt
        self._previous_month_energiledd_dag_kr = 0.0
        self._previous_month_energiledd_natt_kr = 0.0
        self._previous_month_avgifter_kr = 0.0
        self._previous_month_stromstotte_kr = 0.0
        # Ingen arkivert måned ennå. Første månedsskifte setter dette til True
        # sammen med de fire kronekomponentene.
        self._previous_month_bokforte_kroner = True
        # Verifiseringsgrunnlaget for en faktura: metoden og toppene fastleddet
        # ble regnet av, satsene som gjaldt og datakvaliteten da måneden ble
        # lukket. None betyr «ikke arkivert», aldri null: en lagringsfil fra
        # før feltene fantes har dem ikke, og da skal ingenting se kjent ut.
        self._previous_month_fastledd_metode = None
        self._previous_month_fastledd_grunnlag_kw = None
        self._previous_month_toppgrunnlag = None
        self._previous_month_sikringstrinn = None
        self._previous_month_satser = None
        self._previous_month_satsflagg: dict[str, bool] = {}
        self._previous_month_datakvalitet = None

        # Eksport-akkumulering (plusskunder med solceller)
        # Eksportboken er eneste kilde til eksportsummene; de speiles ikke i
        # egne felt.
        self._eksportbok = Eksportbok()
        self._previous_month_cost = 0.0

        # Akkumulert kostnad for Energy Dashboard (stat_cost). Alt utenom
        # fastleddet bokføres per avregnet intervall; fastleddet er et
        # periodebeløp og regnes på nytt ved hver poll (kostnad.py).
        self._monthly_accumulated_cost_strom = 0.0
        self._monthly_stromstotte = 0.0
        self._monthly_energiledd_dag = 0.0
        self._monthly_energiledd_natt = 0.0
        self._monthly_avgifter = 0.0
        # Energiledd fra før oppgraderingen til intervallbokføring. Beløpet
        # finnes bare som én sum og lar seg ikke splitte i dag, natt og
        # avgifter i ettertid, så det bæres som en åpningsbalanse og faller
        # bort ved første månedsskifte.
        self._monthly_energiledd_apning = 0.0
        self._monthly_accumulated_cost_kapasitetsledd = 0.0

        # Daily cost accumulation
        self._daily_cost = 0.0
        self._dagsposter: Dagsposter | None = Dagsposter()
        self._daily_avtale_ukjent = False
        self._current_date = _aware(dt_util.now()).astimezone(OSLO).strftime("%Y-%m-%d")

        # Cache last known prices (survives brief sensor outages, max 2 timer)
        self._last_electricity_company_price: float | None = None
        self._last_electricity_company_price_time: datetime | None = None
        self._last_spot_price: float | None = None
        self._last_spot_price_time: datetime | None = None

        # Vakthold på input-sensorene. Per rolle: siste gang entiteten leverte et
        # tall. Utfallet måles fra det tidspunktet, ikke fra første poll som ser
        # feilen, slik at et hull mellom to polls ikke nullstiller klokken.
        try:
            terskel = float(entry.data.get(CONF_ENERGI_FROSSEN_TIMER, DEFAULT_ENERGI_FROSSEN_TIMER))
        except (ValueError, TypeError):
            terskel = DEFAULT_ENERGI_FROSSEN_TIMER
        if not math.isfinite(terskel):
            terskel = DEFAULT_ENERGI_FROSSEN_TIMER
        self.energi_frossen_terskel_timer = min(
            max(terskel, MIN_ENERGI_FROSSEN_TIMER), MAX_ENERGI_FROSSEN_TIMER
        )
        self._input_sist_gyldig = {}
        self._input_utfall_aktiv = set()
        # Siste typede resultat per rolle, fylt av _les_inputer ved hver poll.
        # Tomt før første poll, og da er det ingenting å rapportere ennå.
        self._input_resultater = {}
        self._input_sist_gyldig_avlest = {}
        # Varselet om prissensor uten enhet reises ved overgang, ikke ved hver
        # poll, og bare for de rollene som faktisk er ubekreftede nå.
        self._prisenhet_issue_aktiv = False
        self._prisenhet_issue_roller: list[str] = []
        self._prisenhet_issue_synket = False
        # Settes fra Store ved oppstart, ellers på første poll. None betyr
        # "vet ikke ennå", og da kan telleren ikke meldes frossen.
        self._last_energy_increase = None
        self._vakthold_issues = {}
        self._vakthold_issues_synket = False

        # Avregningsboken (L1). Den er eneste kilde til hvilken time en
        # kilowattime hører til, hvilken tariff den har og hvilken pris som
        # gjelder for den. Coordinatoren leser av den; den regner ikke det
        # samme selv ved siden av. Dag/natt-regelen følger tariffversjonen på
        # intervallets lokale dato.
        self._tariffkalender = Tariffkalender(
            grunnregel=_tariffregel(self._tariffer.ved(date.min)),
            bytter=tuple((dato, _tariffregel(self._tariffer.ved(dato))) for dato in self._tariffer.datoer),
        )
        self._bok = self._ny_bok()
        self._spotpris_mva = SpotprisMva()
        self._januargrunnlag = Januargrunnlag()
        self._avtalegrunnlag: dict[str, Avtalegrunnlag] = {}
        self._monthly_uten_norgespris_sats = 0.0
        self._previous_month_uten_norgespris_sats = 0.0
        self._daily_uten_norgespris_sats = 0.0
        # Kronene hvert intervall alt har bidratt med, slik at et intervall som
        # får mer energi eller en ny prisrute bare bidrar med differansen. Uten
        # den ville en time blitt bokført på nytt ved hver poll.
        self._kr_bokfort: dict[datetime, Kroner] = {}
        # kWh hvert lukkede intervall alt er registrert i døgnmaks med, slik at
        # en forsinket avlesning inn i en ferdig time oppdaterer toppen, mens
        # en uendret time ikke regnes om ved hver poll.
        self._timesmaks_bokfort: dict[datetime, float] = {}

        # Persistent storage - keyed by entry_id for multi-instance isolation
        self._store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
        self._store_loaded = False

    def _ny_bok(self, raa: Any = None) -> Avregningsbok:
        """Bygg boken, eventuelt fra en lagret Store-fil (kontrakt D).

        En fil som ikke er et oppslagsverk i det hele tatt behandles som ingen
        fil. Det er samme regel som resten av lastingen følger: en ødelagt
        lagring gir standardverdier, ikke en exception i oppstarten.
        """
        return Avregningsbok.fra_lagring(
            raa if isinstance(raa, Mapping) else None,
            tariffregel=self._tariffkalender,
            tariffmodus=self.tariffmodus,
            dso_id=self._dso_id,
        )

    def _input_entiteter(self) -> list[tuple[str, str | None]]:
        """(rolle, entity_id) for alle fem rollene, også de som ikke er satt."""
        return [
            (INPUT_ROLLE_EFFEKT, self.power_sensor),
            (INPUT_ROLLE_SPOTPRIS, self.spot_price_sensor),
            (INPUT_ROLLE_ENERGI, self.energy_sensor),
            (INPUT_ROLLE_EKSPORT, self.export_power_sensor),
            (INPUT_ROLLE_LEVERANDORPRIS, self.electricity_company_price_sensor),
        ]

    def _les_inputer(self, now: datetime) -> dict[str, Inputresultat]:
        """Les alle fem rollene én gang, gjennom adapteren.

        Alt i denne oppdateringen leser fra det samme oppslaget, slik at
        vaktholdet, beregningene og diagnostikken aldri ser hver sin poll.
        """
        resultater = {
            rolle: les_input(self.hass, entity_id, rolle, naa=now)
            for rolle, entity_id in self._input_entiteter()
        }
        self._input_resultater = resultater
        for rolle, resultat in resultater.items():
            if isinstance(resultat, Gyldig):
                self._input_sist_gyldig_avlest[rolle] = resultat.avlest_kl
        return resultater

    def _effekt_watt(self, rolle: str) -> float | None:
        """Watt fra en effektrolle, eller None når det ikke kom noen måling.

        None og ikke 0: en 0 er en måling som sier at anlegget ikke bruker noe,
        og det er en annen påstand enn at målingen uteble.

        Negative avlesninger klippes til 0. power_sensor er unidireksjonell
        import (OBIS 1.7.0), eksport går via export_power_sensor, så en negativ
        effektverdi er sensorstøy eller feilkonfig og skal ikke telle.

        Clampen mot MAX_POWER_CLAMP_W står igjen etter enhetsnormaliseringen
        fordi den fanger noe annet enn feil enhet: en sensor som leverer et tall
        ingen husinstallasjon kan produsere.
        """
        resultat = self._input_resultater.get(rolle)
        if not isinstance(resultat, Gyldig):
            return None
        verdi = resultat.verdi
        if verdi > MAX_POWER_CLAMP_W:
            _LOGGER.warning(
                "Sensor %s leser %s W, over grensen %s. Avvist.",
                resultat.entity_id,
                verdi,
                MAX_POWER_CLAMP_W,
            )
            return None
        return max(verdi, 0.0)

    def _read_price_sensor(self, rolle: str) -> float | None:
        """Prisen i NOK/kWh for en prisrolle, eller None når den uteble.

        Cachen av forrige verdi ligger hos kalleren: den er til for
        prissensorene i denne integrasjonen, og et ikke-gyldig resultat skal
        aldri overskrive den.
        """
        resultat = self._input_resultater.get(rolle)
        return resultat.verdi if isinstance(resultat, Gyldig) else None

    def _kildeidentitet(self, entity_id: str) -> str:
        """Identiteten boken binder avlesningene sine til (kontrakt §5).

        `unique_id` er fasiten. Mangler den, er entity-id-en det eneste vi har,
        og den merkes som sådan slik at en sensor som senere får en unique_id
        blir en ny kilde og ikke en fortsettelse av den gamle. Det er samme
        regel som `Baseline.samme_kilde`, uttrykt som én streng fordi boken
        sammenligner identiteter og ikke kjenner fallbacken.
        """
        identitet = kildeidentitet(self.hass, entity_id)
        return identitet if identitet is not None else f"entity:{entity_id}"

    def _les_avlesning(
        self, now: datetime, effekt_kw: float | None, elapsed_hours: float
    ) -> Avlesning | None:
        """Gjør denne pollens input om til en avlesning boken kan ta imot (B1).

        Med energisensor er avlesningen tellerstanden med sensorens egen
        observasjonstid. Uten er den den syntetiske avlesningen i B1: energien
        i pollvinduet, med polltiden som observasjonstid og `estimert` som
        kvalitet. Stien velges av konfigurasjonen, aldri av tilstanden.
        """
        if self.energy_sensor:
            resultat = self._input_resultater.get(INPUT_ROLLE_ENERGI)
            if not isinstance(resultat, Gyldig) or resultat.verdi <= 0:
                # En teller på 0 er enten et blankt oppstartstall eller en
                # sensor som ikke har lest ennå. Begge duger dårlig som
                # baseline, og et ikke-gyldig resultat rører ingenting.
                return None
            return Avlesning(
                source_identity=self._kildeidentitet(self.energy_sensor),
                entity_id=self.energy_sensor,
                value_kwh=resultat.verdi,
                observed_at=_aware(resultat.observed_at),
            )
        if not self.power_sensor or effekt_kw is None:
            return None
        # Null energi er også en avlesning. Den første pollen har ikke noe
        # vindu bak seg, og uten en avlesning der ville boken stått uten
        # utgangspunkt og den neste pollen bokført null i stedet for vinduet
        # sitt. En effekt på null er dessuten en måling som sier at anlegget
        # ikke brukte noe, ikke at målingen uteble.
        energi = effekt_kw * elapsed_hours if elapsed_hours > 0 and effekt_kw > 0 else 0.0
        return Avlesning(
            source_identity=self._kildeidentitet(self.power_sensor),
            entity_id=self.power_sensor,
            value_kwh=energi,
            observed_at=_aware(now),
            kvalitet=Energikvalitet.ESTIMERT,
        )

    def _compute_energy_delta(self, now: datetime | None = None) -> float:
        """Bokfør energisensorens avlesning og gi kilowattimene som ble bokført.

        Fordelingen over avregningsintervallene, tariffen og prisen eies av
        `Avregningsbok` (docs/kontrakter/avregning.md). Her ligger bare det som
        hører Home Assistant til: logglinjene, repair-varselet og klokken
        vaktholdet måler frossen teller med.

        Baselinen er bundet til kilden sin (docs/kontrakter/input-og-konfig.md
        §5). Et målerbytte, altså en ny fysisk kilde, gir delta 0 og ny baseline
        med en gang; uten den bindingen ble en ny teller som sto på 1020 der den
        gamle sto på 1000 til 20 kWh falskt månedsforbruk.

        Et ikke-gyldig resultat rører ikke baselinen. Neste avlesning måler
        derfor fra den siste vi faktisk stolte på, ikke fra et hull.

        Et forkastet delta er ikke bare en loggelinje: det er kWh som forsvinner
        fra månedsforbruket, så det reises et fiksbart repair-varsel med tallet
        slik at brukeren kan korrigere mot fakturaen.
        """
        if not self.energy_sensor:
            return 0.0
        tidspunkt = now if now is not None else dt_util.now()
        avlesning = self._les_avlesning(tidspunkt, None, 0.0)
        if avlesning is None:
            return 0.0
        return self._bokfor(avlesning, tidspunkt).bokfort_kwh

    def _bokfor(self, avlesning: Avlesning, now: datetime, *, sprangsjekket: bool = False) -> Bokforing:
        """Send avlesningen til boken og følg opp utfallet mot brukeren."""
        forrige = self._bok.sist_observert
        bokforing = self._bok.bokfor(avlesning, sprangsjekket=sprangsjekket)
        utfall = bokforing.utfall

        if utfall is Utfall.BASELINE and forrige is not None:
            # Kildeidentiteten er unique_id fra entity-registeret, og hos
            # AMS- og Elhub-integrasjoner er den målepunkt-ID eller
            # målerserienummer, altså noe som peker på én husstand.
            # home-assistant.log limes inn i offentlige issues like ofte som
            # diagnostikkdumpen, og dumpen aliaserer den nettopp derfor
            # (diagnostikk.py). Loggen sier at kilden er en annen, ikke hvilken.
            _LOGGER.info(
                "%s er en ny kilde. Ny baseline på %.3f kWh, delta 0.",
                avlesning.entity_id,
                avlesning.value_kwh,
            )
        elif utfall is Utfall.FALL_AVVENTER:
            # Ikke noe varsel ennå. Retter standen seg ved neste avlesning, var
            # det et sensorhikk, og da er det ingenting å kvittere for.
            _LOGGER.info(
                "%s gikk nedover (%.3f -> %.3f). Venter på neste avlesning før baselinen flyttes.",
                avlesning.entity_id,
                forrige.value_kwh if forrige else 0.0,
                avlesning.value_kwh,
            )
        elif utfall is Utfall.AVVIST_SPRANG:
            _LOGGER.warning(
                "%s delta %.1f kWh krever over %.0f kW i snitt. Ignorerer som sprang.",
                avlesning.entity_id,
                bokforing.avvist_kwh,
                MAX_SNITTEFFEKT_KW,
            )
            self._meld_forkastet_delta(now, bokforing.avvist_kwh, forrige)
        elif utfall is Utfall.AVVIST_FOR_LANGT_VINDU:
            _LOGGER.debug(
                "Pollvinduet var lengre enn %s timer. Estimert energi forkastet.",
                MAX_ELAPSED_HOURS,
            )

        if bokforing.tellerfall_kwh and utfall is not Utfall.AVVIST_SPRANG:
            # Telleren falt og teller videre fra den lave standen. Forbruket
            # mellom siste avlesning før fallet og første etter kan ikke måles.
            _LOGGER.warning(
                "%s falt %.3f kWh og teller videre derfra. Målerreset eller målerbytte.",
                avlesning.entity_id,
                bokforing.tellerfall_kwh,
            )
            self._meld_forkastet_delta(now, -bokforing.tellerfall_kwh, forrige)

        if bokforing.bokfort_kwh > 0 and not avlesning.er_estimert:
            # Klokken vaktholdet måler frossen teller med. Den syntetiske stien
            # har ingen teller som kan fryse, så den skal ikke stille den.
            self._last_energy_increase = now
        self._speil_baseline()
        return bokforing

    def _fores_av_boken(self) -> bool:
        """Om boken fører den måneden coordinatoren viser.

        Boken rullerer på observasjonstid og coordinatoren på klokken, så de
        kan stå et øyeblikk fra hverandre. I det vinduet er bokens summer en
        annen måneds og skal ikke legges til.
        """
        return self._bok.aktiv_maned in (None, self._current_month)

    def _boksum_for_maaneden(self) -> Manedssum:
        """Bokens kilowattimer for måneden coordinatoren viser.

        Boken rullerer på observasjonstid og coordinatoren på klokken, så rundt
        et månedsskifte kan den ene ha rullert og den andre ikke. Spørsmålet
        stilles derfor om en navngitt måned, ikke om «bokens sum nå», og da har
        alle tre tilstandene ett svar: måneden er den boken fører, den er
        nettopp arkivert, eller den finnes ikke i boken ennå. Den siste er null
        kilowattimer, ikke forrige måneds total.
        """
        return self._boksum_for(self._current_month)

    def _boksum_for(self, maned: str) -> Manedssum:
        """Bokens sum for en navngitt måned, aktiv eller arkivert.

        En bok som ennå ikke har bokført noe, fører ingen måned, men et
        migreringsflagg på den gjelder måneden den skal begynne å føre.
        """
        if self._bok.aktiv_maned == maned:
            return self._bok.maanedssum()
        arkivert = self._bok.arkiverte_maneder().get(maned)
        if arkivert is not None:
            return arkivert
        mangler = self._bok.aktiv_maned is None and self._bok.ufullstendig
        return Manedssum(maned=maned, ufullstendig=mangler, kwh_estimert=None if mangler else 0.0)

    def _aapningsbalanse(self) -> ConsumptionData:
        """Månedsforbruket som ikke ligger i boken (kontrakt D).

        Etter migreringen fra v2 er det gamle månedssummer uten
        intervallhistorikk, og etter et månedsskifte er det null. Den regnes ut
        av differansen framfor å bæres som et eget lagret tall, så den kan ikke
        drifte fra boken.
        """
        sum_ = self._boksum_for_maaneden()
        return ConsumptionData(
            dag=self._monthly_consumption.dag - sum_.kwh_dag,
            natt=self._monthly_consumption.natt - sum_.kwh_natt,
        )

    def _forbruk_fra_boken(self, balanse: ConsumptionData) -> ConsumptionData:
        """Åpningsbalansen pluss bokens egne intervaller for måneden."""
        sum_ = self._boksum_for_maaneden()
        return ConsumptionData(dag=balanse.dag + sum_.kwh_dag, natt=balanse.natt + sum_.kwh_natt)

    def _del_ved_maanedsskifte(self, avlesning: Avlesning | None) -> list[Avlesning]:
        """Del en avlesning som krysser en fakturamåned ved grensen.

        Boken deler vinduet selv når den bokfører (C6), men den arkiverer den
        gamle måneden i samme kall, og da er intervallene borte før kronene for
        dem er gjort opp. Deles avlesningen her, er den gamle måneden ferdig
        bokført når arkiveringen skjer.

        Delingen er ren interpolasjon i tid, den samme `fordel_delta` gjør, så
        to deler gir nøyaktig samme fordeling som én.
        """
        if avlesning is None:
            return []
        grunnlag = self._bok.fordelingsgrunnlag(avlesning)
        if grunnlag is None:
            # Ny kilde, et fall i tellerstanden eller et sprang. Boken avgjør
            # det på avlesningen slik måleren ga den, ikke på en del av den.
            return [avlesning]
        forrige, delta = grunnlag
        fra, til = forrige.observed_at, avlesning.observed_at
        if til <= fra or lokal_maned(fra) == lokal_maned(til):
            return [avlesning]

        deler: list[Avlesning] = []
        forrige_tid, forrige_verdi = fra, forrige.value_kwh
        for grense in self._maanedsgrenser(fra, til):
            andel = (grense.timestamp() - forrige_tid.timestamp()) / (til.timestamp() - fra.timestamp())
            verdi = delta * andel if avlesning.er_estimert else forrige_verdi + delta * andel
            deler.append(replace(avlesning, value_kwh=verdi, observed_at=grense))
            forrige_tid, forrige_verdi = grense, verdi
        if avlesning.er_estimert:
            rest = delta * (til.timestamp() - forrige_tid.timestamp()) / (til.timestamp() - fra.timestamp())
            deler.append(replace(avlesning, value_kwh=rest))
        else:
            deler.append(avlesning)
        return deler

    @staticmethod
    def _maanedsgrenser(fra: datetime, til: datetime) -> list[datetime]:
        """Fakturamånedenes startpunkt i UTC, strengt mellom `fra` og `til`."""
        grenser: list[datetime] = []
        aar, mnd = (int(del_) for del_ in lokal_maned(fra).split("-"))
        while True:
            aar, mnd = (aar + 1, 1) if mnd == 12 else (aar, mnd + 1)
            grense = datetime(aar, mnd, 1, tzinfo=OSLO).astimezone(UTC)
            if grense >= til:
                return grenser
            if grense > fra:
                grenser.append(grense)

    @property
    def _monthly_accumulated_cost_energiledd(self) -> float:
        """Nettleiens energidel denne måneden, med forbruksavgift og Enova.

        Feltet `monthly_accumulated_cost_energiledd_kr` har alltid ment dette,
        og dommen over K3 hadde rett i at navnet er upresist: satsen som ganges
        er hele `total_nettleie_price`, ikke energileddet alene. Navnet står
        likevel, for brukerne har langtidsstatistikk på sensoren, og et bytte av
        betydning ville rettet navnet og ødelagt tallrekken i samme slengen.
        Splitten ligger i stedet ved siden av som `monthly_energiledd_dag_kr`,
        `monthly_energiledd_natt_kr` og `monthly_avgifter_kr`, som summerer
        nøyaktig hit. Et nytt navn hører til L3c, der sensorattributtene skrives
        om i samme endring.
        """
        return (
            self._monthly_energiledd_dag
            + self._monthly_energiledd_natt
            + self._monthly_avgifter
            + self._monthly_energiledd_apning
        )

    @property
    def _monthly_accumulated_cost(self) -> float:
        """Månedens kostnad: alt som følger energien, pluss fastleddet.

        Én akkumulator, ikke to. `monthly_cost_kr` og
        `monthly_accumulated_cost_kr` var to veier til samme tall og kunne
        svare ulikt; nå er de det samme tallet.
        """
        return (
            self._monthly_accumulated_cost_strom
            + self._monthly_accumulated_cost_energiledd
            + self._monthly_accumulated_cost_kapasitetsledd
        )

    @property
    def _monthly_cost(self) -> float:
        """Samme tall som `_monthly_accumulated_cost`, med det gamle navnet."""
        return self._monthly_accumulated_cost

    def _satser(self, intervall: AvregnetIntervall) -> Satser:
        """Satsene som gjaldt i et avregnet intervall.

        Sesongsatsene slås opp på intervallets egen start, ikke på klokken
        pollen står på, og tariffen kommer fra intervallet (C2.4).
        """
        lokal = intervall.start_utc.astimezone(OSLO)
        dag_sats, natt_sats = self._get_aktive_energileddsatser(lokal)
        # Avgiftene og mva følger også intervallets dato. Desemberforbruket
        # regnes med årets satser selv om neste års alt er lagt inn.
        mva = get_mva_sats_ved(self.avgiftssone, lokal.date())
        return Satser(
            energiledd_inkl_mva=dag_sats if intervall.tariff is Tariff.DAG else natt_sats,
            avgifter_inkl_mva=get_avgifter_inkl_mva_ved(self.avgiftssone, lokal.date()),
            mva_sats=mva,
            norgespris_inkl_mva=get_norgespris_inkl_mva_ved(self.avgiftssone, lokal.date()),
            stromstotte_terskel=get_stromstotte_terskel_ved(self.avgiftssone, lokal.date()),
            stromstotte_max_kwh=get_stromstotte_max_kwh(self.boligtype),
            norgespris_max_kwh=get_norgespris_max_kwh(self.boligtype),
            har_norgespris=har_norgespris_ved(self.entry.data, lokal),
        )

    def _kraftpost(self, intervall: AvregnetIntervall) -> Kraftpost | None:
        start = intervall.start_utc
        if start in self._januargrunnlag.poster:
            return self._januargrunnlag.poster[start]
        return self._grunnlag_for(intervall.lokal_maned).poster.get(start)

    def _intervallkroner(self, intervall: AvregnetIntervall, kwh_for: float) -> tuple[Satser, Kroner]:
        satser = self._satser(intervall)
        tid = intervall.start_utc
        start = norgespris_start_ved(self.entry.data, tid)
        post = self._kraftpost(intervall)
        if post is not None and post.kwh > 0:
            # Timen beholder kraftvilkårene fra første bokførte forbruk.
            # Januarsatser kan bekreftes i etterkant.
            januarpost = tid in self._januargrunnlag.poster
            sats = (
                self._januarsats(post) if januarpost else self._grunnlag_for(intervall.lokal_maned).sats(tid)
            )
            satser = replace(
                satser,
                mva_sats=post.mva,
                norgespris_inkl_mva=sats,
                stromstotte_terskel=self._januarterksel(post) if januarpost else post.stotteterskel,
                stromstotte_max_kwh=post.stottetak,
                norgespris_max_kwh=post.norgespristak,
            )
        return satser, med_avtale(intervall, satser, kwh_for, start)

    @staticmethod
    def _januarsats(post: Kraftpost) -> float | None:
        eks_mva = get_norgespris_eks_mva_ved(post.start.astimezone(OSLO).date())
        return None if eks_mva is None else eks_mva * (1 + post.mva)

    @staticmethod
    def _januarterksel(post: Kraftpost) -> float:
        return get_stromstotte_terskel_eks_mva_ved(post.start.astimezone(OSLO).date()) * (1 + post.mva)

    def _maanedsavtale(self, maned: str) -> datetime | None:
        tid = datetime.fromisoformat(f"{maned}-01").replace(tzinfo=OSLO)
        return avtale_i_maaneden(norgespris_start_ved(self.entry.data, tid), maned)

    def _grunnlag_for(self, maned: str) -> Avtalegrunnlag:
        if maned not in self._avtalegrunnlag:
            self._avtalegrunnlag[maned] = Avtalegrunnlag(maned, self._maanedsavtale(maned))
        return self._avtalegrunnlag[maned]

    def forbruk_foer_norgespris(self, maned: str, kwh: float) -> bool:
        """Kan bokført forbruk omfatte spot før avtalestart i denne måneden?

        Første målerstand kan være eldre enn oppsettet. Bruk samme UTC-vindu
        som med_avtale. Uten alle postene kan vi ikke utelukke blandet forbruk.
        """
        start = self._maanedsavtale(maned)
        if start is None or kwh <= 0:
            return False
        if start == datetime.fromisoformat(f"{maned}-01").replace(tzinfo=OSLO).astimezone(UTC):
            return False
        grunnlag = self._avtalegrunnlag.get(maned)
        if grunnlag is None or grunnlag.ukjent or grunnlag.start != start:
            return True
        bokfort = 0.0
        for post in grunnlag.poster.values():
            if post.kwh > 0 and (post.observert_fra or post.start) < start:
                return True
            bokfort += post.kwh
        # Snapshotet viser kWh avrundet til tre desimaler.
        return abs(bokfort - kwh) > 0.0005

    def _korriger_oppsettstime(self, grunnlag: Avtalegrunnlag) -> None:
        """Rett en eldre oppstart med Norgespris når hele bokføringen kan etterprøves.

        Før målevinduet ble lagret, fordelte vi også forbruk på minuttene
        før oppsettet. HA kjenner opprettelsestiden. Bare hvis alle kWh og
        alle kraftbeløp kan gjenskapes, kan vi erstatte det gamle bidraget.
        """
        opprettet = getattr(self.entry, "created_at", None)
        siste = self._bok.sist_observert
        if not isinstance(opprettet, datetime) or opprettet.tzinfo is None or siste is None:
            return
        fra = opprettet.astimezone(UTC)
        tid = intervallstart(fra)
        til = min(siste.observed_at, tid + AVREGNINGSINTERVALL)
        if (
            grunnlag.start is None
            or not tid < grunnlag.start <= fra < til
            or lokal_dato(tid) != self._current_date
            or lokal_maned(tid) != self._current_month
            or tid in self._januargrunnlag.poster
            or siste.er_estimert
        ):
            return
        time = self._bok.intervall(tid)
        if (
            time is None
            or time.observert_fra is not None
            or time.pris is None
            or not time.pris.pris_prover
            or abs(time.kwh - self._monthly_consumption.total) > 1e-6
        ):
            return
        satser = self._satser(time)
        rettelse = korrigert_oppsettstime(
            time,
            satser,
            start=grunnlag.start,
            fra=fra,
            til=til,
            bokfort=Kroner(
                strom_kr=self._monthly_accumulated_cost_strom,
                stromstotte_kr=self._monthly_stromstotte,
                norgespris_kompensasjon_kr=self._monthly_norgespris_compensation,
                norgespris_differanse_kr=self._monthly_norgespris_diff,
            ),
            dagskostnad=self._daily_cost,
        )
        if rettelse is None:
            return
        post, diff = rettelse
        self._bok.avgrens_oppsettstime(fra, til)
        self._legg_til_kroner(diff, lokal_dato(tid))
        grunnlag.registrer(post, satser.norgespris_inkl_mva)
        grunnlag.ukjent = False

    def _les_avtalegrunnlag(self, data: dict[str, Any]) -> None:
        start = date.fromisoformat(f"{self._current_month}-01")
        forrige = (start - timedelta(days=1)).strftime("%Y-%m")
        for maned, total in (
            (self._current_month, self._monthly_consumption.total),
            (forrige, self._previous_month_consumption.total),
        ):
            aktiv = maned == self._current_month
            grunnlag = les_avtalegrunnlag(
                data,
                maned,
                total,
                aktiv=aktiv,
                valgt=self._maanedsavtale(maned),
                avgiftssone=self.avgiftssone,
                boligtype=self.boligtype,
            )
            if aktiv and grunnlag.ukjent and "avtalegrunnlag" not in data:
                self._korriger_oppsettstime(grunnlag)
            self._avtalegrunnlag[maned] = grunnlag

    def _korriger_avtaler(self, naa: datetime) -> bool:
        endret = self._korriger_januar(naa)
        for maned, grunnlag in self._avtalegrunnlag.items():
            aktiv = maned == self._current_month
            total = self._monthly_consumption.total if aktiv else self._previous_month_consumption.total
            januararkiv = self._januargrunnlag if maned == januar(naa) else None
            per_dag = grunnlag.korriger_maaned(self._maanedsavtale(maned), total, januararkiv)
            if per_dag is None:
                continue
            endret = True
            if aktiv and grunnlag.ukjent and januararkiv is None:
                self._daily_avtale_ukjent = True
            for dato, diff in per_dag.items():
                if aktiv:
                    self._legg_til_kroner(diff, dato)
                else:
                    self._legg_til_kraft_forrige_maaned(diff)
        return endret

    def _korriger_januar(self, naa: datetime) -> bool:
        maned = januar(naa)
        if maned is None:
            self._januargrunnlag.poster.clear()
            return False
        arkivert = maned == self._arkivert_forrige_maaned(naa)
        if not arkivert and maned != self._current_month:
            return False
        start = norgespris_start_ved(self.entry.data, naa)
        total = self._previous_month_consumption.total if arkivert else self._monthly_consumption.total
        # Slå opp sats for forbruksdatoen også etter at måneden er avsluttet.
        endringer = self._januargrunnlag.korriger(
            start, self._januarsats, total, terskel_for=self._januarterksel
        )
        for tid, diff in endringer:
            if arkivert:
                self._legg_til_kraft_forrige_maaned(diff)
            else:
                self._legg_til_kroner(diff, lokal_dato(tid))
        return bool(endringer)

    def _legg_til_kraft_forrige_maaned(self, diff: Kroner) -> None:
        self._previous_month_cost += diff.strom_kr
        self._previous_month_stromstotte_kr += diff.stromstotte_kr
        self._previous_month_norgespris_compensation += diff.norgespris_kompensasjon_kr
        self._previous_month_norgespris_diff += diff.norgespris_differanse_kr
        self._previous_month_uten_norgespris_sats += diff.kwh_uten_norgespris_sats

    def _kwh_fra_og_med(self, naa: datetime, starter: set[datetime]) -> dict[datetime, float]:
        """kWh i boken fra og med hvert av intervallene i `starter`.

        Tak-splitten trenger å vite hvor mye måneden hadde bak seg da et
        intervall begynte. Månedstotalen er kjent (den bærer også
        åpningsbalansen fra en migrering), og det som ligger foran et intervall
        er totalen minus det som ligger fra og med det.
        """
        if not starter:
            return {}
        tidligst = min(starter)
        etter: dict[datetime, float] = {}
        lopende = 0.0
        for intervall in self._bok.intervaller_bakfra(naa):
            if intervall.start_utc < tidligst:
                break
            lopende += intervall.kwh
            etter[intervall.start_utc] = lopende
        return etter

    def _akkumuler_kroner(self, now: datetime, berorte: Iterable[datetime] = ()) -> bool:
        """Bokfør kronene for intervallene denne pollen rørte (C2.4).

        Intervallene regnes opp på nytt, og bare differansen mot det de alt har
        bidratt med legges til. Det er det som gjør at en time som får sin
        fjerde prisrute, eller mer energi etter at den er lukket, ender på
        riktig beløp uten å bli talt to ganger.

        Fastleddet er ikke med. Det er et periodebeløp og regnes av tiden, ikke
        av kilowattimene.
        """
        if not self._fores_av_boken():
            return False
        naa = _aware(now)
        starter = set(berorte)
        starter.add(intervallstart(naa))
        etter = self._kwh_fra_og_med(naa, starter)
        total = self._monthly_consumption.total
        registrer = januar(naa) == self._current_month
        januar_endret = False
        for start in sorted(starter):
            intervall = self._bok.intervall(start, naa)
            if intervall is None or intervall.lokal_maned != self._current_month:
                continue
            kwh_for = max(0.0, total - etter.get(start, intervall.kwh))
            satser, nye = self._intervallkroner(intervall, kwh_for)
            tidligere = self._kr_bokfort.get(start, INGEN_KRONER)
            dato = lokal_dato(start)
            self._legg_til_kroner(nye - tidligere, dato)
            if dato == self._current_date and self._dagsposter is not None:
                self._dagsposter.prisdekning(intervall)
            self._kr_bokfort[start] = nye
            # Eldre filer mangler målevindu og faktisk kraftpost. Et nytt
            # poll kan oppdatere beløpet for uendret avtale, men gjør ikke
            # timen til et sikkert grunnlag for senere etterberegning.
            if tidligere.kwh > 0 and self._kraftpost(intervall) is None:
                continue
            post = Kraftpost.fra_intervall(intervall, satser, nye)
            if not registrer:
                self._grunnlag_for(self._current_month).registrer(post, satser.norgespris_inkl_mva)
            else:
                forrige = self._januargrunnlag.poster.get(start)
                if post != forrige:
                    self._januargrunnlag.poster[start] = post
                    januar_endret = True
        return januar_endret

    def _etterbokfor_lukket_maned(self, now: datetime, bokforing: Bokforing) -> bool:
        """Før en forsinket hale inn i måneden coordinatoren allerede lukket.

        Ved en poll uten avlesning rett etter midnatt må coordinatoren likevel
        rullere sensorene til den nye måneden. Kommer den neste avlesningen
        etterpå, deler boken deltaet ved midnatt. Den gamle delen kan da ikke
        gå inn i inneværende månedsbøker, men den skal heller ikke forsvinne
        fra forrige måneds kWh eller kroner.

        Energileddet øker med forbruket i ``fordeling``. For kraft og støtte
        kan det utvidede målevinduet flytte avtalegrensen i timens forbruk.
        Regn fra taket ved timens start og trekk fra faktisk bokført bidrag.
        """
        forrige_maned = self._arkivert_forrige_maaned(now)
        if self._current_month != now.strftime("%Y-%m") or forrige_maned is None:
            return False

        berorte = sorted(start for start in bokforing.fordeling if lokal_maned(start) == forrige_maned)
        if not berorte:
            return False

        kwh_for = self._previous_month_consumption.total
        endret = False
        for start in berorte:
            intervall = self._bok.intervall(start, _aware(now))
            if intervall is None:
                _LOGGER.warning("Mangler intervall for forsinket hale i %s", forrige_maned)
                continue
            kwh = bokforing.fordeling[start]
            # Hele timen fordeles på nytt over det nå kjente målevinduet.
            # Nettariffen følger bare økningen. Kraften erstatter forrige bidrag.
            forrige = self._kraftpost(intervall)
            tidligere_kwh = max(0.0, intervall.kwh - kwh)
            tillegg = replace(intervall, kwh=kwh)
            if forrige is None and tidligere_kwh > 1e-6:
                # En eldre fil har summen, men mangler beløpet som skulle
                # vært trukket fra. Før bare det nye målevinduet. Vi kan
                # heller ikke arkivere dette som et kjent bidrag for hele timen.
                self._grunnlag_for(forrige_maned).ukjent = True
                tillegg = replace(tillegg, observert_fra=max(start, bokforing.vindu_fra or start))
                satser, kroner = self._intervallkroner(tillegg, kwh_for)
                diff = kraftdeler(kroner)
            else:
                satser, hele = self._intervallkroner(intervall, max(0.0, kwh_for - tidligere_kwh))
                post = Kraftpost.fra_intervall(intervall, satser, hele)
                diff = post.bokfort - (forrige.bokfort if forrige else INGEN_KRONER)
                kroner = kroner_for_intervall(tillegg, satser, kwh_for=kwh_for)
                if forrige_maned == januar(_aware(now)):
                    self._januargrunnlag.poster[start] = post
                else:
                    self._grunnlag_for(forrige_maned).registrer(post, satser.norgespris_inkl_mva)
            if intervall.tariff is Tariff.DAG:
                self._previous_month_consumption.dag += kwh
            else:
                self._previous_month_consumption.natt += kwh
            self._previous_month_cost += kroner.energiledd_kr
            self._legg_til_kraft_forrige_maaned(diff)
            self._previous_month_energiledd_dag_kr += kroner.energiledd_dag_kr
            self._previous_month_energiledd_natt_kr += kroner.energiledd_natt_kr
            self._previous_month_avgifter_kr += kroner.avgifter_kr
            kwh_for += kwh
            endret = True
        if endret:
            self._etterbokfor_lukket_fastledd(now, berorte)
            self._oppdater_lukket_datakvalitet(forrige_maned)
            if forrige_maned == januar(_aware(now)):
                self._korriger_januar(_aware(now))
        return endret

    def _arkivert_forrige_maaned(self, now: datetime) -> str | None:
        """`YYYY-MM` for måneden forrige-måned-feltene beskriver, eller None.

        Etter et flermånedersgap er feltene nullstilt uten navn, og da finnes
        det ingen arkivert måned å føre en sen hale eller lese eksport fra.
        """
        forrige_dag = now.replace(day=1) - timedelta(days=1)
        if self._previous_month_name != self._format_month_name(forrige_dag):
            return None
        return forrige_dag.strftime("%Y-%m")

    def _eksportsummer(self) -> tuple[Eksportsum, Eksportsum]:
        """Inneværende og arkivert forrige måneds eksport, rett fra eksportboken.

        Forrige måned er den som faktisk ble arkivert, ikke kalendermåneden
        før: etter et flermånedersgap finnes det ingen.
        """
        maanedsstart = datetime.fromisoformat(f"{self._current_month}-01")
        forrige_maned = self._arkivert_forrige_maaned(maanedsstart)
        forrige = self._eksportbok.maaned(forrige_maned) if forrige_maned else Eksportsum()
        return self._eksportbok.maaned(self._current_month), forrige

    def _fastleddtariff_ved(self, dato: date) -> Fastleddtariff:
        """Fastleddtariffen på en lokal dato: katalogversjonen, brukerens valg og mva.

        Metoden og flaggene med standardverdi kommer fra den normaliserte
        tariffen, så standardverdiene står bare i tariff.py. Tallene leses fra
        katalogen slik de står, så et trinn på 155 kroner fortsatt er 155 og
        ikke 155.0 i sensoren og i lagringen; et tall som mangler, er bare
        fraværende og har ingen standard. Mva slås opp på datoen, som
        energileddet og de nasjonale avgiftene. Tariffen holdes per versjon og
        mva-sats, for den spørres etter flere ganger i hver poll.
        """
        mva = get_mva_sats_ved(self.avgiftssone, dato)
        nokkel = (self._tariffer.gjelder_fra(dato), mva)
        tariff = self._fastleddtariffer.get(nokkel)
        if tariff is None:
            grunnlag = self._tariffer.grunnlag_ved(dato)
            normalisert = self._tariffer.ved(dato)
            tariff = Fastleddtariff(
                metode=normalisert.fastledd_metode,
                mva_sats=mva,
                trinn=tuple(
                    self._egne_trinn
                    if self._egne_trinn is not None
                    else _katalogtrinn(grunnlag, self.boligtype)
                ),
                terskel_inkludert=normalisert.terskel_inkludert,
                kildegrense_kw=grunnlag.get("kjent_fastledd_maks_kw"),
                kildegrense_inkludert=normalisert.kildegrense_inkludert,
                lineaer=grunnlag.get("fastledd_lineaer") or None,
                sesongfaktor=grunnlag.get("fastledd_sesongfaktor") or {},
                # Id-en betyr det samme i alle versjoner, men raden og prisen
                # er versjonens. Finnes den ikke der, er beløpet ukjent.
                sikringstrinn=finn_sikringstrinn(grunnlag, self.sikringstrinn_valg),
            )
            self._fastleddtariffer[nokkel] = tariff
        return tariff

    def _fastleddsegmenter(self, maned: str) -> tuple[Fastleddsegment, ...]:
        """Fastleddtariffene i fakturamåneden `YYYY-MM`, ett segment per versjon.

        En versjon fra den 1. gjelder hele måneden, og det er normaltilfellet.
        Ett segment gir samme regnestykke som før versjonene fantes.
        """
        lagret = self._fastleddsegmenter_for
        if lagret is not None and lagret[0] == maned:
            return lagret[1]
        segmenter = tuple(
            Fastleddsegment(fra=segment.fra, til=segment.til, tariff=self._fastleddtariff_ved(segment.fra))
            for segment in self._tariffer.segmenter(*_maanedsdatoer(maned))
        )
        self._fastleddsegmenter_for = (maned, segmenter)
        return segmenter

    def _fastledd_dato(self) -> date:
        """Dagen i fakturamåneden visningen av fastleddet gjelder.

        I dag, så lenge coordinatoren står i måneden. Under månedsskiftet står
        den ennå i måneden som lukkes, og da er det den månedens siste dag.
        """
        start, neste = _maanedsdatoer(self._current_month)
        return min(max(self._idag(), start), neste - timedelta(days=1))

    def _fastleddtariff(self) -> Fastleddtariff:
        """Tariffen trinnvisningen bruker: segmentet som gjelder i dag."""
        return self._fastleddtariff_ved(self._fastledd_dato())

    @property
    def fastledd_metode(self) -> str:
        """Fastledd-metoden i tariffen som gjelder i dag."""
        return self._fastleddtariff().metode

    @property
    def kapasitetstrinn(self) -> list[KapasitetstrinnTuple]:
        """Trinntabellen i tariffen som gjelder i dag, for visning og diagnostikk."""
        return list(self._fastleddtariff().trinn)

    def _maanedens_fastledd(self) -> Maanedsfastledd:
        """Inneværende måneds fastledd over alle tariffsegmentene i måneden."""
        return fastledd_for_maaned(
            self._fastleddsegmenter(self._current_month),
            (e.kw for e in self._daily_max_power.values()),
            ((e.kw, e.dato) for e in self._weekly_max_power.values()),
        )

    def _fastledd_snapshot(self, daily_max: dict[str, DailyMaxEntry]) -> dict[str, Any]:
        """Frys beregningsgrunnlag og tariffsegmenter uten å flytte den aktive måneden."""
        return {
            **snapshot_med_segmenter(self._fastleddsegmenter(self._current_month)),
            "daily_max": self._serialize_daily_max(daily_max),
            "weekly_max": self._serialize_weekly_max(self._weekly_max_power),
        }

    def _etterbokfor_lukket_fastledd(self, now: datetime, berorte: list[datetime]) -> None:
        """Rett tidligere døgn/årstopper og hele månedens fastledd én gang."""
        snapshot = self._previous_month_fastledd_snapshot
        if snapshot is None:
            # Eldre lagring har bare topp-3, ikke tariffen måneden ble lukket
            # med, og dso.py har ingen tariffhistorikk. Dagens trinn kan være
            # endret siden, og årets ukesgrunnlag ved lukking kan ikke
            # gjenskapes. Toppene rettes; fastleddet står slik måneden ble
            # lukket med sin egen tariff.
            _LOGGER.warning("Mangler tariffgrunnlaget fra månedsslutt; tidligere fastledd beholdes uendret")
            daily = dict(self._previous_month_top_3)
            self._oppdater_lukkede_topper(now, berorte, daily, None)
            self._previous_month_top_3 = dict(sorted(daily.items(), key=lambda p: p[1].kw, reverse=True)[:3])
            return
        daily = self._validate_daily_max_power(snapshot.get("daily_max", {}))
        weekly = self._validate_weekly_max_power(snapshot.get("weekly_max", {}))
        self._oppdater_lukkede_topper(now, berorte, daily, weekly)
        snapshot["daily_max"] = self._serialize_daily_max(daily)
        snapshot["weekly_max"] = self._serialize_weekly_max(weekly)
        self._previous_month_top_3 = dict(sorted(daily.items(), key=lambda p: p[1].kw, reverse=True)[:3])
        belop, beskrivelse = self._lukket_fastledd(snapshot, daily, weekly)
        self._previous_month_cost += belop - self._previous_month_kapasitetsledd
        self._previous_month_kapasitetsledd = belop
        self._previous_month_kapasitetstrinn = beskrivelse
        if self._previous_month_fastledd_metode is not None:
            # Grunnlaget følger fastleddet. En måned lukket av en eldre utgave
            # har ikke noe arkivert grunnlag, og får ikke et halvt et her.
            tariff = Fastleddtariff.fra_snapshot(snapshot)
            self._previous_month_toppgrunnlag = self._toppgrunnlag(tariff, daily, weekly)
            self._previous_month_fastledd_grunnlag_kw = self._grunnlag_kw(tariff, daily, weekly)

    def _lukkede_fastleddsegmenter(self) -> list[dict[str, Any]] | None:
        """Tariffsegmentene i forrige måneds fastledd, når tariffen byttet i måneden.

        None for en måned med én tariff og for et snapshot fra før segmentene
        fantes. Ellers ett element per segment med periode (`til` er dagen
        etter siste dag), dager, andel av måneden, metode, effektgrunnlag
        (None for OV_TREFASE), trinnteksten og segmentets beløp i kr/mnd (None
        når det er ukjent). Regnet med samme regel og samme topper som det
        arkiverte beløpet, så fakturarapporten kan vise hvordan det er delt.
        """
        snapshot = self._previous_month_fastledd_snapshot
        if snapshot is None or len(snapshot.get("segmenter") or ()) < 2:
            return None
        maanedsstart = _maanedsdatoer(self._current_month)[0]
        segmenter = segmenter_fra_snapshot(
            snapshot, (maanedsstart - timedelta(days=1)).replace(day=1), maanedsstart
        )
        doegnmaks = [e.kw for e in self._validate_daily_max_power(snapshot.get("daily_max", {})).values()]
        uker = [
            (e.kw, e.dato) for e in self._validate_weekly_max_power(snapshot.get("weekly_max", {})).values()
        ]
        rader = []
        for segment, andel in zip(segmenter, segmentandeler(segmenter), strict=True):
            grunnlag = fastledd_grunnlag(segment.tariff, doegnmaks, uker)
            kr_mnd, _, trinn = fastledd_for_grunnlag(segment.tariff, grunnlag)
            rader.append(
                {
                    "fra": segment.fra.isoformat(),
                    "til": segment.til.isoformat(),
                    "dager": segment.dager,
                    "andel": andel,
                    "metode": segment.tariff.metode,
                    "grunnlag_kw": None if segment.tariff.metode == FASTLEDD_OV_TREFASE else grunnlag,
                    "trinn": trinn,
                    "kr_mnd": None if fastledd_belop_ukjent(segment.tariff, grunnlag) else kr_mnd,
                }
            )
        return rader

    @staticmethod
    def _grunnlag_kw(
        tariff: Fastleddtariff,
        daily: dict[str, DailyMaxEntry],
        weekly: dict[str, WeeklyMaxEntry],
    ) -> float | None:
        """Effekten fastleddet ble slått opp med, eller None når kW ikke styrer.

        OV_TREFASE slås opp på sikringsraden. Et snitt av døgnmakser der ville
        se ut som et grunnlag uten å være det.
        """
        if tariff.metode == FASTLEDD_OV_TREFASE:
            return None
        return fastledd_grunnlag(
            tariff, (e.kw for e in daily.values()), ((e.kw, e.dato) for e in weekly.values())
        )

    @staticmethod
    def _toppgrunnlag(
        tariff: Fastleddtariff,
        daily: dict[str, DailyMaxEntry],
        weekly: dict[str, WeeklyMaxEntry],
    ) -> list[dict[str, Any]]:
        """Toppene metoden faktisk bruker, med dato og time.

        Samme utvalg som `fastledd_grunnlag`, så en faktura kan kontrolleres
        topp for topp: tre døgnmakser for NVE-modellen og UKJENT, én for
        MND_MAX, de fem høyeste vektede ukestoppene for FEM_VEKTET_ÅR og ingen
        for OV_TREFASE, der sikringsraden er grunnlaget.
        """
        if tariff.metode == FASTLEDD_OV_TREFASE:
            return []
        if tariff.metode == FASTLEDD_FEM_VEKTET_AR:
            vektet = sorted(
                ((vektet_kw(e.kw, e.dato, tariff.sesongfaktor), e) for e in weekly.values()),
                key=lambda par: par[0],
                reverse=True,
            )[:FEM_VEKTET_ANTALL_TOPPER]
            return [
                {"dato": e.dato, "time": e.hour, "kw": e.kw, "vektet_kw": round(kw, 6)} for kw, e in vektet
            ]
        antall = 1 if tariff.metode == FASTLEDD_MND_MAX else 3
        topper = sorted(daily.items(), key=lambda par: par[1].kw, reverse=True)[:antall]
        return [{"dato": dato, "time": e.hour, "kw": e.kw} for dato, e in topper]

    @staticmethod
    def _sikringsrad(tariff: Fastleddtariff) -> dict[str, Any] | None:
        """Den valgte sikringsraden som fastleddet ble slått opp på, eller None."""
        if tariff.metode != FASTLEDD_OV_TREFASE:
            return None
        valgt = tariff.sikringstrinn
        if valgt is None:
            return None
        nummer, trinn = valgt
        return {"nummer": nummer, "id": trinn["id"], "label": trinn["label"], "kr_mnd": trinn["kr_mnd"]}

    def _satser_paa_dato(self, dato: date) -> dict[str, Any]:
        """Satsene uten mva og avgifter slik de gjaldt på en lokal dato."""
        dag_eks, natt_eks = self._energiledd_eks_ved(dato)
        return {
            "energiledd_dag_eks_mva": dag_eks,
            "energiledd_natt_eks_mva": natt_eks,
            "forbruksavgift_eks_mva": get_forbruksavgift_ved(self.avgiftssone, dato),
            "enova_eks_mva": get_enova_avgift_ved(dato),
            "mva_sats": get_mva_sats_ved(self.avgiftssone, dato),
            "stromstotte_terskel_eks_mva": get_stromstotte_terskel_eks_mva_ved(dato),
            "norgespris_eks_mva": get_norgespris_eks_mva_ved(dato),
        }

    def _maanedens_satser(self, maned: str) -> dict[str, Any]:
        """Satsene ved månedens slutt, og om noen av dem byttet underveis.

        Hver dag i måneden slås opp. En fakturalinje som deler seg i to
        satser, skal kunne forklares med at satsen byttet, ikke se ut som et
        avvik i forbruket.
        """
        foerste = date.fromisoformat(f"{maned}-01")
        dager = days_in_month(datetime(foerste.year, foerste.month, 1))
        per_dag = [self._satser_paa_dato(foerste + timedelta(days=n)) for n in range(dager)]
        siste = per_dag[-1]
        return {
            **siste,
            "tariffmodus": self.tariffmodus,
            "sats_byttet": any(satser != siste for satser in per_dag),
        }

    def _datakvalitet(self, maned: str) -> dict[str, Any]:
        """Hvor fullstendig bokføringen av måneden er, fra bokens egne summer."""
        sum_ = self._boksum_for(maned)
        kvalitet = self._kvalitet_fra_sum(maned, sum_)
        kvalitet["sluttmaaling"] = sum_.sluttmaaling
        return kvalitet

    def arkivert_datakvalitet(self) -> dict[str, dict[str, Any]]:
        """Bokførte timer og prisdekning for avsluttede måneder, uten rå målerdata."""
        arkiv = {}
        for maned, sum_ in self._bok.arkiverte_maneder().items():
            if maned >= self._current_month:
                continue
            try:
                navn = self._format_month_name(datetime.fromisoformat(f"{maned}-01"))
                kvalitet = self._kvalitet_fra_sum(maned, sum_)
            except (ValueError, OverflowError):
                continue
            arkiv[maned] = {**kvalitet, "kwh": round(sum_.kwh_total, 3), "navn": navn}
        return arkiv

    @staticmethod
    def _kvalitet_fra_sum(maned: str, sum_: Manedssum) -> dict[str, Any]:
        aar, mnd = (int(del_) for del_ in maned.split("-"))
        start = datetime(aar, mnd, 1, tzinfo=OSLO)
        slutt = datetime(aar + 1, 1, 1, tzinfo=OSLO) if mnd == 12 else datetime(aar, mnd + 1, 1, tzinfo=OSLO)
        return {
            # Absolutt tid: mars har 743 timer og oktober 745.
            "timer_i_maaneden": round(sekunder_mellom(start, slutt) / 3600),
            "bokforte_intervaller": sum_.intervaller,
            "kwh_estimert": sum_.kwh_estimert,
            "kwh_uten_pris": sum_.kwh_uten_pris,
            "kwh_delvis_pris": sum_.kwh_delvis_pris,
            "avvist_kwh": sum_.avvist_kwh,
            "avregning_ufullstendig": sum_.ufullstendig,
        }

    def _oppdater_lukket_datakvalitet(self, maned: str) -> None:
        """Les datakvaliteten på nytt når en sen hale eller bokens arkivering rører måneden.

        Boken lukker måneden på observasjonstid og coordinatoren på klokken.
        Det boken fører inn etter at coordinatoren har lukket, hører likevel
        til måneden.
        """
        if self._previous_month_datakvalitet is not None:
            self._previous_month_datakvalitet = self._datakvalitet(maned)

    def _oppdater_lukkede_topper(
        self,
        now: datetime,
        berorte: list[datetime],
        daily: dict[str, DailyMaxEntry],
        weekly: dict[str, WeeklyMaxEntry] | None,
    ) -> None:
        """Kun den gamle månedens topper, aldri den aktive månedens døgnmaks."""
        for start in berorte:
            intervall = self._bok.intervall(start, _aware(now))
            if intervall is None:
                continue
            dato, time = lokal_dato(start), lokal_time(start)
            kw = round(intervall.kwh, 3)
            tidligere = daily.get(dato)
            if tidligere is None or kw > tidligere.kw:
                daily[dato] = DailyMaxEntry(kw=kw, hour=time)
            if weekly is not None:
                uke = ukestart(date.fromisoformat(dato)).isoformat()
                uketopp = weekly.get(uke)
                if uketopp is None or kw > uketopp.kw:
                    weekly[uke] = WeeklyMaxEntry(kw=kw, dato=dato, hour=time)
            if self._trenger_ukesmaks:
                # Den korrigerte timen er også en del av det løpende året,
                # men får ikke overskrive en høyere topp fra den nye måneden.
                self._registrer_ukesmaks(dato, kw, time)

    def _lukket_fastledd(
        self,
        snapshot: dict[str, Any],
        daily: dict[str, DailyMaxEntry],
        weekly: dict[str, WeeklyMaxEntry],
    ) -> tuple[float, str]:
        """Historisk fastledd, regnet med tariffsegmentene måneden ble lukket med.

        Katalogen leses ikke her. En tariffversjon som er lagt inn eller endret
        etter at måneden ble lukket, regner ikke måneden om. Månedens datoer
        trengs bare for et snapshot fra før segmentene fantes, og tas da som
        måneden før den coordinatoren står i. Med ett segment er andelen 1, så
        datoene endrer ikke beløpet, heller ikke etter flere måneders nedetid.
        """
        maanedsstart = _maanedsdatoer(self._current_month)[0]
        lukket_start = (maanedsstart - timedelta(days=1)).replace(day=1)
        segmenter = segmenter_fra_snapshot(snapshot, lukket_start, maanedsstart)
        if all(segment.tariff.metode == FASTLEDD_OV_TREFASE for segment in segmenter):
            # Sikringstrinn påvirkes ikke av en forsinket effektmåling.
            return self._previous_month_kapasitetsledd, self._previous_month_kapasitetstrinn
        doegnmaks = [e.kw for e in daily.values()]
        uker = [(e.kw, e.dato) for e in weekly.values()]
        maaned = fastledd_for_maaned(segmenter, doegnmaks, uker)
        if maaned.belop_ukjent:
            self._previous_month_fastledd_grunnlag_bekreftet = False
        # Trinnteksten er tariffens ved månedens slutt, som ved lukkingen.
        siste = segmenter[-1].tariff
        _, _, beskrivelse = fastledd_for_grunnlag(siste, fastledd_grunnlag(siste, doegnmaks, uker))
        return maaned.belop, beskrivelse

    def _legg_til_kroner(self, diff: Kroner, dato: str) -> None:
        """Legg en differanse inn i månedens og dagens bøker."""
        self._monthly_accumulated_cost_strom += diff.strom_kr
        self._monthly_uten_norgespris_sats += diff.kwh_uten_norgespris_sats
        self._monthly_stromstotte += diff.stromstotte_kr
        self._monthly_energiledd_dag += diff.energiledd_dag_kr
        self._monthly_energiledd_natt += diff.energiledd_natt_kr
        self._monthly_avgifter += diff.avgifter_kr
        self._monthly_norgespris_compensation += diff.norgespris_kompensasjon_kr
        self._monthly_norgespris_diff += diff.norgespris_differanse_kr
        if dato == self._current_date:
            # Dagsboken er de samme intervallene, avgrenset av intervallets egen
            # lokale dato. En time som får mer energi i morgen hører fortsatt til
            # i går, og skal ikke dukke opp i morgendagens tall.
            self._daily_cost += diff.energi_kr
            if self._dagsposter is not None:
                self._dagsposter.bokfoer(diff)
            self._daily_uten_norgespris_sats += diff.kwh_uten_norgespris_sats

    def _oppdater_fastledd(self, now: datetime, belop: float | None) -> None:
        """Fastleddet som periodebeløp: kr/mnd ganger forløpt andel av måneden.

        Regnet på nytt ved hver poll framfor å summeres opp av små tidsbiter.
        To ting følger av det. Et trinnskifte midt i måneden gjelder hele
        måneden, slik nettselskapet fakturerer, i stedet for å tidsvekte det
        gamle og det nye trinnet mot hverandre. Og en Egendefinert-bruker som
        fyller inn trinntabellen den 20. får hele månedens forløpte andel med en
        gang, i stedet for et stille hull for de nitten dagene før (K3, funn 5).

        Andelen måles i absolutt tid, så mars og oktober er ikke
        spesialtilfeller. `belop` er None når fastleddet er ukjent.
        """
        self._monthly_accumulated_cost_kapasitetsledd = fastledd_belop(
            belop, forlopt_andel_av_maaned(_aware(now))
        )

    def _oppdater_fastledd_helmaaned(self, belop: float | None) -> None:
        """Sett fastleddet til hele månedens beløp, for måneden som lukkes.

        Nettselskapet fakturerer sluttrinnet for hele fakturamåneden, så det er
        det tallet som arkiveres, ikke andelen som var forløpt da siste poll
        kom inn.
        """
        self._monthly_accumulated_cost_kapasitetsledd = fastledd_belop(belop, 1.0)

    def _fastledd_i_dag(self, now: datetime, belop: float | None) -> float:
        """Dagens andel av månedens fastledd, i kroner."""
        naa = _aware(now)
        return fastledd_belop(belop, andel_av_maaned(sekunder_forlopt_i_dogn(naa), naa))

    def _oppdater_timesmaks(self, now: datetime) -> bool:
        """Skriv bokens lukkede intervaller til døgnmaks. True hvis noe endret seg.

        Dette erstatter veggklokke-bøtten som `_current_hour_energy` var.
        Intervallene er de samme timene, men de kommer fra boken, så de er de
        samme kilowattimene som avregningen bruker og de er UTC-forankret.
        Sommertidsskiftene trenger derfor ingen egen kode her: timen som finnes
        to ganger er to intervaller, og timen som ikke finnes er ingen.

        `current_hour_energy` speiles fra det åpne intervallet, slik
        felttabellen sier den skal være.

        Bare intervaller i inneværende måned teller. Boken arkiverer forrige
        måned først når en avlesning i den nye måneden bokføres, så uten
        avlesning står de gamle intervallene igjen etter at coordinatoren har
        rullert og tømt døgnmaks. Uten filteret ville første poll i ny måned
        skrevet forrige måneds toppdag inn på nytt, og trinnet for hele den
        nye måneden ville kommet fra en dag som ikke er i den.
        """
        naa = _aware(now)
        apen = intervallstart(naa)
        endret = False
        for intervall in self._bok.intervaller(naa):
            start = intervall.start_utc
            if start >= apen or intervall.kwh <= 0:
                continue
            if intervall.lokal_maned != self._current_month:
                continue
            if self._timesmaks_bokfort.get(start) == intervall.kwh:
                continue
            self._timesmaks_bokfort[start] = intervall.kwh
            if self._registrer_timesmaks(lokal_dato(start), intervall.kwh, lokal_time(start)):
                endret = True
        apent = self._bok.intervall(apen, naa)
        self._current_hour_energy = apent.kwh if apent is not None else 0.0
        return endret

    def _speil_baseline(self) -> None:
        """Skriv bokens siste observasjon til v2-baselinen Store-filen bærer.

        Boken er kilden (kontrakt C5). `energi_baseline` står igjen fordi en
        nedgradering til 1.17 skal finne den der den lå, og fordi
        diagnostikken viser den.
        """
        siste = self._bok.sist_observert
        if siste is None or siste.er_estimert:
            self._baseline = None
            return
        identitet = siste.source_identity
        self._baseline = Baseline(
            source_identity=None if identitet.startswith("entity:") else identitet,
            entity_id=siste.entity_id,
            value_kwh=siste.value_kwh,
            observed_at=siste.observed_at,
        )

    def _meld_forkastet_delta(
        self, now: datetime, raw_delta: float, forrige_avlesning: Avlesning | None = None
    ) -> None:
        """Reis et fiksbart repair-varsel om kWh som ble kastet.

        Fiksbart fordi det eneste som skal skje er at brukeren ser tallet og
        bekrefter; integrasjonen kan ikke gjenskape forbruket selv.

        `forrige` er tidspunktet for avlesningen spranget måles fra. Det er
        sjelden forrige poll: hovedtilfellet er comebacket etter et langt
        utfall, der telleren sto på samme tall i flere døgn hos oss mens
        måleren gikk videre.
        """
        baselinetid = _som_lokal(forrige_avlesning.observed_at) if forrige_avlesning else None
        forrige = baselinetid or self._last_update or now
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            f"energi_delta_forkastet_{self.entry.entry_id}",
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="energi_delta_forkastet",
            translation_placeholders={
                "sensor": self.energy_sensor or "",
                "kwh": f"{raw_delta:.1f}",
                "forrige": forrige.strftime("%d.%m.%Y kl. %H:%M"),
            },
        )

    # ------------------------------------------------------------------
    # Vakthold på input-sensorene
    #
    # Bakgrunn: HAN-leseren lå nede 237 timer sommeren 2026 mens integrasjonen
    # rapporterte videre som om ingenting var galt, og det ble oppdaget ti dager
    # for sent. Tre deteksjoner dekker de tre måtene input dør på: entiteten
    # forsvinner, telleren fryser mens entiteten ser frisk ut, og prisen blir
    # for gammel til å regne kostnad av.
    # ------------------------------------------------------------------

    def _konfigurerte_inputer(self) -> list[tuple[str, str]]:
        """(rolle, entity_id) for hver input brukeren faktisk har satt opp."""
        return [(rolle, eid) for rolle, eid in self._input_entiteter() if eid]

    def _input_er_gyldig(self, rolle: str) -> bool:
        """Om rollen leverte et tall vi kan regne på i denne oppdateringen.

        Manglende entitet, unavailable/unknown, uleselige verdier og enheter vi
        ikke kan regne om er samme sak for utfalls-deteksjonen: det kommer ingen
        brukbar måling inn. Enhetsfeil får i tillegg sitt eget problem, siden en
        sensor som bytter enhet under drift er noe annet enn et utfall.
        """
        return isinstance(self._input_resultater.get(rolle), Gyldig)

    @staticmethod
    def _vakthold_problem(
        type_: str,
        rolle: str,
        entity_id: str,
        siden: datetime,
        now: datetime,
        *,
        resultat: Inputresultat | None = None,
    ) -> dict[str, Any]:
        """Én rad i data["input_problemer"].

        `finnes` skiller en slettet entitet fra en som svarer unavailable. De to
        krever hver sin handling av brukeren: den ene er en entitet som er borte
        fra HA, den andre en integrasjon som ikke leverer.
        """
        minutter = max(0, int(sekunder_mellom(siden, now) // 60))
        grunn = getattr(resultat, "grunn", None)
        return {
            "type": type_,
            "input": rolle,
            "entity_id": entity_id,
            "siden": siden.isoformat(),
            "minutter": minutter,
            "timer": round(minutter / 60, 1),
            "finnes": grunn != GRUNN_FINNES_IKKE,
            "grunn": grunn,
            "raa_enhet": getattr(resultat, "raa_enhet", None),
        }

    def _oppdater_vakthold(self, now: datetime, *, spot_price_valid: bool) -> list[dict[str, Any]]:
        """Vurder alle inputene og returner de aktive problemene.

        Rekkefølgen er stabil (utfall før frossen før spot) slik at attributtene
        ikke blafrer mellom polls.
        """
        grace_sekunder = INPUT_UTFALL_GRACE_MINUTTER * 60
        problemer: list[dict[str, Any]] = []
        gyldig_naa: dict[str, bool] = {}

        for rolle, entity_id in self._konfigurerte_inputer():
            resultat = self._input_resultater.get(rolle)
            gyldig = isinstance(resultat, Gyldig)
            gyldig_naa[rolle] = gyldig
            if gyldig:
                self._input_sist_gyldig[rolle] = now
                if rolle in self._input_utfall_aktiv:
                    self._input_utfall_aktiv.discard(rolle)
                    if rolle == INPUT_ROLLE_ENERGI:
                        # Telleren gikk sin gang mens vi var blinde. Det vi
                        # mistet er alt meldt som utfall, og et sprang som blir
                        # forkastet melder seg selv, så frossen-klokken starter
                        # på nytt her framfor å fyre i det sensoren er tilbake.
                        self._last_energy_increase = now
                continue
            siden = self._input_sist_gyldig.setdefault(rolle, now)
            if isinstance(resultat, Ugyldig) and resultat.grunn in ENHETSGRUNNER:
                # Ingen grace: dette er ikke et utfall som går over av seg selv,
                # det er en sensor som leverer noe vi ikke har lov til å regne
                # på, og hvert minutt den står slik er et minutt uten tall.
                problemer.append(
                    self._vakthold_problem(VAKTHOLD_ENHET, rolle, entity_id, siden, now, resultat=resultat)
                )
                continue
            if rolle == INPUT_ROLLE_LEVERANDORPRIS:
                # Leverandørprisen mater bare sammenligningssensoren, så et
                # utfall der rapporteres som attributt og hever ikke vaktholdet.
                # Enhetsgrenen over gjelder likevel: kontrakt §1 sier at en
                # sensor som bytter enhet under drift er en ekte feil i alle
                # roller, og uten den ville en leverandørpris som gikk til
                # EUR/kWh bare blitt stille.
                continue
            if sekunder_mellom(siden, now) > grace_sekunder:
                self._input_utfall_aktiv.add(rolle)
                problemer.append(
                    self._vakthold_problem(VAKTHOLD_UTFALL, rolle, entity_id, siden, now, resultat=resultat)
                )

        # Rangering, slik at én årsak gir ett varsel: står energisensoren selv i
        # utfall, eier utfalls-deteksjonen hendelsen. Frossen-teksten sier at
        # sensoren rapporterer men telleren står stille, og det er usant når
        # sensoren er borte.
        if self.energy_sensor and gyldig_naa.get(INPUT_ROLLE_ENERGI, False):
            eksport_w = self._effekt_watt(INPUT_ROLLE_EKSPORT)
            if self._effekt_watt(INPUT_ROLLE_EFFEKT) == 0 and eksport_w is not None and eksport_w > 0:
                # Under solcelleeksport uten import skal importtelleren stå
                # stille. Start fristen på nytt, også for å unngå et varsel
                # straks eksporten stopper. Ugyldig eksport er ikke bevis
                # på produksjon, og positiv import skal fortsatt overvåkes.
                self._last_energy_increase = now
            elif self._last_energy_increase is None:
                # Fersk installasjon, eller lagret verdi som manglet: start
                # klokken nå framfor å melde frossen på null grunnlag.
                self._last_energy_increase = now
            elif sekunder_mellom(self._last_energy_increase, now) > self.energi_frossen_terskel_timer * 3600:
                problemer.append(
                    self._vakthold_problem(
                        VAKTHOLD_FROSSEN,
                        INPUT_ROLLE_ENERGI,
                        self.energy_sensor,
                        self._last_energy_increase,
                        now,
                        resultat=self._input_resultater.get(INPUT_ROLLE_ENERGI),
                    )
                )

        if not spot_price_valid and self.spot_price_sensor:
            siden = self._input_sist_gyldig.setdefault(INPUT_ROLLE_SPOTPRIS, now)
            # Samme grace som de andre inputene. Cachen er in-memory, så ved
            # første poll etter en HA-omstart er den tom mens Nord Pool ennå
            # ikke har levert. Uten grace varsler vi hver eneste omstart.
            if sekunder_mellom(siden, now) > grace_sekunder:
                problemer.append(
                    self._vakthold_problem(
                        VAKTHOLD_SPOT_UTLOPT,
                        INPUT_ROLLE_SPOTPRIS,
                        self.spot_price_sensor,
                        siden,
                        now,
                        resultat=self._input_resultater.get(INPUT_ROLLE_SPOTPRIS),
                    )
                )
                # Samme rangering igjen: spot_utlopt sier alt utfallet sier, og
                # i tillegg at kostnaden har sluttet å akkumulere.
                problemer = [
                    p
                    for p in problemer
                    if not (p["type"] == VAKTHOLD_UTFALL and p["input"] == INPUT_ROLLE_SPOTPRIS)
                ]

        self._oppdater_vakthold_issues(problemer)
        return problemer

    @staticmethod
    def _vakthold_plassholdere(type_: str, rader: list[dict[str, Any]]) -> dict[str, str]:
        """Teksten varselet vises med, bygget av alle radene av samme sort.

        Ett varsel dekker alle inputene som er nede av samme grunn, så teksten
        må bygges av hele listen. Ble den bygget av den første raden alene,
        sto det effektmåleren i varselet mens det var energimåleren som lå
        nede, og brukeren feilsøkte en sensor som var frisk.

        Rollenavnene er norske også i den engelske teksten, slik `_ROLLE_TEKST`
        alt er. Tallene og enhetene står uten ord i `detaljer`, nettopp fordi
        ordet rundt dem hører hjemme i malen som faktisk oversettes.
        """
        varigheter = [_vakthold_varighet(float(rad["timer"])) for rad in rader]
        enheter = [str(rad.get("raa_enhet") or "uten enhet") for rad in rader]
        verdier = enheter if type_ == VAKTHOLD_ENHET else varigheter
        detaljer = "\n".join(
            f"- {_ROLLE_TEKST.get(rad['input'], rad['input'])} ({rad['entity_id']}): {verdi}"
            for rad, verdi in zip(rader, verdier, strict=True)
        )
        return {
            "input": ", ".join(_ROLLE_TEKST.get(rad["input"], rad["input"]) for rad in rader),
            "entity_id": ", ".join(str(rad["entity_id"]) for rad in rader),
            "timer": _vakthold_varighet(max(float(rad["timer"]) for rad in rader)),
            "enhet": enheter[0],
            "detaljer": detaljer,
        }

    def _oppdater_vakthold_issues(self, problemer: list[dict[str, Any]]) -> None:
        """Hold ett varsel per sort i takt med inputene som faktisk er nede.

        Varselet skrives om når innholdet endrer seg, ikke ved hver poll. Er to
        sensorer nede og den ene frisker til, skal teksten slutte å peke på
        den, men et uendret utfall skal ikke skrive i issue-registeret hvert
        minutt. Varselet forsvinner først når ingen rader av sorten står igjen.
        """
        rader_per_sort: dict[str, list[dict[str, Any]]] = {}
        for problem in problemer:
            rader_per_sort.setdefault(str(problem["type"]), []).append(problem)

        for type_, prefix in _VAKTHOLD_ISSUE_PREFIX.items():
            issue_id = f"{prefix}_{self.entry.entry_id}"
            rader = rader_per_sort.get(type_)
            if rader:
                plassholdere = self._vakthold_plassholdere(type_, rader)
                if self._vakthold_issues.get(type_) == plassholdere:
                    continue
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key=f"vakthold_{type_}",
                    translation_placeholders=plassholdere,
                )
                self._vakthold_issues[type_] = plassholdere
            elif type_ in self._vakthold_issues or not self._vakthold_issues_synket:
                # Første poll rydder også issues som overlevde en omstart.
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                self._vakthold_issues.pop(type_, None)
        self._vakthold_issues_synket = True

    async def _handle_month_rollover(self, now: datetime) -> None:
        """Archive previous month's data and reset accumulators."""
        prev_month_date = now.replace(day=1) - timedelta(days=1)
        expected_prev = prev_month_date.strftime("%Y-%m")

        # Multi-måned gap: hvis lagret måned er eldre enn forrige måned
        # (f.eks. HA var nede i flere måneder), er dataen foreldet.
        # Nullstill forrige-måned i stedet for å arkivere gammel data med feil label.
        is_multi_month_gap = self._current_month < expected_prev

        self._previous_month_uten_norgespris_sats = (
            0.0 if is_multi_month_gap else self._monthly_uten_norgespris_sats
        )
        if is_multi_month_gap:
            _LOGGER.warning(
                "Multi-måned gap: lagret måned %s, forventet %s. Nullstiller forrige-måned-data.",
                self._current_month,
                expected_prev,
            )
            self._previous_month_consumption = ConsumptionData()
            self._previous_month_name = None
            self._previous_month_norgespris_diff = 0.0
            self._previous_month_norgespris_compensation = 0.0
            self._previous_month_cost = 0.0
            self._previous_month_top_3 = {}
            self._previous_month_fastledd_snapshot = None
            self._previous_month_fastledd_grunnlag_bekreftet = True
            self._previous_month_kapasitetsledd = 0
            self._previous_month_kapasitetstrinn = ""
            self._previous_month_energiledd_dag_kr = 0.0
            self._previous_month_energiledd_natt_kr = 0.0
            self._previous_month_avgifter_kr = 0.0
            self._previous_month_stromstotte_kr = 0.0
            self._previous_month_bokforte_kroner = True
            self._previous_month_fastledd_metode = None
            self._previous_month_fastledd_grunnlag_kw = None
            self._previous_month_toppgrunnlag = None
            self._previous_month_sikringstrinn = None
            self._previous_month_satser = None
            self._previous_month_satsflagg = {}
            self._previous_month_datakvalitet = None
        else:
            self._previous_month_consumption = self._monthly_consumption.copy()
            self._previous_month_name = self._format_month_name(prev_month_date)
            self._previous_month_norgespris_diff = self._monthly_norgespris_diff
            self._previous_month_norgespris_compensation = self._monthly_norgespris_compensation
            self._previous_month_energiledd_dag_kr = self._monthly_energiledd_dag
            self._previous_month_energiledd_natt_kr = self._monthly_energiledd_natt
            self._previous_month_avgifter_kr = self._monthly_avgifter
            self._previous_month_stromstotte_kr = self._monthly_stromstotte
            self._previous_month_bokforte_kroner = True
            # Timene i måneden er alt skrevet til døgnmaks fra boken, også den
            # siste: `_oppdater_timesmaks` kjører inne i bokføringen, før boken
            # arkiverer måneden.

            # Compute kapasitetsledd for previous month before reset. Beløpet
            # regnes over månedens tariffsegmenter; metoden, toppene og
            # trinnteksten er tariffens ved månedens slutt.
            prev_top_3 = self._get_top_3_days()
            self._previous_month_top_3 = prev_top_3
            self._previous_month_fastledd_snapshot = self._fastledd_snapshot(self._daily_max_power)
            segmenter = self._fastleddsegmenter(self._current_month)
            maaned = self._maanedens_fastledd()
            belop_ukjent = maaned.belop_ukjent
            self._previous_month_fastledd_grunnlag_bekreftet = not belop_ukjent
            tariff = segmenter[-1].tariff
            grunnlag = fastledd_grunnlag(
                tariff,
                (e.kw for e in self._daily_max_power.values()),
                ((e.kw, e.dato) for e in self._weekly_max_power.values()),
            )
            self._previous_month_fastledd_metode = tariff.metode
            self._previous_month_fastledd_grunnlag_kw = (
                None if tariff.metode == FASTLEDD_OV_TREFASE else grunnlag
            )
            self._previous_month_toppgrunnlag = self._toppgrunnlag(
                tariff, self._daily_max_power, self._weekly_max_power
            )
            self._previous_month_sikringstrinn = self._sikringsrad(tariff)
            self._previous_month_satser = self._maanedens_satser(self._current_month)
            # Senere utgaver kan ha fått bekreftede årssatser etter at
            # beløpene ble bokført med reservesatsene. Bevar forbeholdet.
            self._previous_month_satsflagg = {
                "previous_month_avgifter_sats_kjent": nasjonale_avgifter_kjent(prev_month_date.date()),
                "previous_month_stromstotte_sats_kjent": stromstotte_terskel_kjent(prev_month_date.date()),
            }
            # Coordinatoren står fortsatt i måneden som lukkes. Boken kan ha
            # arkivert den allerede eller føre den ennå, og summen er den samme.
            self._previous_month_datakvalitet = self._datakvalitet(self._current_month)
            # TRE_DØGNMAX_MND, MND_MAX og UKJENT leser bare inneværende måned, så
            # uten målinger finnes det ikke noe grunnlag å arkivere. OV_TREFASE og
            # FEM_VEKTET_ÅR har et beløp uansett (sikringsstørrelse, grunnbeløp).
            if not prev_top_3 and all(
                segment.tariff.metode in FASTLEDD_TRINNBASERTE for segment in segmenter
            ):
                self._previous_month_kapasitetsledd = 0
                self._previous_month_kapasitetstrinn = ""
            else:
                _, _, prev_trinn = fastledd_for_grunnlag(tariff, grunnlag)
                self._previous_month_kapasitetsledd = maaned.belop
                self._previous_month_kapasitetstrinn = prev_trinn

            # Måneden som lukkes fakturerer sluttrinnet for hele måneden, ikke
            # en tidsvektet blanding av trinnene den var innom. Fastleddet
            # settes til fullt beløp før kostnaden arkiveres.
            self._oppdater_fastledd_helmaaned(None if belop_ukjent else self._previous_month_kapasitetsledd)
            self._previous_month_cost = self._monthly_cost

        # Archive energiledd rates for accurate previous-month calculations.
        # For sesong-DSO-er bruker vi forrige måneds siste dag (now - 1 dag) for å fange
        # satsen som faktisk gjaldt mesteparten av forrige måned. Eksempel: rollover
        # 1. juli kl 00:00: vi vil ha juni-satsen, ikke juli-satsen.
        forrige_dag = now - timedelta(days=1)
        forrige_dag_dag, forrige_dag_natt = self._get_aktive_energileddsatser(forrige_dag)
        self._previous_month_energiledd_dag = forrige_dag_dag
        self._previous_month_energiledd_natt = forrige_dag_natt

        # Reset current month data. _weekly_max_power står bevisst igjen: det er
        # et rullerende tolvmånedersvindu og hører ikke til kalendermåneden.
        self._daily_max_power = {}
        self._timesmaks_bokfort = {}
        self._current_hour_energy = 0.0
        self._current_hour = now.hour
        self._monthly_consumption = ConsumptionData()
        self._monthly_norgespris_diff = 0.0
        self._monthly_norgespris_compensation = 0.0
        self._kr_bokfort = {}
        self._monthly_accumulated_cost_strom = 0.0
        self._monthly_stromstotte = 0.0
        self._monthly_energiledd_dag = 0.0
        self._monthly_energiledd_natt = 0.0
        self._monthly_avgifter = 0.0
        self._monthly_energiledd_apning = 0.0
        self._monthly_accumulated_cost_kapasitetsledd = 0.0
        self._monthly_uten_norgespris_sats = 0.0
        self._current_month = now.strftime("%Y-%m")
        self._avtalegrunnlag = {m: g for m, g in self._avtalegrunnlag.items() if m == expected_prev}
        self._grunnlag_for(self._current_month)
        await self._save_stored_data()

    @staticmethod
    def _calculate_stromstotte(
        spot_price: float,
        monthly_total_kwh: float,
        boligtype: str,
        terskel: float,
    ) -> float:
        """Calculate strømstøtte per kWh.

        Forskrift § 5: 90 % av spotpris over terskel. Terskelen er sonebevisst
        (se get_stromstotte_terskel / incident 005) og hører til datoen, så den
        har ingen standardverdi: en udatert terskel ville stille gitt fjorårets
        sats i januar. Norgespris-kunder mottar ikke strømstøtte, men vi
        beregner den alltid slik at sammenligning mellom Norgespris og
        spot+støtte fungerer.
        """
        stromstotte_max = get_stromstotte_max_kwh(boligtype)
        if stromstotte_max == 0 or monthly_total_kwh >= stromstotte_max:
            return 0.0
        if spot_price > terskel:
            return (spot_price - terskel) * STROMSTOTTE_RATE
        return 0.0

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch data from sensors and calculate values."""
        now = dt_util.now()
        if now.tzinfo is not None:
            now = now.astimezone(OSLO)

        # Load stored data on first run. The agreement may have changed
        # when options reloaded the coordinator.
        korrigert_avtale = False
        if not self._store_loaded:
            await self._load_stored_data()
            korrigert_avtale = self._korriger_avtaler(_aware(now))
            self._bygg_kronebokforing()
            self._store_loaded = True
        elif januar(_aware(now)) is None:
            self._januargrunnlag.poster.clear()

        # Alle fem rollene leses én gang, gjennom adapteren, og resten av
        # oppdateringen ser bare normaliserte verdier.
        #
        # En manglende entitet kaster ikke lenger UpdateFailed. Den feilet hele
        # oppdateringen før vaktholdet hadde sagt fra, og stoppet samtidig
        # energi og energiledd som ikke trengte den sensoren i det hele tatt.
        # Nå melder vaktholdet utfallet, og alt som fortsatt har datagrunnlag
        # regnes videre.
        self._les_inputer(now)
        self._meld_prisenhet_ubekreftet()

        current_power_w = self._effekt_watt(INPUT_ROLLE_EFFEKT)
        current_power_kw = current_power_w / 1000 if current_power_w is not None else None

        # Tid siden forrige oppdatering (felles for forbruk og eksport). Målt i
        # absolutt tid: en rett subtraksjon av to tidspunkt med samme
        # tzinfo-objekt måler veggklokke, og da blir ett ekte minutt til seks
        # ved vår-DST og til null ved høst-DST.
        elapsed_hours = 0.0
        if self._last_update is not None:
            elapsed_hours = sekunder_mellom(self._last_update, now) / 3600
            elapsed_hours = max(0.0, min(elapsed_hours, MAX_ELAPSED_HOURS))

        # Prisen leses før energien bokføres, slik at prisprøven for ruten vi
        # står i er registrert når intervallet leses av.
        #
        # Visningscachen er visningens, ikke avregningens: `spot_price` under
        # kan være inntil to timer gammel, mens boken bare får prøver som
        # faktisk kom inn denne pollen. En time uten prøve blir `uten_pris` og
        # telles i `kwh_uten_pris`, den får ikke naboens pris (C2.5, C4).
        mva_sats_for_spot = get_mva_sats_ved(self.avgiftssone, _aware(now).date())
        raw_spot = self._read_price_sensor(INPUT_ROLLE_SPOTPRIS)
        eksportpris_endret = False
        pris_endret = False
        if raw_spot is not None:
            prove_eks_mva = (
                raw_spot / (1 + mva_sats_for_spot)
                if self.spotpris_inkl_mva and mva_sats_for_spot > 0
                else raw_spot
            )
            # Første pris og senere rettelser lagres med en gang. Med en
            # teller som bare melder på hel time er rutene det eneste som
            # skjer i boken mellom timeskiftene, og en omstart før neste
            # avlesning ville ellers gitt timen bare prisen fra siste kvarter.
            pris_endret = self._bok.registrer_prisprove(_aware(now), prove_eks_mva)
            if pris_endret and mva_sats_for_spot > 0:
                self._spotpris_mva.registrer(_aware(now), self.spotpris_inkl_mva)
            # Eksportboken lagres når en rute får ny pris, ikke ved hver
            # prøve: samme pris hvert minutt ville skrevet hele filen 1440
            # ganger i døgnet.
            eksportpris_endret = bool(self.export_power_sensor) and self._eksportbok.registrer_pris(
                _aware(now), prove_eks_mva
            )
            spot_price_raw = raw_spot
            self._last_spot_price = spot_price_raw
            self._last_spot_price_time = now
            spot_price_valid = True
        elif (
            self._last_spot_price is not None
            and self._last_spot_price_time is not None
            and sekunder_mellom(self._last_spot_price_time, now) < _SPOT_CACHE_MAX_AGE.total_seconds()
        ):
            spot_price_raw = self._last_spot_price
            spot_price_valid = True
        else:
            spot_price_raw = 0.0
            spot_price_valid = False

        # Normaliser til inkl. mva. Resten av kjeden behandler spot_price som inkl. mva,
        # samme enhet som STROMSTOTTE_LEVEL og NORGESPRIS_INKL_MVA. Se incident 004.
        if self.spotpris_inkl_mva:
            spot_price = spot_price_raw
        else:
            spot_price = spot_price_raw * (1 + mva_sats_for_spot)

        # Dagsboken nullstilles før energien bokføres. Skjedde det etterpå,
        # ville timen etter midnatt blitt bokført mot gårsdagens dato og så
        # strøket av nullstillingen.
        today_str = now.strftime("%Y-%m-%d")
        if today_str != self._current_date:
            self._daily_cost = 0.0
            self._dagsposter = Dagsposter()
            self._daily_avtale_ukjent = False
            self._daily_uten_norgespris_sats = 0.0
            self._current_date = today_str

        # Akkumuler energi FØRST, slik at siste syklus havner i riktig måned.
        # Avlesningen går i boken, som fordeler den over avregningsintervallene
        # etter observasjonstid (C1). Tariffen kommer fra intervallets egen
        # start, ikke fra klokken pollen står på.
        dirty = eksportpris_endret or korrigert_avtale or pris_endret
        energy_kwh = 0.0
        berorte: set[datetime] = set()
        aapningsbalanse = self._aapningsbalanse()
        avlesning = self._les_avlesning(now, current_power_kw, elapsed_hours)
        deler = self._del_ved_maanedsskifte(avlesning)
        for del_avlesning in deler:
            # En delt avlesning er alt godkjent som helhet. Spranggrensen kan
            # ikke måles på delene hver for seg.
            fall = self._bok.ventende_fall
            forrige = self._bok.sist_observert
            bokforing = self._bokfor(del_avlesning, now, sprangsjekket=len(deler) > 1)
            if self._dagsposter is not None:
                self._dagsposter.maaling(today_str, bokforing, del_avlesning)
            dirty |= fall is not self._bok.ventende_fall
            # En ny tellerobservasjon styrer neste fordeling, selv ved
            # uendret stand. En duplikatpoll beholder samme observasjon.
            if not del_avlesning.er_estimert:
                dirty |= forrige is not self._bok.sist_observert
            elif bokforing.utfall in (Utfall.BASELINE, Utfall.AVVIST_FOR_LANGT_VINDU):
                dirty = True
            energy_kwh += bokforing.bokfort_kwh
            if bokforing.bokfort_kwh > 0 or bokforing.avvist_kwh:
                dirty = True
            if self._etterbokfor_lukket_maned(now, bokforing):
                dirty = True
            lukket_maned = self._arkivert_forrige_maaned(now)
            if lukket_maned is not None and lukket_maned in bokforing.arkiverte_maneder:
                # Boken lukket måneden etter coordinatoren. Det som ble avvist
                # i mellomtiden, hører til måneden og skal stå i kvaliteten.
                self._oppdater_lukket_datakvalitet(lukket_maned)
                dirty = True
            # Rullerte boken inne i bokføringen, trenger det ingen egen gren
            # her: `_boksum_for_maaneden` leser arkivet når coordinatoren står
            # i måneden boken lukket, og den aktive boken når den står i den
            # nye. En gren som alltid leste arkivet la forrige måneds total inn
            # som den nye månedens åpning når rulleringen hadde skjedd i en
            # tidligere poll, uten avlesning.
            self._monthly_consumption = self._forbruk_fra_boken(aapningsbalanse)
            berorte |= set(bokforing.fordeling)
            dirty |= self._akkumuler_kroner(now, bokforing.fordeling)
            # Døgnmaks føres her inne, ikke etter løkken: krysser avlesningen et
            # månedsskifte, arkiverer boken den gamle måneden når den andre
            # delen bokføres, og da er den siste timen i måneden borte.
            if self._oppdater_timesmaks(now):
                dirty = True

        # En poll uten avlesning kjører ikke løkken over, og da ville en time
        # som ble ferdig mens sensoren var borte stått ubokført i døgnmaks til
        # neste avlesning kom. Kallet er idempotent.
        if self._oppdater_timesmaks(now):
            dirty = True

        # Eksport fordeles i egne UTC-prisruter. Forbruksboken kan allerede ha
        # glemt forrige måneds prøver; eksportboken eier derfor sine egne.
        export_energy_kwh = 0.0
        if self.export_power_sensor and elapsed_hours > 0:
            export_power_w = self._effekt_watt(INPUT_ROLLE_EKSPORT)
            export_power_kw = (export_power_w or 0.0) / 1000
            if export_power_kw > 0:
                export_energy_kwh = export_power_kw * elapsed_hours
                self._eksportbok.bokfor(
                    _aware(now).astimezone(UTC) - timedelta(hours=elapsed_hours),
                    _aware(now),
                    export_energy_kwh,
                )
                dirty = True
        self._eksportbok.avslutt_eldre(_aware(now))

        self._last_update = now
        self._current_hour = now.hour

        # Månedsskifte: boken har alt bokført den gamle måneden ferdig over, så
        # arkiveringen skjer her, før noe av nåtidssnapshotet regnes. Uten det
        # kunne første juli-snapshot kombinere null kilowattimer med junis trinn
        # og tak-flagg.
        current_month_str = now.strftime("%Y-%m")
        if current_month_str != self._current_month:
            await self._handle_month_rollover(now)
            # Etter arkiveringen står måneden på null, og det boken alt har
            # bokført i den nye måneden er det eneste forbruket som finnes.
            self._monthly_consumption = self._forbruk_fra_boken(ConsumptionData())
            if self._oppdater_timesmaks(now):
                dirty = True

        # Det åpne intervallet regnes opp uansett: en prisprøve kan ha endret
        # timeprisen uten at noen energi ble bokført. Etter en rullering er det
        # også her den nye månedens intervaller får kronene sine.
        dirty |= self._akkumuler_kroner(now, berorte)

        if self._trenger_ukesmaks and self._prune_ukesmaks(now):
            dirty = True

        # Get top 3 days
        top_3 = self._get_top_3_days()
        top_3_kw_values = [entry.kw for entry in top_3.values()]
        avg_power = sum(top_3_kw_values) / 3 if len(top_3) >= 3 else sum(top_3_kw_values) / max(len(top_3), 1)

        # Effektgrunnlaget nettselskapets fastledd-metode bruker. Sammenfaller med
        # snittet av topp-3 for NVE-modellen, men ikke for de fem som avviker.
        # Regnes én gang per poll; alt under som trenger grunnlaget får det herfra.
        # Grunnlaget og trinnet er segmentet som gjelder i dag. Beløpet er
        # månedens, regnet over alle tariffsegmentene i fakturamåneden.
        fastleddtariff = self._fastleddtariff()
        fastledd_grunnlag_kw = self._fastledd_grunnlag()

        # Calculate capacity tier
        pris_i_dag, trinn_nummer, trinn_intervall = fastledd_for_grunnlag(
            fastleddtariff, fastledd_grunnlag_kw
        )
        maanedens_fastledd = self._maanedens_fastledd()
        kapasitetsledd = maanedens_fastledd.belop
        fastledd_ukjent_naa = maanedens_fastledd.ukjent
        fastledd_maaned = None if maanedens_fastledd.belop_ukjent else kapasitetsledd

        # Trinnummeret starter på 1. Begge prisene må komme fra dagens
        # tariff, selv når månedens fastledd er vektet over et tariffbytte.
        margin_neste_trinn = 0.0
        neste_trinn_pris = pris_i_dag
        trinnforskjell = None
        trinn = fastleddtariff.trinn
        if (
            fastleddtariff.metode in FASTLEDD_TRINNBASERTE
            and trinn_nummer is not None
            and trinn_nummer < len(trinn)
        ):
            grense = trinn[trinn_nummer - 1][0]
            margin_neste_trinn = round(grense - fastledd_grunnlag_kw, 2)
            neste_trinn_pris = trinn[trinn_nummer][1]
            trinnforskjell = round(neste_trinn_pris - pris_i_dag, 2)

        kapasitet_varsel = (
            trinnforskjell is not None
            and (margin_neste_trinn != 0 or neste_trinn_pris != pris_i_dag)
            and margin_neste_trinn < self.kapasitet_varsel_terskel
        )

        # Vaktholdet vurderes etter at energien er bokført og spot_price_valid
        # er avgjort, og før noen beregning kan skjule at inputen er borte. Det
        # skal se den avlesningen som nettopp kom: en teller som våknet i denne
        # pollen er ikke frossen lenger.
        input_problemer = self._oppdater_vakthold(now, spot_price_valid=spot_price_valid)

        # Calculate energiledd
        energiledd = self._get_energiledd(now)

        # Calculate strømstøtte (sonebevisst terskel, se incident 005)
        monthly_total_kwh = self._monthly_consumption.total
        stromstotte_terskel = get_stromstotte_terskel_ved(self.avgiftssone, now.date())
        stromstotte = self._calculate_stromstotte(
            spot_price, monthly_total_kwh, self.boligtype, stromstotte_terskel
        )
        stromstotte_max = get_stromstotte_max_kwh(self.boligtype)
        stromstotte_gjenstaaende = max(0.0, stromstotte_max - monthly_total_kwh)

        # Spotpris etter strømstøtte
        spotpris_etter_stotte = spot_price - stromstotte

        # Fastleddet fordelt utover månedens timer. Dette er en visningssats,
        # den Energy Dashboard trenger for å ha én kr/kWh å gange med, og den
        # eneste bruken den har. Ingen krone i bokføringen kommer herfra:
        # fastledd er et periodebeløp (kostnad.py).
        dim = days_in_month(now)
        fastledd_per_kwh = (kapasitetsledd / dim) / 24

        norgespris = get_norgespris_inkl_mva_ved(self.avgiftssone, now.date())
        har_norgespris = har_norgespris_ved(self.entry.data, now)
        norgespris_max = get_norgespris_max_kwh(self.boligtype)
        norgespris_over_tak = monthly_total_kwh >= norgespris_max

        strompris_norgespris = spot_price if norgespris_over_tak else norgespris
        total_pris_norgespris = (
            None if strompris_norgespris is None else strompris_norgespris + energiledd + fastledd_per_kwh
        )
        raa_kraftpris = strompris_norgespris if har_norgespris else spot_price
        kraftpris_med_ordning = strompris_norgespris if har_norgespris else spotpris_etter_stotte
        strompris_per_kwh = None if raa_kraftpris is None else raa_kraftpris + energiledd
        strompris_per_kwh_etter_stotte = (
            None if kraftpris_med_ordning is None else kraftpris_med_ordning + energiledd
        )
        total_price_uten_stotte = None if strompris_per_kwh is None else strompris_per_kwh + fastledd_per_kwh
        total_price = (
            None
            if strompris_per_kwh_etter_stotte is None
            else strompris_per_kwh_etter_stotte + fastledd_per_kwh
        )

        # Offentlige avgifter (for Energy Dashboard), med satsene for i dag
        idag = _aware(now).date()
        mva_sats = get_mva_sats_ved(self.avgiftssone, idag)
        forbruksavgift = get_forbruksavgift_ved(self.avgiftssone, idag)
        forbruksavgift_inkl_mva = forbruksavgift * (1 + mva_sats)
        enova_inkl_mva = get_enova_avgift_ved(idag) * (1 + mva_sats)
        offentlige_avgifter = forbruksavgift_inkl_mva + enova_inkl_mva

        # NB: energiledd fra dso.py inkluderer allerede forbruksavgift + enova
        total_price_inkl_avgifter = total_price

        alternativ_pris = (
            spotpris_etter_stotte + energiledd + fastledd_per_kwh if har_norgespris else total_pris_norgespris
        )
        kroner_spart_per_kwh = (
            None if alternativ_pris is None or total_price is None else alternativ_pris - total_price
        )

        # Kraft, energiledd, avgifter, strømstøtte og Norgespris-linjen er alt
        # bokført per avregnet intervall over, med intervallets egen pris.
        # Fastleddet er det eneste som gjenstår, og det er et periodebeløp:
        # kr/mnd ganger forløpt andel av måneden, regnet på nytt her.
        self._oppdater_fastledd(now, fastledd_maaned)

        # Get electricity company price if configured
        electricity_company_price = None
        electricity_company_total = None
        if self.electricity_company_price_sensor:
            raw_ec = self._read_price_sensor(INPUT_ROLLE_LEVERANDORPRIS)
            if raw_ec is not None:
                electricity_company_price = raw_ec
                self._last_electricity_company_price = raw_ec
                self._last_electricity_company_price_time = now
            elif (
                self._last_electricity_company_price is not None
                and self._last_electricity_company_price_time is not None
                and sekunder_mellom(self._last_electricity_company_price_time, now)
                < _SPOT_CACHE_MAX_AGE.total_seconds()
            ):
                # Samme maks-alder som spot: en død leverandørsensor skal ikke
                # gi evig gammel pris i electricity_company_total.
                electricity_company_price = self._last_electricity_company_price
            if electricity_company_price is not None:
                electricity_company_total = electricity_company_price + energiledd + fastledd_per_kwh

        # Single save per cycle
        if dirty:
            await self._save_stored_data()

        # Etter rulleringen, så forrige måned er den som nettopp ble arkivert.
        eksportsum, forrige_eksportsum = self._eksportsummer()

        return self._build_data_dict(
            energiledd=energiledd,
            kapasitetsledd=kapasitetsledd,
            trinn_nummer=trinn_nummer,
            trinn_intervall=trinn_intervall,
            fastledd_per_kwh=fastledd_per_kwh,
            fastledd_i_dag=self._fastledd_i_dag(now, fastledd_maaned),
            spot_price=spot_price,
            spot_price_valid=spot_price_valid,
            spotpris_alder_minutter=(
                max(0, int(sekunder_mellom(self._last_spot_price_time, now) // 60))
                if raw_spot is None and spot_price_valid and self._last_spot_price_time is not None
                else None
            ),
            stromstotte=stromstotte,
            stromstotte_terskel=stromstotte_terskel,
            spotpris_etter_stotte=spotpris_etter_stotte,
            norgespris=norgespris,
            har_norgespris=har_norgespris,
            strompris_norgespris=strompris_norgespris,
            total_pris_norgespris=total_pris_norgespris,
            kroner_spart_per_kwh=kroner_spart_per_kwh,
            total_price=total_price,
            total_price_uten_stotte=total_price_uten_stotte,
            total_price_inkl_avgifter=total_price_inkl_avgifter,
            strompris_per_kwh=strompris_per_kwh,
            strompris_per_kwh_etter_stotte=strompris_per_kwh_etter_stotte,
            forbruksavgift_inkl_mva=forbruksavgift_inkl_mva,
            enova_inkl_mva=enova_inkl_mva,
            offentlige_avgifter=offentlige_avgifter,
            electricity_company_price=electricity_company_price,
            electricity_company_total=electricity_company_total,
            current_power_kw=current_power_kw,
            avg_power=avg_power,
            fastledd_grunnlag=fastledd_grunnlag_kw,
            fastledd_ukjent=fastledd_ukjent_naa,
            top_3=top_3,
            now=now,
            stromstotte_max=stromstotte_max,
            monthly_total_kwh=monthly_total_kwh,
            norgespris_over_tak=norgespris_over_tak,
            stromstotte_gjenstaaende=stromstotte_gjenstaaende,
            margin_neste_trinn=margin_neste_trinn,
            naavarende_trinn_pris=pris_i_dag if trinn_nummer is not None else None,
            neste_trinn_pris=neste_trinn_pris,
            trinnforskjell_kr_mnd=trinnforskjell,
            kapasitet_varsel=kapasitet_varsel,
            input_problemer=input_problemer,
            eksportsum=eksportsum,
            forrige_eksportsum=forrige_eksportsum,
        )

    @staticmethod
    def _rundet(belop: float | None, presisjon: int = 4) -> float | None:
        return round(belop, presisjon) if belop is not None else None

    def _build_data_dict(self, **kw: Any) -> dict[str, Any]:
        """Assemble the coordinator data dict from computed values."""
        top_3 = kw["top_3"]
        prev_top_3 = self._previous_month_top_3
        ec_price = kw["electricity_company_price"]
        ec_total = kw["electricity_company_total"]
        now = kw["now"]
        aktiv_dag, aktiv_natt = self._get_aktive_energileddsatser(now)
        perioder_meta = self._serialize_perioder(now)
        aktiv_periode = self._aktiv_periode_label(now)
        eksportsum: Eksportsum = kw["eksportsum"]
        forrige_eksportsum: Eksportsum = kw["forrige_eksportsum"]
        forrige_slutt = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0) - timedelta(
            microseconds=1
        )
        forrige_sats_kjent = get_norgespris_inkl_mva_ved(self.avgiftssone, forrige_slutt.date()) is not None
        sats_kjent = kw["norgespris"] is not None
        # Strømstøtten og avgiftene regnes med siste verifiserte år når året
        # mangler i tabellen. Flaggene gjør det synlig. En måned ligger alltid
        # i ett år, så datoen for månedens siste øyeblikk dekker hele måneden.
        idag = _aware(now).date()
        januar_maned = januar(_aware(now))
        gjelder_fra = self._tariff_gjelder_fra(idag)

        status = self._bok.statusfelt(_aware(now))
        # Den pågående timen skal ikke kunne skjule et hull tidligere i måneden.
        # Ved månedsskiftet kan boken fortsatt stå i forrige måned.
        maaned = self._boksum_for_maaneden()
        status.update(
            avregning_ufullstendig=maaned.ufullstendig,
            avregning_avvist_kwh=maaned.avvist_kwh,
            kwh_uten_pris=maaned.kwh_uten_pris,
            kwh_delvis_pris=maaned.kwh_delvis_pris,
        )
        bokforte_timer = maaned.intervaller
        if self._bok.aktiv_maned == self._current_month:
            bokforte_timer -= status["avregning_apne_intervaller"]

        resultat = {
            # Bokens egne statusfelt (felttabellen i avregningskontrakten).
            **status,
            "bokforte_timer": bokforte_timer,
            "avregning_grunnlag": self._avregning_rapport(_aware(now), maaned, kw["fastledd_i_dag"]),
            "energiledd": round(kw["energiledd"], 4),
            "energiledd_dag": aktiv_dag,
            "energiledd_natt": aktiv_natt,
            "energiledd_perioder": perioder_meta,
            "aktiv_energiledd_periode": aktiv_periode,
            "tarifforigin": self._tarifforigin(now, aktiv_dag, aktiv_natt),
            "tariff_gjelder_fra": gjelder_fra.isoformat() if gjelder_fra is not None else None,
            "neste_tariff": self._neste_tariff(idag),
            "kapasitetsledd": kw["kapasitetsledd"],
            "kapasitetstrinn_nummer": kw["trinn_nummer"],
            "kapasitetstrinn_intervall": kw["trinn_intervall"],
            "kapasitetsledd_per_kwh": round(kw["fastledd_per_kwh"], 4),
            "fastledd_metode": self.fastledd_metode,
            "fastledd_grunnlag_kw": round(kw["fastledd_grunnlag"], 2),
            "fastledd_mangler_sikringsvalg": self._mangler_sikringsvalg(),
            "fastledd_ukjent": kw["fastledd_ukjent"],
            "spot_price": round(kw["spot_price"], 4),
            "spot_price_valid": kw["spot_price_valid"],
            "spotpris_mva_endret": self._spotpris_mva.endret(self._current_month),
            "dagens_spotpris_mva_endret": self._spotpris_mva.endret(self._current_date),
            "previous_month_spotpris_mva_endret": self._spotpris_mva.endret(forrige_slutt.strftime("%Y-%m")),
            "spotpris_alder_minutter": kw["spotpris_alder_minutter"],
            "stromstotte": round(kw["stromstotte"], 4),
            "stromstotte_terskel": round(kw["stromstotte_terskel"], 4),
            "spotpris_etter_stotte": round(kw["spotpris_etter_stotte"], 4),
            "norgespris": self._rundet(kw["norgespris"]),
            "strompris_norgespris": self._rundet(kw["strompris_norgespris"]),
            "total_pris_norgespris": self._rundet(kw["total_pris_norgespris"]),
            "kroner_spart_per_kwh": self._rundet(kw["kroner_spart_per_kwh"]),
            "total_price": self._rundet(kw["total_price"]),
            "total_price_uten_stotte": self._rundet(kw["total_price_uten_stotte"]),
            "total_price_inkl_avgifter": self._rundet(kw["total_price_inkl_avgifter"]),
            "strompris_per_kwh": self._rundet(kw["strompris_per_kwh"]),
            "strompris_per_kwh_etter_stotte": self._rundet(kw["strompris_per_kwh_etter_stotte"]),
            "forbruksavgift_inkl_mva": round(kw["forbruksavgift_inkl_mva"], 4),
            "enova_inkl_mva": round(kw["enova_inkl_mva"], 4),
            "offentlige_avgifter": round(kw["offentlige_avgifter"], 4),
            "electricity_company_price": round(ec_price, 4) if ec_price is not None else None,
            "electricity_company_total": round(ec_total, 4) if ec_total is not None else None,
            "current_power_kw": (
                round(kw["current_power_kw"], 2) if kw["current_power_kw"] is not None else None
            ),
            "avg_top_3_kw": round(kw["avg_power"], 2),
            "top_3_days": top_3,
            "is_day_rate": self._is_day_rate(kw["now"]),
            "dso": self.dso["name"],
            "har_norgespris": kw["har_norgespris"],
            "previous_month_har_norgespris": (
                self._previous_month_name is not None and har_norgespris_ved(self.entry.data, forrige_slutt)
            ),
            "norgespris_sats_kjent": sats_kjent,
            "previous_month_norgespris_sats_kjent": forrige_sats_kjent,
            "stromstotte_sats_kjent": stromstotte_terskel_kjent(idag),
            "previous_month_stromstotte_sats_kjent": self._previous_month_satsflagg.get(
                "previous_month_stromstotte_sats_kjent", stromstotte_terskel_kjent(forrige_slutt.date())
            ),
            "avgifter_sats_kjent": nasjonale_avgifter_kjent(idag),
            "previous_month_avgifter_sats_kjent": self._previous_month_satsflagg.get(
                "previous_month_avgifter_sats_kjent", nasjonale_avgifter_kjent(forrige_slutt.date())
            ),
            "kwh_uten_norgespris_sats": round(max(0.0, self._monthly_uten_norgespris_sats), 6),
            "previous_month_kwh_uten_norgespris_sats": round(
                max(0.0, self._previous_month_uten_norgespris_sats), 6
            ),
            "norgespris_januargrunnlag": (
                self._januargrunnlag.dekning(_aware(now), januar_maned) if januar_maned is not None else None
            ),
            "avgiftssone": self.avgiftssone,
            # Periodemerkelappene følger med i samme oppdatering som de
            # akkumulerte verdiene, slik at sensorene kan sette last_reset fra
            # nøyaktig den oppdateringen som nullstiller dem.
            "current_month": self._current_month,
            "current_date": self._current_date,
            "monthly_consumption_dag_kwh": round(self._monthly_consumption.dag, 3),
            "monthly_consumption_natt_kwh": round(self._monthly_consumption.natt, 3),
            "monthly_consumption_total_kwh": round(self._monthly_consumption.total, 3),
            "previous_month_consumption_dag_kwh": round(self._previous_month_consumption.dag, 3),
            "previous_month_consumption_natt_kwh": round(self._previous_month_consumption.natt, 3),
            "previous_month_consumption_total_kwh": round(self._previous_month_consumption.total, 3),
            "previous_month_top_3": prev_top_3,
            "previous_month_fastledd_grunnlag_bekreftet": self._previous_month_fastledd_grunnlag_bekreftet,
            "previous_month_avg_top_3_kw": round(
                sum(e.kw for e in prev_top_3.values()) / max(len(prev_top_3), 1),
                2,
            )
            if prev_top_3
            else 0.0,
            "previous_month_name": self._previous_month_name,
            "previous_month_kapasitetsledd": (
                self._previous_month_kapasitetsledd
                if self._previous_month_fastledd_grunnlag_bekreftet
                else None
            ),
            "previous_month_kapasitetstrinn": self._previous_month_kapasitetstrinn,
            "previous_month_energiledd_dag": self._previous_month_energiledd_dag,
            "previous_month_energiledd_natt": self._previous_month_energiledd_natt,
            "previous_month_energiledd_dag_kr": round(self._previous_month_energiledd_dag_kr, 4),
            "previous_month_energiledd_natt_kr": round(self._previous_month_energiledd_natt_kr, 4),
            "previous_month_avgifter_kr": round(self._previous_month_avgifter_kr, 4),
            "previous_month_stromstotte_kr": round(self._previous_month_stromstotte_kr, 4),
            "previous_month_bokforte_kroner": self._previous_month_bokforte_kroner,
            # Verifiseringsgrunnlaget for fakturaen. Kopier, så ingen som leser
            # data-dicten kan endre arkivet.
            "previous_month_fastledd_metode": self._previous_month_fastledd_metode,
            "previous_month_fastledd_grunnlag_kw": self._rundet(self._previous_month_fastledd_grunnlag_kw, 3),
            "previous_month_toppgrunnlag": (
                [dict(topp) for topp in self._previous_month_toppgrunnlag]
                if self._previous_month_toppgrunnlag is not None
                else None
            ),
            "previous_month_sikringstrinn": (
                dict(self._previous_month_sikringstrinn) if self._previous_month_sikringstrinn else None
            ),
            "previous_month_satser": dict(self._previous_month_satser)
            if self._previous_month_satser
            else None,
            "previous_month_datakvalitet": (
                dict(self._previous_month_datakvalitet) if self._previous_month_datakvalitet else None
            ),
            "previous_month_fastledd_segmenter": self._lukkede_fastleddsegmenter(),
            "stromstotte_tak_naadd": kw["stromstotte_max"] == 0
            or kw["monthly_total_kwh"] >= kw["stromstotte_max"],
            "norgespris_over_tak": kw["norgespris_over_tak"],
            "boligtype": self.boligtype,
            "stromstotte_gjenstaaende_kwh": round(kw["stromstotte_gjenstaaende"], 1),
            "margin_neste_trinn_kw": kw["margin_neste_trinn"],
            "naavarende_trinn_pris": kw["naavarende_trinn_pris"],
            "neste_trinn_pris": kw["neste_trinn_pris"],
            "trinnforskjell_kr_mnd": kw["trinnforskjell_kr_mnd"],
            "kapasitet_varsel": kw["kapasitet_varsel"],
            # Vakthold på input-sensorene. maaledata_problem er sannheten
            # binary_sensoren leser; listen forteller hvilken input og hvor lenge.
            "input_problemer": kw["input_problemer"],
            # Grensesnittet mot diagnostikken (kontrakt §10). Alt kommer fra
            # denne fullførte oppdateringen, så diagnostikken aldri viser en
            # blanding av to polls. Entity-id-er aliaseres av diagnostikklaget.
            "input_resultater": self._input_resultater_rapport(kw["now"]),
            "baseline": self._baseline_rapport(),
            "maaledata_problem": bool(kw["input_problemer"]),
            "sist_energi_okning": (
                self._last_energy_increase.isoformat() if self._last_energy_increase else None
            ),
            "energi_frossen_terskel_timer": self.energi_frossen_terskel_timer,
            "leverandorpris_gyldig": (
                None
                if not self.electricity_company_price_sensor
                else self._input_er_gyldig(INPUT_ROLLE_LEVERANDORPRIS)
            ),
            "monthly_norgespris_diff_kr": self._rundet(
                self._monthly_norgespris_diff if sats_kjent else None, 2
            ),
            "previous_month_norgespris_diff_kr": self._rundet(
                self._previous_month_norgespris_diff if forrige_sats_kjent else None, 2
            ),
            "monthly_norgespris_compensation_kr": self._rundet(
                self._monthly_norgespris_compensation if sats_kjent else None, 2
            ),
            "previous_month_norgespris_compensation_kr": self._rundet(
                self._previous_month_norgespris_compensation if forrige_sats_kjent else None, 2
            ),
            "daily_cost_kr": (
                round(self._daily_cost + kw["fastledd_i_dag"], 2)
                if not self._daily_avtale_ukjent and self._daily_uten_norgespris_sats <= 1e-9
                else None
            ),
            "monthly_stromstotte_kr": round(self._monthly_stromstotte, 4),
            "monthly_energiledd_dag_kr": round(self._monthly_energiledd_dag, 4),
            "monthly_energiledd_natt_kr": round(self._monthly_energiledd_natt, 4),
            "monthly_avgifter_kr": round(self._monthly_avgifter, 4),
            "monthly_accumulated_cost_kr": round(self._monthly_accumulated_cost, 4),
            "monthly_accumulated_cost_strom_kr": round(self._monthly_accumulated_cost_strom, 4),
            "monthly_accumulated_cost_energiledd_kr": round(self._monthly_accumulated_cost_energiledd, 4),
            "monthly_accumulated_cost_kapasitetsledd_kr": round(
                self._monthly_accumulated_cost_kapasitetsledd, 4
            ),
            "eksport_konfigurert": self.export_power_sensor is not None,
            "monthly_export_kwh": round(eksportsum.kwh, 3),
            # Inntekten er kjent delsum, samme regel som forbrukets kroner:
            # energi uten pris gir ingen kroner og står synlig i
            # `*_kwh_uten_pris` (kontrakt C4). Et kvarter uten pris skal ikke
            # gjøre resten av måneden ukjent.
            "monthly_export_revenue_kr": round(eksportsum.inntekt_kr, 2),
            "monthly_export_kwh_uten_pris": round(eksportsum.kwh_uten_pris, 6),
            "monthly_export_price_complete": eksportsum.prisdekning_komplett,
            "monthly_cost_kr": round(self._monthly_cost, 2),
            "monthly_net_cost_kr": round(self._monthly_cost - eksportsum.inntekt_kr, 2),
            "previous_month_export_kwh": round(forrige_eksportsum.kwh, 3),
            "previous_month_export_revenue_kr": round(forrige_eksportsum.inntekt_kr, 2),
            "previous_month_export_kwh_uten_pris": round(forrige_eksportsum.kwh_uten_pris, 6),
            "previous_month_export_price_complete": forrige_eksportsum.prisdekning_komplett,
            "previous_month_cost_kr": (
                round(self._previous_month_cost, 2)
                if self._previous_month_fastledd_grunnlag_bekreftet
                else None
            ),
            "previous_month_net_cost_kr": (
                round(self._previous_month_cost - forrige_eksportsum.inntekt_kr, 2)
                if self._previous_month_fastledd_grunnlag_bekreftet
                else None
            ),
        }

        if self._grunnlag_for(self._current_month).ukjent:
            for felt in (
                "monthly_norgespris_diff_kr",
                "monthly_norgespris_compensation_kr",
                "monthly_stromstotte_kr",
                "monthly_accumulated_cost_kr",
                "monthly_accumulated_cost_strom_kr",
                "monthly_cost_kr",
                "monthly_net_cost_kr",
            ):
                resultat[felt] = None
        if self._grunnlag_for(forrige_slutt.strftime("%Y-%m")).ukjent:
            # Energiledd, avgifter og fastledd er bokført uavhengig av kraftavtalen.
            for felt in (
                "previous_month_norgespris_diff_kr",
                "previous_month_norgespris_compensation_kr",
                "previous_month_stromstotte_kr",
                "previous_month_cost_kr",
                "previous_month_net_cost_kr",
            ):
                resultat[felt] = None
        return resultat

    def _get_top_3_days(self) -> dict[str, DailyMaxEntry]:
        """Get the top 3 days with highest power consumption."""
        sorted_days = sorted(self._daily_max_power.items(), key=lambda x: x[1].kw, reverse=True)
        return dict(sorted_days[:3])

    @property
    def _trenger_ukesmaks(self) -> bool:
        """Om nettselskapet avregner ukestopper over et rullerende år, nå eller snart.

        Ukestoppene samles fra fakturamånedens første dag, og også når en
        versjon som begynner innen tolv måneder bruker FEM_VEKTET_ÅR. Den
        versjonens første faktura ser tolv måneder bakover, og topper som
        ikke ble samlet da, kan ikke hentes inn i ettertid. 72 av 73 brukere
        lagrer ellers data ingen leser.
        """
        idag = self._idag()
        lagret = self._ukesmaks_trengs_for
        if lagret is not None and lagret[:2] == (idag, self._current_month):
            return lagret[2]
        fra = min(_maanedsdatoer(self._current_month)[0], idag)
        datoer = [fra, *(d for d in self._tariffer.datoer if fra < d and _tolv_maaneder_tilbake(d) <= idag)]
        trengs = any(self._fastleddtariff_ved(dato).metode == FASTLEDD_FEM_VEKTET_AR for dato in datoer)
        self._ukesmaks_trengs_for = (idag, self._current_month, trengs)
        return trengs

    def _registrer_timesmaks(self, dato: str, kwh: float, hour: int | None) -> bool:
        """Bokfør en fullført times snitteffekt. True hvis noe ble endret.

        En fullført klokketimes kWh er samme tall som timens snitt-kW, og er det
        nettselskapene måler. Skrives til døgnmaks alltid, og til ukesmaks for
        nettselskap som avregner årstopper.
        """
        kw = round(kwh, 3)
        endret = False
        forrige = self._daily_max_power.get(dato)
        if kw > (forrige.kw if forrige else 0):
            self._daily_max_power[dato] = DailyMaxEntry(kw=kw, hour=hour)
            endret = True
        if self._trenger_ukesmaks and self._registrer_ukesmaks(dato, kw, hour):
            endret = True
        return endret

    def _registrer_ukesmaks(self, dato: str, kw: float, hour: int | None) -> bool:
        """Hold ukens høyeste time. Nøkkelen er mandagens dato.

        Hele uken vektes med mandagens måned, så alle timene i uken har samme
        vekt og den høyeste rå kW-en er også den høyeste vektede. Derfor
        sammenlignes rå kW her. Vektingen skjer i `fastledd.vektet_kw`, før de fem høyeste
        plukkes ut, slik fellesbestemmelsene beskriver rekkefølgen.
        """
        try:
            dag = date.fromisoformat(dato)
        except ValueError:
            _LOGGER.warning("Ugyldig dato for ukesmaks: %s", dato)
            return False
        nokkel = ukestart(dag).isoformat()
        forrige = self._weekly_max_power.get(nokkel)
        if forrige is not None and kw <= forrige.kw:
            return False
        self._weekly_max_power[nokkel] = WeeklyMaxEntry(kw=kw, dato=dato, hour=hour)
        return True

    def _prune_ukesmaks(self, now: datetime) -> bool:
        """Kast ukestopper som har falt ut av tolvmånedersvinduet.

        Vinduet er halvåpent: en topp datert nøyaktig tolv kalendermåneder
        tilbake er ute, dagen etter er inne. Grensen måles mot toppens egen
        dato, ikke mot mandagsnøkkelen, for det er effekten som skal være
        «løpende siste 12 mnd». En topp på en søndag ville ellers dødd seks
        dager for tidlig.
        """
        grense = _tolv_maaneder_tilbake(now.date())
        utgaatt = [
            nokkel for nokkel, entry in self._weekly_max_power.items() if _toppdato(nokkel, entry) <= grense
        ]
        for nokkel in utgaatt:
            del self._weekly_max_power[nokkel]
        return bool(utgaatt)

    def _fastledd_grunnlag(self, tariff: Fastleddtariff | None = None) -> float:
        """Effektverdien i kW fastleddet slås opp med, etter metoden i tariffen.

        Uten tariff er det tariffen som gjelder i dag.
        """
        return fastledd_grunnlag(
            self._fastleddtariff() if tariff is None else tariff,
            (e.kw for e in self._daily_max_power.values()),
            ((e.kw, e.dato) for e in self._weekly_max_power.values()),
        )

    def _fastledd_ukjent(self) -> bool:
        """Om inneværende måneds fastledd er ukjent fordi ingen kjenner trinnene."""
        return self._maanedens_fastledd().ukjent

    def _mangler_sikringsvalg(self) -> bool:
        """Om et sikringsbasert fastledd i fakturamåneden står uten gyldig brukervalg."""
        return any(
            segment.tariff.metode == FASTLEDD_OV_TREFASE and segment.tariff.sikringstrinn is None
            for segment in self._fastleddsegmenter(self._current_month)
        )

    def _get_kapasitetsledd(self, grunnlag_kw: float) -> tuple[float, int | None, str]:
        """Fastledd i kr/mnd for et effektgrunnlag i dagens tariff: (pris, trinnummer, beskrivelse)."""
        return fastledd_for_grunnlag(self._fastleddtariff(), grunnlag_kw)

    # -- tariffen på en dato ------------------------------------------------

    def _idag(self) -> date:
        """Dagens lokale dato. Det tariffen for «nå» slås opp på."""
        return _oslo_dato(dt_util.now())

    def _tariff_ved(self, dato: date) -> Nettselskapstariff:
        """Nettselskapets tariff på den lokale datoen, fra katalogens versjoner."""
        return self._tariffer.ved(dato)

    def _grunnsatser_eks(self, tariff: Nettselskapstariff) -> tuple[float, float]:
        """Dag- og nattsats uten avgifter når ingen sesongperiode styrer.

        I manual er det brukerens egne tall, på alle datoer. Har tariffen på
        datoen sesongperioder, er det katalogens grunnsats, for da er manual
        ignorert (kontrakt §6).
        """
        if self.tariffmodus == TARIFFMODUS_MANUAL and not tariff.energiledd_perioder:
            return (
                _som_sats(self._manuell_dag_eks, tariff.energiledd_dag_eks_mva),
                _som_sats(self._manuell_natt_eks, tariff.energiledd_natt_eks_mva),
            )
        return tariff.energiledd_dag_eks_mva, tariff.energiledd_natt_eks_mva

    def _energiledd_eks_ved(self, dato: date) -> tuple[float, float]:
        """(dag, natt) uten avgifter og mva slik de gjelder på den lokale datoen.

        Først tariffversjonen på datoen, så sesongperioden i den. Faller
        tilbake til grunnsatsene når ingen periode treffer (skal ikke skje når
        periodene dekker hele året, men er en trygg fallback).
        """
        tariff = self._tariff_ved(dato)
        periode = _aktiv_periode(tariff.energiledd_perioder, dato)
        if periode is not None:
            return periode.dag_eks_mva, periode.natt_eks_mva
        return self._grunnsatser_eks(tariff)

    @property
    def sesong_styrer(self) -> bool:
        """Om sesongperioder styrer energileddet i dagens tariff."""
        return bool(self._tariff_ved(self._idag()).energiledd_perioder)

    @property
    def manual_ignorert(self) -> bool:
        """Om brukerens faste satser står til side for sesongperioder i dag."""
        return self.tariffmodus == TARIFFMODUS_MANUAL and self.sesong_styrer

    @property
    def energiledd_dag_eks_mva(self) -> float:
        """Dagens grunnsats for dag, uten avgifter og mva."""
        return self._grunnsatser_eks(self._tariff_ved(self._idag()))[0]

    @property
    def energiledd_natt_eks_mva(self) -> float:
        """Dagens grunnsats for natt, uten avgifter og mva."""
        return self._grunnsatser_eks(self._tariff_ved(self._idag()))[1]

    @property
    def energiledd_dag(self) -> float:
        """Dagens grunnsats for dag, inkl. forbruksavgift, Enova og mva for i dag."""
        return compute_energiledd_inkl_mva_ved(self.energiledd_dag_eks_mva, self.avgiftssone, self._idag())

    @property
    def energiledd_natt(self) -> float:
        """Dagens grunnsats for natt, inkl. forbruksavgift, Enova og mva for i dag."""
        return compute_energiledd_inkl_mva_ved(self.energiledd_natt_eks_mva, self.avgiftssone, self._idag())

    def _tariff_gjelder_fra(self, dato: date) -> date | None:
        """Datoen tariffversjonen på `dato` tok over, eller None for grunntariffen."""
        return self._tariffer.gjelder_fra(dato)

    def _neste_tariff(self, dato: date) -> dict[str, Any] | None:
        """Neste tariffversjon etter `dato`, med det brukeren vil merke, eller None.

        Satsene er de avregningen vil bruke fra den datoen, inkl. avgifter og
        mva for den datoen, så manual og sesongperioder virker som ellers.
        Dagvinduet er med, for et nytt vindu flytter timer mellom dag og natt
        selv om satsene står. Fastleddet er beløpet den nye tariffen gir for
        månedens effekttopper så langt, og None der det ikke er kjent.
        """
        neste = self._tariffer.neste_bytte(dato)
        if neste is None:
            return None
        dag, natt = self._energiledd_inkl_ved(neste)
        tariff = self._tariffer.ved(neste)
        fastleddtariff = self._fastleddtariff_ved(neste)
        maaned = fastledd_for_maaned(
            (Fastleddsegment(fra=neste, til=neste + timedelta(days=1), tariff=fastleddtariff),),
            (e.kw for e in self._daily_max_power.values()),
            ((e.kw, e.dato) for e in self._weekly_max_power.values()),
        )
        return {
            "gyldig_fra": neste.isoformat(),
            "energiledd_dag": round(dag, 4),
            "energiledd_natt": round(natt, 4),
            "dag_start_time": tariff.dag_start_time,
            "dag_slutt_time": tariff.dag_slutt_time,
            "fastledd_metode": fastleddtariff.metode,
            "fastledd": None if maaned.belop_ukjent else round(maaned.belop, 2),
        }

    def _serialize_perioder(self, now: datetime) -> list[dict[str, Any]] | None:
        """Sesongperiodene i dagens tariff som dict-liste for sensor-attributter.

        Returnerer None når tariffen ikke har sesongprising. Satser er inkl.
        avgifter og mva, med avgiftene som gjelder i dag.
        """
        dato = _oslo_dato(now)
        perioder = self._tariff_ved(dato).energiledd_perioder
        if not perioder:
            return None

        def inkl(eks: float) -> float:
            return round(compute_energiledd_inkl_mva_ved(eks, self.avgiftssone, dato), 4)

        return [
            {"fra": p.fra, "til": p.til, "dag": inkl(p.dag_eks_mva), "natt": inkl(p.natt_eks_mva)}
            for p in perioder
        ]

    def _aktiv_periode_label(self, now: datetime) -> str | None:
        """«fra til til» for aktiv sesongperiode i dagens tariff, ellers None."""
        dato = _oslo_dato(now)
        periode = _aktiv_periode(self._tariff_ved(dato).energiledd_perioder, dato)
        return None if periode is None else f"{periode.fra} til {periode.til}"

    def _tarifforigin(self, now: datetime, aktiv_dag: float, aktiv_natt: float) -> dict[str, Any]:
        """Hvor satsene i denne oppdateringen kom fra (kontrakt §10).

        D2 leser dette framfor å tolke `entry.data` på nytt, slik at
        diagnostikken forteller hvilke tall som faktisk ble brukt, ikke hvilke
        som ligger lagret. På en sesong-DSO er det periodens satser.
        `gyldig_fra` er datoen tariffversjonen tok over, None for grunntariffen.
        """
        dato = _oslo_dato(now)
        tariff = self._tariff_ved(dato)
        aktiv_dag_eks, aktiv_natt_eks = self._energiledd_eks_ved(dato)
        gyldig_fra = self._tariff_gjelder_fra(dato)
        sesong = bool(tariff.energiledd_perioder)
        return {
            "modus": self.tariffmodus,
            "dso": self._dso_id,
            "gyldig_fra": gyldig_fra.isoformat() if gyldig_fra is not None else None,
            "sesongperioder_styrer": sesong,
            "manual_ignorert": self.tariffmodus == TARIFFMODUS_MANUAL and sesong,
            "energiledd_dag_eks_mva": round(aktiv_dag_eks, 5),
            "energiledd_natt_eks_mva": round(aktiv_natt_eks, 5),
            "energiledd_dag_inkl_mva": round(aktiv_dag, 5),
            "energiledd_natt_inkl_mva": round(aktiv_natt, 5),
        }

    def _energiledd_inkl_ved(self, dato: date) -> tuple[float, float]:
        """(dag, natt) inkl. forbruksavgift, Enova og mva på den lokale datoen."""
        dag_eks, natt_eks = self._energiledd_eks_ved(dato)
        return (
            compute_energiledd_inkl_mva_ved(dag_eks, self.avgiftssone, dato),
            compute_energiledd_inkl_mva_ved(natt_eks, self.avgiftssone, dato),
        )

    def _get_aktive_energileddsatser(self, now: datetime) -> tuple[float, float]:
        """(dag, natt) inkl. avgifter for den lokale datoen tidspunktet faller på.

        Tariffversjonen, sesongperioden og avgiftene slås alle opp på samme
        dato. En time som starter 23:00 dagen før en ny versjon, har gammel
        sats, og timen 00:00 har ny.
        """
        return self._energiledd_inkl_ved(_oslo_dato(now))

    def _get_energiledd(self, now: datetime) -> float:
        """Get energiledd based on time of day."""
        dag, natt = self._get_aktive_energileddsatser(now)
        return dag if self._is_day_rate(now) else natt

    def _is_day_rate(self, now: datetime) -> bool:
        """Om tidspunktet ligger i dagtariffen.

        Regelen bor i `Tariffkalender` og leses derfra, ikke av en kopi her.
        Kopien fantes, og den var grunnen til at avregningen og visningen kunne
        svare ulikt på samme time.

        En naiv tid tolkes som Europe/Oslo. Avregningen sender aldri en slik
        inn; den er til for tester og for visningsfelt som ennå ikke er
        tidssoneklare.
        """
        return self._tariffkalender.tariff(_aware(now)) is Tariff.DAG

    def _format_month_name(self, dt: datetime) -> str:
        """Format date as Norwegian month name with year."""
        months: list[str] = [
            "januar",
            "februar",
            "mars",
            "april",
            "mai",
            "juni",
            "juli",
            "august",
            "september",
            "oktober",
            "november",
            "desember",
        ]
        return f"{months[dt.month - 1]} {dt.year}"

    def _meld_prisenhet_ubekreftet(self) -> None:
        """Be brukeren bekrefte en prissensor uten enhet (kontrakt §4).

        Sensoren godtas som NOK/kWh, for integrasjonen skal virke fra første
        minutt, men antakelsen skal være synlig. Flagget er per rolle: den som
        bekreftet spotprisen og senere la til en leverandørprissensor uten enhet
        skal få spørsmålet om den òg.

        Varselet reises ikke for en sensor som har enhet. Det er hele poenget:
        den som har en Nord Pool-sensor med NOK/kWh skal ikke se noe.
        """
        issue_id = f"prisenhet_ubekreftet_{self.entry.entry_id}"
        bekreftet = self.entry.data.get(CONF_PRISENHET_BEKREFTET) or []
        if not isinstance(bekreftet, list):
            bekreftet = []

        ubekreftede = [
            rolle
            for rolle in (INPUT_ROLLE_SPOTPRIS, INPUT_ROLLE_LEVERANDORPRIS)
            if rolle not in bekreftet
            and isinstance(resultat := self._input_resultater.get(rolle), Gyldig)
            and resultat.raa_enhet is None
        ]
        if not ubekreftede:
            if self._prisenhet_issue_aktiv or not self._prisenhet_issue_synket:
                # `not synket` er første poll etter oppstart, og den rydder også
                # et varsel som overlevde en omstart. Uten det ble en issue
                # stående for godt hvis sensoren fikk enhet mens HA var nede:
                # minnet sa at ingen issue var aktiv, og da ble den aldri
                # slettet. Samme mønster som `_vakthold_issues_synket`.
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
                self._prisenhet_issue_aktiv = False
                self._prisenhet_issue_roller = []
            self._prisenhet_issue_synket = True
            return

        if self._prisenhet_issue_roller == ubekreftede:
            return
        entiteter = [
            str(getattr(self._input_resultater.get(rolle), "entity_id", "")) for rolle in ubekreftede
        ]
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="prisenhet_ubekreftet",
            translation_placeholders={
                "roller": ", ".join(_ROLLE_TEKST.get(r, r) for r in ubekreftede),
                "entity_id": ", ".join(entiteter),
            },
            data={"entry_id": self.entry.entry_id, "roller": ",".join(ubekreftede)},
        )
        self._prisenhet_issue_aktiv = True
        self._prisenhet_issue_roller = list(ubekreftede)
        self._prisenhet_issue_synket = True

    def _input_resultater_rapport(self, now: datetime) -> dict[str, dict[str, Any]]:
        """Siste resultat per rolle, på formen diagnostikken leser (§10)."""
        rapport: dict[str, dict[str, Any]] = {}
        for rolle, entity_id in self._input_entiteter():
            resultat = self._input_resultater.get(rolle)
            if resultat is None:
                continue
            sist_gyldig = self._input_sist_gyldig_avlest.get(rolle)
            rapport[rolle] = {
                "entity_id": entity_id,
                "type": _RESULTATTYPE[type(resultat)],
                "grunn": getattr(resultat, "grunn", None),
                "raa_enhet": getattr(resultat, "raa_enhet", None),
                "enhet_normalisert": getattr(resultat, "enhet_normalisert", None),
                "verdi": resultat.verdi if isinstance(resultat, Gyldig) else None,
                "observed_at": resultat.observed_at if isinstance(resultat, Gyldig) else None,
                "avlest_kl": resultat.avlest_kl if isinstance(resultat, Gyldig) else None,
                "alder_sekunder": (
                    round(sekunder_mellom(sist_gyldig, now), 1) if sist_gyldig is not None else None
                ),
            }
        return rapport

    def _avregning_rapport(self, now: datetime, maaned: Manedssum, fastledd_i_dag: float) -> dict[str, Any]:
        """Frys et avgrenset beregningsgrunnlag sammen med pollens øvrige data.

        Siste lukkede og åpne intervaller forklarer bokføringen nær nåtid.
        Ingen historikk eller nye sensoroppslag gjøres ved diagnostikknedlasting.
        """
        siste = self._bok.siste_lukkede(now)
        intervaller = ([siste] if siste is not None else []) + self._bok.apne_intervaller(now)
        etter = self._kwh_fra_og_med(now, {i.start_utc for i in intervaller})
        total = self._monthly_consumption.total
        rader = []
        for intervall in intervaller:
            kwh_for = max(0.0, total - etter.get(intervall.start_utc, intervall.kwh))
            satser, kroner = self._intervallkroner(intervall, kwh_for)
            rader.append(
                {
                    **asdict(intervall),
                    "kwh_for": kwh_for,
                    "satser": asdict(satser),
                    "kroner": asdict(kroner),
                }
            )
        avlesning = self._bok.sist_observert
        return {
            "oppdatert": now,
            "dagens_fastledd": fastledd_i_dag,
            "dagsposter": self._dagsposter.grunnlag() if self._dagsposter else None,
            "dagens_avtale_ukjent": self._daily_avtale_ukjent,
            "kwh_estimert": maaned.kwh_estimert,
            "foerste_maaling": maaned.foerste_maaling,
            "avtale_fra": self._grunnlag_for(self._current_month).start,
            "siste_energistand_kwh": (
                avlesning.value_kwh if avlesning and not avlesning.er_estimert else None
            ),
            "intervaller": rader,
        }

    def _baseline_rapport(self) -> dict[str, Any] | None:
        """Energibaselinen slik diagnostikken viser den (§10).

        `forkastet` er med fordi et uventet nullforbruk rett etter en omstart
        skal kunne forklares uten å lese loggen.
        """
        if self._baseline is None:
            return {"forkastet": self._baseline_forkastet} if self._baseline_forkastet else None
        return {
            **self._baseline.som_lagret(),
            "forkastet": self._baseline_forkastet,
        }

    async def _load_stored_data(self) -> None:
        """Load stored data from disk."""
        data: dict[str, Any] | None = await self._store.async_load()
        eksport_aapning = forrige_eksport_aapning = (0.0, 0.0)

        # Migration: try to load from old DSO-based storage if new storage is empty
        if not data:
            old_store: Store[dict[str, Any]] = Store(self.hass, 1, f"{DOMAIN}_{self._dso_id}")
            data = await old_store.async_load()
            if isinstance(data, dict) and data:
                # Store kan logge en skrivefeil uten å kaste den videre.
                # En egen skriver med fsync gjør at leseren aldri får en
                # ventende skriving fra skriverens minne ved HA-stopp.
                migrering: Store[dict[str, Any]] = Store(
                    self.hass, 1, f"{DOMAIN}_{self.entry.entry_id}", atomic_writes=True
                )
                await migrering.async_save(data)
                if await self._store.async_load() != data:
                    raise UpdateFailed("Could not verify migrated storage. Original data retained.")
                await old_store.async_remove()
                _LOGGER.info("Migrated data from DSO-based storage to entry-based storage")

        if data is not None and not isinstance(data, dict):
            _LOGGER.warning("Corrupt storage data, using defaults: expected a dictionary")
            data = None

        # Boken leser hele filen, ikke bare sine egne nøkler: en v1- eller
        # v2-fil har ingen intervallhistorikk å gjenskape, og måneden den
        # migreres i merkes `ufullstendig` (kontrakt D).
        self._bok = self._ny_bok(data)
        self._spotpris_mva = SpotprisMva.fra_lagring(
            data.get("spotpris_mva") if data else None, _aware(dt_util.now())
        )
        self._januargrunnlag = Januargrunnlag.fra_lagring(
            data.get("norgespris_januargrunnlag") if data else None, _aware(dt_util.now())
        )

        if data:
            try:
                self._daily_max_power = self._validate_daily_max_power(data.get("daily_max_power", {}))
                self._weekly_max_power = self._validate_weekly_max_power(data.get("weekly_max_power", {}))
                self._monthly_consumption = self._validate_consumption(
                    data.get("monthly_consumption", {"dag": 0.0, "natt": 0.0})
                )
                self._monthly_norgespris_diff = self._validate_float(data.get("monthly_norgespris_diff", 0.0))
                self._previous_month_consumption = self._validate_consumption(
                    data.get("previous_month_consumption", {"dag": 0.0, "natt": 0.0})
                )
                self._previous_month_top_3 = self._validate_daily_max_power(
                    data.get("previous_month_top_3", {})
                )
                self._previous_month_fastledd_snapshot = self._les_fastledd_snapshot(
                    data.get("previous_month_fastledd_snapshot")
                )
                self._previous_month_fastledd_grunnlag_bekreftet = (
                    data.get("previous_month_fastledd_grunnlag_bekreftet", True) is True
                )
                # Et eldre snapshot kan inneholde det åpne katalogtrinnet
                # fra før kildens øvre grense ble kjent. Ikke vis det som
                # en bekreftet fakturapris bare fordi ingen ny hale kommer.
                # Uten snapshot er dagens grense det beste som finnes.
                snapshot = self._previous_month_fastledd_snapshot
                lukkede = snapshottariffer(snapshot) if snapshot else (self._fastleddtariff(),)
                topper = [e.kw for e in self._previous_month_top_3.values()]
                if any(
                    utenfor_kildegrense(lukket, fastledd_grunnlag(lukket, topper, ())) for lukket in lukkede
                ):
                    self._previous_month_fastledd_grunnlag_bekreftet = False
                self._previous_month_name = data.get("previous_month_name")
                self._previous_month_norgespris_diff = self._validate_float(
                    data.get("previous_month_norgespris_diff", 0.0)
                )
                self._monthly_norgespris_compensation = self._validate_float(
                    data.get("monthly_norgespris_compensation", 0.0)
                )
                self._previous_month_norgespris_compensation = self._validate_float(
                    data.get("previous_month_norgespris_compensation", 0.0)
                )
                self._previous_month_kapasitetsledd = self._validate_float(
                    data.get("previous_month_kapasitetsledd", 0)
                )
                self._previous_month_kapasitetstrinn = str(data.get("previous_month_kapasitetstrinn", ""))
                self._previous_month_energiledd_dag = self._validate_float(
                    data.get("previous_month_energiledd_dag", self.energiledd_dag)
                )
                self._previous_month_energiledd_natt = self._validate_float(
                    data.get("previous_month_energiledd_natt", self.energiledd_natt)
                )
                self._previous_month_energiledd_dag_kr = self._validate_float(
                    data.get("previous_month_energiledd_dag_kr", 0.0)
                )
                self._previous_month_energiledd_natt_kr = self._validate_float(
                    data.get("previous_month_energiledd_natt_kr", 0.0)
                )
                self._previous_month_avgifter_kr = self._validate_float(
                    data.get("previous_month_avgifter_kr", 0.0)
                )
                self._previous_month_stromstotte_kr = self._validate_float(
                    data.get("previous_month_stromstotte_kr", 0.0)
                )
                bokforte_komponenter = (
                    "previous_month_energiledd_dag_kr",
                    "previous_month_energiledd_natt_kr",
                    "previous_month_avgifter_kr",
                    "previous_month_stromstotte_kr",
                )
                lagret_bokforting = data.get("previous_month_bokforte_kroner")
                if isinstance(lagret_bokforting, bool):
                    self._previous_month_bokforte_kroner = lagret_bokforting
                else:
                    # Filer fra før arkivet fikk kroner kan ikke rekonstruere
                    # nettleien. previous_month_cost inneholder også strøm,
                    # og kWh * siste sats gjetter feil ved satsendring. La
                    # sensoren være ukjent til neste reelle månedsskifte.
                    self._previous_month_bokforte_kroner = not self._previous_month_name or all(
                        key in data for key in bokforte_komponenter
                    )
                # Additive nøkler. En fil uten dem gir None, «ikke arkivert».
                self._les_verifiseringsgrunnlag(data)
                self._daily_cost = self._validate_float(data.get("daily_cost", 0.0))
                self._dagsposter = Dagsposter.fra_lagring(data.get("dagsposter"), self._daily_cost)
                self._daily_uten_norgespris_sats = self._validate_float(
                    data.get("daily_uten_norgespris_sats")
                )
                # Eksportsummene fra før eksportboken. Brukes bare som åpning
                # når filen ikke har en lesbar bok.
                eksport_aapning = (
                    self._validate_float(data.get("monthly_export_kwh", 0.0)),
                    self._validate_float(data.get("monthly_export_revenue", 0.0)),
                )
                # `monthly_cost` og `monthly_accumulated_cost` leses ikke: de er
                # summer av feltene under, og en lagret sum kunne avvike fra
                # delene sine.
                self._monthly_accumulated_cost_strom = self._validate_float(
                    data.get("monthly_accumulated_cost_strom", 0.0)
                )
                self._monthly_stromstotte = self._validate_float(data.get("monthly_stromstotte", 0.0))
                self._monthly_uten_norgespris_sats = self._validate_float(
                    data.get("monthly_uten_norgespris_sats")
                )
                self._previous_month_uten_norgespris_sats = self._validate_float(
                    data.get("previous_month_uten_norgespris_sats")
                )
                if any(
                    nokkel in data
                    for nokkel in ("monthly_energiledd_dag", "monthly_energiledd_natt", "monthly_avgifter")
                ):
                    self._monthly_energiledd_dag = self._validate_float(
                        data.get("monthly_energiledd_dag", 0.0)
                    )
                    self._monthly_energiledd_natt = self._validate_float(
                        data.get("monthly_energiledd_natt", 0.0)
                    )
                    self._monthly_avgifter = self._validate_float(data.get("monthly_avgifter", 0.0))
                    self._monthly_energiledd_apning = self._validate_float(
                        data.get("monthly_energiledd_apning", 0.0)
                    )
                else:
                    # En fil fra før splitten har bare summen. Den kan ikke deles
                    # i dag, natt og avgifter i ettertid, så den bæres som
                    # åpningsbalanse og faller bort ved første månedsskifte.
                    self._monthly_energiledd_apning = self._validate_float(
                        data.get("monthly_accumulated_cost_energiledd", 0.0)
                    )
                # Fastleddet regnes på nytt ved hver poll og lastes ikke. Det
                # lagrede tallet er med for nedgradering og for diagnostikken.
                forrige_eksport_aapning = (
                    self._validate_float(data.get("previous_month_export_kwh", 0.0)),
                    self._validate_float(data.get("previous_month_export_revenue", 0.0)),
                )
                self._previous_month_cost = self._validate_float(data.get("previous_month_cost", 0.0))
                self._current_date = data.get("current_date", dt_util.now().strftime("%Y-%m-%d"))
                self._current_hour_energy = self._validate_float(data.get("current_hour_energy", 0.0))
                stored_hour = data.get("current_hour")
                if isinstance(stored_hour, int) and 0 <= stored_hour <= 23:
                    self._current_hour = stored_hour
                stored_month = data.get("current_month")
                if stored_month is not None:
                    # Backward compat: old format stored month as integer
                    if type(stored_month) is int and 1 <= stored_month <= 12:
                        # Cannot reconstruct year from int alone; assume current year
                        stored_month = f"{dt_util.now().year}-{stored_month:02d}"
                    try:
                        if not isinstance(stored_month, str) or len(stored_month) != 7:
                            raise ValueError("ugyldig måned")
                        maanedsstart = datetime.fromisoformat(f"{stored_month}-01")
                        # Eksportåpningen trenger også en representerbar forrige måned.
                        _ = maanedsstart - timedelta(days=1)
                    except (ValueError, OverflowError):
                        _LOGGER.warning("Ignorerer ugyldig lagret current_month: %s", stored_month)
                    else:
                        # Set to stored month so the normal month-transition in
                        # _async_update_data fires and properly archives previous month data
                        self._current_month = stored_month
                # Additiv nøkkel: mangler den, står vi på None og vaktholdet
                # starter klokken ved første poll i stedet for å melde frossen.
                stored_increase = data.get("last_energy_increase")
                if stored_increase:
                    try:
                        self._last_energy_increase = _som_lokal(datetime.fromisoformat(stored_increase))
                    except (ValueError, TypeError):
                        _LOGGER.warning(
                            "Kunne ikke lese last_energy_increase fra storage: %s", stored_increase
                        )

                stored_last_update = data.get("last_update")
                last_update_age_hours: float | None = None
                naa = dt_util.now()
                if stored_last_update:
                    try:
                        loaded_last_update = datetime.fromisoformat(stored_last_update)
                        # Bare gjenopprett hvis gapet er innenfor MAX_ELAPSED_HOURS.
                        # Lengre gap betyr restart-pause; da vil vi heller starte friskt
                        # (None) enn å akkumulere current_power * hele restart-vinduet.
                        last_update_age_hours = sekunder_mellom(loaded_last_update, naa) / 3600
                        if self._last_energy_increase is not None and last_update_age_hours > 0:
                            # HA var av i gapet, og da kunne ingen se telleren øke.
                            # Frossen-klokken skal bare telle tid vi faktisk så på,
                            # ellers gir et strømbrudd på en natt et frossen-varsel
                            # i det HA kommer opp igjen. Klokken skyves fram med
                            # nedetiden: det som var målt før avstengningen står,
                            # det blinde gapet teller ikke.
                            observert = max(
                                0.0,
                                sekunder_mellom(self._last_energy_increase, loaded_last_update),
                            )
                            self._last_energy_increase = trekk_fra_sekunder(naa, observert)
                        if 0 <= last_update_age_hours <= MAX_ELAPSED_HOURS:
                            self._last_update = loaded_last_update
                    except (ValueError, TypeError) as err:
                        _LOGGER.warning("Kunne ikke lese last_update fra storage: %s", err)

                # Energibaselinen (kontrakt §5). Samme kilde gjenopptar uansett
                # alder: en hytte som sto avslått i en uke skal få forbruket
                # sitt fordelt, ikke slettet. Vernet mot det gigantiske spranget
                # er spranggrensen (MAX_ENERGY_DELTA_KWH og MAX_SNITTEFFEKT_KW), som viser
                # brukeren tallet.
                #
                # Alt som ligger lagret fra før 1.17 er en rå sensorverdi uten
                # kilde og uten enhet. Den forkastes én gang, og neste avlesning
                # setter ny baseline med delta 0. Månedsdata beholdes.
                lagret_baseline = data.get(BASELINE_NOKKEL)
                self._baseline = Baseline.fra_lagret(lagret_baseline)
                if self._bok.sist_observert is None and self._baseline is not None:
                    # v2-fil: boken har ingen observasjon, men baselinen i
                    # filen er den samme opplysningen og skal ikke kastes.
                    self._bok.sett_baseline(
                        Avlesning(
                            source_identity=self._baseline.source_identity
                            or f"entity:{self._baseline.entity_id}",
                            entity_id=self._baseline.entity_id,
                            value_kwh=self._baseline.value_kwh,
                            observed_at=_aware(self._baseline.observed_at),
                        )
                    )
                # Forkastet betyr at det faktisk lå en baseline der som ikke lot
                # seg lese. `_save_stored_data` skriver `energi_baseline: None`
                # ved hver lagring uten baseline, så `BASELINE_NOKKEL in data`
                # er sann også hos den som aldri har hatt en, og det ga et
                # forkastet-flagg og en INFO-linje hos hver eneste ny bruker.
                self._baseline_forkastet = self._baseline is None and (
                    lagret_baseline is not None or data.get("last_tpi_kwh") is not None
                )
                if self._baseline is not None and not self.energy_sensor:
                    # Energisensoren er fjernet fra konfigurasjonen. Settes den
                    # inn igjen, er det per definisjon en ny kilde (§5). Det er
                    # ikke en forkastet baseline: den var lesbar, den har bare
                    # ingen sensor å høre til.
                    self._baseline = None
                    self._bok.sett_baseline(None)
                if self._baseline_forkastet:
                    _LOGGER.info(
                        "Energibaselinen i lagringsfilen manglet kildeidentitet og ble forkastet. "
                        "Neste avlesning setter ny baseline; månedsdata er urørt."
                    )

                if self._baseline is None:
                    # Uten baseline vet vi ikke om telleren har stått stille
                    # eller om HA bare har vært av. Å ha vært avslått er ikke en
                    # frossen måler, så klokken starter ved første poll i stedet
                    # for at hytta får varsel i det den slås på igjen.
                    self._last_energy_increase = None
            except (TypeError, KeyError, AttributeError) as err:
                _LOGGER.warning("Corrupt storage data, using defaults: %s", err)
            _LOGGER.debug("Loaded stored data: %s", self._daily_max_power)

        # Bare lagrede beløp trenger kontroll mot tidligere avtale.
        if data:
            self._les_avtalegrunnlag(data)
            # Et usikkert månedsbeløp smitter bare over på det lagrede
            # døgnet. Nytt døgn starter med egne, kjente bidrag.
            self._daily_avtale_ukjent = self._grunnlag_for(self._current_month).ukjent and (
                data.get("daily_avtale_ukjent") is not False
            )
        self._speil_baseline()
        eksport_lagret = data.get("eksportbok") if data else None
        eksportbok = None
        if isinstance(eksport_lagret, dict):
            try:
                eksportbok = Eksportbok.fra_lagring(eksport_lagret)
            except (TypeError, ValueError, KeyError, AttributeError, OverflowError) as err:
                _LOGGER.warning("Ugyldig eksportbok; bruker lagrede månedsåpninger: %s", err)
        if eksportbok is not None:
            self._eksportbok = eksportbok
        else:
            # Eldre summer har ikke rutefordeling. Behold dem som åpning,
            # og pris bare ny energi gjennom den separate eksportboken.
            # En skadet nyere bok kan ha mistet prisgap. Behold delsummen,
            # men ikke påstå komplett prisdekning uten den tapte historikken.
            self._eksportbok = Eksportbok()
            self._eksportbok.sett_apning(
                self._current_month, *eksport_aapning, prisdekning_ukjent=eksport_lagret is not None
            )
            maanedsstart = datetime.fromisoformat(f"{self._current_month}-01")
            forrige = (maanedsstart - timedelta(days=1)).strftime("%Y-%m")
            self._eksportbok.sett_apning(
                forrige, *forrige_eksport_aapning, prisdekning_ukjent=eksport_lagret is not None
            )

    def _bygg_kronebokforing(self) -> None:
        """Sett `_kr_bokfort` til det bokens intervaller svarer til nå (C5).

        Nettariffen beregnes fra boken. For kraft og støtte bruker vi lagret
        bidrag når det finnes, også når vilkårene i oppsettet har endret seg.
        """
        self._kr_bokfort = {}
        if not self._fores_av_boken():
            return
        # Boken har bare de siste timene som intervaller; det som ligger foran
        # dem, også de ferdige summene fra lagringen, er totalen minus dem.
        intervaller = self._bok.intervaller()
        kwh_for = max(0.0, self._monthly_consumption.total - summer_intervaller(intervaller))
        for intervall in intervaller:
            _, beregnet = self._intervallkroner(intervall, kwh_for)
            post = self._kraftpost(intervall)
            if post is not None:
                beregnet = beregnet - kraftdeler(beregnet) + post.bokfort
            self._kr_bokfort[intervall.start_utc] = beregnet
            kwh_for += intervall.kwh

    @staticmethod
    def _validate_float(value: Any) -> float:
        """Validate and return a finite float, defaulting to 0.0."""
        try:
            val = float(value)
        except (ValueError, TypeError):
            return 0.0
        return val if math.isfinite(val) else 0.0

    @staticmethod
    def _validate_daily_max_power(data: Any) -> dict[str, DailyMaxEntry]:
        """Validate daily max power dict, migrating old float format to new dict format."""
        if not isinstance(data, dict):
            return {}
        result: dict[str, DailyMaxEntry] = {}
        for key, val in data.items():
            if isinstance(val, dict):
                try:
                    fval = float(val.get("kw", 0))
                except (ValueError, TypeError):
                    continue
                if math.isfinite(fval) and fval >= 0:
                    hour = val.get("hour")
                    if hour is not None:
                        try:
                            hour = int(hour)
                            if not 0 <= hour <= 23:
                                hour = None
                        except (ValueError, TypeError):
                            hour = None
                    result[str(key)] = DailyMaxEntry(kw=fval, hour=hour)
            else:
                try:
                    fval = float(val)
                except (ValueError, TypeError):
                    continue
                if math.isfinite(fval) and fval >= 0:
                    result[str(key)] = DailyMaxEntry(kw=fval, hour=None)
        return result

    @staticmethod
    def _validate_weekly_max_power(data: Any) -> dict[str, WeeklyMaxEntry]:
        """Valider lagrede ukestopper. Poster uten gyldig dato forkastes.

        Datoen bærer sesongvekten, så en post uten den er ubrukelig og skal ut
        heller enn å bli vektet feil.
        """
        if not isinstance(data, dict):
            return {}
        result: dict[str, WeeklyMaxEntry] = {}
        for key, val in data.items():
            if not isinstance(val, dict):
                continue
            try:
                kw = float(val.get("kw", 0))
            except (ValueError, TypeError):
                continue
            if not math.isfinite(kw) or kw < 0:
                continue
            dato = str(val.get("dato", ""))
            try:
                date.fromisoformat(dato)
            except ValueError:
                continue
            hour = val.get("hour")
            if hour is not None:
                try:
                    hour = int(hour)
                    if not 0 <= hour <= 23:
                        hour = None
                except (ValueError, TypeError):
                    hour = None
            result[str(key)] = WeeklyMaxEntry(kw=kw, dato=dato, hour=hour)
        return result

    @staticmethod
    def _validate_consumption(data: Any) -> ConsumptionData:
        """Validate consumption dict has dag/natt keys with finite floats."""
        if not isinstance(data, dict):
            return ConsumptionData()
        result = ConsumptionData()
        for key in ("dag", "natt"):
            try:
                val = float(data.get(key, 0.0))
            except (ValueError, TypeError):
                val = 0.0
            if not math.isfinite(val) or val < 0:
                val = 0.0
            setattr(result, key, val)
        return result

    @staticmethod
    def _serialize_daily_max(data: dict[str, DailyMaxEntry]) -> dict[str, dict[str, Any]]:
        """Convert DailyMaxEntry dict to JSON-serializable format."""
        return {k: {"kw": v.kw, "hour": v.hour} for k, v in data.items()}

    @staticmethod
    def _serialize_weekly_max(data: dict[str, WeeklyMaxEntry]) -> dict[str, dict[str, Any]]:
        """WeeklyMaxEntry-er som JSON. Samme form leses av `_validate_weekly_max_power`."""
        return {k: {"kw": v.kw, "dato": v.dato, "hour": v.hour} for k, v in data.items()}

    def _les_fastledd_snapshot(self, raw: object) -> dict[str, Any] | None:
        """Les valgfri historikk; eldre lagring og skadde felt er ikke et grunnlag.

        Et snapshot fra før segmentene fantes har bare toppnivået, og leses som
        før. Har det segmenter, må hvert av dem være en gyldig tariff med `fra`
        før `til`, og hvert segment må begynne der det forrige slutter. At det
        første begynner den 1. og det siste slutter ved neste månedsstart,
        sjekkes ikke. Et skadet segment gjør hele snapshotet uleselig, for
        toppnivået alene er bare tariffen ved månedens slutt og ville gitt feil
        beløp i stillhet.
        """
        if not isinstance(raw, dict):
            return None
        try:
            snapshot = self._les_snapshottariff(raw)
            if snapshot is None:
                return None
            if "segmenter" in raw:
                segmenter = [self._les_snapshottariff(segment) for segment in raw["segmenter"]]
                if not segmenter or any(segment is None for segment in segmenter):
                    return None
                datoer = [
                    (date.fromisoformat(str(segment["fra"])), date.fromisoformat(str(segment["til"])))
                    for segment in cast("list[dict[str, Any]]", segmenter)
                ]
                if any(fra >= til for fra, til in datoer) or any(
                    forrige[1] != neste[0] for forrige, neste in pairwise(datoer)
                ):
                    return None
                for segment, (fra, til) in zip(cast("list[dict[str, Any]]", segmenter), datoer, strict=True):
                    segment["fra"], segment["til"] = fra.isoformat(), til.isoformat()
                snapshot["segmenter"] = segmenter
            snapshot["daily_max"] = self._serialize_daily_max(
                self._validate_daily_max_power(raw.get("daily_max", {}))
            )
            weekly = self._validate_weekly_max_power(raw.get("weekly_max", {}))
            snapshot["weekly_max"] = self._serialize_weekly_max(weekly)
            return snapshot
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            _LOGGER.warning("Uleselig historisk fastledd-grunnlag; bruker tilgjengelig eldre historikk")
            return None

    def _les_snapshottariff(self, raw: Mapping[str, Any]) -> dict[str, Any] | None:
        """Én tariff i et snapshot, validert. None når den ikke kan brukes.

        Kaster for et felt som ikke har riktig type, og kalleren fanger det.
        """
        snapshot = dict(raw)
        if snapshot["metode"] not in FASTLEDD_METODER:
            return None
        snapshot["trinn"] = [[None if kw is None else float(kw), float(kr)] for kw, kr in snapshot["trinn"]]
        if any(
            (kw is not None and (not math.isfinite(kw) or kw <= 0)) or not math.isfinite(kr) or kr < 0
            for kw, kr in snapshot["trinn"]
        ):
            return None
        snapshot["mva_sats"] = float(snapshot["mva_sats"])
        kildegrense = snapshot.get("kjent_fastledd_maks_kw", self.dso.get("kjent_fastledd_maks_kw"))
        if kildegrense is not None:
            kildegrense = float(kildegrense)
            if not math.isfinite(kildegrense) or kildegrense <= 0:
                return None
        snapshot["kjent_fastledd_maks_kw"] = kildegrense
        inkludert = snapshot.get(
            "kjent_fastledd_maks_kw_inkludert", self.dso.get("kjent_fastledd_maks_kw_inkludert", True)
        )
        if not isinstance(inkludert, bool):
            return None
        snapshot["kjent_fastledd_maks_kw_inkludert"] = inkludert
        if not math.isfinite(snapshot["mva_sats"]) or snapshot["mva_sats"] < 0:
            return None
        snapshot["terskel_inkludert"] = bool(snapshot["terskel_inkludert"])
        lineaer = snapshot.get("lineaer")
        if lineaer is not None:
            snapshot["lineaer"] = {
                key: float(lineaer[key]) for key in ("grunnbelop_aar_eks_mva", "sats_kw_aar_eks_mva")
            }
            if any(not math.isfinite(v) or v < 0 for v in snapshot["lineaer"].values()):
                return None
        snapshot["sesongfaktor"] = {
            str(int(key)): float(value) for key, value in snapshot.get("sesongfaktor", {}).items()
        }
        if any(
            not 1 <= int(k) <= 12 or not math.isfinite(v) or v < 0
            for k, v in snapshot["sesongfaktor"].items()
        ):
            return None
        sikring = snapshot.get("sikringstrinn")
        if sikring is not None:
            rad = _les_sikringsrad(sikring)
            if rad is None:
                return None
            snapshot["sikringstrinn"] = rad
        return snapshot

    def _les_verifiseringsgrunnlag(self, data: Mapping[str, Any]) -> None:
        """Last metode, topper, sikringsrad, satser og datakvalitet for forrige måned.

        Hvert felt valideres for seg. Et skadet felt blir None, ikke en
        delvis verdi: et grunnlag med to av tre topper ser riktig ut og er
        det ikke.
        """
        metode = data.get("previous_month_fastledd_metode")
        self._previous_month_fastledd_metode = metode if metode in FASTLEDD_METODER else None
        self._previous_month_fastledd_grunnlag_kw = _ikke_negativ(
            data.get("previous_month_fastledd_grunnlag_kw")
        )
        self._previous_month_toppgrunnlag = _les_toppgrunnlag(data.get("previous_month_toppgrunnlag"))
        self._previous_month_sikringstrinn = _les_sikringsrad(data.get("previous_month_sikringstrinn"))
        self._previous_month_satser = _les_satser(data.get("previous_month_satser"))
        self._previous_month_satsflagg = {
            navn: verdi
            for navn in ("previous_month_avgifter_sats_kjent", "previous_month_stromstotte_sats_kjent")
            if isinstance(verdi := data.get(navn), bool)
        }
        self._previous_month_datakvalitet = _les_datakvalitet(data.get("previous_month_datakvalitet"))

    async def async_lagre(self) -> None:
        """Skriv boken til Store utenfor pollen, ved unload og ved stopp.

        Pollen lagrer ved prisendringer. Ved en ordnet avslutning tas også
        tidspunktet for siste prøve med, selv om prisen var uendret.

        Har lagret bok ennå ikke blitt lest, er det ingenting å skrive: den
        tomme tilstanden ville overskrevet boken som ligger på disk.
        """
        if not self._store_loaded:
            return
        await self._save_stored_data()

    async def async_shutdown(self) -> None:
        """Stopp pollingen og lagre. HA kaller denne når entryet lastes ut."""
        await super().async_shutdown()
        await self.async_lagre()

    async def _save_stored_data(self) -> None:
        """Save data to disk."""
        eksportsum, forrige_eksportsum = self._eksportsummer()
        data: dict[str, Any] = {
            # Boken skriver `skjema_versjon` selv, og den er én teller for hele
            # filen (kontrakt D). Den sto på 2 fra K1 og løftes til 3 her.
            # v1- og v2-feltene under skrives uendret, så en nedgradering
            # beholder månedsdataene sine.
            **self._bok.til_lagring(_aware(dt_util.now())),
            "spotpris_mva": self._spotpris_mva.til_lagring(),
            "daily_max_power": self._serialize_daily_max(self._daily_max_power),
            "weekly_max_power": self._serialize_weekly_max(self._weekly_max_power),
            "monthly_consumption": {
                "dag": self._monthly_consumption.dag,
                "natt": self._monthly_consumption.natt,
            },
            "current_month": self._current_month,
            "previous_month_consumption": {
                "dag": self._previous_month_consumption.dag,
                "natt": self._previous_month_consumption.natt,
            },
            "previous_month_top_3": self._serialize_daily_max(self._previous_month_top_3),
            "previous_month_fastledd_snapshot": self._previous_month_fastledd_snapshot,
            "previous_month_fastledd_grunnlag_bekreftet": self._previous_month_fastledd_grunnlag_bekreftet,
            "previous_month_name": self._previous_month_name,
            "monthly_norgespris_diff": self._monthly_norgespris_diff,
            "previous_month_norgespris_diff": self._previous_month_norgespris_diff,
            "monthly_norgespris_compensation": self._monthly_norgespris_compensation,
            "previous_month_norgespris_compensation": self._previous_month_norgespris_compensation,
            "previous_month_kapasitetsledd": self._previous_month_kapasitetsledd,
            "previous_month_kapasitetstrinn": self._previous_month_kapasitetstrinn,
            "previous_month_energiledd_dag": self._previous_month_energiledd_dag,
            "previous_month_energiledd_natt": self._previous_month_energiledd_natt,
            "previous_month_energiledd_dag_kr": self._previous_month_energiledd_dag_kr,
            "previous_month_energiledd_natt_kr": self._previous_month_energiledd_natt_kr,
            "previous_month_avgifter_kr": self._previous_month_avgifter_kr,
            "previous_month_stromstotte_kr": self._previous_month_stromstotte_kr,
            "previous_month_bokforte_kroner": self._previous_month_bokforte_kroner,
            "previous_month_fastledd_metode": self._previous_month_fastledd_metode,
            "previous_month_fastledd_grunnlag_kw": self._previous_month_fastledd_grunnlag_kw,
            "previous_month_toppgrunnlag": self._previous_month_toppgrunnlag,
            "previous_month_sikringstrinn": self._previous_month_sikringstrinn,
            "previous_month_satser": self._previous_month_satser,
            **self._previous_month_satsflagg,
            "previous_month_datakvalitet": self._previous_month_datakvalitet,
            "daily_cost": self._daily_cost,
            "dagsposter": self._dagsposter.til_lagring() if self._dagsposter else None,
            "daily_avtale_ukjent": self._daily_avtale_ukjent,
            "daily_uten_norgespris_sats": self._daily_uten_norgespris_sats,
            "current_date": self._current_date,
            "current_hour_energy": self._current_hour_energy,
            "current_hour": self._current_hour,
            # Summene skrives ved siden av boken, for nedgradering til en
            # utgave uten eksportbok.
            "monthly_export_kwh": eksportsum.kwh,
            "monthly_export_revenue": eksportsum.inntekt_kr,
            "eksportbok": self._eksportbok.til_lagring(),
            "monthly_cost": self._monthly_cost,
            "monthly_accumulated_cost": self._monthly_accumulated_cost,
            "monthly_accumulated_cost_strom": self._monthly_accumulated_cost_strom,
            "monthly_accumulated_cost_energiledd": self._monthly_accumulated_cost_energiledd,
            "monthly_accumulated_cost_kapasitetsledd": self._monthly_accumulated_cost_kapasitetsledd,
            "monthly_stromstotte": self._monthly_stromstotte,
            "monthly_uten_norgespris_sats": self._monthly_uten_norgespris_sats,
            "previous_month_uten_norgespris_sats": self._previous_month_uten_norgespris_sats,
            "avtalegrunnlag": {m: g.til_lagring() for m, g in self._avtalegrunnlag.items()},
            "norgespris_januargrunnlag": self._januargrunnlag.til_lagring(_aware(dt_util.now())),
            "monthly_energiledd_dag": self._monthly_energiledd_dag,
            "monthly_energiledd_natt": self._monthly_energiledd_natt,
            "monthly_avgifter": self._monthly_avgifter,
            "monthly_energiledd_apning": self._monthly_energiledd_apning,
            "previous_month_export_kwh": forrige_eksportsum.kwh,
            "previous_month_export_revenue": forrige_eksportsum.inntekt_kr,
            "previous_month_cost": self._previous_month_cost,
            "last_update": self._last_update.isoformat() if self._last_update else None,
            BASELINE_NOKKEL: self._baseline.som_lagret() if self._baseline else None,
            # Additiv nøkkel (v1.17.0). Eldre lagringsfiler mangler den og
            # faller tilbake til "vet ikke" ved oppstart, uten versjonsbump.
            "last_energy_increase": _iso_utc(self._last_energy_increase),
        }
        try:
            await self._store.async_save(data)
        except OSError:
            _LOGGER.warning("Failed to save storage data (disk full?)")
            return
        if _LOGGER.isEnabledFor(logging.DEBUG):
            # Redigeringen går gjennom hele filen, og filen er ikke liten.
            # Den skal bare koste noe når noen faktisk leser loggen.
            _LOGGER.debug("Lagret %s nøkler: %s", len(data), _uten_kildeidentitet(data))
