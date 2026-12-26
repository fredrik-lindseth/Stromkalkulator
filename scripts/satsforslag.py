#!/usr/bin/env python3
"""Gjør avvikene mot fri-nettleie om til forslag til nye tall i dso.py.

Vakten i `sjekk_mot_fri_nettleie.py` sier at noe avviker. Dette scriptet sier
hvilke felt som må endres, fra hva til hva, og alt en kontrollør trenger for å
etterprøve det mot nettselskapets prisliste: fri-nettleies råverdi, om tallet
er regnet om, tariffens gyldighet, kildene fri-nettleie oppgir og commit-SHA-en
filene ble lest fra. Scriptet skriver ikke til dso.py.

Inndata er en mappe med `<slug>.yml` fra fri-nettleie, for eksempel
`tariffer/` i en klone. Commit-SHA-en gis med `--sha`, eller står i første
linje av hver fil:

    # Kilde: kraftsystemet/fri-nettleie tariffer/<slug>.yml @ <sha>, CC BY 4.0

fri-nettleie er ekstern inndata, og forslagene skal en dag skrives inn i kode.
Derfor kontrolleres hver fil før den brukes: tall innenfor rimelige grenser,
datoer på formen ÅÅÅÅ-MM-DD, slug og commit-SHA etter strenge mønstre, og
kilder som rene http(s)-adresser. En fil som ikke består, gir ingen forslag,
bare en linje under `ufullstendig`. Meldingene gjengir aldri tekst fra filen.

Bare udempede avvik blir forslag. Et avvik som ikke kan uttrykkes som nye tall
i felt vi alt har (metodebytte, et trinn fri-nettleie mangler), står under
`ikke_forslag`. Har metoden byttet, foreslås heller ikke fastleddet, fordi
prisene da hører til en annen modell. Oppgir fri-nettleie ingen metode, står
fastleddet under `ufullstendig` av samme grunn.

Fastledd regnes eksakt fra kr/år eks. mva til kr/mnd inkl. mva og rundes én
gang, til øre med halvparten opp. Er dagens tall det eksakte tallet rundet til
sin egen presisjon (hele kroner, tiøre eller øre), er forskjellen avrunding og
blir ikke et forslag. Har forslaget øre der katalogen har hele kroner eller
tiøre, står det en merknad på feltet: katalogen er avrundet, og det er
nettselskapets prisliste som avgjør hvordan beløpet skal stå.

Hvert forslag sier hvilken av våre tariffer feltene står i (`tariff_sti`, tom
for toppnivået) og om det er en ny versjon eller en retting (`endring`).
Begynner perioden hos fri-nettleie etter vår siste tariffversjon, og ikke før
første dag i måneden før sammenligningsdatoen, er det en ny tariff som skal
inn som ny versjon fra `gyldig_fra`. Feltene viser da hva som er endret fra
tariffen som gjelder dagen før, og resten føres videre. Ellers er det en
retting av tall i tariffen stien peker på. Kommende tariffer fri-nettleie har
lagt inn før de gjelder, blir dermed forslag med en gang.

Har fri-nettleie et annet dagvindu enn vårt, har forslaget `tidsregel`:
timene slik fri-nettleie skriver dem, dag_start_time og dag_slutt_time de
tilsvarer, og helg_som_natt når dagene i unntaket kan oversettes entydig.
Kan de ikke det, er helg_som_natt null og `forklaring` sier hvorfor, så
ingen gjetter. Vinduet er alltid med som felt, også når feltet ikke står i
dso.py ennå (`gammel_er_standard`), og helg_som_natt er med som felt når den
er entydig og skiller seg fra vår. Ellers er `tidsregel` null.

Et nettselskap der forslaget ikke kan lages, for eksempel fordi en sti ikke
treffer tallet vakten leste, står under `ufullstendig` med grunnen, og de
andre behandles som vanlig.

Utdata er deterministisk: samme filer, samme dato og samme katalog gir
byte-lik JSON. Exit-koden er 2 når noe står under `ufullstendig`,
`avviste_filer` eller `ugyldige_filnavn`, ellers 0, også når det er forslag.

Bruk:
    python scripts/satsforslag.py --mappe fri-nettleie/tariffer --sha <sha>
    python scripts/satsforslag.py --mappe tests/fixtures/fri_nettleie/utsnitt --dato 2027-01-15 --json-ut ut.json

Data fra https://github.com/kraftsystemet/fri-nettleie/ (CC BY 4.0).
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import sjekk_mot_fri_nettleie as sjekk
import yaml

# sjekk_mot_fri_nettleie har alt registrert const.py som `_sk.const`.
_const = importlib.import_module("_sk.const")
get_mva_sats_ved = _const.get_mva_sats_ved

SLUG_MONSTER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SLUG_MAKS = 64
SHA_MONSTER = re.compile(r"[0-9a-f]{40}")
DATO_MONSTER = re.compile(r"\d{4}-\d{2}-\d{2}")
KILDELINJE = re.compile(
    r"# Kilde: kraftsystemet/fri-nettleie tariffer/(?P<slug>[a-z0-9-]+)\.yml @ (?P<sha>[0-9a-f]{40}), CC BY 4\.0"
)
# Ingen @, mellomrom, anførselstegn eller vinkelparenteser: kildene skal kunne
# stå i en PR-tekst uten å nevne noen eller lage markup.
URL_MONSTER = re.compile(
    r"https?://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~%/+,;=:()-]*)?(?:\?[A-Za-z0-9._~%/+,;=:&()-]*)?"
    r"(?:#[A-Za-z0-9._~%/-]*)?"
)
URL_MAKS = 300
METODE_MONSTER = re.compile(r"[A-ZÆØÅ_]+")
# Verdiene skjemaet til fri-nettleie (tariff.cue, #Dag) tillater.
DAGER = frozenset(
    {
        "mandag",
        "tirsdag",
        "onsdag",
        "torsdag",
        "fredag",
        "lørdag",
        "søndag",
        "ukedag",
        "helg",
        "helligdager",
        "fridag",
        "virkedag",
        "alle",
    }
)
KUNDEGRUPPE_MONSTER = re.compile(r"[a-zæøå_]+")

# Grensene er vide nok for alt fri-nettleie har i dag og trange nok til at et
# tall som er hundre ganger for stort, stopper her. Ved commit 42d18e8 var
# laveste energiledd -2 øre (KE Nett natt), høyeste 39,68 øre, dyreste
# fastleddstrinn 355 075 kr/år og høyeste terskel 500 kW.
ENERGILEDD_ORE = (-50.0, 150.0)
FASTLEDD_KR_AAR = (0.0, 1_000_000.0)
TERSKEL = (0.0, 10_000.0)


@dataclass(frozen=True)
class Tariffil:
    """En fil fra fri-nettleie som har bestått kontrollen."""

    data: dict[str, Any]
    sha: str


def _tall(verdi: Any, grenser: tuple[float, float]) -> bool:
    return (
        isinstance(verdi, int | float)
        and not isinstance(verdi, bool)
        and math.isfinite(verdi)
        and grenser[0] <= verdi <= grenser[1]
    )


def _iso_dato(verdi: Any) -> bool:
    """Bare strenger. YAML gjør en dato uten anførselstegn til et objekt, og
    vakten leser datoene med fromisoformat."""
    if not isinstance(verdi, str) or not DATO_MONSTER.fullmatch(verdi):
        return False
    try:
        date.fromisoformat(verdi)
    except ValueError:
        return False
    return True


def _kontroller_energiledd(el: Any, sted: str) -> list[str]:
    if not isinstance(el, dict):
        return [f"{sted}: energiledd er ikke en tabell"]
    feil = []
    if not _tall(el.get("grunnpris"), ENERGILEDD_ORE):
        feil.append(f"{sted}.grunnpris: mangler eller er utenfor {ENERGILEDD_ORE} øre/kWh")
    unntak = el.get("unntak") or []
    if not isinstance(unntak, list):
        return [*feil, f"{sted}.unntak: er ikke en liste"]
    for j, u in enumerate(unntak):
        if not isinstance(u, dict):
            feil.append(f"{sted}.unntak[{j}]: er ikke en tabell")
            continue
        if not _tall(u.get("pris"), ENERGILEDD_ORE):
            feil.append(f"{sted}.unntak[{j}].pris: mangler eller er utenfor {ENERGILEDD_ORE} øre/kWh")
        for nokkel in ("navn", "timer"):
            if nokkel in u and not isinstance(u[nokkel], str):
                feil.append(f"{sted}.unntak[{j}].{nokkel}: er ikke tekst")
        dager = u.get("dager")
        if dager is not None and not (isinstance(dager, list) and all(d in DAGER for d in dager)):
            feil.append(f"{sted}.unntak[{j}].dager: ukjent dag")
        maaneder = u.get("måneder")
        if maaneder is not None and not (
            isinstance(maaneder, list) and all(m in sjekk.MAANED_MAP for m in maaneder)
        ):
            feil.append(f"{sted}.unntak[{j}].måneder: ukjent månedsnavn")
    return feil


def _kontroller_fastledd(fastledd: Any, sted: str) -> list[str]:
    if not isinstance(fastledd, dict):
        return [f"{sted}: fastledd er ikke en tabell"]
    feil = []
    metode = fastledd.get("metode")
    if metode is not None and not (isinstance(metode, str) and METODE_MONSTER.fullmatch(metode)):
        feil.append(f"{sted}.metode: følger ikke mønsteret for metodenavn")
    terskler = fastledd.get("terskler") or []
    if not isinstance(terskler, list):
        return [*feil, f"{sted}.terskler: er ikke en liste"]
    forrige = -math.inf
    for j, t in enumerate(terskler):
        if not isinstance(t, dict):
            feil.append(f"{sted}.terskler[{j}]: er ikke en tabell")
            continue
        if not _tall(t.get("terskel"), TERSKEL):
            feil.append(f"{sted}.terskler[{j}].terskel: mangler eller er utenfor {TERSKEL}")
        elif t["terskel"] <= forrige:
            feil.append(f"{sted}.terskler[{j}].terskel: ikke stigende")
        else:
            forrige = t["terskel"]
        if not _tall(t.get("pris"), FASTLEDD_KR_AAR):
            feil.append(f"{sted}.terskler[{j}].pris: mangler eller er utenfor {FASTLEDD_KR_AAR} kr/år")
    return feil


def kontroller_tariffil(data: Any) -> list[str]:
    """Alt som er galt med en fil fra fri-nettleie. Tom liste betyr at den kan brukes."""
    if not isinstance(data, dict):
        return ["filen er ikke en YAML-tabell"]
    feil = []
    if not _iso_dato(data.get("sist_oppdatert")):
        feil.append("sist_oppdatert: mangler eller er ikke en ISO-dato")
    kilder = data.get("kilder")
    if not isinstance(kilder, list) or not kilder:
        feil.append("kilder: mangler eller er tom")
    else:
        for j, kilde in enumerate(kilder):
            if not (isinstance(kilde, str) and len(kilde) <= URL_MAKS and URL_MONSTER.fullmatch(kilde)):
                feil.append(f"kilder[{j}]: er ikke en ren http(s)-adresse")
    tariffer = data.get("tariffer")
    if not isinstance(tariffer, list) or not tariffer:
        return [*feil, "tariffer: mangler eller er tom"]
    for i, t in enumerate(tariffer):
        sted = f"tariffer[{i}]"
        if not isinstance(t, dict):
            feil.append(f"{sted}: er ikke en tabell")
            continue
        grupper = t.get("kundegrupper")
        if not (
            isinstance(grupper, list)
            and grupper
            and all(isinstance(g, str) and KUNDEGRUPPE_MONSTER.fullmatch(g) for g in grupper)
        ):
            feil.append(f"{sted}.kundegrupper: mangler eller følger ikke mønsteret")
        if not _iso_dato(t.get("gyldig_fra")):
            feil.append(f"{sted}.gyldig_fra: mangler eller er ikke en ISO-dato")
        if "gyldig_til" in t:
            if not _iso_dato(t["gyldig_til"]):
                feil.append(f"{sted}.gyldig_til: er ikke en ISO-dato")
            elif _iso_dato(t.get("gyldig_fra")) and t["gyldig_til"] <= t["gyldig_fra"]:
                feil.append(f"{sted}.gyldig_til: er ikke etter gyldig_fra")
        if "energiledd" in t:
            feil.extend(_kontroller_energiledd(t["energiledd"], f"{sted}.energiledd"))
        if "fastledd" in t:
            feil.extend(_kontroller_fastledd(t["fastledd"], f"{sted}.fastledd"))
    return feil


def les_tariffil(sti: Path, sha: str | None) -> tuple[Tariffil | None, list[str]]:
    """Les og kontroller én fil. Gir enten filen eller grunnene til at den avvises."""
    tekst = sti.read_text(encoding="utf-8")
    forste = tekst.split("\n", 1)[0]
    kildelinje = KILDELINJE.fullmatch(forste)
    if kildelinje and kildelinje["slug"] != sti.stem:
        return None, ["kildelinjen nevner en annen fil"]
    fil_sha = kildelinje["sha"] if kildelinje else None
    if sha and fil_sha and sha != fil_sha:
        return None, ["kildelinjen har en annen commit-SHA enn --sha"]
    valgt_sha = sha or fil_sha
    if valgt_sha is None:
        return None, ["mangler commit-SHA: gi --sha eller en kildelinje øverst i filen"]
    try:
        data = yaml.safe_load(tekst)
    except yaml.YAMLError:
        return None, ["filen er ikke gyldig YAML"]
    feil = kontroller_tariffil(data)
    if feil:
        return None, feil
    return Tariffil(data, valgt_sha), []


def _slaa_opp(entry: Any, sti: sjekk.Sti) -> Any:
    for ledd in sti:
        entry = entry[ledd]
    return entry


class IkkeSjekket(Exception):
    """Et nettselskap kan ikke gis forslag. Meldingen er grunnen."""


def _som_tall(verdi: Decimal) -> float:
    """Hele tall som int og resten som float, slik dso.py skriver dem."""
    return int(verdi) if verdi == verdi.to_integral_value() else float(verdi)


def eksakt_verdi(verdi: sjekk.Feltverdi, mva_sats: float) -> Fraction:
    """Tallet dso.py skal ha, eksakt, regnet fra fri-nettleies råverdi."""
    if verdi.omregning == sjekk.OMREGNING_ORE:
        return Fraction(str(verdi.raa)) / 100
    if verdi.omregning == sjekk.OMREGNING_SISTE_TIME:
        return Fraction(str(verdi.raa)) + 1
    if verdi.omregning == sjekk.OMREGNING_AAR_TIL_MND:
        return sjekk.mnd_inkl_mva(verdi.raa, 1 + mva_sats)
    if verdi.omregning in (sjekk.OMREGNING_INGEN, sjekk.OMREGNING_UTLEDET):
        return Fraction(str(verdi.raa))
    raise ValueError(f"ukjent omregning: {verdi.omregning}")


def ny_verdi(verdi: sjekk.Feltverdi, mva_sats: float) -> float:
    """Tallet som foreslås for dso.py.

    Fastledd i kr/mnd rundes én gang, til øre med halvparten opp, fra den
    eksakte omregningen. dso.py lagrer øre der prislisten har øre (162,50 hos
    Nettselskapet), så hele kroner ville gjort et riktig tall feil. Energiledd
    og tall uten omregning står med de desimalene fri-nettleie har.
    """
    eksakt = eksakt_verdi(verdi, mva_sats)
    if verdi.omregning == sjekk.OMREGNING_AAR_TIL_MND:
        return _som_tall(sjekk.rund_halv_opp(eksakt, 2))
    return _som_tall(Decimal(eksakt.numerator) / Decimal(eksakt.denominator))


def bare_avrunding(gammel: float, eksakt: Fraction) -> bool:
    """Er dagens tall det eksakte tallet rundet opp eller ned til sin egen presisjon?

    Prislistene runder ulikt: Etna skriver 623,70 der omregningen gir 623,625,
    Modalen 78,13 for 78,125, og de fleste hele kroner. Ligger dagens tall
    nærmere det eksakte enn én enhet på sin siste desimal, er forskjellen
    avrunding og ikke en ny pris.
    """
    return abs(Fraction(str(gammel)) - eksakt) < Fraction(1, 10 ** _desimaler(gammel))


def _desimaler(verdi: float) -> int:
    """Antall desimaler tallet er skrevet med: 614 har 0, 623.7 har 1, 162.55 har 2."""
    eksponent = Decimal(str(verdi)).normalize().as_tuple().exponent
    return max(0, -eksponent) if isinstance(eksponent, int) else 0


PRESISJON = {0: "hele kroner", 1: "tiøre"}


def merknad(verdi: sjekk.Feltverdi, gammel: float, ny: float) -> str | None:
    """Merknad når forslaget har øre der katalogen har en grovere presisjon.

    Prislistene runder ulikt, og katalogen har det tallet prislisten skriver.
    Det eksakte tallet er et forslag til kontroll, ikke en fasit, så den som
    kontrollerer skal se at prislisten avgjør.
    """
    if verdi.omregning != sjekk.OMREGNING_AAR_TIL_MND or _desimaler(ny) <= _desimaler(gammel):
        return None
    katalogens = PRESISJON.get(_desimaler(gammel), "en annen presisjon")
    return (
        f"Katalogen har {katalogens} her, og forslaget er eksakt omregnet med øre. "
        "Prislisten avgjør hvordan beløpet skal stå."
    )


def tariffdel(sti: sjekk.Sti) -> sjekk.Sti:
    """Delen av stien som peker på tariffen: () for toppnivået, ellers versjonen."""
    return sti[:2] if sti and sti[0] == "tariffversjoner" else ()


ENDRING_NY_VERSJON = "ny_versjon"
ENDRING_RETTING = "retting"


def endringstype(entry: Any, periode_fra: date, paa: date) -> str:
    """Ny versjon fra periodens gyldig_fra, eller retting av tall som alt gjelder.

    En periode som begynner etter vår siste versjon, er en tariff vi ikke har.
    Begynte den før forrige måned, har vi likevel regnet med den tariffen en
    stund, og da er det tallene våre som er gale, ikke en tariff som mangler.
    """
    versjoner = sjekk.tariffversjoner(entry)
    etter_siste = not versjoner or periode_fra > versjoner[-1][0]
    if etter_siste and periode_fra >= sjekk.forste_i_forrige_maaned(paa):
        return ENDRING_NY_VERSJON
    return ENDRING_RETTING


def _stinokkel(sti: list[str | int]) -> list[tuple[int, int, str]]:
    """Sorteringsnøkkel der indekser sorteres som tall og navn som tekst."""
    return [(0, ledd, "") if isinstance(ledd, int) else (1, 0, ledd) for ledd in sti]


# (dso_id, slug, gyldig_fra, gyldig_til, tariffens sti i oppføringen)
Gruppenokkel = tuple[str, str, str, str | None, sjekk.Sti]


def _behandle(
    resultat: sjekk.Resultat, filer: dict[str, Tariffil], paa: date
) -> tuple[
    list[tuple[Gruppenokkel, dict[str, Any]]],
    dict[Gruppenokkel, dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Feltendringer, tidsregler, ikke-forslag og ufullstendige rader for ett nettselskap.

    Kaster IkkeSjekket når noe ved nettselskapet gjør at ingen av forslagene
    kan stoles på, så de andre feltene ikke slipper ut alene.
    """
    felt: list[tuple[Gruppenokkel, dict[str, Any]]] = []
    tidsregler: dict[Gruppenokkel, dict[str, Any]] = {}
    ikke_forslag: list[dict[str, Any]] = []
    ufullstendig: list[dict[str, Any]] = []
    udempede = [f for f in resultat.funn if f.teller]
    # Metodebytte gjelder én sammenligningsdato. En kommende tariff med ny
    # metode skal ikke stoppe forslag for tariffen som gjelder i dag.
    metodebytte = {f.dato for f in udempede if f.felt == sjekk.FELT_METODE and f.utfall is sjekk.Utfall.AVVIK}
    entry = sjekk.DSO_LIST[resultat.dso_id]
    for funn in udempede:
        slug = funn.slug or resultat.slug
        rad = {"dso_id": resultat.dso_id, "slug": slug, "felt": funn.felt, "signatur": funn.signatur}
        if funn.utfall is sjekk.Utfall.UFULLSTENDIG:
            grunn = (
                "oppføringen i dso.py kan ikke leses"
                if funn.felt == sjekk.FELT_KATALOG
                else "vakten fikk ikke kontrollert feltet"
            )
            ufullstendig.append({**rad, "grunn": grunn})
            continue
        assert slug is not None  # et avvik krever en fil å avvike fra
        data = filer[slug].data
        dato = funn.dato or paa
        if funn.felt == sjekk.FELT_FASTLEDD:
            kundegruppe = funn.verdier[0].kundegruppe if funn.verdier else "husholdning"
            tariff = sjekk.aktiv_tariff(data, dato, kundegruppe)
            if tariff is None or not sjekk.deres_metode(tariff):
                # Uten metode vet vi ikke hvilken modell prisene hører til.
                ufullstendig.append({**rad, "grunn": "fri-nettleie oppgir ingen fastledd-metode"})
                continue
        if not funn.verdier:
            ikke_forslag.append({**rad, "grunn": "kan ikke uttrykkes som nye tall i eksisterende felt"})
            continue
        if funn.dato in metodebytte and funn.felt == sjekk.FELT_FASTLEDD:
            ikke_forslag.append(
                {**rad, "grunn": "fastledd-metoden avviker, prisene hører til en annen modell"}
            )
            continue
        for verdi in funn.verdier:
            tariff = sjekk.aktiv_tariff(data, dato, verdi.kundegruppe)
            assert tariff is not None  # vakten fant avviket i nettopp denne tariffen
            if verdi.standard:
                if _finnes(entry, verdi.sti):
                    raise IkkeSjekket(f"stien {list(verdi.sti)} finnes, men vakten leste standardverdien")
                gammel = verdi.vaar
            else:
                try:
                    gammel = _slaa_opp(entry, verdi.sti)
                except (KeyError, IndexError, TypeError):
                    raise IkkeSjekket(f"stien {list(verdi.sti)} finnes ikke i oppføringen") from None
                if gammel != verdi.vaar:
                    raise IkkeSjekket(f"stien {list(verdi.sti)} peker på {gammel}, vakten leste {verdi.vaar}")
            mva_sats = get_mva_sats_ved(
                sjekk.resolve_avgiftssone(entry), date.fromisoformat(tariff["gyldig_fra"])
            )
            if verdi.omregning == sjekk.OMREGNING_AAR_TIL_MND:
                if bare_avrunding(gammel, eksakt_verdi(verdi, mva_sats)):
                    continue
            elif Fraction(str(gammel)) == eksakt_verdi(verdi, mva_sats):
                continue
            ny = ny_verdi(verdi, mva_sats)
            nokkel = (
                resultat.dso_id,
                slug,
                tariff["gyldig_fra"],
                tariff.get("gyldig_til"),
                tariffdel(verdi.sti),
            )
            if funn.felt == sjekk.FELT_TIDSVINDU and nokkel not in tidsregler:
                regel, helgefelt = _tidsregel(entry, tariff, dato, tariffdel(verdi.sti))
                tidsregler[nokkel] = regel
                if helgefelt:
                    felt.append((nokkel, helgefelt))
            felt.append(
                (
                    nokkel,
                    {
                        "sti": list(verdi.sti),
                        "kundegruppe": verdi.kundegruppe,
                        "gammel": gammel,
                        "ny": ny,
                        "raaverdi": verdi.raa,
                        "raaenhet": verdi.raa_enhet,
                        "omregning": verdi.omregning,
                        "omregnet": verdi.omregning not in (sjekk.OMREGNING_INGEN, sjekk.OMREGNING_ORE),
                        "mva_sats": mva_sats if verdi.omregning == sjekk.OMREGNING_AAR_TIL_MND else None,
                        "merknad": merknad(verdi, gammel, ny),
                        "gammel_er_standard": verdi.standard,
                    },
                )
            )
    return felt, tidsregler, ikke_forslag, ufullstendig


def _finnes(entry: Any, sti: sjekk.Sti) -> bool:
    try:
        _slaa_opp(entry, sti)
    except (KeyError, IndexError, TypeError):
        return False
    return True


OMREGNING_DAGER = "dager i unntaket til helg_som_natt"


def _tidsregel(
    entry: Any, tariff: dict[str, Any], dato: date, del_: sjekk.Sti
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Hele dag/natt-regelen fri-nettleie har, og helg_som_natt som felt når den skal endres.

    Et forslag om ny versjon skal være en hel tariff. Bytter nettselskapet
    vindu, kan helgeregelen også ha byttet, så den står her sammen med
    vinduet, oversatt bare når oversettelsen er entydig.
    """
    vindu = sjekk.deres_dagvindu(tariff, dato)
    assert vindu is not None  # vakten sammenlignet nettopp dette vinduet
    helg, forklaring = sjekk.helgeregel(vindu)
    regel = {
        "timer": vindu.timer,
        "dager": [{"slag": slag, "dager": list(dager)} for slag, dager in sorted(vindu.dagregler)],
        "dag_start_time": vindu.start,
        "dag_slutt_time": vindu.slutt,
        "helg_som_natt": helg,
        "entydig": helg is not None,
        "forklaring": (
            f"fri-nettleie skriver timene {vindu.timer}, som etter deres beskrivelse betyr fra og med "
            f"første til og med siste time, altså dagpris fra {vindu.start:02d}:00 til "
            f"{vindu.slutt:02d}:00. {forklaring[0].upper()}{forklaring[1:]}."
        ),
    }
    grunnlag = _slaa_opp(entry, del_) if del_ else entry
    vaar = bool(grunnlag.get("helg_som_natt", True))
    if helg is None or helg == vaar:
        return regel, None
    ((_slag, dager),) = vindu.dagregler
    return regel, {
        "sti": [*del_, "helg_som_natt"],
        "kundegruppe": "husholdning",
        "gammel": vaar,
        "ny": helg,
        "raaverdi": ", ".join(dager) or "alle",
        "raaenhet": "dager",
        "omregning": OMREGNING_DAGER,
        "omregnet": True,
        "mva_sats": None,
        "merknad": None,
        "gammel_er_standard": "helg_som_natt" not in grunnlag,
    }


def lag_forslag(
    mappe: Path,
    paa: date,
    i_dag: date,
    sha: str | None = None,
    filter_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Kontroller filene i mappen mot katalogen og gjør avvikene om til forslag.

    `paa` er datoen tariffene sammenlignes på, `i_dag` avgjør om et unntak i
    KJENTE_AVVIK fortsatt gjelder. De er skilt av samme grunn som i vakten.
    """
    filer: dict[str, Tariffil] = {}
    avviste: dict[str, list[str]] = {}
    ugyldige_navn = 0
    for sti in sorted(mappe.glob("*.yml")):
        if len(sti.stem) > SLUG_MAKS or not SLUG_MONSTER.fullmatch(sti.stem):
            ugyldige_navn += 1
            continue
        fil, feil = les_tariffil(sti, sha)
        if fil is None:
            avviste[sti.stem] = feil
        else:
            filer[sti.stem] = fil

    alle_slugs = set(filer) | set(avviste)
    resultater: list[sjekk.Resultat] = []
    ufullstendig: list[dict[str, Any]] = []
    for dso_id, entry in sorted(sjekk.DSO_LIST.items()):
        if dso_id == "custom" or (filter_ids and dso_id not in filter_ids):
            continue
        kilder = sjekk.tariffiler(dso_id, alle_slugs, paa)
        slug = next((navn for navn in kilder if navn in avviste), None)
        if slug is not None:
            ufullstendig.append(
                {
                    "dso_id": dso_id,
                    "slug": slug,
                    "felt": "inndata",
                    "signatur": "filen er avvist",
                    "grunn": "se avviste_filer",
                }
            )
            continue
        resultater.append(
            sjekk.kontroller_dso(
                dso_id, entry, set(filer), paa, hent=lambda s: filer[s].data if s in filer else None
            )
        )
    sjekk.anvend_unntak(resultater, i_dag)

    # Ett forslag per nettselskap, tariffperiode og tariff hos oss.
    # Fritidstabellen kan ligge i en annen periode hos fri-nettleie enn
    # husholdningstabellen, og to av våre tariffer kan avvike fra samme periode.
    grupper: dict[Gruppenokkel, list[dict[str, Any]]] = defaultdict(list)
    tidsregler: dict[Gruppenokkel, dict[str, Any]] = {}
    ikke_forslag: list[dict[str, Any]] = []
    for resultat in resultater:
        try:
            endringer, regler, ikke, mangler = _behandle(resultat, filer, paa)
        except IkkeSjekket as grunn:
            # Ett nettselskap som ikke lar seg behandle, skal ikke stoppe resten.
            ufullstendig.append(
                {
                    "dso_id": resultat.dso_id,
                    "slug": resultat.slug,
                    "felt": "forslag",
                    "signatur": "forslaget kunne ikke lages",
                    "grunn": str(grunn),
                }
            )
            continue
        for nokkel, rad in endringer:
            grupper[nokkel].append(rad)
        tidsregler.update(regler)
        ikke_forslag.extend(ikke)
        ufullstendig.extend(mangler)

    forslag = []
    for nokkel_, felt in sorted(grupper.items(), key=lambda g: (g[0][0], g[0][2], _stinokkel(list(g[0][4])))):
        dso_id, slug, gyldig_fra, gyldig_til, del_ = nokkel_
        fil = filer[slug]
        forslag.append(
            {
                "dso_id": dso_id,
                "slug": slug,
                "fri_nettleie_sha": fil.sha,
                "gyldig_fra": gyldig_fra,
                "gyldig_til": gyldig_til,
                "tariff_sti": list(del_),
                "endring": endringstype(sjekk.DSO_LIST[dso_id], date.fromisoformat(gyldig_fra), paa),
                "tidsregel": tidsregler.get(nokkel_),
                "sist_oppdatert": fil.data["sist_oppdatert"],
                "kilder": list(fil.data["kilder"]),
                "felt": sorted(felt, key=lambda f: _stinokkel(f["sti"])),
            }
        )

    def radnokkel(rad: dict[str, Any]) -> tuple[str, str, str]:
        return (rad["dso_id"], rad["felt"], rad["signatur"])

    return {
        "dato": paa.isoformat(),
        "forslag": forslag,
        "ikke_forslag": sorted(ikke_forslag, key=radnokkel),
        "ufullstendig": sorted(ufullstendig, key=radnokkel),
        "avviste_filer": [{"slug": slug, "feil": feil} for slug, feil in sorted(avviste.items())],
        "ugyldige_filnavn": ugyldige_navn,
    }


def til_json(resultat: dict[str, Any]) -> str:
    return json.dumps(resultat, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mappe", type=Path, required=True, help="Mappe med <slug>.yml fra fri-nettleie")
    p.add_argument("--sha", help="Commit-SHA i fri-nettleie filene er lest fra (40 heksadesimale tegn)")
    p.add_argument(
        "--dato",
        type=date.fromisoformat,
        default=date.today(),
        help="Dato å sammenligne for (ÅÅÅÅ-MM-DD), default: i dag",
    )
    p.add_argument("--dso", help="Komma-separert liste over DSO-IDer")
    p.add_argument("--json-ut", type=Path, help="Skriv forslagene hit i stedet for til stdout")
    args = p.parse_args(argv)

    if args.sha is not None and not SHA_MONSTER.fullmatch(args.sha):
        print("[!] --sha må være 40 små heksadesimale tegn", file=sys.stderr)
        return 2
    if not args.mappe.is_dir():
        print(f"[!] finner ikke mappen {args.mappe}", file=sys.stderr)
        return 2
    filter_ids = None
    if args.dso:
        try:
            filter_ids = sjekk.parse_filter(args.dso)
        except ValueError as feil:
            print(f"[!] {feil}", file=sys.stderr)
            return 2

    resultat = lag_forslag(args.mappe, args.dato, date.today(), args.sha, filter_ids)
    tekst = til_json(resultat)
    if args.json_ut:
        args.json_ut.write_text(tekst, encoding="utf-8")
    else:
        sys.stdout.write(tekst)
    return exit_kode(resultat)


def exit_kode(resultat: dict[str, Any]) -> int:
    """2 når noe ikke ble sjekket, som i vakten. Forslag alene er ikke en feil."""
    ikke_sjekket = resultat["ufullstendig"] or resultat["avviste_filer"] or resultat["ugyldige_filnavn"]
    return 2 if ikke_sjekket else 0


if __name__ == "__main__":
    sys.exit(main())
