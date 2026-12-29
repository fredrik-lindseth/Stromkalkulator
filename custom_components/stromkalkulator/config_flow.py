"""Config flow for Nettleie integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from .const import (
    AVGIFTSSONE_OPTIONS,
    AVGIFTSSONE_STANDARD,
    BOLIGTYPE_BOLIG,
    BOLIGTYPE_OPTIONS,
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_EGENDEFINERT_KAPASITETSTRINN,
    CONF_EGENDEFINERT_SATSER_BEKREFTET,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_ENERGI_FROSSEN_TIMER,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_ENERGY_SENSOR,
    CONF_EXPORT_POWER_SENSOR,
    CONF_HAR_NORGESPRIS,
    CONF_KAPASITET_VARSEL_TERSKEL,
    CONF_POWER_SENSOR,
    CONF_SIKRINGSTRINN,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    CONF_TARIFFMODUS,
    DEFAULT_DSO,
    DEFAULT_ENERGI_FROSSEN_TIMER,
    DEFAULT_ENERGILEDD_DAG,
    DEFAULT_ENERGILEDD_NATT,
    DEFAULT_KAPASITET_VARSEL_TERSKEL,
    DEFAULT_NAME,
    DOMAIN,
    DSO_EGENDEFINERT,
    DSO_LIST,
    INPUT_ROLLE_EFFEKT,
    INPUT_ROLLE_EKSPORT,
    INPUT_ROLLE_ENERGI,
    INPUT_ROLLE_LEVERANDORPRIS,
    INPUT_ROLLE_SPOTPRIS,
    MAX_ENERGI_FROSSEN_TIMER,
    MIN_ENERGI_FROSSEN_TIMER,
    TARIFFMODUS_CATALOG,
    TARIFFMODUS_MANUAL,
    compute_energiledd_inkl_mva_ved,
    les_tariffmodus,
    resolve_avgiftssone,
)
from .dso import (
    finn_sikringstrinn,
    parse_kapasitetstrinn,
)
from .inputadapter import (
    GRUNN_FEIL_DIMENSJON,
    GRUNN_FEIL_VALUTA,
    GRUNN_FINNES_IKKE,
    GRUNN_IKKE_KUMULATIV,
    GRUNN_UKJENT_ENHET,
    GRUNN_URIMELIG_VERDI,
    Ugyldig,
    Utilgjengelig,
    les_input,
)
from .nordpool_mva import async_nordpool_mva_konflikt
from .norgespris_avtale import (
    CONF_NORGESPRIS_AVTALER,
    CONF_NORGESPRIS_FRA,
    CONFIG_ENTRY_VERSION,
    NORGESPRIS_LEGACY_AAR,
    NORGESPRIS_LEGACY_FRA,
    norgespris_avtaleaar,
    norgespris_avtaler,
    norgespris_start_fra_verdi,
    norgespris_start_ved,
    norsk_tid,
)
from .sensorforslag import async_foreslaa_sensorer
from .sensorkilder import async_er_tibber_periodeteller
from .tariff import sikringsgrunnlag, tariff_ved

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping
    from datetime import datetime

    from homeassistant.core import HomeAssistant

    from .dso import DSOEntry

    # Home Assistant bruker probatio i stedet for voluptuous fra 2026.12, og
    # sender importen under dit i kjøretid. Typesjekken ser ikke omveien.
    import probatio as vol  # isort: skip
else:
    import voluptuous as vol

_LOGGER: logging.Logger = logging.getLogger(__name__)

# Feilnøkkel per `Ugyldig`-grunn fra adapteren. Grunnene som ikke står her er
# de som ikke skal stoppe et oppsett: at sensoren akkurat nå leverer noe
# uleselig sier ingenting om at valget er feil, og en spotpris-sensor er ofte
# `unknown` i minuttene rett etter en omstart.
_FEILNOKKEL_PER_GRUNN: dict[str, str] = {
    GRUNN_UKJENT_ENHET: "enhet_ukjent",
    GRUNN_FEIL_DIMENSJON: "enhet_feil_dimensjon",
    GRUNN_FEIL_VALUTA: "enhet_feil_valuta",
    GRUNN_IKKE_KUMULATIV: "energi_ikke_kumulativ",
    GRUNN_URIMELIG_VERDI: "spot_value_unreasonable",
}

# Config-feltet hver rolle valideres gjennom.
_ROLLE_PER_FELT: dict[str, str] = {
    CONF_POWER_SENSOR: INPUT_ROLLE_EFFEKT,
    CONF_SPOT_PRICE_SENSOR: INPUT_ROLLE_SPOTPRIS,
    CONF_ENERGY_SENSOR: INPUT_ROLLE_ENERGI,
    CONF_EXPORT_POWER_SENSOR: INPUT_ROLLE_EKSPORT,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: INPUT_ROLLE_LEVERANDORPRIS,
}


def _valider_sensorfelt(hass: Any, user_input: dict[str, Any]) -> dict[str, str]:
    """Valider alle fem sensorrollene gjennom adapteren.

    Samme kode i oppsett, options og reconfigure, og samme kode som runtime
    bruker. Før sto det en halv vakt bare på spotprisen, og den avviste
    øre/kWh den kunne regnet om mens den slapp EUR gjennom til å bli lest som
    kroner. At de påkrevde sensorene er valgt, håndhever skjemaet selv.
    """
    errors: dict[str, str] = {}
    naa = dt_util.now()

    for felt, rolle in _ROLLE_PER_FELT.items():
        entity_id = user_input.get(felt)
        if not entity_id:
            continue
        resultat = les_input(hass, entity_id, rolle, naa=naa)
        if isinstance(resultat, Utilgjengelig) and resultat.grunn == GRUNN_FINNES_IKKE:
            errors[felt] = "sensor_not_found"
        elif isinstance(resultat, Ugyldig):
            feilnokkel = _FEILNOKKEL_PER_GRUNN.get(resultat.grunn)
            if feilnokkel:
                errors[felt] = feilnokkel

    return errors


def _dso_options() -> list[selector.SelectOptionDict]:
    """Get sorted DSO options with Egendefinert last."""
    return [
        *sorted(
            [
                selector.SelectOptionDict(value=key, label=value["name"])
                for key, value in DSO_LIST.items()
                if value.get("supported", False) and key != DSO_EGENDEFINERT
            ],
            key=lambda x: x["label"],
        ),
        selector.SelectOptionDict(value=DSO_EGENDEFINERT, label="Egendefinert"),
    ]


def _sikringsgrunnlag(dso_id: str | None) -> Mapping[str, Any] | None:
    """Tariffen sikringsradene vises fra: den som gjelder i dag, eller den neste med sikring.

    None når nettselskapet ikke fakturerer etter sikringsstørrelse, verken nå
    eller i en kommende tariffversjon.
    """
    dso = DSO_LIST.get(dso_id or "")
    if dso is None:
        return None
    return sikringsgrunnlag(dso, norsk_tid(dt_util.now()).date())


def _uten_forvalg(valgt: str | None = None) -> dict[str, str]:
    """Beskrivelsen til et påkrevd nedtrekk der brukeren må velge selv.

    Uten forslag og default velger HA-frontenden det første alternativet på
    egen hånd, og da sto Alut som nettselskap for alle som ikke så etter. En
    tom streng gir et tomt felt, og skjemaet kan ikke sendes før det er fylt ut.
    """
    return {"suggested_value": valgt or ""}


def _bruker_sikringstrinn(dso_id: str | None) -> bool:
    """Om nettselskapet fakturerer fastledd etter sikringsstørrelse, i dag eller fra en kommende dato."""
    return _sikringsgrunnlag(dso_id) is not None


def _sikringstrinn_selector(dso_id: str) -> selector.SelectSelector:
    """Nedtrekk med nettselskapets egne fastledd-rader, ordrett fra prislisten.

    Vi ber ikke om ampere som et tall, fordi satsen hos flere nettselskap også
    avhenger av systemspenning (3x230 V IT mot 3x400 V TN). Å utlede raden fra
    et amperetall alene ville vært en tolkning vi ikke har grunnlag for.
    Radene er fra tariffen `_sikringsgrunnlag` velger.
    """
    trinn = (_sikringsgrunnlag(dso_id) or {}).get("fastledd_sikringstrinn", [])
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[selector.SelectOptionDict(value=t["id"], label=t["label"]) for t in trinn],
            mode=selector.SelectSelectorMode.LIST,
        ),
    )


def _config_data_schema(current: Mapping[str, Any]) -> vol.Schema:
    """Bygg konfigurasjons-skjemaet med defaults fra ``current`` (typisk entry.data).

    Delt mellom options-flowen og reconfigure-steget slik at de to inngangene
    alltid viser og validerer de samme feltene.
    """
    avgiftssone_options: list[selector.SelectOptionDict] = [
        selector.SelectOptionDict(value=key, label=label) for key, label in AVGIFTSSONE_OPTIONS.items()
    ]

    felter: dict[Any, Any] = {
        vol.Required(
            CONF_DSO,
            default=current.get(CONF_DSO, DEFAULT_DSO),
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_dso_options(),
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    }

    # Sikringsstørrelse vises kun for nettselskap som fakturerer etter den.
    # Bytter brukeren til et slikt nettselskap i denne submiten, finnes ikke
    # feltet ennå; da tømmes valget og et repair-varsel ber om at
    # innstillingene åpnes på nytt (se __init__.py).
    dso_id: str = current.get(CONF_DSO, DEFAULT_DSO)
    if _bruker_sikringstrinn(dso_id):
        lagret = finn_sikringstrinn(_sikringsgrunnlag(dso_id) or {}, current.get(CONF_SIKRINGSTRINN))
        nokkel = (
            vol.Required(CONF_SIKRINGSTRINN, default=lagret[1]["id"])
            if lagret
            else vol.Required(CONF_SIKRINGSTRINN, description=_uten_forvalg())
        )
        felter[nokkel] = _sikringstrinn_selector(dso_id)

    felter.update(
        {
            vol.Required(
                CONF_BOLIGTYPE,
                default=current.get(CONF_BOLIGTYPE, BOLIGTYPE_BOLIG),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(value=key, label=label)
                        for key, label in BOLIGTYPE_OPTIONS.items()
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                ),
            ),
            vol.Required(
                CONF_AVGIFTSSONE,
                default=current.get(CONF_AVGIFTSSONE, AVGIFTSSONE_STANDARD),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=avgiftssone_options,
                    mode=selector.SelectSelectorMode.DROPDOWN,
                ),
            ),
            **_norgespris_felter(current),
            vol.Required(
                CONF_POWER_SENSOR,
                default=current.get(CONF_POWER_SENSOR),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                    device_class="power",
                ),
            ),
            vol.Required(
                CONF_SPOT_PRICE_SENSOR,
                default=current.get(CONF_SPOT_PRICE_SENSOR),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                ),
            ),
            vol.Optional(
                CONF_SPOTPRIS_INKL_MVA,
                default=current.get(CONF_SPOTPRIS_INKL_MVA, False),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_ENERGY_SENSOR,
                description={"suggested_value": current.get(CONF_ENERGY_SENSOR)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                    device_class="energy",
                ),
            ),
            vol.Optional(
                CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
                description={"suggested_value": current.get(CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                ),
            ),
            vol.Optional(
                CONF_EXPORT_POWER_SENSOR,
                description={"suggested_value": current.get(CONF_EXPORT_POWER_SENSOR)},
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                    device_class="power",
                ),
            ),
            # Energiledd er et overstyringsfelt, ikke et påkrevd tall med
            # forrige verdi som default (kontrakt §6). Var det påkrevd, ville
            # hver eneste lagring i innstillingene fryst katalogens sats på
            # entryet, og det var nettopp den mekanismen som gjorde at en
            # tariffendring aldri nådde fram. Tomt felt betyr «følg katalogen».
            # Egendefinert har ingen katalog og beholder derfor sitt tall.
            **_energiledd_felt(current, dso_id == DSO_EGENDEFINERT),
            # Kapasitetstrinn er brukerens egne kun for Egendefinert. De kjente
            # nettselskapene har trinn med kilde i dso.py, og et felt her ville
            # invitert til å overstyre en verifisert prisliste med et minne.
            **(_kapasitetstrinn_felt(current) if dso_id == DSO_EGENDEFINERT else {}),
            vol.Optional(
                CONF_ENERGI_FROSSEN_TIMER,
                default=current.get(CONF_ENERGI_FROSSEN_TIMER, DEFAULT_ENERGI_FROSSEN_TIMER),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_ENERGI_FROSSEN_TIMER,
                    max=MAX_ENERGI_FROSSEN_TIMER,
                    step=1,
                    unit_of_measurement="t",
                    mode=selector.NumberSelectorMode.BOX,
                ),
            ),
            vol.Optional(
                CONF_KAPASITET_VARSEL_TERSKEL,
                default=current.get(CONF_KAPASITET_VARSEL_TERSKEL, DEFAULT_KAPASITET_VARSEL_TERSKEL),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=20,
                    step=0.5,
                    unit_of_measurement="kW",
                    mode=selector.NumberSelectorMode.BOX,
                ),
            ),
        }
    )

    return vol.Schema(felter)


def _energiledd_sats_selector() -> selector.NumberSelector:
    """Tallfeltet for et energiledd, i NOK/kWh eks. mva og avgifter."""
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0,
            max=2,
            step="any",
            unit_of_measurement="NOK/kWh",
            mode=selector.NumberSelectorMode.BOX,
        ),
    )


def _energiledd_felt(current: Mapping[str, Any], egendefinert: bool) -> dict[Any, Any]:
    """Energiledd-feltene, som overstyring eller som påkrevd tall.

    `suggested_value` og ikke `default`: et default fyller feltet på nytt hver
    gang skjemaet åpnes, og da kan overstyringen aldri fjernes igjen.

    Forslaget står bare i `manual`, altså der brukeren faktisk har skrevet et
    tall. Grunnen er at HA-frontenden fyller feltet med `suggested_value` og
    sender verdien tilbake ved lagring, også når brukeren ikke rørte det. For
    en `legacy_unconfirmed`-entry ville det gjort at et besøk i innstillingene
    låste den utdaterte satsen som `manual` og slettet satsvarselet, altså
    stikk i strid med kontrakt §6: «lagrer uten å røre feltet» skal bety
    «følg katalogen». I `catalog` og `legacy_unconfirmed` står feltet derfor
    tomt, og katalogtallet står som hint i stegbeskrivelsen.
    """
    if egendefinert:
        return {
            vol.Required(
                CONF_ENERGILEDD_DAG,
                default=current.get(CONF_ENERGILEDD_DAG, DEFAULT_ENERGILEDD_DAG),
            ): _energiledd_sats_selector(),
            vol.Required(
                CONF_ENERGILEDD_NATT,
                default=current.get(CONF_ENERGILEDD_NATT, DEFAULT_ENERGILEDD_NATT),
            ): _energiledd_sats_selector(),
        }
    manuell = les_tariffmodus(current) == TARIFFMODUS_MANUAL

    def forslag(felt: str) -> dict[str, Any]:
        return {"suggested_value": current.get(felt)} if manuell else {}

    return {
        vol.Optional(
            CONF_ENERGILEDD_DAG,
            description=forslag(CONF_ENERGILEDD_DAG),
        ): _energiledd_sats_selector(),
        vol.Optional(
            CONF_ENERGILEDD_NATT,
            description=forslag(CONF_ENERGILEDD_NATT),
        ): _energiledd_sats_selector(),
    }


def _kapasitetstrinn_felt(current: Mapping[str, Any]) -> dict[Any, Any]:
    """Tekstfeltet der brukeren skriver sitt eget nettselskaps fastledd-trinn.

    Valgfritt med vilje. Tomt felt betyr «jeg vet ikke», og da står
    kapasitetsleddet som ukjent (kontrakt §9). Det er ikke det samme som null,
    og det er bedre enn et tall vi ikke har kilde på.
    """
    return {
        vol.Optional(
            CONF_EGENDEFINERT_KAPASITETSTRINN,
            description={"suggested_value": current.get(CONF_EGENDEFINERT_KAPASITETSTRINN)},
        ): selector.TextSelector(),
    }


def _valider_kapasitetstrinn(user_input: dict[str, Any]) -> dict[str, str]:
    """Feilnøkkel hvis trinntabellen ikke lar seg lese. Tom tabell er lovlig."""
    raa = user_input.get(CONF_EGENDEFINERT_KAPASITETSTRINN)
    if not raa:
        return {}
    try:
        parse_kapasitetstrinn(str(raa))
    except ValueError as feil:
        _LOGGER.debug("Ugyldig trinntabell «%s»: %s", raa, feil)
        return {CONF_EGENDEFINERT_KAPASITETSTRINN: "trinntabell_ugyldig"}
    return {}


def _ore(verdi: float) -> str:
    """Sats i NOK/kWh vist som øre med norsk desimalkomma."""
    return f"{verdi * 100:.2f}".replace(".", ",")


def _tariffhint(current: Mapping[str, Any]) -> dict[str, str]:
    """Plassholderne som forteller hva nettselskapets prisliste fører nå.

    Katalogtallene vises inkl. forbruksavgift, Enova og mva, fordi det er
    tallet brukeren kjenner igjen fra fakturaen. Selve feltene tas imot eks.
    avgifter, og det står i teksten over dem.
    """
    dso_id: str = current.get(CONF_DSO, DEFAULT_DSO)
    dso = DSO_LIST.get(dso_id)
    sone: str = current.get(CONF_AVGIFTSSONE, AVGIFTSSONE_STANDARD)
    if dso is None or dso_id == DSO_EGENDEFINERT:
        # Egendefinert har ingen prisliste å lese fra. Strekene står der
        # framfor et plausibelt tall (incident 006), og setningen etter i
        # teksten forklarer hvorfor de er tomme.
        return {"dso": "Egendefinert", "katalog_dag": "-", "katalog_natt": "-"}
    # Tariffen som gjelder i dag. En versjon som først gjelder fra en senere
    # dato, er ikke det anlegget regner med når skjemaet lagres.
    idag = norsk_tid(dt_util.now()).date()
    tariff = tariff_ved(dso, idag)
    return {
        "dso": dso["name"],
        "katalog_dag": _ore(compute_energiledd_inkl_mva_ved(tariff.energiledd_dag_eks_mva, sone, idag)),
        "katalog_natt": _ore(compute_energiledd_inkl_mva_ved(tariff.energiledd_natt_eks_mva, sone, idag)),
    }


# Valgfrie entitetsfelt som skal kunne tømmes igjen. Home Assistant utelater et
# tømt `vol.Optional`-felt fra user_input, så et rett `{**current, **user_input}`
# gjeninnfører bindingen brukeren nettopp fjernet. Det er grunnen til at ingen
# har fått fjernet en valgfri sensor de en gang valgte.
_TOMBARE_FELT: tuple[str, ...] = (
    CONF_ENERGY_SENSOR,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_EXPORT_POWER_SENSOR,
    # Trinntabellen følger samme regel: tømmer brukeren feltet, er fastleddet
    # ukjent igjen. Feltet finnes bare for Egendefinert, så et bytte til et
    # kjent nettselskap fjerner tabellen her, slik sikringstrinnet fjernes
    # lenger nede.
    CONF_EGENDEFINERT_KAPASITETSTRINN,
)


CONF_NORGESPRIS_STARTVALG = "norgespris_startvalg"


def _norgespris_fra_nyttaar(lokal: datetime) -> bool:
    """Bestillinger i overgangsvinduet har virkning fra 1. januar."""
    # Energidepartementet utvidet fristen spesielt for 2027 den 15. desember 2026.
    # https://www.regjeringen.no/no/aktuelt/regjeringen-utvider-pameldingsfristen-for-norgespris/id3197219/
    frist = 20 if lokal.year == 2027 else 14
    return lokal.year > NORGESPRIS_LEGACY_AAR and lokal.month == 1 and lokal.day <= frist


def _norgespris_startalternativer(naa: datetime, har_start: bool) -> list[str]:
    lokal = norsk_tid(naa)
    valg = ["behold", "av"] if har_start else ["av"]
    if lokal.year > NORGESPRIS_LEGACY_AAR and lokal.month <= 2:
        valg.append("fra_nyttaar")
    if not _norgespris_fra_nyttaar(lokal):
        valg.append("fra_naa")
    return [*valg, "velg_tid"]


def _norgespris_felter(data: Mapping[str, Any]) -> dict[Any, Any]:
    naa = dt_util.now()
    start = norgespris_start_ved(data, naa)
    return {
        vol.Optional(CONF_NORGESPRIS_STARTVALG, default="behold" if start else "av"): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_norgespris_startalternativer(naa, start is not None),
                mode=selector.SelectSelectorMode.DROPDOWN,
                translation_key=CONF_NORGESPRIS_STARTVALG,
            )
        ),
    }


def _norgespris_startfeil(start: datetime | None, naa: datetime) -> str | None:
    aar = norgespris_avtaleaar(naa)
    if start is None or start < NORGESPRIS_LEGACY_FRA or norgespris_avtaleaar(start) != aar:
        return "norgespris_fra_ugyldig"
    if _norgespris_fra_nyttaar(start) and start != start.replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    ):
        return "norgespris_fra_januar"
    return None


def _norgesprisvalg(data: dict[str, Any], user_input: dict[str, Any]) -> dict[str, str]:
    """Oppdater den aktuelle avtaleperioden og bevar tidligere valg."""
    valg = user_input.get(CONF_NORGESPRIS_STARTVALG)
    if valg is None or valg == "behold":
        return {}

    naa = norsk_tid(dt_util.now())
    tidligere = norgespris_start_ved(data, naa)
    if valg not in _norgespris_startalternativer(naa, tidligere is not None):
        return {CONF_NORGESPRIS_STARTVALG: "norgespris_startvalg_ugyldig"}

    aar = norgespris_avtaleaar(naa)
    periode = str(aar)
    avtaler = norgespris_avtaler(data)
    if valg == "av":
        # Avbestilling gjelder hele perioden. La fravær av et valg stå urørt
        # slik at fornyelsesvarselet fortsatt vises når andre felt lagres.
        if periode in avtaler:
            avtaler[periode] = None
    else:
        start: datetime | None
        if valg == "fra_nyttaar":
            start = naa.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        elif valg == "fra_naa":
            start = naa
        else:
            # Datosteget har alt avvist et ugyldig tidspunkt.
            start = norgespris_start_fra_verdi(user_input[CONF_NORGESPRIS_FRA])
        assert start is not None
        avtaler[periode] = start.isoformat()

    data[CONF_NORGESPRIS_AVTALER] = avtaler
    if aar == NORGESPRIS_LEGACY_AAR:
        data[CONF_HAR_NORGESPRIS] = valg != "av"
    return {}


_NORGESPRIS_SKJEMAFELT = (CONF_NORGESPRIS_STARTVALG, CONF_NORGESPRIS_FRA)


class _NorgesprisDatosteg:
    """Felles datosteg for oppsett, innstillinger og rekonfigurering."""

    def _vis_norgespris_start(
        self,
        vis_skjema: Callable[..., config_entries.ConfigFlowResult],
        fortsett: Callable[[dict[str, Any]], Awaitable[config_entries.ConfigFlowResult]],
        data: Mapping[str, Any],
        valg: dict[str, Any],
    ) -> config_entries.ConfigFlowResult:
        self._norgespris_vis_skjema = vis_skjema
        self._norgespris_fortsett = fortsett
        self._norgespris_valg = dict(valg)
        self._norgespris_startforslag = norgespris_start_ved(data, dt_util.now())
        return self._norgespris_tidsskjema(self._norgespris_startforslag)

    def _norgespris_tidsskjema(
        self, start: datetime | None, feil: str | None = None
    ) -> config_entries.ConfigFlowResult:
        forslag = {"suggested_value": start.replace(tzinfo=None).isoformat()} if start else {}
        return self._norgespris_vis_skjema(
            step_id="norgespris_start",
            data_schema=vol.Schema(
                {vol.Required(CONF_NORGESPRIS_FRA, description=forslag): selector.DateTimeSelector()}
            ),
            errors={CONF_NORGESPRIS_FRA: feil} if feil else {},
        )

    async def async_step_norgespris_start(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Vis dato og klokkeslett etter at brukeren valgte dem manuelt."""
        if user_input is None:
            return self._norgespris_tidsskjema(self._norgespris_startforslag)
        start = norgespris_start_fra_verdi(user_input.get(CONF_NORGESPRIS_FRA))
        if feil := _norgespris_startfeil(start, dt_util.now()):
            return self._norgespris_tidsskjema(start or self._norgespris_startforslag, feil)
        return await self._norgespris_fortsett({**self._norgespris_valg, **user_input})


def _ny_entry_data(current: dict[str, Any], user_input: dict[str, Any]) -> dict[str, Any]:
    """Slå skjemaet sammen med det som alt står på entryet.

    Tre ting skjer her som en rett sammenslåing ikke gjør: tømte valgfrie
    entitetsfelt fjernes, tariffmodusen settes ut fra om energiledd-feltet er
    fylt ut, og et bytte av nettselskap tar med seg avgiftssone og sikringstrinn.
    """
    ny: dict[str, Any] = {
        **current,
        **{k: v for k, v in user_input.items() if k not in _NORGESPRIS_SKJEMAFELT},
    }

    for felt in _TOMBARE_FELT:
        if not user_input.get(felt):
            ny.pop(felt, None)

    _sett_tariffmodus(ny, user_input, gammel_dso=current.get(CONF_DSO))
    return ny


@callback
def _lagre_entry_data(hass: HomeAssistant, entry: config_entries.ConfigEntry, data: dict[str, Any]) -> None:
    """Lagre ny entry-data og sørg for at et anlegg som ikke kjører lastes.

    Et lastet anlegg har update-listeneren i __init__.py, som eier reloaden:
    den kjører bare når lagringen faktisk endret noe, og å reloade herfra i
    tillegg er det HA 2026.12 slutter å tillate i flowene.

    Et anlegg som venter i SETUP_RETRY eller står i SETUP_ERROR, har ingen
    listener. Den som retter valget, eller lagrer det samme etter å ha
    fikset en sensor, venter at anlegget kommer i gang nå og ikke etter neste
    tilbakeoppringing eller aldri, så flowen planlegger reloaden selv, endret
    eller ikke. Bare de gjenopprettbare tilstandene, for å laste ut et anlegg
    i noen annen tilstand (mislykket migrering, oppsett eller utlasting som
    pågår) kaster OperationNotAllowed i reload-tasken.

    async_update_entry og async_schedule_reload finnes i HA 2025.1, som er
    minimum i hacs.json; async_update_and_abort kom senere.
    """
    hass.config_entries.async_update_entry(entry, data=data)
    if entry.state is not config_entries.ConfigEntryState.LOADED and entry.state.recoverable:
        hass.config_entries.async_schedule_reload(entry.entry_id)


def _sett_tariffmodus(ny: dict[str, Any], user_input: dict[str, Any], *, gammel_dso: str | None) -> None:
    """Avgjør hvor satsene skal komme fra etter denne lagringen (kontrakt §6).

    Tomt energiledd-felt betyr `catalog`, utfylt betyr `manual`. Det gjelder
    også den som står i `legacy_unconfirmed`: åpner de innstillingene og lagrer
    uten å røre feltet, er svaret «følg katalogen».
    """
    ny_dso = ny.get(CONF_DSO, DEFAULT_DSO)

    if ny_dso == DSO_EGENDEFINERT:
        # Ingen katalog å falle tilbake på, så satsene er alltid brukerens.
        ny[CONF_TARIFFMODUS] = TARIFFMODUS_MANUAL
        return

    if ny_dso != gammel_dso:
        # Et energiledd hører til ett nettselskaps prisliste. Overlever det et
        # bytte, får brukeren BKKs sats med Elvias kapasitetstrinn.
        ny[CONF_TARIFFMODUS] = TARIFFMODUS_CATALOG
        ny.pop(CONF_ENERGILEDD_DAG, None)
        ny.pop(CONF_ENERGILEDD_NATT, None)
        return

    overstyrt = False
    for felt in (CONF_ENERGILEDD_DAG, CONF_ENERGILEDD_NATT):
        if user_input.get(felt) is None:
            ny.pop(felt, None)
        else:
            overstyrt = True
    ny[CONF_TARIFFMODUS] = TARIFFMODUS_MANUAL if overstyrt else TARIFFMODUS_CATALOG


def _apply_dso_derivation(user_input: dict[str, Any], current: dict[str, Any]) -> None:
    """Ta med avgiftssone og satser over til det nye nettselskapet.

    Energileddet re-avledes ikke lenger her: et kjent nettselskap får
    `catalog`-modus av `_sett_tariffmodus`, og da er katalogen satsen. Det som
    trengs her er avgiftssonen, og at Egendefinert får med seg et tall å starte
    fra, siden det er brukerens eget felt og ingen katalog finnes.
    """
    old_dso = current.get(CONF_DSO)
    new_dso = user_input.get(CONF_DSO)
    if new_dso == old_dso:
        return

    if new_dso != DSO_EGENDEFINERT and new_dso in DSO_LIST:
        dso: DSOEntry = DSO_LIST[new_dso]
        user_input[CONF_AVGIFTSSONE] = resolve_avgiftssone(dso)

    if new_dso == DSO_EGENDEFINERT:
        # Bytter man til Egendefinert nå, står satsene med rettet merking i
        # skjemaet, så varselet om den gamle «inkl. avgifter»-teksten er ikke
        # relevant.
        user_input[CONF_EGENDEFINERT_SATSER_BEKREFTET] = True
        # Skjemaet ble tegnet for det gamle nettselskapet, så energiledd-feltet
        # kan stå tomt fordi katalogen gjaldt. Egendefinert har ingen katalog,
        # og et tomt felt ville gitt en sats fra ingensteds. Vi starter der
        # anlegget faktisk lå, og brukeren retter tallet mot sin egen prisliste.
        forrige = DSO_LIST.get(old_dso or "")
        for felt, katalognokkel in (
            (CONF_ENERGILEDD_DAG, "energiledd_dag_eks_mva"),
            (CONF_ENERGILEDD_NATT, "energiledd_natt_eks_mva"),
        ):
            if user_input.get(felt) is not None:
                continue
            arvet = current.get(felt)
            if arvet is None and forrige is not None:
                arvet = forrige[katalognokkel]  # type: ignore[literal-required]
            if arvet is not None:
                user_input[felt] = arvet

    # Et sikringstrinn hører til ett nettselskaps prisliste. Overlever id-en et
    # bytte, ville den enten peke i tomme luften eller, verre, treffe en rad med
    # samme id og helt annen pris. Tømmes med vilje, også ved bytte til
    # Egendefinert, som ikke har sikringstrinn i det hele tatt.
    if finn_sikringstrinn(_sikringsgrunnlag(new_dso) or {}, user_input.get(CONF_SIKRINGSTRINN)) is None:
        user_input[CONF_SIKRINGSTRINN] = None

    # Trinntabellen hører til Egendefinert alene. Feltet står forhåndsutfylt i
    # skjemaet, så nettleseren sender det med også når brukeren bytter til et
    # kjent nettselskap, og da overlevde tabellen på et entry som aldri leser
    # den. Ufarlig i kroner, men kommentaren ved `_TOMBARE_FELT` lovet at den
    # ble borte, og en lagret tabell ingen leser er en felle for neste lesing.
    if new_dso is not None and new_dso != DSO_EGENDEFINERT:
        user_input[CONF_EGENDEFINERT_KAPASITETSTRINN] = None


async def _async_valider_sensorvalg(hass: HomeAssistant, user_input: dict[str, Any]) -> dict[str, str]:
    """Valider sensorverdier og kjente begrensninger ved direkte kilder."""
    errors = _valider_sensorfelt(hass, user_input)
    if await async_er_tibber_periodeteller(hass, user_input.get(CONF_ENERGY_SENSOR)):
        errors[CONF_ENERGY_SENSOR] = "tibber_periodeteller"
    return errors


async def _async_validate_options_input(
    hass: Any,
    user_input: dict[str, Any],
    entry_id: str,
    current_data: Mapping[str, Any],
) -> dict[str, str]:
    """Valider alle fem sensorrollene og at power-sensoren ikke er i bruk.

    Delt mellom options-flowen og reconfigure-steget. Returnerer en error-dict
    (tom hvis alt er gyldig).
    """
    errors: dict[str, str] = _valider_kapasitetstrinn(user_input)
    errors |= await _async_valider_sensorvalg(hass, user_input)

    new_power = user_input.get(CONF_POWER_SENSOR)
    if new_power and new_power != current_data.get(CONF_POWER_SENSOR):
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.entry_id != entry_id and entry.data.get(CONF_POWER_SENSOR) == new_power:
                errors[CONF_POWER_SENSOR] = "already_configured"
                break

    return errors


class NettleieConfigFlow(_NorgesprisDatosteg, config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg, unused-ignore]
    """Handle a config flow for Nettleie."""

    # VERSION 3: spotpris_inkl_mva-felt lagt til. Default False (eks. mva, riktig
    # for HA-core nordpool). Eksisterende konfig migreres også til False; den
    # gamle koden antok inkl. mva, men det var feil. Se incident 004.
    # VERSION 4: entry unique_id gikk fra "{DOMAIN}_{power_sensor}" til entry_id.
    # Det gamle skjemaet brakk ved rename av power-sensoren og bandt
    # duplikatvernet til sensornavnet. entry_id er stabilt og kollisjonsfritt;
    # duplikatvernet er nå en eksplisitt sjekk mot eksisterende entries' data.
    # VERSION 5: `tariffmodus` sier hvor energiledd-satsen kommer fra. Før vant
    # en sats lagret på entryet over dso.py, og oppsettet lagret katalogens sats
    # på alle, så en tariffendring nådde aldri fram. Se kontrakt §6 og §7.
    VERSION: int = CONFIG_ENTRY_VERSION

    def __init__(self) -> None:
        """Initialize the config flow."""
        self._data: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step - select DSO and avgiftssone."""
        errors: dict[str, str] = {}

        if user_input is not None:
            if (
                user_input.get(CONF_NORGESPRIS_STARTVALG) == "velg_tid"
                and CONF_NORGESPRIS_FRA not in user_input
            ):
                return self._vis_norgespris_start(
                    self.async_show_form, self.async_step_user, self._data, user_input
                )
            errors = _norgesprisvalg(self._data, user_input)
            if not errors:
                self._data.update({k: v for k, v in user_input.items() if k not in _NORGESPRIS_SKJEMAFELT})
                return await self.async_step_sensors()

        # Nettselskapet har ikke noe forvalg. Et feil valg gir gale satser uten
        # at noe varsler om det. Etter en feil vises det brukeren alt valgte.
        valgt = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_DSO, description=_uten_forvalg(valgt.get(CONF_DSO))
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=_dso_options(),
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                    vol.Required(
                        CONF_BOLIGTYPE, default=valgt.get(CONF_BOLIGTYPE, BOLIGTYPE_BOLIG)
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=key, label=label)
                                for key, label in BOLIGTYPE_OPTIONS.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                    **_norgespris_felter(self._data),
                }
            ),
            errors=errors,
        )

    async def async_step_sensors(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the sensors step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            power_sensor: Any = user_input[CONF_POWER_SENSOR]

            # Samme validering som options, reconfigure og runtime: en enhet vi
            # ikke kan regne om skal stoppes her, ikke oppdages som et tusen
            # ganger feil tall en måned senere.
            errors = await _async_valider_sensorvalg(self.hass, user_input)

            # For Egendefinert velges sonen først i neste steg.
            dso_id = self._data.get(CONF_DSO)
            if not errors and dso_id and dso_id != DSO_EGENDEFINERT:
                sone = resolve_avgiftssone(DSO_LIST[dso_id])
                if await async_nordpool_mva_konflikt(self.hass, {**user_input, CONF_AVGIFTSSONE: sone}):
                    errors[CONF_SPOTPRIS_INKL_MVA] = "nordpool_mva"

            # Duplikatvern: samme power-sensor skal ikke kunne legges til to
            # ganger. Sammenlign mot eksisterende entries' data, ikke unique_id
            # (som nå er entry_id og dermed alltid unik).
            if not errors:
                for entry in self._async_current_entries():
                    if entry.data.get(CONF_POWER_SENSOR) == power_sensor:
                        errors[CONF_POWER_SENSOR] = "already_configured"
                        break

            if not errors:
                self._data.update(user_input)

                # If custom DSO, go to pricing step (includes avgiftssone)
                if self._data.get(CONF_DSO) == DSO_EGENDEFINERT:
                    return await self.async_step_pricing()

                # Auto-detect avgiftssone from DSO
                dso: DSOEntry = DSO_LIST[self._data[CONF_DSO]]
                self._data[CONF_AVGIFTSSONE] = resolve_avgiftssone(dso)

                # Ingen sats lagres på entryet. Katalogen i dso.py gjelder
                # løpende, så en tariffendring når fram uten at brukeren må
                # gjøre noe. Det er hele poenget med kontrakt §6: før lagret
                # dette steget katalogens sats, og da frøs den for godt.
                self._data[CONF_TARIFFMODUS] = TARIFFMODUS_CATALOG

                # Sikringsbasert fastledd kan ikke måles, og et gjettet trinn
                # ville gitt et plausibelt men feil beløp. Spør nå, i oppsettet,
                # så nye brukere aldri havner i "ikke valgt"-tilstanden.
                if _bruker_sikringstrinn(self._data[CONF_DSO]):
                    return await self.async_step_sikring()

                return self._create_entry()

        # Etter en feil vises det brukeren sendte inn. Ellers ville et forslag
        # brukeren har fjernet eller byttet ut, kommet tilbake i skjemaet.
        verdier = user_input if user_input is not None else await self._async_sensorforslag()

        def forslag(felt: str) -> dict[str, Any]:
            return {"suggested_value": verdier.get(felt)}

        return self.async_show_form(
            step_id="sensors",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_POWER_SENSOR, description=forslag(CONF_POWER_SENSOR)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor",
                            device_class="power",
                        ),
                    ),
                    vol.Required(
                        CONF_SPOT_PRICE_SENSOR, description=forslag(CONF_SPOT_PRICE_SENSOR)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor",
                        ),
                    ),
                    vol.Optional(
                        CONF_SPOTPRIS_INKL_MVA, default=verdier.get(CONF_SPOTPRIS_INKL_MVA, False)
                    ): selector.BooleanSelector(),
                    vol.Optional(
                        CONF_ENERGY_SENSOR, description=forslag(CONF_ENERGY_SENSOR)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor",
                            device_class="energy",
                        ),
                    ),
                    vol.Optional(
                        CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
                        description=forslag(CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR),
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor",
                        ),
                    ),
                    vol.Optional(
                        CONF_EXPORT_POWER_SENSOR, description=forslag(CONF_EXPORT_POWER_SENSOR)
                    ): selector.EntitySelector(
                        selector.EntitySelectorConfig(
                            domain="sensor",
                            device_class="power",
                        ),
                    ),
                }
            ),
            errors=errors,
        )

    async def _async_sensorforslag(self) -> dict[str, str]:
        """Sensorene som kan fylles ut på forhånd for nettselskapet som er valgt."""
        dso_id = self._data.get(CONF_DSO)
        dso = DSO_LIST.get(dso_id) if dso_id and dso_id != DSO_EGENDEFINERT else None
        return await async_foreslaa_sensorer(
            self.hass,
            prisomrade=dso["prisomrade"] if dso else None,
            foerste_anlegg=not self._async_current_entries(),
        )

    async def async_step_sikring(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Velg fastledd-rad for nettselskap som fakturerer etter sikringsstørrelse."""
        dso_id: str = self._data[CONF_DSO]

        if user_input is not None:
            self._data.update(user_input)
            return self._create_entry()

        return self.async_show_form(
            step_id="sikring",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SIKRINGSTRINN, description=_uten_forvalg()): _sikringstrinn_selector(
                        dso_id
                    )
                }
            ),
            description_placeholders={"dso": DSO_LIST[dso_id]["name"]},
        )

    async def async_step_pricing(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Handle the pricing step for custom grid company."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _valider_kapasitetstrinn(user_input)
            # Vis bryteren her bare ved konflikt. Bevar rettelsen dersom
            # brukeren også må rette kapasitetstrinnene før lagring.
            if CONF_SPOTPRIS_INKL_MVA in user_input:
                self._data[CONF_SPOTPRIS_INKL_MVA] = user_input[CONF_SPOTPRIS_INKL_MVA]
            if await async_nordpool_mva_konflikt(self.hass, {**self._data, **user_input}):
                errors[CONF_SPOTPRIS_INKL_MVA] = "nordpool_mva"
            if not errors:
                self._data.update(user_input)
                # Tomt felt betyr «jeg vet ikke», og da skal det ikke ligge en
                # tom streng på entryet som ser ut som et svar.
                if not self._data.get(CONF_EGENDEFINERT_KAPASITETSTRINN):
                    self._data.pop(CONF_EGENDEFINERT_KAPASITETSTRINN, None)
                # Teksten over feltet er rettet, så den som taster nå har fått
                # riktig beskjed og skal ikke møte varselet om feilmerkingen
                # (incident 007).
                self._data[CONF_EGENDEFINERT_SATSER_BEKREFTET] = True
                # Egendefinert har ingen katalog å falle tilbake på; tallene her er
                # brukerens egne og skal aldri overskrives av dso.py.
                self._data[CONF_TARIFFMODUS] = TARIFFMODUS_MANUAL
                return self._create_entry()

        return self.async_show_form(
            step_id="pricing",
            data_schema=vol.Schema(
                {
                    **(
                        {vol.Optional(CONF_SPOTPRIS_INKL_MVA, default=True): selector.BooleanSelector()}
                        if CONF_SPOTPRIS_INKL_MVA in errors
                        else {}
                    ),
                    vol.Required(CONF_AVGIFTSSONE, default=AVGIFTSSONE_STANDARD): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=key, label=label)
                                for key, label in AVGIFTSSONE_OPTIONS.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        ),
                    ),
                    vol.Required(
                        CONF_ENERGILEDD_DAG, default=DEFAULT_ENERGILEDD_DAG
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=2,
                            step="any",
                            unit_of_measurement="NOK/kWh",
                            mode=selector.NumberSelectorMode.BOX,
                        ),
                    ),
                    vol.Required(
                        CONF_ENERGILEDD_NATT, default=DEFAULT_ENERGILEDD_NATT
                    ): selector.NumberSelector(
                        selector.NumberSelectorConfig(
                            min=0,
                            max=2,
                            step="any",
                            unit_of_measurement="NOK/kWh",
                            mode=selector.NumberSelectorMode.BOX,
                        ),
                    ),
                    **_kapasitetstrinn_felt(user_input or {}),
                }
            ),
            errors=errors,
        )

    def _create_entry(self) -> config_entries.ConfigFlowResult:
        """Create the config entry.

        Setter ikke unique_id her: config-flowen kjenner ikke entry_id før
        entryet er opprettet. async_setup_entry setter unique_id = entry_id ved
        første oppstart. Duplikatvern mot samme power-sensor gjøres i
        async_step_sensors (eksplisitt data-sjekk), ikke via unique_id.
        """
        dso_name: str = DSO_LIST[self._data[CONF_DSO]]["name"]
        title: str = f"{DEFAULT_NAME} ({dso_name})"

        return self.async_create_entry(
            title=title,
            data=self._data,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Reconfigure an existing entry via the standard HA entry menu.

        Reuses the same schema, validation and DSO-derivation as the options
        flow, and the same save: see `_lagre_entry_data` for who reloads.
        unique_id is entry_id and stays put regardless of the chosen power sensor.
        """
        entry: config_entries.ConfigEntry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = await _async_validate_options_input(self.hass, user_input, entry.entry_id, entry.data)
            if not errors:
                if (
                    user_input.get(CONF_NORGESPRIS_STARTVALG) == "velg_tid"
                    and CONF_NORGESPRIS_FRA not in user_input
                ):
                    return self._vis_norgespris_start(
                        self.async_show_form, self.async_step_reconfigure, dict(entry.data), user_input
                    )
                _apply_dso_derivation(user_input, dict(entry.data))
                data = _ny_entry_data(dict(entry.data), user_input)
                errors = _norgesprisvalg(data, user_input)
                if await async_nordpool_mva_konflikt(self.hass, data):
                    errors[CONF_SPOTPRIS_INKL_MVA] = "nordpool_mva"
                if not errors:
                    _lagre_entry_data(self.hass, entry, data)
                    return self.async_abort(reason="reconfigure_successful")

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_config_data_schema(entry.data),
            errors=errors,
            description_placeholders=_tariffhint(dict(entry.data)),
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> NettleieOptionsFlow:
        """Create the options flow."""
        return NettleieOptionsFlow()


class NettleieOptionsFlow(_NorgesprisDatosteg, config_entries.OptionsFlow):
    """Handle options flow for Nettleie."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}
        current: Mapping[str, Any] = self.config_entry.data

        if user_input is not None:
            errors = await _async_validate_options_input(
                self.hass, user_input, self.config_entry.entry_id, current
            )
            if not errors:
                if (
                    user_input.get(CONF_NORGESPRIS_STARTVALG) == "velg_tid"
                    and CONF_NORGESPRIS_FRA not in user_input
                ):
                    return self._vis_norgespris_start(
                        self.async_show_form, self.async_step_init, current, user_input
                    )
                _apply_dso_derivation(user_input, dict(current))

                # unique_id er entry_id (stabil) og skal ikke røres når power-
                # sensoren endres. Duplikatvern håndteres av
                # _validate_options_input over.
                data = _ny_entry_data(dict(current), user_input)
                errors = _norgesprisvalg(data, user_input)
                if await async_nordpool_mva_konflikt(self.hass, data):
                    errors[CONF_SPOTPRIS_INKL_MVA] = "nordpool_mva"
                if not errors:
                    _lagre_entry_data(self.hass, self.config_entry, data)
                    return self.async_create_entry(title="", data={})

        return self.async_show_form(
            step_id="init",
            data_schema=_config_data_schema(current),
            errors=errors,
            description_placeholders=_tariffhint(dict(current)),
        )
