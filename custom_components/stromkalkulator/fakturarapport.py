"""Fakturaverifiserings-rapporten for forrige måned.

Rapporten bygges av coordinatorens data-dict og entryets valg, uten Home
Assistant, så den kan prøves tekst for tekst. Brukeren limer den inn i et
offentlig issue. Derfor leser modulen bare felt som er trygge å dele, og aldri
entity-id-er, entry_id, kildeidentitet eller navn brukeren har gitt anlegget.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Final

from .const import (
    AVGIFTSSONE_STANDARD,
    BOLIGTYPE_BOLIG,
    BOLIGTYPE_FRITIDSBOLIG,
    BOLIGTYPE_OPTIONS,
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_EGENDEFINERT_KAPASITETSTRINN,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_HAR_NORGESPRIS,
    CONF_SPOTPRIS_INKL_MVA,
    DEFAULT_DSO,
    DSO_EGENDEFINERT,
    TARIFFMODUS_CATALOG,
    TARIFFMODUS_LEGACY,
    TARIFFMODUS_MANUAL,
    les_tariffmodus,
)
from .dso import (
    DSO_LIST,
    FASTLEDD_FEM_VEKTET_AR,
    FASTLEDD_MND_MAX,
    FASTLEDD_OV_TREFASE,
    FASTLEDD_TRE_DOGNMAX_MND,
    FASTLEDD_UKJENT,
    parse_kapasitetstrinn,
)
from .norgespris_avtale import OSLO, norgespris_start_ved

if TYPE_CHECKING:
    from collections.abc import Mapping

# Seksjonene i rekkefølgen de står i rapporten. De er konstanter så
# veiledningen og issue-malen kan holdes mot de samme overskriftene i en test.
OVERSKRIFT_OPPSETT: Final = "Oppsett"
OVERSKRIFT_FORBRUK: Final = "Forbruk"
OVERSKRIFT_EFFEKTTOPPER: Final = "Effekttopper"
OVERSKRIFT_SATSER: Final = "Satser brukt"
OVERSKRIFT_BEREGNET_OG_FAKTURA: Final = "Beregnet og faktura"
OVERSKRIFT_DATAKVALITET: Final = "Datakvalitet"
OVERSKRIFT_KONKLUSJON: Final = "Konklusjon"
OVERSKRIFT_KREDITERING: Final = "Kreditering"
SEKSJONSOVERSKRIFTER: Final[tuple[str, ...]] = (
    OVERSKRIFT_OPPSETT,
    OVERSKRIFT_FORBRUK,
    OVERSKRIFT_EFFEKTTOPPER,
    OVERSKRIFT_SATSER,
    OVERSKRIFT_BEREGNET_OG_FAKTURA,
    OVERSKRIFT_DATAKVALITET,
    OVERSKRIFT_KONKLUSJON,
    OVERSKRIFT_KREDITERING,
)

RAPPORTTITTEL: Final = "Fakturaverifiserings-rapport"
UKJENT_MAANED: Final = "(forrige måned ikke tilgjengelig)"

# Måneder lukket av en versjon uten verifiseringsgrunnlaget har None i feltene.
# Det skal stå i klartekst, ikke som tomme celler eller som null.
IKKE_ARKIVERT: Final = (
    "Ikke arkivert for denne måneden. Måneden ble lukket av en eldre versjon av integrasjonen, "
    "som ikke lagret dette grunnlaget."
)
INGEN_MAANED: Final = (
    "Ingen måned er lukket ennå. Rapporten fylles ut etter første månedsskifte med integrasjonen i drift."
)
UKJENT_FASTLEDD: Final = (
    "ukjent: mangler kildebekreftet trinn eller sikringsvalg for måneden, så fastleddet er ikke regnet"
)
UKJENTE_KRONER: Final = "ukjent: arkivet er fra en eldre versjon uten bokførte kroner"

PERSONVERN: Final = (
    "Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. "
    "Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. "
    "Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID."
)

_METODETEKST: Final[dict[str, str]] = {
    FASTLEDD_TRE_DOGNMAX_MND: "snitt av de tre høyeste døgnmaksene i måneden",
    FASTLEDD_MND_MAX: "månedens høyeste time",
    FASTLEDD_OV_TREFASE: "sikringsstørrelse, valgt rad i nettselskapets prisliste",
    FASTLEDD_FEM_VEKTET_AR: (
        "grunnbeløp pluss sats per kW, av snittet av de fem høyeste sesongvektede ukestoppene siste tolv måneder"
    ),
    FASTLEDD_UKJENT: (
        "ikke publisert av nettselskapet, regnet som snitt av de tre høyeste døgnmaksene og ikke bekreftet"
    ),
}

_TOPPOVERSKRIFT: Final[dict[str, str]] = {
    FASTLEDD_TRE_DOGNMAX_MND: "Tre høyeste døgnmakser",
    FASTLEDD_UKJENT: "Tre høyeste døgnmakser",
    FASTLEDD_MND_MAX: "Månedens høyeste time",
    FASTLEDD_FEM_VEKTET_AR: "Fem høyeste vektede ukestopper, siste tolv måneder",
}

_GRUNNLAGSTEKST: Final[dict[str, str]] = {
    FASTLEDD_TRE_DOGNMAX_MND: "snitt av de tre",
    FASTLEDD_UKJENT: "snitt av de tre",
    FASTLEDD_MND_MAX: "høyeste time",
    FASTLEDD_FEM_VEKTET_AR: "snitt av de fem vektede",
}

_TARIFFMODUSTEKST: Final[dict[str, str]] = {
    TARIFFMODUS_CATALOG: "nettselskapets prisliste",
    TARIFFMODUS_MANUAL: "egne satser",
    TARIFFMODUS_LEGACY: "nettselskapets prisliste, en eldre lagret egen sats venter på at du velger",
}


def lag_fakturarapport(data: Mapping[str, Any] | None, entry_data: Mapping[str, Any], versjon: str) -> str:
    """Hele varselteksten: overskrift, instruks og rapporten i en kodeblokk."""
    data = data or {}
    maaned = data.get("previous_month_name") or UKJENT_MAANED
    rapport = _Rapport(data, entry_data, versjon)
    # Kodeblokken gjør at kopiering fra varselet gir rå markdown og ikke
    # renderet HTML. ~~~ kolliderer ikke med ``` om noen limer inn kode.
    return (
        f"**Fakturaverifisering for {maaned}**\n\n"
        "Marker alt i feltet under, kopier, og lim inn i et nytt issue.\n\n"
        "~~~markdown\n"
        f"{rapport.tekst()}\n"
        "~~~\n"
    )


def sum_nettleie(data: Mapping[str, Any]) -> float | None:
    """Summen av nettleielinjene slik rapporten viser dem, rundet til øre.

    Hver linje rundes før summen, så summen i tabellen er summen av tallene
    som står over den. None når fastleddet eller kronene er ukjent.
    """
    linjer = _nettleielinjer(data)
    if any(belop is None for belop in linjer.values()):
        return None
    return round(sum(belop for belop in linjer.values() if belop is not None), 2)


def _nettleielinjer(data: Mapping[str, Any]) -> dict[str, float | None]:
    kroner_kjent = _kroner_kjent(data)
    fastledd = data.get("previous_month_kapasitetsledd", 0)
    return {
        "energiledd_dag": _kr(data, "previous_month_energiledd_dag_kr") if kroner_kjent else None,
        "energiledd_natt": _kr(data, "previous_month_energiledd_natt_kr") if kroner_kjent else None,
        "avgifter": _kr(data, "previous_month_avgifter_kr") if kroner_kjent else None,
        "fastledd": round(float(fastledd), 2) if isinstance(fastledd, int | float) else None,
    }


def _kroner_kjent(data: Mapping[str, Any]) -> bool:
    # Samme regel som Forrige måned-sensoren: et arkiv uten bokførte kroner
    # kan ikke rekonstrueres fra kWh ganger siste sats.
    return not data.get("previous_month_name") or data.get("previous_month_bokforte_kroner", False) is True


def _kr(data: Mapping[str, Any], nokkel: str) -> float:
    verdi = data.get(nokkel)
    return round(float(verdi), 2) if isinstance(verdi, int | float) else 0.0


def _tall(verdi: float, desimaler: int) -> str:
    """Norsk desimalkomma, som på fakturaen."""
    # Null strømstøtte står med minus foran (-0,0), og «-0,00» ser ut som et fradrag.
    if round(verdi, desimaler) == 0:
        verdi = 0.0
    return f"{verdi:.{desimaler}f}".replace(".", ",")


def _ore(nok_per_kwh: float) -> str:
    return _tall(nok_per_kwh * 100, 3)


def _dato(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def _forrige_maaned(data: Mapping[str, Any]) -> tuple[datetime, datetime] | None:
    """Start og slutt for måneden rapporten gjelder, i norsk tid."""
    navaerende = data.get("current_month")
    if not isinstance(navaerende, str):
        return None
    try:
        slutt = datetime.fromisoformat(f"{navaerende}-01").replace(tzinfo=OSLO)
    except ValueError:
        return None
    start = (slutt - timedelta(days=1)).replace(day=1)
    return start, slutt


class _Rapport:
    """Rapportens seksjoner. Hver metode gir én seksjon."""

    def __init__(self, data: Mapping[str, Any], entry_data: Mapping[str, Any], versjon: str) -> None:
        self.data = data
        self.entry_data = entry_data
        self.versjon = versjon
        self.dso_id = entry_data.get(CONF_DSO, DEFAULT_DSO)
        self.dso = DSO_LIST.get(self.dso_id, DSO_LIST[DEFAULT_DSO])
        self.metode: str | None = data.get("previous_month_fastledd_metode")
        self.satser: Mapping[str, Any] | None = data.get("previous_month_satser")
        self.har_norgespris = bool(
            data.get("previous_month_har_norgespris", entry_data.get(CONF_HAR_NORGESPRIS, False))
        )
        self.boligtype = entry_data.get(CONF_BOLIGTYPE, BOLIGTYPE_BOLIG)
        self.norgespris_fra = self._norgespris_fra_i_maaneden()
        # Uten lukket måned er det ingenting å arkivere, og «eldre versjon»
        # ville vært feil forklaring på en ny installasjon.
        self.mangler = IKKE_ARKIVERT if data.get("previous_month_name") else INGEN_MAANED

    def tekst(self) -> str:
        seksjoner = (
            (OVERSKRIFT_OPPSETT, self._oppsett()),
            (OVERSKRIFT_FORBRUK, self._forbruk()),
            (OVERSKRIFT_EFFEKTTOPPER, self._effekttopper()),
            (OVERSKRIFT_SATSER, self._satser()),
            (OVERSKRIFT_BEREGNET_OG_FAKTURA, self._beregnet_og_faktura()),
            (OVERSKRIFT_DATAKVALITET, self._datakvalitet()),
            (OVERSKRIFT_KONKLUSJON, self._konklusjon()),
            (OVERSKRIFT_KREDITERING, "Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)"),
        )
        deler = [f"## {overskrift}\n\n{innhold}" for overskrift, innhold in seksjoner]
        return "\n\n".join(deler) + f"\n\n---\n\n{PERSONVERN}"

    # -- Oppsett ------------------------------------------------------------

    def _norgespris_fra_i_maaneden(self) -> datetime | None:
        """Starttidspunktet når Norgespris begynte inne i måneden, ellers None."""
        periode = _forrige_maaned(self.data)
        if periode is None or not self.har_norgespris:
            return None
        start, slutt = periode
        avtalestart = norgespris_start_ved(self.entry_data, slutt - timedelta(microseconds=1))
        if avtalestart is not None and start < avtalestart < slutt:
            return avtalestart
        return None

    def _avtale(self) -> str:
        if self.norgespris_fra is not None:
            return (
                f"byttet i måneden: spotpris med strømstøtte til {self.norgespris_fra.strftime('%d.%m.%Y')}, "
                "Norgespris fra da"
            )
        if self.har_norgespris:
            return "Norgespris"
        if self.boligtype == BOLIGTYPE_FRITIDSBOLIG:
            return "spotpris, uten strømstøtte (fritidsbolig)"
        return "spotpris med strømstøtte"

    def _tariffmodus(self) -> str:
        modus = self.satser["tariffmodus"] if self.satser else les_tariffmodus(self.entry_data)
        tekst = _TARIFFMODUSTEKST.get(modus, str(modus))
        if modus == TARIFFMODUS_MANUAL and self.dso.get("energiledd_perioder"):
            tekst += ", men nettselskapets sesongsatser gjelder"
        return tekst

    def _fastleddmetode(self) -> str:
        if self.metode is None:
            return (
                "ikke arkivert for måneden"
                if self.data.get("previous_month_name")
                else "ingen måned er lukket ennå"
            )
        return f"{_METODETEKST.get(self.metode, self.metode)} (`{self.metode}`)"

    def _oppsett(self) -> str:
        avgiftssone = self.entry_data.get(CONF_AVGIFTSSONE, AVGIFTSSONE_STANDARD)
        spot = "inkl. mva" if self.entry_data.get(CONF_SPOTPRIS_INKL_MVA, False) else "eks. mva"
        linjer = [
            f"- **Nettselskap:** {self.dso['name']}",
            f"- **Prisområde:** {self._prisomrade()}",
            f"- **Avgiftssone:** {avgiftssone}",
            f"- **Boligtype:** {BOLIGTYPE_OPTIONS.get(self.boligtype, self.boligtype)}",
            f"- **Avtale i måneden:** {self._avtale()}",
            f"- **Energiledd fra:** {self._tariffmodus()}",
            f"- **Fastledd-metode:** {self._fastleddmetode()}",
        ]
        if self.metode == FASTLEDD_OV_TREFASE:
            linjer.append(f"- **Sikringsrad:** {self._sikringsrad()}")
        if self.dso_id == DSO_EGENDEFINERT:
            linjer.extend(self._egendefinert())
        linjer += [
            f"- **Periode:** {self.data.get('previous_month_name') or UKJENT_MAANED}",
            f"- **Integrasjonsversjon:** {self.versjon}",
            f"- **Spotpris fra sensoren:** {spot}",
        ]
        return "\n".join(linjer)

    def _prisomrade(self) -> str:
        # Egendefinert har en plassholder i katalogen, ikke brukerens område.
        if self.dso_id == DSO_EGENDEFINERT:
            return "ikke kjent for Egendefinert"
        return str(self.dso["prisomrade"])

    def _sikringsrad(self) -> str:
        rad = self.data.get("previous_month_sikringstrinn")
        if not rad:
            return "ikke valgt, så fastleddet er ukjent"
        return f"rad {rad['nummer']}, {rad['label']} ({_tall(float(rad['kr_mnd']), 2)} kr/mnd)"

    def _egendefinert(self) -> list[str]:
        """Brukerens egne satser og trinn, slik de står i oppsettet nå."""
        satser = []
        for navn, nokkel in (("dag", CONF_ENERGILEDD_DAG), ("natt/helg", CONF_ENERGILEDD_NATT)):
            verdi = self.entry_data.get(nokkel)
            satser.append(
                f"{navn} {_ore(float(verdi))} øre/kWh"
                if isinstance(verdi, int | float)
                else f"{navn} ikke satt"
            )
        try:
            trinn = parse_kapasitetstrinn(str(self.entry_data.get(CONF_EGENDEFINERT_KAPASITETSTRINN) or ""))
        except ValueError:
            trinn = []
        if trinn:
            trinntekst = ", ".join(
                f"til {f'{grense:g}'.replace('.', ',')} kW: {_tall(pris, 2)} kr" for grense, pris in trinn
            )
        else:
            trinntekst = "ikke fylt inn, så fastleddet er ukjent"
        return [
            f"- **Egne energiledd uten mva og avgifter:** {', '.join(satser)}",
            f"- **Egne kapasitetstrinn (kr/mnd):** {trinntekst}",
        ]

    # -- Forbruk ------------------------------------------------------------

    def _kwh(self, nokkel: str) -> str:
        verdi = self.data.get(nokkel)
        return _tall(float(verdi) if isinstance(verdi, int | float) else 0.0, 3)

    def _forbruk(self) -> str:
        return (
            "| Kategori | kWh |\n"
            "| --- | ---: |\n"
            f"| Dag | {self._kwh('previous_month_consumption_dag_kwh')} |\n"
            f"| Natt/helg | {self._kwh('previous_month_consumption_natt_kwh')} |\n"
            f"| **Totalt** | **{self._kwh('previous_month_consumption_total_kwh')}** |"
        )

    # -- Effekttopper -------------------------------------------------------

    def _effekttopper(self) -> str:
        trinn = self.data.get("previous_month_kapasitetstrinn")
        if self.metode is None:
            # Trinnet arkiveres også av eldre versjoner, så det kan stå.
            return f"{self.mangler}\n\n- **Trinn:** {trinn}" if trinn else self.mangler
        if self.metode == FASTLEDD_OV_TREFASE:
            return (
                f"Fastleddet følger sikringsstørrelsen, ikke målt effekt. Sikringsrad: {self._sikringsrad()}."
            )
        topper: list[Mapping[str, Any]] = self.data.get("previous_month_toppgrunnlag") or []
        if not topper:
            # Coordinatoren arkiverer 0,0 kW når måneden ikke har målinger.
            # Det er fravær av grunnlag, ikke en målt effekt på null.
            return "Ingen målinger i måneden, så det finnes ingen topper og ikke noe effektgrunnlag."
        vektet = self.metode == FASTLEDD_FEM_VEKTET_AR
        rader = [
            "| Dato | Time | kW |" + (" Vektet kW |" if vektet else ""),
            "| --- | --- | ---: |" + (" ---: |" if vektet else ""),
        ]
        for topp in topper:
            time = topp.get("time")
            timetekst = f"kl. {time:02d}-{(time + 1):02d}" if isinstance(time, int) else "ukjent"
            rad = f"| {_dato(topp['dato'])} | {timetekst} | {_tall(float(topp['kw']), 3)} |"
            if vektet:
                rad += f" {_tall(float(topp['vektet_kw']), 3)} |"
            rader.append(rad)
        linjer = [f"### {_TOPPOVERSKRIFT.get(self.metode, 'Topper')}", "", *rader, ""]
        grunnlag = self.data.get("previous_month_fastledd_grunnlag_kw")
        if isinstance(grunnlag, int | float):
            linjer.append(
                f"- **Effektgrunnlag:** {_tall(float(grunnlag), 3)} kW "
                f"({_GRUNNLAGSTEKST.get(self.metode, 'etter metoden')})"
            )
        linjer.append(f"- **Trinn:** {trinn or 'ikke tilgjengelig'}")
        if vektet:
            linjer.append("- Ukestoppene er fra de siste tolv månedene, så datoene kan ligge før måneden.")
        return "\n".join(linjer)

    # -- Satser -------------------------------------------------------------

    def _satser(self) -> str:
        if not self.satser:
            return self.mangler
        s = self.satser
        mva = float(s["mva_sats"])
        avgifter_kjent = self.data.get("previous_month_avgifter_sats_kjent", True) is not False
        stotte_kjent = self.data.get("previous_month_stromstotte_sats_kjent", True) is not False
        avgiftsmerknad = "" if avgifter_kjent else "ikke bekreftet for året"

        def rad(navn: str, eks: float | None, merknad: str = "") -> str:
            verdier = (
                "ikke vedtatt | ikke vedtatt" if eks is None else f"{_ore(eks)} | {_ore(eks * (1 + mva))}"
            )
            return f"| {navn} | {verdier} | {merknad} |" if merknad else f"| {navn} | {verdier} | |"

        dag, natt = float(s["energiledd_dag_eks_mva"]), float(s["energiledd_natt_eks_mva"])
        avgift = float(s["forbruksavgift_eks_mva"]) + float(s["enova_eks_mva"])
        norgespris = s.get("norgespris_eks_mva")
        rader = [
            "| Sats (øre/kWh) | Uten mva | Med mva | Merknad |",
            "| --- | ---: | ---: | --- |",
            rad("Energiledd dag, uten avgifter", dag),
            rad("Energiledd natt/helg, uten avgifter", natt),
            rad("Forbruksavgift", float(s["forbruksavgift_eks_mva"]), avgiftsmerknad),
            rad("Enova-avgift", float(s["enova_eks_mva"]), avgiftsmerknad),
            rad("Energiledd dag med avgifter", dag + avgift, avgiftsmerknad),
            rad("Energiledd natt/helg med avgifter", natt + avgift, avgiftsmerknad),
            rad(
                "Strømstøtteterskel",
                float(s["stromstotte_terskel_eks_mva"]),
                "" if stotte_kjent else "ikke bekreftet for året",
            ),
            rad("Norgespris", float(norgespris) if isinstance(norgespris, int | float) else None),
        ]
        mvatekst = f"- **Mva:** {_tall(mva * 100, 0)} %" + (
            "" if avgifter_kjent else ", ikke bekreftet for året"
        )
        merknader = [
            mvatekst,
            "- Satsene er de som gjaldt ved månedens slutt.",
        ]
        if not avgifter_kjent or not stotte_kjent:
            merknader.append(
                "- «Ikke bekreftet for året» betyr at årets sats ikke var lagt inn, og at siste kjente sats er brukt."
            )
        if s.get("sats_byttet"):
            merknader.append(
                "- Minst én sats byttet i løpet av måneden, så fakturaen kan ha to linjer for samme ledd."
            )
        # Energileddet arkiveres slik prislisten sto ved månedsskiftet, mens
        # kronene er bokført time for time. Å regne kroner av satsen ville
        # skjult nettopp avviket en fakturakontroll skal finne.
        merknader.append(
            "- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, "
            "og er ikke regnet ut fra satsene over."
        )
        return "\n".join([*rader, "", *merknader])

    # -- Beregnet og faktura -----------------------------------------------

    def _beregnet_og_faktura(self) -> str:
        linjer = _nettleielinjer(self.data)

        def belop(verdi: float | None, ukjent: str) -> str:
            return _tall(verdi, 2) if verdi is not None else ukjent

        sum_ = sum_nettleie(self.data)
        if sum_ is not None:
            sumtekst = f"**{_tall(sum_, 2)}**"
        elif linjer["fastledd"] is None:
            sumtekst = "ukjent: fastleddet er ikke regnet"
        else:
            sumtekst = UKJENTE_KRONER
        rader = [
            "| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |",
            "| --- | ---: | ---: | --- |",
            f"| Energiledd dag, {self._kwh('previous_month_consumption_dag_kwh')} kWh | "
            f"{belop(linjer['energiledd_dag'], UKJENTE_KRONER)} | | |",
            f"| Energiledd natt/helg, {self._kwh('previous_month_consumption_natt_kwh')} kWh | "
            f"{belop(linjer['energiledd_natt'], UKJENTE_KRONER)} | | |",
            f"| Forbruksavgift og Enova-avgift | {belop(linjer['avgifter'], UKJENTE_KRONER)} | | |",
            f"| Fastledd (kapasitetsledd) | {belop(linjer['fastledd'], UKJENT_FASTLEDD)} | | |",
            f"| **Sum nettleie** | {sumtekst} | | |",
            *self._stotterader(),
        ]
        merknader = [
            "Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. "
            "Fyll inn fakturaens beløp og sats i de tomme kolonnene.",
            # Fakturaene deler nettleien ulikt opp: BKK har avgiftene på to
            # linjer, Elvia har dem inne i energileddet.
            "Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. "
            "Er avgiftene bakt inn i energileddet, sammenligner du summen av de tre første linjene "
            "med fakturaens energiledd for dag og natt til sammen.",
        ]
        if self.har_norgespris:
            merknader.append(
                "Norgespris-kompensasjonen er (Norgespris - spotpris) ganger kWh, med samme fortegn som på BKKs faktura."
            )
        return "\n".join(rader) + "\n\n" + "\n\n".join(merknader)

    def _stotterader(self) -> list[str]:
        rader = []
        spot_i_maaneden = not self.har_norgespris or self.norgespris_fra is not None
        if spot_i_maaneden:
            stotte = self.data.get("previous_month_stromstotte_kr")
            if not _kroner_kjent(self.data):
                tekst = UKJENTE_KRONER
            else:
                # Fakturaen trekker støtten fra, så den står med minus.
                tekst = _tall(-float(stotte) if isinstance(stotte, int | float) else 0.0, 2)
            rader.append(f"| Strømstøtte | {tekst} | | |")
        if self.har_norgespris:
            komp = self.data.get("previous_month_norgespris_compensation_kr")
            if self.data.get("previous_month_norgespris_sats_kjent", True) is False:
                tekst = "ukjent: mangler vedtatt Norgespris-sats"
            elif isinstance(komp, int | float):
                tekst = _tall(float(komp), 2)
            else:
                tekst = "ukjent"
            rader.append(f"| Norgespris-kompensasjon | {tekst} | | |")
        return rader

    # -- Datakvalitet -------------------------------------------------------

    def _datakvalitet(self) -> str:
        kvalitet: Mapping[str, Any] | None = self.data.get("previous_month_datakvalitet")
        rader: list[str] = []
        if kvalitet:
            ufullstendig = (
                "ja, måneden krysset en oppgradering og mangler timehistorikk"
                if kvalitet["avregning_ufullstendig"]
                else "nei"
            )
            rader = [
                "| Kontroll | Verdi |",
                "| --- | --- |",
                f"| Timer bokført | {kvalitet['bokforte_intervaller']} av {kvalitet['timer_i_maaneden']} |",
                f"| kWh uten pris | {_tall(float(kvalitet['kwh_uten_pris']), 3)} |",
                f"| kWh med delvis pris | {_tall(float(kvalitet['kwh_delvis_pris']), 3)} |",
                f"| Avvist kWh (sprang, målerbytte, duplikat) | {_tall(float(kvalitet['avvist_kwh']), 3)} |",
                f"| Ufullstendig avregning | {ufullstendig} |",
            ]
        uten_sats = self.data.get("previous_month_kwh_uten_norgespris_sats")
        if self.har_norgespris and isinstance(uten_sats, int | float) and uten_sats > 0:
            rader.append(f"| kWh uten vedtatt Norgespris-sats | {_tall(float(uten_sats), 3)} |")
        januar = self._januargrunnlag()
        if januar:
            rader.append(januar)
        if not kvalitet:
            tekst = self.mangler
            if rader:
                tekst += "\n\n| Kontroll | Verdi |\n| --- | --- |\n" + "\n".join(rader)
            return tekst
        return "\n".join(rader)

    def _januargrunnlag(self) -> str | None:
        """Hvor mye av januar Norgespris-omregningen manglet, vist når rapporten gjelder januar."""
        grunnlag = self.data.get("norgespris_januargrunnlag")
        maaned = self.data.get("current_month")
        if not (isinstance(maaned, str) and maaned.endswith("-02") and isinstance(grunnlag, dict)):
            return None
        return (
            f"| Januargrunnlag | {grunnlag['mangler_timer']} timer uten målegrunnlag, "
            f"{_tall(float(grunnlag['kwh_uten_spotpris']), 3)} kWh uten spotpris, "
            f"{_tall(float(grunnlag['kwh_delvis_spotpris']), 3)} kWh med delvis spotpris, "
            f"{_tall(float(grunnlag['kwh_estimert']), 3)} kWh estimert |"
        )

    # -- Konklusjon ---------------------------------------------------------

    @staticmethod
    def _konklusjon() -> str:
        return (
            "- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)\n"
            "- [ ] Avvik som bør undersøkes:"
        )
