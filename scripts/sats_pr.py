#!/usr/bin/env python3
"""Gjør satsforslagene om til én pull request per nettselskap og gyldighetsdato.

Kjeden er: `sjekk_mot_fri_nettleie.py` finner avvik, `satsforslag.py` gjør dem
om til feltendringer, `dso_skriver.py` fører dem inn i dso.py, og dette
scriptet legger resultatet på en gren og åpner eller oppdaterer PR-en. Eierens
del er å lese nettselskapets prisliste, føre inn kontrolldato og prislistens
https-adresse som `kilde` og merge. Jobbens referanse til fri-nettleie står i
`forslag_fra` og blir stående.

Grenen heter `satser/<dso_id>/<gyldig_fra>`. Den er alltid main pluss én commit
fra jobben, som bare rører dso.py. Commit-meldingen har tre linjer jobben
kjenner igjen neste gang:

    Satsforslag-avtrykk: sha256 av tallene i forslaget
    Satsforslag-dso:     blob-SHA-en til dso.py slik jobben skrev den
    Fri-nettleie-commit: commiten i fri-nettleie tallene er lest fra

Avtrykket dekker bare tallene (felt, gammel og ny verdi, datoer, endringstype),
ikke fri-nettleies commit-SHA. Uten det ville hver ny commit i fri-nettleie,
også om et annet nettselskap, gitt ny `forslag_fra` i versjonen og en ny
force-push.

Jobbens commit letes bare etter blant commitene på grenen som ikke ligger på
main. En sats-PR som er merget med rebase eller squash, legger en commit med
markørene på main, og den sier ingenting om en annen gren.

Ved hver kjøring sammenlignes grenen med det jobben ville skrevet nå:

- Ingen gren: grenen pushes og PR-en opprettes.
- Bare jobbens commit, samme dso.py: ingenting røres.
- Bare jobbens commit, annen dso.py: grenen skrives på nytt (main har flyttet
  seg, eller forslaget er endret). PR-teksten skrives bare på nytt når den er
  endret, og kryss eieren har satt i sjekklisten, står så lenge tallene er de
  samme.
- Eieren har lagt commits oppå, og forslaget er uendret: står dso.py på main
  likt, røres ingenting. Har main flyttet seg, lages jobbens commit på nytt og
  eierens commits legges oppå med cherry-pick, så kontrolldato, kilde og
  rettinger følger med. Går det ikke rent, står grenen urørt.
- Forslaget er endret etter at eieren har redigert: tallene eieren
  kontrollerte, gjelder ikke lenger. Det gamle grenhodet tas vare på i
  `satser-forrige/<dso_id>/<gyldig_fra>`, grenen skrives på nytt fra main, og
  en kommentar sier hvordan eierens commits hentes tilbake.
- Eieren har lukket PR-en uten merge, og forslaget er det samme: den åpnes
  ikke igjen. Avviket går til issue-flyten, der et unntak i KJENTE_AVVIK er
  riktig vei om avviket er villet.

En åpen sats-PR uten forslag lukkes og grenen slettes, men bare når
nettselskapet ble kontrollert uten hull, og bare når eieren ikke har rørt
grenen. PR-er fra forker ignoreres, selv om grennavnet passer. En åpen
sats-PR eldre enn grensen (21 dager) får etikett og kommentar første gang, og
står i `gamle` hver kjøring etter det, så workflowen ender rød til den er
merget eller lukket.

Kjøringen er delt i to faser, så tokenet aldri er i nærheten av det som leser
fri-nettleie. `--forbered` kjører skriveren og rundturen og skriver planen
(ny dso.py, PR-tekst og commit-melding per gren) til en mappe. Den henter
grenene uten token og nekter å kjøre med et token i miljøet. `--publiser`
leser planen og tilstanden på GitHub og pusher, oppretter, endrer og lukker.
Den kjører verken skriveren eller satsforslag, trenger bare
standardbiblioteket, og kontrollerer grennavn og avtrykk i planen på nytt.
Underprosessene skriveren og rundturen får uansett et miljø uten token.

Alt jobben ikke kan gjøre til en PR, går til issue-flyten med grunnen: rader
satsforslag melder som ufullstendig eller ikke-forslag, avviste filer, forslag
skriveren avviser (exit 1), forslag som endrer antall kapasitetstrinn og må
føres inn for hånd (exit 3), og forslag som ikke går rundt (en ny kjøring av
satsforslag mot den skrevne filen gir fortsatt forslag). Et nettselskap er
dekket bare når hvert av forslagene har en åpen PR og ingenting om det står i
noen av listene over. Workflowen åpner issue for avvik som ikke er dekket.

Tekst fra fri-nettleie går aldri rått inn i PR-teksten. Alt som ikke er jobbens
egne faste tekster, går gjennom `kode()` eller `trygg_tekst()`: @ byttes ut,
backticks og markdown nøytraliseres, og adresser fra datasettet står i
kodespenn, så de verken nevner noen eller blir lenker.

Bruk:
    python scripts/sats_pr.py --dry-run --forslag forslag.json
    python scripts/sats_pr.py --forbered plan/ --forslag forslag.json --mappe fri-nettleie/tariffer \\
        --repo eier/repo
    python3 scripts/sats_pr.py --publiser plan/ --repo eier/repo --utfall sats-pr.json

`--dry-run` uten `--repo` gjør ingen nettkall og skriver planen, PR-teksten og
diffen. Med `--repo` leser tørrkjøringen også grenene og PR-ene, men skriver
ingenting. Uten tørrkjøring kreves tokenet i GH_TOKEN; mangler det, står
PR-delen stille og exit-koden er 0, så issue-flyten går som før.

Exit-koder: 0 kjøringen er gjennomført (også når noe gikk til issue-flyten),
1 feil i git, gh eller skriveren, 2 bruksfeil.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

REPO_ROOT = Path(__file__).resolve().parent.parent
DSO_RELATIV = "custom_components/stromkalkulator/dso.py"
GREN_PREFIKS = "satser/"
# Der en gren tas vare på før jobben skriver over eierens arbeid i den.
FORRIGE_PREFIKS = "satser-forrige/"
ETIKETT = "satser"
ETIKETT_ESKALERT = "pris-drift-eskalert"
STANDARD_REPO = "fredrik-lindseth/Stromkalkulator"
FRI_NETTLEIE = "https://github.com/kraftsystemet/fri-nettleie"

MARKOR_AVTRYKK = "Satsforslag-avtrykk"
MARKOR_DSO = "Satsforslag-dso"
MARKOR_SHA = "Fri-nettleie-commit"
MARKOR_LINJE = re.compile(
    rf"^({MARKOR_AVTRYKK}|{MARKOR_DSO}|{MARKOR_SHA}): ([0-9a-f]{{40,64}})$", re.MULTILINE
)

# Identiteten commitene får i Actions. Jobben kjenner igjen sine egne commits
# på markørene, ikke på navnet, så eieren kan godt committe med samme identitet.
GIT_IDENTITET = {
    "GIT_AUTHOR_NAME": "github-actions[bot]",
    "GIT_AUTHOR_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "github-actions[bot]",
    "GIT_COMMITTER_EMAIL": "41898282+github-actions[bot]@users.noreply.github.com",
}

DSO_ID_MONSTER = re.compile(r"[a-z0-9_]+")
SLUG_MONSTER = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHA_MONSTER = re.compile(r"[0-9a-f]{40}")
DATO_MONSTER = re.compile(r"\d{4}-\d{2}-\d{2}")
REPO_MONSTER = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# Bare katalogens egne adresser blir lenker, og bare når de ikke kan lage markup.
LENKE_MONSTER = re.compile(r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9._~%/+,;=:&?#-]*)?")

ENDRING_NY_VERSJON = "ny_versjon"
ENDRING_RETTING = "retting"

EXIT_OK = 0
EXIT_FEIL = 1
EXIT_BRUK = 2

SKRIVER_AVVIST = 1
SKRIVER_FOR_HAAND = 3

INCIDENT_006 = "docs/incidents/006-kapasitetstrinn-uten-kilde.md"
# Begynnelsen på skriverens merknad når den har fjernet kontrollert i en versjon.
KONTROLL_FJERNET = "kontrolldatoen er fjernet fordi tallene er endret"


class Feil(Exception):
    """git, gh eller et script svarte ikke som ventet. Exit 1."""


# ---------------------------------------------------------------------------
# Forslagene


@dataclass(frozen=True)
class Gruppe:
    """Forslagene for ett nettselskap fra én dato. Blir én gren og én PR."""

    dso_id: str
    gyldig_fra: str
    forslag: tuple[dict[str, Any], ...]

    @property
    def gren(self) -> str:
        return grennavn(self.dso_id, self.gyldig_fra)

    @property
    def endring(self) -> str:
        """ny_versjon når alle forslagene er det, ellers retting."""
        if all(f["endring"] == ENDRING_NY_VERSJON for f in self.forslag):
            return ENDRING_NY_VERSJON
        return ENDRING_RETTING

    @property
    def sha(self) -> str:
        return str(self.forslag[0]["fri_nettleie_sha"])

    @property
    def avtrykk(self) -> str:
        return avtrykk(list(self.forslag))


def grennavn(dso_id: str, gyldig_fra: str) -> str:
    """`satser/<dso_id>/<gyldig_fra>`, med begge leddene kontrollert."""
    if not DSO_ID_MONSTER.fullmatch(dso_id) or not DATO_MONSTER.fullmatch(gyldig_fra):
        raise Feil(f"kan ikke lage grennavn av {dso_id!r} og {gyldig_fra!r}")
    return f"{GREN_PREFIKS}{dso_id}/{gyldig_fra}"


def avtrykk(forslag: list[dict[str, Any]]) -> str:
    """sha256 av tallene i forslagene, uavhengig av rekkefølge og fri-nettleies commit."""
    innhold = sorted(
        (
            {
                "dso_id": f["dso_id"],
                "gyldig_fra": f["gyldig_fra"],
                "gyldig_til": f.get("gyldig_til"),
                "tariff_sti": f["tariff_sti"],
                "endring": f["endring"],
                "felt": sorted(
                    (
                        {
                            "sti": felt["sti"],
                            "gammel": felt["gammel"],
                            "ny": felt["ny"],
                            "gammel_er_standard": felt.get("gammel_er_standard", False),
                        }
                        for felt in f["felt"]
                    ),
                    key=lambda felt: json.dumps(felt["sti"]),
                ),
            }
            for f in forslag
        ),
        key=lambda f: json.dumps(f, sort_keys=True),
    )
    return hashlib.sha256(json.dumps(innhold, sort_keys=True).encode()).hexdigest()


def med_sha(forslag: tuple[dict[str, Any], ...], sha: str) -> list[dict[str, Any]]:
    """Forslagene med en annen fri-nettleie-commit, så `forslag_fra` i versjonen blir den samme som sist."""
    return [{**f, "fri_nettleie_sha": sha} for f in forslag]


def grupper(data: dict[str, Any], filter_ids: set[str] | None = None) -> list[Gruppe]:
    """Forslagene fra satsforslag.py samlet per nettselskap og gyldig_fra."""
    samlet: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for f in data.get("forslag", []):
        if filter_ids and f["dso_id"] not in filter_ids:
            continue
        samlet.setdefault((f["dso_id"], f["gyldig_fra"]), []).append(f)
    return [Gruppe(dso_id, fra, tuple(f)) for (dso_id, fra), f in sorted(samlet.items())]


# ---------------------------------------------------------------------------
# Tekst som er trygg i en PR


_KONTROLLTEGN = re.compile(r"[\x00-\x1f\x7f​-‏‪-‮⁠-⁩]")
# & er med fordi en entitet som &commat; eller &num; ellers blir @ eller # når GitHub viser teksten.
_MARKDOWN = re.compile(r"([\\`*_{}\[\]()<>#|!~&])")


def rens(verdi: Any, maks: int = 200) -> str:
    """Én linje uten kontrolltegn, @, backticks og |, kappet til `maks` tegn.

    @ byttes med det fullbredde tegnet, som GitHub ikke leser som en nevning.
    """
    tekst = unicodedata.normalize("NFC", str(verdi))
    tekst = _KONTROLLTEGN.sub(" ", tekst)
    tekst = " ".join(tekst.split())
    # | ville delt en tabellcelle, også inne i et kodespenn.
    tekst = tekst.replace("@", "\uff20").replace("`", "'").replace("|", "\u00a6")
    if len(tekst) > maks:
        tekst = tekst[: maks - 1] + "…"
    return tekst


def kode(verdi: Any, maks: int = 200) -> str:
    """Verdien som kodespenn. Der lager GitHub verken lenker, nevninger eller markup."""
    return f"`{rens(verdi, maks) or ' '}`"


def trygg_tekst(verdi: Any, maks: int = 600) -> str:
    """Løpende tekst der markdown er nøytralisert og adresser ikke blir lenker."""
    tekst = _MARKDOWN.sub(r"\\\1", rens(verdi, maks))
    return tekst.replace("://", ":/​/")


def _tall(verdi: Any) -> str:
    if isinstance(verdi, bool):
        return "ja" if verdi else "nei"
    if isinstance(verdi, int | float):
        return repr(verdi) if isinstance(verdi, float) else str(verdi)
    return kode(verdi)


def _lenke(tekst: str, url: Any) -> str:
    """Markdown-lenke når adressen er en ren https-adresse, ellers adressen i kodespenn."""
    if isinstance(url, str) and len(url) <= 300 and LENKE_MONSTER.fullmatch(url):
        return f"[{tekst}]({url})"
    return f"{tekst}: {kode(url)}"


# ---------------------------------------------------------------------------
# Feltene i tabellen


TIMEFELT = {"dag_start_time": "Dagtariff fra kl.", "dag_slutt_time": "Dagtariff til kl."}
ENERGIFELT = {
    "energiledd_dag_eks_mva": "Energiledd dag, kr/kWh eks. mva",
    "energiledd_natt_eks_mva": "Energiledd natt, kr/kWh eks. mva",
}


def _trinngrense(tabell: Any, i: int) -> str:
    """«til 2 kW», «over 100 kW» eller tom tekst når tabellen ikke kan leses."""
    try:
        trinn = tabell[i]
        grense = trinn["max"] if isinstance(trinn, dict) else trinn[0]
        if grense == float("inf"):
            forrige = tabell[i - 1]
            under = forrige["max"] if isinstance(forrige, dict) else forrige[0]
            return f"over {_tall(under)} kW" if i > 0 else "alle kW"
        return f"til {_tall(grense)} kW"
    except (IndexError, KeyError, TypeError):
        return ""


def feltnavn(rel: list[Any], tariff: dict[str, Any]) -> str:
    """Et lesbart navn på feltet stien peker på, i tariffen den står i."""
    if len(rel) == 1 and rel[0] in TIMEFELT:
        return TIMEFELT[rel[0]]
    if len(rel) == 1 and rel[0] in ENERGIFELT:
        return ENERGIFELT[rel[0]]
    if rel == ["helg_som_natt"]:
        return "Helg og helligdager som natt"
    if len(rel) == 3 and rel[0] == "kapasitetstrinn" and isinstance(rel[1], int):
        grense = _trinngrense(tariff.get("kapasitetstrinn"), rel[1])
        hva = "kW-grense" if rel[2] in (0, "max", "min") else "kr/mnd inkl. mva"
        return f"Kapasitetstrinn {rel[1] + 1}{f' ({grense})' if grense else ''}, {hva}"
    if len(rel) == 4 and rel[0] == "kapasitetstrinn_per_boligtype" and isinstance(rel[2], int):
        tabell = (tariff.get("kapasitetstrinn_per_boligtype") or {}).get(rel[1])
        grense = _trinngrense(tabell, rel[2])
        hva = "kW-grense" if rel[3] in (0, "max", "min") else "kr/mnd inkl. mva"
        return f"Kapasitetstrinn {rel[2] + 1} for {trygg_tekst(rel[1], 40)}{f' ({grense})' if grense else ''}, {hva}"
    if len(rel) == 3 and rel[0] == "energiledd_perioder" and isinstance(rel[1], int):
        try:
            periode = tariff["energiledd_perioder"][rel[1]]
            hvilken = f"{trygg_tekst(periode['fra'], 10)} til {trygg_tekst(periode['til'], 10)}"
        except (IndexError, KeyError, TypeError):
            hvilken = f"periode {rel[1] + 1}"
        slag = "dag" if rel[2] == "dag_eks_mva" else "natt"
        return f"Energiledd {slag} {hvilken}, kr/kWh eks. mva"
    if len(rel) == 3 and rel[0] == "fastledd_sikringstrinn" and isinstance(rel[1], int):
        try:
            hvilken = trygg_tekst(tariff["fastledd_sikringstrinn"][rel[1]]["label"], 60)
        except (IndexError, KeyError, TypeError):
            hvilken = f"rad {rel[1] + 1}"
        return f"Sikringstrinn {hvilken}, kr/mnd inkl. mva"
    if len(rel) == 2 and rel[0] == "fastledd_lineaer":
        return f"Lineært fastledd, {trygg_tekst(rel[1], 40)}"
    return kode(".".join(str(ledd) for ledd in rel))


# ---------------------------------------------------------------------------
# PR-tekst


def _tariff_i(oppforing: dict[str, Any], tariff_sti: list[Any]) -> dict[str, Any]:
    """Tariffen stien peker på: toppnivået eller en versjon. Tom tabell om den mangler."""
    tariff: Any = oppforing
    for ledd in tariff_sti:
        try:
            tariff = tariff[ledd]
        except (IndexError, KeyError, TypeError):
            return {}
    return tariff if isinstance(tariff, dict) else {}


def _dagregel(gruppe: Gruppe, oppforing: dict[str, Any]) -> tuple[int, int, bool]:
    """Dagvinduet og helgeregelen tariffen får med forslaget, med standardverdiene der feltet mangler."""
    tariff = _tariff_i(oppforing, gruppe.forslag[0]["tariff_sti"])
    verdier = {
        "dag_start_time": tariff.get("dag_start_time", 6),
        "dag_slutt_time": tariff.get("dag_slutt_time", 22),
        "helg_som_natt": tariff.get("helg_som_natt", True),
    }
    for f in gruppe.forslag:
        for felt in f["felt"]:
            navn = felt["sti"][len(f["tariff_sti"]) :]
            if len(navn) == 1 and navn[0] in verdier:
                verdier[navn[0]] = felt["ny"]
    return int(verdier["dag_start_time"]), int(verdier["dag_slutt_time"]), bool(verdier["helg_som_natt"])


# Tidsregelen først, i den rekkefølgen den leses, så energiledd og trinn.
FELTREKKEFOLGE = ("dag_start_time", "dag_slutt_time", "helg_som_natt")


def _radnokkel(rel: list[Any]) -> int:
    return FELTREKKEFOLGE.index(rel[0]) if len(rel) == 1 and rel[0] in FELTREKKEFOLGE else len(FELTREKKEFOLGE)


def _raaverdi(felt: dict[str, Any]) -> str:
    """Tallet slik fri-nettleie skriver det. Timer står som time, de andre med enhet."""
    if felt.get("raaenhet") == "time":
        return f"time {_tall(felt.get('raaverdi'))}"
    return f"{_tall(felt.get('raaverdi'))} {trygg_tekst(felt.get('raaenhet', ''), 40)}".strip()


def _tabell(gruppe: Gruppe, oppforing: dict[str, Any]) -> list[str]:
    linjer = [
        "| Felt | Nå | Forslag | fri-nettleie | Regnet om |",
        "| --- | ---: | ---: | --- | --- |",
    ]
    for f in gruppe.forslag:
        tariff = _tariff_i(oppforing, f["tariff_sti"])
        rader = [(felt["sti"][len(f["tariff_sti"]) :], felt) for felt in f["felt"]]
        # sorted er stabil, så trinnene beholder rekkefølgen fra satsforslag.
        for rel, felt in sorted(rader, key=lambda rad: _radnokkel(rad[0])):
            gammel = _tall(felt["gammel"]) + (" (standard)" if felt.get("gammel_er_standard") else "")
            raa = _raaverdi(felt)
            linjer.append(
                f"| {feltnavn(rel, tariff)} | {gammel} | {_tall(felt['ny'])} | {raa} | "
                f"{'ja' if felt.get('omregnet') else ''} |"
            )
    return linjer


def _omregning(gruppe: Gruppe) -> list[str]:
    """Påminnelsene for tallene som er regnet om, bare de som finnes i forslaget."""
    felt = [felt for f in gruppe.forslag for felt in f["felt"] if felt.get("omregnet")]
    tekst = []
    mva = sorted({felt["mva_sats"] for felt in felt if isinstance(felt.get("mva_sats"), int | float)})
    if mva:
        satser = " og ".join(f"{round(m * 100)} %" for m in mva)
        tekst.append(
            f"Kronebeløpene som er regnet om, er fri-nettleies årspris eks. mva delt på 12 med {satser} mva "
            "og rundet til øre. Har prislisten en kolonne per måned med mva, er det den som gjelder, også "
            "når den runder annerledes."
        )
    if any(felt["sti"][-1] in TIMEFELT for felt in felt):
        tekst.append(
            "Timene er regnet om fordi fri-nettleie skriver siste time i vinduet, mens dso.py har første "
            "time etter: 8-19 hos fri-nettleie er dag fra 08 til 20."
        )
    if any(felt["sti"][-1] == "helg_som_natt" for felt in felt):
        tekst.append("Helgeregelen er lest av hvilke dager dagunntaket gjelder hos fri-nettleie.")
    if any(
        felt.get("omregning") == "sats per kW utledet av tersklene"
        for f in gruppe.forslag
        for felt in f["felt"]
    ):
        tekst.append("Satsen per kW er utledet av tersklene, fordi fri-nettleie ikke har den som eget tall.")
    return tekst


def pr_tittel(gruppe: Gruppe, oppforing: dict[str, Any]) -> str:
    navn = rens(oppforing.get("name", gruppe.dso_id), 80)
    if gruppe.endring == ENDRING_NY_VERSJON:
        return f"Ny tariff for {navn} fra {gruppe.gyldig_fra}"
    return f"Retting av satsene til {navn} (tariff fra {gruppe.gyldig_fra})"


def pr_tekst(
    gruppe: Gruppe,
    rapport: dict[str, Any],
    oppforing: dict[str, Any],
    repo: str = STANDARD_REPO,
    sha: str | None = None,
) -> str:
    """Brødteksten eieren leser. Skrevet for at kontrollen skal ta minutter.

    `rapport` er rapporten fra dso_skriver.py, `oppforing` nettselskapet i
    DSO_LIST på main og `sha` commiten i fri-nettleie tallene står med i
    grenen.
    """
    navn = trygg_tekst(oppforing.get("name", gruppe.dso_id), 80)
    forste = gruppe.forslag[0]
    sha = sha or gruppe.sha
    ny_versjon = gruppe.endring == ENDRING_NY_VERSJON
    i_versjon = any(f["tariff_sti"] for f in gruppe.forslag)
    kontroll_fjernet = any(str(m).startswith(KONTROLL_FJERNET) for m in rapport.get("merknader") or [])
    deler: list[str] = []

    if ny_versjon:
        deler.append(
            f"Den ukentlige satsjobben fant en ny tariff for {navn} i fri-nettleie, gyldig fra "
            f"{gruppe.gyldig_fra}. Den er lagt inn som ny tariffversjon nederst i `tariffversjoner` i "
            "dso.py. Tariffen som gjelder før denne datoen, er urørt."
        )
        deler.append(
            "PR-en er rød til satsene er kontrollert. Valideringen krever `kontrollert` på hver "
            "tariffversjon, og at `kilde` er https-adressen til nettselskapets egen prisliste. Jobben "
            "fyller aldri inn noen av dem. Referansen til fri-nettleie står i `forslag_fra`, og den er "
            "ingen kilde. De to feilene er ventet og betyr at kontrollen gjenstår, ikke at jobben har "
            "feilet."
        )
    else:
        hvor = "en tariffversjon" if i_versjon else "toppnivået"
        deler.append(
            f"Den ukentlige satsjobben fant tall i tariffen til {navn} fra {gruppe.gyldig_fra} som ikke stemmer "
            f"med fri-nettleie. Tallene er byttet på stedet i {hvor} i dso.py, og ingen annen linje er "
            "endret."
        )
        if i_versjon:
            deler.append(
                "Kontrolldatoen er fjernet fordi tallene er endret, så PR-en er rød til versjonen er "
                "kontrollert på nytt. Den feilen er ventet og betyr at kontrollen gjenstår, ikke at jobben "
                "har feilet."
                if kontroll_fjernet
                else "Versjonen har ingen `kontrollert`, så PR-en er rød til den er kontrollert."
            )
        else:
            deler.append(
                "En retting i toppnivået har ingen kontrolldato og dermed ingen kontrollport i testene, så "
                "PR-en er åpnet som utkast. Marker den klar for review først når tallene er kontrollert mot "
                "prislisten."
            )

    deler.append("\n".join(_tabell(gruppe, oppforing)))
    deler.extend(_omregning(gruppe))

    if gyldig_til := forste.get("gyldig_til"):
        deler.append(
            f"fri-nettleie har perioden til {trygg_tekst(gyldig_til, 10)}. dso.py har ingen sluttdato, så tariffen "
            "gjelder til neste versjon."
        )

    videreført = sorted({v for r in rapport.get("forslag", []) for v in r.get("videreført", [])})
    if videreført:
        deler.append("Videreført uendret fra tariffen før: " + ", ".join(kode(v) for v in videreført) + ".")

    tidsregel = next((f["tidsregel"] for f in gruppe.forslag if f.get("tidsregel")), None)
    start, slutt, helg = _dagregel(gruppe, oppforing)
    if tidsregel:
        deler.append("Dag og natt: " + trygg_tekst(tidsregel.get("forklaring", "")))

    merknader = rapport.get("merknader") or []
    if merknader:
        deler.append("Merknader fra skriveren:\n" + "\n".join(f"- {trygg_tekst(m)}" for m in merknader))

    kommentarer = _kommentarer(rapport)
    if kommentarer:
        deler.append(
            "Kommentarer i dso.py som kan beskrive de gamle tallene:\n"
            + "\n".join(f"- {k}" for k in kommentarer)
        )

    kilder = [_lenke(f"Prissiden til {navn}", oppforing.get("url"))]
    fil = f"tariffer/{forste['slug']}.yml"
    if SLUG_MONSTER.fullmatch(str(forste["slug"])) and SHA_MONSTER.fullmatch(sha):
        kilder.append(f"[{fil} i fri-nettleie på {sha[:7]}]({FRI_NETTLEIE}/blob/{sha}/{fil})")
    else:
        kilder.append(f"{kode(fil)} i fri-nettleie")
    if sist := forste.get("sist_oppdatert"):
        kilder[-1] += f", sist oppdatert {trygg_tekst(sist, 10)}"
    if forste.get("kilder"):
        kilder.append(
            "Kildene fri-nettleie oppgir: " + ", ".join(kode(k, 300) for k in forste["kilder"][:10])
        )
    deler.append("Kilder:\n" + "\n".join(f"- {k}" for k in kilder))

    sjekk = [
        "- [ ] Tallene i tabellen stemmer med prislisten.",
        f"- [ ] Prislisten gjelder fra {gruppe.gyldig_fra}.",
        f"- [ ] Dag er fra {start:02d} til {slutt:02d}"
        + (", og helg og helligdager er natt." if helg else ", også i helg og på helligdager."),
    ]
    if "helligdager_ekstra" in videreført:
        sjekk.append("- [ ] `helligdager_ekstra` er bekreftet for den nye perioden, eller fjernet.")
    if ny_versjon:
        sjekk.append(
            "- [ ] `kontrollert` er satt til datoen du kontrollerte, og `kilde` er https-adressen til "
            "nettselskapets egen prisliste, ikke fri-nettleie. `forslag_fra` blir stående."
        )
    else:
        if kommentarer:
            sjekk.append(
                "- [ ] Kommentarene ved de endrede tallene beskriver de nye tallene, med kilde og dato."
            )
        if i_versjon:
            sjekk.append(
                "- [ ] `kontrollert` i versjonen er satt til datoen du kontrollerte, og `kilde` er "
                "https-adressen til nettselskapets egen prisliste."
            )
        else:
            sjekk.append("- [ ] PR-en er markert klar for review.")
    deler.append("Kontroll:\n" + "\n".join(sjekk))

    deler.append(
        "Kapasitetstrinn skal aldri godtas uten kilde. Står ikke trinnene i nettselskapets egen prisliste, "
        "eller har prislisten et annet antall trinn, skal tabellen ikke hentes fra fri-nettleie "
        f"([incident 006](https://github.com/{repo}/blob/main/{INCIDENT_006}))."
    )
    deler.append(
        "En merget sats-PR når ikke brukerne av seg selv. Releaseflyten publiserer bare når "
        "manifestversjonen heves, så satsen kommer ut med neste release."
    )
    return "\n\n".join(deler) + "\n"


def _kommentarer(rapport: dict[str, Any]) -> list[str]:
    """Kommentarene skriveren meldte på og over linjer med byttede tall."""
    ut: list[str] = []
    for r in rapport.get("forslag", []):
        for felt in r.get("felt", []):
            if felt.get("innlinjekommentar"):
                ut.append(f"linje {_tall(felt.get('linje'))}: {kode(felt['innlinjekommentar'])}")
        for linje in r.get("kommentarer_over", []):
            ut.append(f"over feltet: {kode(linje)}")
    return list(dict.fromkeys(ut))


def commit_melding(gruppe: Gruppe, oppforing: dict[str, Any], sha: str, dso_blob: str) -> str:
    return (
        f"{pr_tittel(gruppe, oppforing)}\n\n"
        "Laget av den ukentlige satsjobben fra fri-nettleie. Satsene er ikke\n"
        "kontrollert mot nettselskapets prisliste.\n\n"
        f"{MARKOR_AVTRYKK}: {gruppe.avtrykk}\n"
        f"{MARKOR_DSO}: {dso_blob}\n"
        f"{MARKOR_SHA}: {sha}\n"
    )


def les_markorer(melding: str) -> dict[str, str]:
    return {m[1]: m[2] for m in MARKOR_LINJE.finditer(melding)}


# ---------------------------------------------------------------------------
# Skriveren og rundturen


@dataclass(frozen=True)
class Skriveutfall:
    """Svaret fra skriveren. `tekst` er None når forslaget er avvist."""

    tekst: str | None
    rapport: dict[str, Any]
    kode: int
    melding: str = ""


class Skriver(Protocol):
    def __call__(self, forslag: list[dict[str, Any]], dso_id: str, tekst: str) -> Skriveutfall: ...


class Rundtur(Protocol):
    def __call__(self, tekst: str, dso_id: str, mappe: Path, sha: str, dato: str) -> list[dict[str, Any]]: ...


def _siste_linje(tekst: str) -> str:
    linjer = [linje for linje in tekst.splitlines() if linje.strip()]
    return linjer[-1].removeprefix("[!] ") if linjer else "ingen melding"


# Det som kan gi skrivetilgang til GitHub. Underprosessene som leser
# fri-nettleie og skriver dso.py, får et miljø uten disse.
_HEMMELIG = re.compile(r"TOKEN|PRIVATE_KEY|^GH_|^GITHUB_PAT")


def miljo_uten_token() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not _HEMMELIG.search(k)}


@dataclass
class SkriverCli:
    """dso_skriver.py som egen prosess, med dso.py og rapporten i en midlertidig mappe.

    Exit-koden er svaret. En rapport skrives bare når skriveren kom forbi
    lesingen av forslaget, så rapportfilen slettes før kjøringen og leses
    bare ved 0 og 3.
    """

    python: str = sys.executable
    script: Path = REPO_ROOT / "scripts" / "dso_skriver.py"

    def __call__(self, forslag: list[dict[str, Any]], dso_id: str, tekst: str) -> Skriveutfall:
        with tempfile.TemporaryDirectory(prefix="sats-pr-") as mappe:
            tmp = Path(mappe)
            forslagsfil = tmp / "forslag.json"
            forslagsfil.write_text(json.dumps({"forslag": forslag}), encoding="utf-8")
            dsofil = tmp / "dso.py"
            dsofil.write_text(tekst, encoding="utf-8")
            rapportfil = tmp / "rapport.json"
            rapportfil.unlink(missing_ok=True)
            svar = subprocess.run(
                [
                    self.python,
                    str(self.script),
                    "--forslag",
                    str(forslagsfil),
                    "--dso",
                    dso_id,
                    "--dso-fil",
                    str(dsofil),
                    "--rapport-ut",
                    str(rapportfil),
                ],
                capture_output=True,
                encoding="utf-8",
                check=False,
                env=miljo_uten_token(),
            )
            if svar.returncode == 0:
                if not rapportfil.exists():
                    raise Feil("dso_skriver.py svarte 0 uten å skrive rapport")
                rapport = json.loads(rapportfil.read_text(encoding="utf-8"))
                return Skriveutfall(dsofil.read_text(encoding="utf-8"), rapport, 0)
            if svar.returncode in (SKRIVER_AVVIST, SKRIVER_FOR_HAAND):
                rapport = (
                    json.loads(rapportfil.read_text(encoding="utf-8"))
                    if svar.returncode == SKRIVER_FOR_HAAND and rapportfil.exists()
                    else {}
                )
                return Skriveutfall(None, rapport, svar.returncode, _siste_linje(svar.stderr))
            raise Feil(f"dso_skriver.py svarte {svar.returncode}: {_siste_linje(svar.stderr)}")


@dataclass
class RundturCli:
    """satsforslag.py på en kopi av koden med den skrevne dso.py, for ett nettselskap.

    Går forslaget rundt, gir en ny kjøring ingen forslag for nettselskapet og
    datoen. Kopien trengs fordi satsforslag leser dso.py fra repoet sitt.
    """

    python: str = sys.executable

    def __call__(self, tekst: str, dso_id: str, mappe: Path, sha: str, dato: str) -> list[dict[str, Any]]:
        with tempfile.TemporaryDirectory(prefix="sats-pr-rundtur-") as tmpnavn:
            tmp = Path(tmpnavn)
            komponent = tmp / "custom_components" / "stromkalkulator"
            shutil.copytree(
                REPO_ROOT / "custom_components" / "stromkalkulator",
                komponent,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
            (komponent / "dso.py").write_text(tekst, encoding="utf-8")
            (tmp / "scripts").mkdir()
            for navn in ("satsforslag.py", "sjekk_mot_fri_nettleie.py"):
                shutil.copy2(REPO_ROOT / "scripts" / navn, tmp / "scripts" / navn)
            ut = tmp / "ut.json"
            svar = subprocess.run(
                [
                    self.python,
                    str(tmp / "scripts" / "satsforslag.py"),
                    "--mappe",
                    str(mappe),
                    "--sha",
                    sha,
                    "--dato",
                    dato,
                    "--dso",
                    dso_id,
                    "--json-ut",
                    str(ut),
                ],
                capture_output=True,
                encoding="utf-8",
                check=False,
                env=miljo_uten_token(),
            )
            if svar.returncode not in (0, 2) or not ut.exists():
                raise Feil(f"satsforslag.py svarte {svar.returncode}: {_siste_linje(svar.stderr)}")
            data = json.loads(ut.read_text(encoding="utf-8"))
            return [f for f in data["forslag"] if f["dso_id"] == dso_id]


# ---------------------------------------------------------------------------
# git


@dataclass(frozen=True)
class Commit:
    sha: str
    foreldre: tuple[str, ...]
    melding: str


class Git:
    """Tynt lag over git i repoet. Arbeidstreet røres aldri: commits lages med plumbing."""

    def __init__(self, rot: Path, remote: str = "origin") -> None:
        self.rot = rot
        self.remote = remote

    def _kjor(self, *argv: str, inn: str | None = None, miljo: dict[str, str] | None = None) -> str:
        svar = subprocess.run(
            ["git", "-C", str(self.rot), *argv],
            input=inn,
            capture_output=True,
            encoding="utf-8",
            check=False,
            env={**os.environ, **(miljo or {})},
        )
        if svar.returncode != 0:
            raise Feil(f"git {' '.join(argv[:3])} feilet: {svar.stderr.strip()}")
        return svar.stdout

    def sha(self, ref: str) -> str:
        return self._kjor("rev-parse", "--verify", f"{ref}^{{commit}}").strip()

    def hent_grener(self, hovedgren: str) -> None:
        self._kjor(
            "fetch",
            "--no-tags",
            "--prune",
            self.remote,
            f"+refs/heads/{hovedgren}:refs/remotes/{self.remote}/{hovedgren}",
            f"+refs/heads/{GREN_PREFIKS}*:refs/remotes/{self.remote}/{GREN_PREFIKS}*",
        )

    def er_forfar(self, forfar: str, etterkommer: str) -> bool:
        try:
            self._kjor("merge-base", "--is-ancestor", forfar, etterkommer)
        except Feil:
            return False
        return True

    def fjerngren(self, gren: str) -> str | None:
        try:
            return self.sha(f"refs/remotes/{self.remote}/{gren}")
        except Feil:
            return None

    def fil(self, commit: str, sti: str) -> str:
        return self._kjor("show", f"{commit}:{sti}")

    def blob(self, commit: str, sti: str) -> str:
        return self._kjor("rev-parse", f"{commit}:{sti}").strip()

    def logg(self, hode: str, *, utenom: str, antall: int = 50) -> list[Commit]:
        """Commitene bakover langs første forelder, nyeste først, uten dem som ligger på `utenom`."""
        ut = self._kjor(
            "log", "--first-parent", f"-n{antall}", "--format=%H%x1f%P%x1f%B%x1e", hode, f"^{utenom}"
        )
        commits = []
        for post in ut.split("\x1e"):
            if not post.strip():
                continue
            sha, foreldre, melding = post.strip("\n").split("\x1f", 2)
            commits.append(Commit(sha, tuple(foreldre.split()), melding))
        return commits

    def commits_etter(self, fra: str, til: str, *, utenom: str) -> list[str]:
        """Commitene i fra..til uten merger og uten det som ligger på `utenom`, eldste først."""
        return self._kjor("rev-list", "--reverse", "--no-merges", f"{fra}..{til}", f"^{utenom}").split()

    def endrede_filer(self, fra: str, til: str) -> list[str]:
        return sorted(self._kjor("diff-tree", "-r", "--name-only", "--no-commit-id", fra, til).split())

    def lag_commit(self, base: str, sti: str, tekst: str, melding: str) -> str:
        """Commit med base som forelder og bare filen `sti` byttet. Indeksen og treet røres ikke."""
        blob = self._kjor("hash-object", "-w", "--stdin", inn=tekst).strip()
        with tempfile.TemporaryDirectory(prefix="sats-pr-indeks-") as tmp:
            indeks = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
            self._kjor("read-tree", base, miljo=indeks)
            self._kjor("update-index", "--add", "--cacheinfo", f"100644,{blob},{sti}", miljo=indeks)
            tre = self._kjor("write-tree", miljo=indeks).strip()
        return self._kjor("commit-tree", tre, "-p", base, "-F", "-", inn=melding, miljo=GIT_IDENTITET).strip()

    def plukk(self, commits: list[str], paa: str) -> str | None:
        """Legg commitene oppå `paa` med cherry-pick. None når det ikke går rent."""
        if not commits:
            return paa
        with tempfile.TemporaryDirectory(prefix="sats-pr-plukk-") as tmp:
            arbeid = Path(tmp) / "tre"
            self._kjor("worktree", "add", "--detach", str(arbeid), paa)
            try:
                svar = subprocess.run(
                    ["git", "-C", str(arbeid), "cherry-pick", "--allow-empty", *commits],
                    capture_output=True,
                    encoding="utf-8",
                    check=False,
                    env={**os.environ, **{k: v for k, v in GIT_IDENTITET.items() if "COMMITTER" in k}},
                )
                if svar.returncode != 0:
                    subprocess.run(["git", "-C", str(arbeid), "cherry-pick", "--abort"], capture_output=True)
                    return None
                return Git(arbeid).sha("HEAD")
            finally:
                self._kjor("worktree", "remove", "--force", str(arbeid))

    def push(self, commit: str, gren: str, forventet: str | None) -> None:
        """Force-push med lease: grenen må stå der jobben så den, ellers stopper pushen."""
        self._kjor(
            "push",
            f"--force-with-lease=refs/heads/{gren}:{forventet or ''}",
            self.remote,
            f"{commit}:refs/heads/{gren}",
        )

    def tving(self, commit: str, gren: str) -> None:
        """Sett en gren til commiten uansett hva den sto på. Bare for kopien av eierens arbeid."""
        self._kjor("push", "--force", self.remote, f"{commit}:refs/heads/{gren}")

    def slett(self, gren: str, forventet: str) -> None:
        self._kjor(
            "push", f"--force-with-lease=refs/heads/{gren}:{forventet}", self.remote, f":refs/heads/{gren}"
        )


# ---------------------------------------------------------------------------
# GitHub


class Gh:
    """Tynt lag over `gh` for PR-ene. I tørrkjøring stopper hver skriving med Feil."""

    def __init__(self, repo: str, *, bare_les: bool = False) -> None:
        self.repo = repo
        self.bare_les = bare_les

    def _kjor(self, *argv: str, skriver: bool = False) -> str:
        if skriver and self.bare_les:
            raise Feil(f"tørrkjøringen forsøkte å skrive: gh {' '.join(argv[:2])}")
        svar = subprocess.run(
            ["gh", *argv, "--repo", self.repo], capture_output=True, encoding="utf-8", check=False
        )
        if svar.returncode != 0:
            raise Feil(f"gh {' '.join(argv[:2])} feilet: {svar.stderr.strip()}")
        return svar.stdout

    def pr_liste(self) -> list[dict[str, Any]]:
        ut = self._kjor(
            "pr",
            "list",
            "--state",
            "all",
            "--limit",
            "500",
            "--json",
            "number,state,headRefName,headRefOid,isCrossRepository,createdAt,labels,isDraft,title,body",
        )
        return list(json.loads(ut))

    def opprett(self, gren: str, base: str, tittel: str, tekst: str, *, utkast: bool) -> int:
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as fil:
            fil.write(tekst)
        try:
            argv = ["pr", "create", "--head", gren, "--base", base, "--title", tittel]
            argv += ["--body-file", fil.name, "--label", ETIKETT]
            if utkast:
                argv.append("--draft")
            ut = self._kjor(*argv, skriver=True)
        finally:
            Path(fil.name).unlink()
        treff = re.search(r"/pull/(\d+)", ut)
        if not treff:
            raise Feil(f"gh pr create ga ikke et PR-nummer: {ut.strip()}")
        return int(treff[1])

    def rediger(self, nummer: int, tittel: str, tekst: str) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".md", encoding="utf-8", delete=False) as fil:
            fil.write(tekst)
        try:
            self._kjor("pr", "edit", str(nummer), "--title", tittel, "--body-file", fil.name, skriver=True)
        finally:
            Path(fil.name).unlink()

    def kommenter(self, nummer: int, tekst: str) -> None:
        self._kjor("pr", "comment", str(nummer), "--body", tekst, skriver=True)

    def lukk(self, nummer: int, tekst: str) -> None:
        self._kjor("pr", "close", str(nummer), "--comment", tekst, skriver=True)

    def etikett(self, nummer: int, etikett: str) -> None:
        self._kjor("pr", "edit", str(nummer), "--add-label", etikett, skriver=True)


# ---------------------------------------------------------------------------
# Tilstanden til en gren og hva som skal skje med den


class Handling(StrEnum):
    OPPRETT = "opprett"
    OPPDATER = "oppdater"
    UENDRET = "uendret"
    FLYTT = "flytt"
    FLYTT_KONFLIKT = "flytt_konflikt"
    NULLSTILL = "nullstill"
    EIER_HAR_SKREVET_OM = "eier_har_skrevet_om"
    AVVIST_AV_EIER = "avvist_av_eier"


# Handlingene som gir grenen nytt innhold fra jobben.
PUSHER = {Handling.OPPRETT, Handling.OPPDATER, Handling.FLYTT, Handling.NULLSTILL}

# Grunnen issuet får når en gren står uten åpen PR etter kjøringen.
GRUNN_UTEN_PR = {
    Handling.AVVIST_AV_EIER: (
        "sats-PR-en er lukket uten merge, og forslaget er det samme. Er avviket villet, før det opp i "
        "KJENTE_AVVIK med utløpsdato."
    ),
    Handling.EIER_HAR_SKREVET_OM: (
        "grenen finnes uten satsjobbens commit og uten åpen PR, så jobben rører den ikke. Slett grenen "
        "eller åpne PR-en for hånd."
    ),
    Handling.UENDRET: "grenen står uendret, men har ingen åpen PR.",
}


@dataclass(frozen=True)
class Robotcommit:
    """Jobbens commit på grenen. `ren` når den er urørt siden jobben laget den."""

    sha: str
    avtrykk: str
    fri_nettleie_sha: str
    ren: bool


@dataclass(frozen=True)
class Grentilstand:
    hode: str | None
    robot: Robotcommit | None
    eier_etter: bool
    aapen_pr: dict[str, Any] | None
    avvist_av_eier: bool
    fusjonert: bool = False


def vurder(tilstand: Grentilstand, nytt_avtrykk: str, robot_dso: str | None, ny_dso: str) -> Handling:
    """Hva som skal skje med grenen. Ren funksjon, så hver gren i tabellen over kan prøves alene.

    `robot_dso` er dso.py slik jobbens commit har den, `ny_dso` det jobben
    ville skrevet nå.
    """
    if tilstand.hode is None or tilstand.fusjonert:
        return Handling.OPPRETT
    robot = tilstand.robot
    if robot is None:
        return Handling.EIER_HAR_SKREVET_OM
    samme = robot.avtrykk == nytt_avtrykk
    if tilstand.aapen_pr is None and tilstand.avvist_av_eier and samme:
        return Handling.AVVIST_AV_EIER
    eier_har_rort = tilstand.eier_etter or not robot.ren
    if not samme:
        return Handling.NULLSTILL if eier_har_rort else Handling.OPPDATER
    if not robot.ren:
        # Eieren har endret jobbens egen commit. Den kan ikke skilles fra
        # eierens arbeid, så grenen står til forslaget endrer seg.
        return Handling.UENDRET
    if robot_dso == ny_dso:
        return Handling.UENDRET
    return Handling.FLYTT if tilstand.eier_etter else Handling.OPPDATER


# ---------------------------------------------------------------------------
# Kjøringen


@dataclass
class Planpost:
    """Én gren slik forberedelsen har laget den: ny dso.py, PR-tekst og commit-melding.

    Alt her er regnet ut uten token. Publiseringen leser bare dette og
    tilstanden på GitHub, og kjører verken skriveren eller satsforslag.
    """

    dso_id: str
    gyldig_fra: str
    gren: str
    endring: str
    avtrykk: str
    sha: str
    dso_tekst: str
    tittel: str
    tekst: str
    melding: str
    # Bare en retting i toppnivået. Den har ingen kontrolldato som kan holde PR-en rød.
    utkast: bool = False
    diff: str = ""

    def til_json(self) -> dict[str, Any]:
        return dict(self.__dict__)

    @classmethod
    def fra_json(cls, data: dict[str, Any]) -> Planpost:
        post = cls(**{k: data[k] for k in cls.__dataclass_fields__})
        # Planen er en fil mellom to steg. Grennavn og avtrykk kontrolleres på nytt.
        if post.gren != grennavn(post.dso_id, post.gyldig_fra) or not re.fullmatch(
            r"[0-9a-f]{64}", post.avtrykk
        ):
            raise Feil(f"planen har en gren som ikke stemmer med nettselskap og dato: {post.gren!r}")
        if (
            not SHA_MONSTER.fullmatch(post.sha)
            or post.endring not in (ENDRING_NY_VERSJON, ENDRING_RETTING)
            or not isinstance(post.utkast, bool)
        ):
            raise Feil(f"planen for {post.gren} har ugyldig commit-SHA eller endring")
        return post


@dataclass
class Forberedelse:
    """Det publiseringen trenger. Lagres som plan.json mellom de to stegene i workflowen."""

    base: str | None
    poster: list[Planpost] = field(default_factory=list)
    til_issue: list[dict[str, Any]] = field(default_factory=list)
    # Alle grener med forslag, også de som stoppet, så PR-ene deres ikke lukkes.
    alle_grener: list[str] = field(default_factory=list)
    med_hull: list[str] = field(default_factory=list)
    filter_ids: list[str] | None = None

    def til_json(self) -> dict[str, Any]:
        return {
            "base": self.base,
            "poster": [p.til_json() for p in self.poster],
            "til_issue": self.til_issue,
            "alle_grener": self.alle_grener,
            "med_hull": self.med_hull,
            "filter_ids": self.filter_ids,
        }

    @classmethod
    def fra_json(cls, data: dict[str, Any]) -> Forberedelse:
        base = data.get("base")
        if base is not None and not SHA_MONSTER.fullmatch(str(base)):
            raise Feil("planen har en base som ikke er en commit-SHA")
        return cls(
            base=base,
            poster=[Planpost.fra_json(p) for p in data.get("poster", [])],
            til_issue=list(data.get("til_issue", [])),
            alle_grener=[str(g) for g in data.get("alle_grener", [])],
            med_hull=[str(d) for d in data.get("med_hull", [])],
            filter_ids=data.get("filter_ids"),
        )


@dataclass
class Gruppeutfall:
    dso_id: str
    gyldig_fra: str
    gren: str
    handling: str
    pr: int | None = None
    tittel: str = ""
    tekst: str = ""
    diff: str = ""

    @property
    def dekket(self) -> bool:
        return self.pr is not None


@dataclass
class Utfall:
    aktiv: bool
    torrkjoring: bool
    grupper: list[Gruppeutfall] = field(default_factory=list)
    til_issue: list[dict[str, Any]] = field(default_factory=list)
    lukket: list[dict[str, Any]] = field(default_factory=list)
    beholdt: list[dict[str, Any]] = field(default_factory=list)
    eskalert: list[int] = field(default_factory=list)
    # Åpne sats-PR-er eldre enn grensen. Så lenge listen ikke er tom, ender jobben rød.
    gamle: list[dict[str, Any]] = field(default_factory=list)
    dekket: list[str] = field(default_factory=list)
    melding: str = ""

    def til_json(self) -> dict[str, Any]:
        return {
            "aktiv": self.aktiv,
            "torrkjoring": self.torrkjoring,
            "melding": self.melding,
            "grupper": [
                {
                    "dso_id": g.dso_id,
                    "gyldig_fra": g.gyldig_fra,
                    "gren": g.gren,
                    "handling": g.handling,
                    "pr": g.pr,
                    "dekket": g.dekket,
                }
                for g in self.grupper
            ],
            "til_issue": self.til_issue,
            "lukket": self.lukket,
            "beholdt": self.beholdt,
            "eskalert": self.eskalert,
            "gamle": self.gamle,
            "dekket": self.dekket,
        }


def til_issue_fra_forslag(data: dict[str, Any], filter_ids: set[str] | None) -> list[dict[str, Any]]:
    """Radene satsforslag.py ikke kunne gjøre til forslag, med grunnen."""
    rader = []
    for liste in ("ufullstendig", "ikke_forslag"):
        for rad in data.get(liste, []):
            if filter_ids and rad.get("dso_id") not in filter_ids:
                continue
            rader.append(
                {"dso_id": rad.get("dso_id"), "felt": rad.get("felt"), "grunn": rad.get("grunn", liste)}
            )
    for rad in data.get("avviste_filer", []):
        rader.append(
            {
                "dso_id": None,
                "felt": "inndata",
                "grunn": f"filen {rad.get('slug')}.yml i fri-nettleie er avvist",
            }
        )
    if data.get("ugyldige_filnavn"):
        rader.append(
            {
                "dso_id": None,
                "felt": "inndata",
                "grunn": f"{data['ugyldige_filnavn']} filnavn i fri-nettleie følger ikke mønsteret",
            }
        )
    return rader


_AVKRYSSET = re.compile(r"^- \[[xX]\] (.+)$", re.MULTILINE)


def bevar_kryss(gammel: str, ny: str) -> str:
    """Den nye PR-teksten med kryssene eieren har satt i den gamle, for punkter som står likt i begge."""
    krysset = set(_AVKRYSSET.findall(gammel or ""))
    return "\n".join(
        f"- [x] {linje[6:]}" if linje.startswith("- [ ] ") and linje[6:] in krysset else linje
        for linje in ny.split("\n")
    )


def _dso_fra_gren(gren: str) -> str:
    return gren.removeprefix(GREN_PREFIKS).split("/", 1)[0]


@dataclass
class Satsjobb:
    """Hele kjøringen, i to deler.

    `forbered` leser forslagene, kjører skriveren og rundturen og lager
    planen. Den trenger ikke tokenet og skal ikke ha det. `publiser` leser
    planen og tilstanden på GitHub og pusher, oppretter, endrer og lukker. Den
    kjører verken skriveren eller satsforslag. git, gh, skriveren og
    rundturen settes inn utenfra, så testene kan bytte dem.
    """

    git: Git | None
    gh: Gh | None
    skriver: Skriver | None
    rundtur: Rundtur | None
    dso_list: dict[str, Any]
    repo: str = STANDARD_REPO
    base: str = "HEAD"
    base_gren: str = "main"
    mappe: Path | None = None
    i_dag: date = field(default_factory=date.today)
    torrkjoring: bool = False
    eier: str | None = None
    eskaler_etter_dager: int = 21
    # Filen tørrkjøringen uten GitHub skriver forslagene inn i (en kopi).
    dso_fil: Path = REPO_ROOT / DSO_RELATIV

    def kjor(self, data: dict[str, Any], filter_ids: set[str] | None = None) -> Utfall:
        return self.publiser(self.forbered(data, filter_ids))

    # -- forberedelsen, uten token ----------------------------------------

    def forbered(self, data: dict[str, Any], filter_ids: set[str] | None = None) -> Forberedelse:
        forb = Forberedelse(base=None, til_issue=til_issue_fra_forslag(data, filter_ids))
        forb.filter_ids = sorted(filter_ids) if filter_ids else None
        # Et nettselskap med hull i kontrollen kan mangle forslag fordi det ikke
        # ble sjekket. Da sier fraværet ingenting, og PR-en blir stående.
        forb.med_hull = sorted(
            {str(r.get("dso_id")) for liste in ("ufullstendig", "ikke_forslag") for r in data.get(liste, [])}
        )
        if self.git is not None:
            forb.base = self.git.sha(self.base)
            self.git.hent_grener(self.base_gren)
            self._krev_hovedgren(forb.base)
            main_tekst = self.git.fil(forb.base, DSO_RELATIV)
        else:
            main_tekst = self.dso_fil.read_text(encoding="utf-8")
        dato = str(data.get("dato", self.i_dag.isoformat()))
        for gruppe in grupper(data, filter_ids):
            try:
                forb.alle_grener.append(gruppe.gren)
                post = self._planlegg(gruppe, main_tekst, dato)
            except Feil as feil:
                forb.til_issue.append(
                    {"dso_id": gruppe.dso_id, "felt": "sats-pr", "grunn": f"jobben stoppet: {feil}"}
                )
                continue
            if isinstance(post, dict):
                forb.til_issue.append(post)
            else:
                forb.poster.append(post)
        return forb

    def _planlegg(self, gruppe: Gruppe, main_tekst: str, dato: str) -> Planpost | dict[str, Any]:
        gren = gruppe.gren  # kontrollerer dso_id og gyldig_fra før noe brukes
        oppforing = dict(self.dso_list.get(gruppe.dso_id) or {})
        robot = self._robotcommit(gren) if self.git is not None else None
        # Samme tall som sist: behold fri-nettleie-commiten fra grenen, så
        # forslag_fra i versjonen og dermed filen er den samme.
        sha = robot.fri_nettleie_sha if robot and robot.avtrykk == gruppe.avtrykk else gruppe.sha
        if not SHA_MONSTER.fullmatch(sha):
            raise Feil(f"fri-nettleie-commiten {sha!r} er ikke 40 heksadesimale tegn")
        if self.skriver is None:
            raise Feil("forberedelsen trenger skriveren")
        skrevet = self.skriver(med_sha(gruppe.forslag, sha), gruppe.dso_id, main_tekst)
        if skrevet.tekst is None:
            for_haand = skrevet.kode == SKRIVER_FOR_HAAND
            return {
                "dso_id": gruppe.dso_id,
                "felt": "for hånd" if for_haand else "skriveren",
                "grunn": (
                    f"forslaget fra {gruppe.gyldig_fra} må føres inn for hånd: {skrevet.melding}"
                    if for_haand
                    else f"skriveren avviste forslaget fra {gruppe.gyldig_fra}: {skrevet.melding}"
                ),
            }
        if skrevet.tekst == main_tekst:
            return {
                "dso_id": gruppe.dso_id,
                "felt": "skriveren",
                "grunn": f"skriveren fant forslaget fra {gruppe.gyldig_fra} alt ført inn på main",
            }
        if self.rundtur is not None and self.mappe is not None:
            igjen = [
                f
                for f in self.rundtur(skrevet.tekst, gruppe.dso_id, self.mappe, gruppe.sha, dato)
                if f["gyldig_fra"] == gruppe.gyldig_fra
            ]
            if igjen:
                return {
                    "dso_id": gruppe.dso_id,
                    "felt": "rundtur",
                    "grunn": (
                        f"satsforslag mot den skrevne filen ga fortsatt forslag fra {gruppe.gyldig_fra}, "
                        "så endringen går ikke rundt"
                    ),
                }
        return Planpost(
            dso_id=gruppe.dso_id,
            gyldig_fra=gruppe.gyldig_fra,
            gren=gren,
            endring=gruppe.endring,
            avtrykk=gruppe.avtrykk,
            sha=sha,
            dso_tekst=skrevet.tekst,
            tittel=pr_tittel(gruppe, oppforing),
            tekst=pr_tekst(gruppe, skrevet.rapport, oppforing, self.repo, sha),
            melding=commit_melding(gruppe, oppforing, sha, _blob_sha(skrevet.tekst)),
            utkast=gruppe.endring == ENDRING_RETTING and not any(f["tariff_sti"] for f in gruppe.forslag),
            diff=str(skrevet.rapport.get("diff", "")),
        )

    # -- publiseringen, med token -----------------------------------------

    def publiser(self, forb: Forberedelse) -> Utfall:
        utfall = Utfall(aktiv=True, torrkjoring=self.torrkjoring, til_issue=list(forb.til_issue))
        filter_ids = set(forb.filter_ids) if forb.filter_ids else None
        prer: list[dict[str, Any]] = []
        base = forb.base
        if self.git is not None and self.gh is not None:
            if base is None or self.git.sha(self.base) != base:
                raise Feil("planen er laget fra en annen commit enn den publiseringen står på")
            self.git.hent_grener(self.base_gren)
            self._krev_hovedgren(base)
            prer = [
                p
                for p in self.gh.pr_liste()
                if str(p.get("headRefName", "")).startswith(GREN_PREFIKS) and not p.get("isCrossRepository")
            ]
        for post in forb.poster:
            g = Gruppeutfall(
                post.dso_id,
                post.gyldig_fra,
                post.gren,
                "plan",
                tittel=post.tittel,
                tekst=post.tekst,
                diff=post.diff,
            )
            if self.git is not None and self.gh is not None and base is not None:
                try:
                    self._publiser_post(g, post, base, prer)
                except Feil as feil:
                    utfall.til_issue.append(
                        {"dso_id": post.dso_id, "felt": "sats-pr", "grunn": f"jobben stoppet: {feil}"}
                    )
                    g.handling, g.pr = "feil", None
                if not self.torrkjoring and not g.dekket and g.handling in GRUNN_UTEN_PR:
                    utfall.til_issue.append(
                        {
                            "dso_id": post.dso_id,
                            "felt": "sats-pr",
                            "grunn": GRUNN_UTEN_PR[Handling(g.handling)],
                        }
                    )
            utfall.grupper.append(g)

        if self.git is not None and self.gh is not None and base is not None:
            self._lukk_uten_forslag(prer, forb, filter_ids, utfall)
            self._gamle_og_eskalering(prer, filter_ids, utfall)
        utfall.dekket = self._dekket(forb, utfall)
        return utfall

    def _publiser_post(self, g: Gruppeutfall, post: Planpost, base: str, prer: list[dict[str, Any]]) -> None:
        assert self.git is not None
        tilstand = self._tilstand(post.gren, prer)
        robot_dso = self.git.fil(tilstand.robot.sha, DSO_RELATIV) if tilstand.robot else None
        handling = vurder(tilstand, post.avtrykk, robot_dso, post.dso_tekst)
        g.handling = handling.value
        g.pr = int(tilstand.aapen_pr["number"]) if tilstand.aapen_pr else None
        if not self.torrkjoring:
            self._utfor(g, post, tilstand, handling, base)

    def _hovedref(self) -> str:
        assert self.git is not None
        return f"refs/remotes/{self.git.remote}/{self.base_gren}"

    def _robotcommit(self, gren: str) -> Robotcommit | None:
        """Jobbens commit på grenen, lett etter bare blant commitene som ikke ligger på hovedgrenen.

        En sats-PR som er merget med rebase eller squash, legger en commit med
        markørene på main. Den sier ingenting om en annen gren, og regnes ikke
        med.
        """
        assert self.git is not None
        hode = self.git.fjerngren(gren)
        if hode is None:
            return None
        for commit in self.git.logg(hode, utenom=self._hovedref()):
            markorer = les_markorer(commit.melding)
            if MARKOR_AVTRYKK in markorer:
                ren = (
                    len(commit.foreldre) == 1
                    and markorer.get(MARKOR_DSO) == self.git.blob(commit.sha, DSO_RELATIV)
                    and self.git.endrede_filer(commit.foreldre[0], commit.sha) == [DSO_RELATIV]
                )
                return Robotcommit(commit.sha, markorer[MARKOR_AVTRYKK], markorer.get(MARKOR_SHA, ""), ren)
        return None

    def _tilstand(self, gren: str, prer: list[dict[str, Any]]) -> Grentilstand:
        assert self.git is not None
        hode = self.git.fjerngren(gren)
        for_grenen = [p for p in prer if p.get("headRefName") == gren]
        aapen = next((p for p in for_grenen if p.get("state") == "OPEN"), None)
        if hode is None:
            return Grentilstand(None, None, False, aapen, False)
        if self.git.er_forfar(hode, self._hovedref()):
            # Grenen er merget og ikke slettet. Den har ingenting utenfor main, og
            # en ny endring fra samme dato får en ny gren oppå den gamle.
            return Grentilstand(hode, None, False, aapen, False, fusjonert=True)
        robot = self._robotcommit(gren)
        avvist = any(p.get("state") == "CLOSED" and p.get("headRefOid") == hode for p in for_grenen)
        return Grentilstand(hode, robot, robot is not None and robot.sha != hode, aapen, avvist)

    def _eierens_commits(self, tilstand: Grentilstand) -> list[str]:
        """Commitene eieren har lagt oppå jobbens, uten det som kom inn fra main ved en merge."""
        assert self.git is not None and tilstand.robot is not None and tilstand.hode is not None
        return self.git.commits_etter(tilstand.robot.sha, tilstand.hode, utenom=self._hovedref())

    def _utfor(
        self, g: Gruppeutfall, post: Planpost, tilstand: Grentilstand, handling: Handling, base: str
    ) -> None:
        assert self.git is not None and self.gh is not None
        utkast = post.utkast
        if handling in PUSHER:
            commit = self.git.lag_commit(base, DSO_RELATIV, post.dso_tekst, post.melding)
            endret = self.git.endrede_filer(base, commit)
            if endret != [DSO_RELATIV]:
                raise Feil(f"jobbens commit rører {endret}, bare {DSO_RELATIV} er lov")
            hode = commit
            eierens: list[str] = []
            if (
                tilstand.robot is not None
                and tilstand.hode is not None
                and tilstand.hode != tilstand.robot.sha
            ):
                eierens = self._eierens_commits(tilstand)
            if handling == Handling.FLYTT:
                flyttet = self.git.plukk(eierens, commit)
                if flyttet is None:
                    g.handling = Handling.FLYTT_KONFLIKT.value
                    return
                hode = flyttet
            forrige = None
            if handling == Handling.NULLSTILL and tilstand.hode is not None:
                # Eierens arbeid forsvinner fra PR-grenen. Det tas vare på i en egen gren.
                forrige = grennavn(post.dso_id, post.gyldig_fra).replace(GREN_PREFIKS, FORRIGE_PREFIKS, 1)
                self.git.tving(tilstand.hode, forrige)
            self.git.push(hode, post.gren, tilstand.hode)
            if g.pr is None:
                g.pr = self.gh.opprett(post.gren, self.base_gren, post.tittel, post.tekst, utkast=utkast)
                return
            samme_tall = tilstand.robot is not None and tilstand.robot.avtrykk == post.avtrykk
            gammel_tekst = str((tilstand.aapen_pr or {}).get("body") or "")
            # Kryssene i sjekklisten gjelder tallene. Er tallene de samme, står de.
            ny_tekst = bevar_kryss(gammel_tekst, post.tekst) if samme_tall else post.tekst
            if (post.tittel, ny_tekst) != (str((tilstand.aapen_pr or {}).get("title") or ""), gammel_tekst):
                self.gh.rediger(g.pr, post.tittel, ny_tekst)
            if not samme_tall and handling in (Handling.NULLSTILL, Handling.OPPDATER):
                self.gh.kommenter(g.pr, nullstillingskommentar(tilstand, forrige, eierens))
        elif g.pr is None and handling == Handling.UENDRET:
            # Grenen står, men PR-en mangler (for eksempel merget uten at forslaget forsvant).
            g.pr = self.gh.opprett(post.gren, self.base_gren, post.tittel, post.tekst, utkast=utkast)

    def _krev_hovedgren(self, base: str) -> None:
        """PR-ene går mot hovedgrenen. En base utenfor den ville tatt med commits som aldri har vært der."""
        assert self.git is not None
        if not self.git.er_forfar(base, self._hovedref()):
            raise Feil(
                f"basen {base[:12]} ligger ikke på {self.base_gren}. Kjør jobben fra {self.base_gren}."
            )

    # -- PR-er uten forslag, gamle PR-er og eskalering ---------------------

    def _lukk_uten_forslag(
        self, prer: list[dict[str, Any]], forb: Forberedelse, filter_ids: set[str] | None, utfall: Utfall
    ) -> None:
        assert self.git is not None and self.gh is not None
        aktive = set(forb.alle_grener)
        for pr in prer:
            gren = str(pr["headRefName"])
            if pr.get("state") != "OPEN" or gren in aktive:
                continue
            dso_id = _dso_fra_gren(gren)
            if filter_ids and dso_id not in filter_ids:
                continue
            rad = {"dso_id": dso_id, "gren": gren, "pr": pr["number"]}
            if dso_id in forb.med_hull:
                utfall.beholdt.append({**rad, "grunn": "nettselskapet ble ikke kontrollert uten hull"})
                continue
            tilstand = self._tilstand(gren, prer)
            if tilstand.robot is None or not tilstand.robot.ren or tilstand.eier_etter:
                utfall.beholdt.append({**rad, "grunn": "eieren har endret grenen"})
                continue
            if self.torrkjoring:
                utfall.lukket.append(rad)
                continue
            self.gh.lukk(
                int(pr["number"]),
                "Forslaget er borte: fri-nettleie og dso.py stemmer overens for dette nettselskapet nå, eller "
                "avviket er ført opp som unntak i KJENTE_AVVIK. Lukker automatisk.",
            )
            if tilstand.hode:
                self.git.slett(gren, tilstand.hode)
            utfall.lukket.append(rad)

    def _gamle_og_eskalering(
        self, prer: list[dict[str, Any]], filter_ids: set[str] | None, utfall: Utfall
    ) -> None:
        """Åpne sats-PR-er eldre enn grensen: listes hver kjøring, og får etikett og kommentar første gang."""
        assert self.gh is not None
        for pr in prer:
            if pr.get("state") != "OPEN":
                continue
            gren = str(pr["headRefName"])
            if filter_ids and _dso_fra_gren(gren) not in filter_ids:
                continue
            opprettet = datetime.fromisoformat(str(pr["createdAt"]).replace("Z", "+00:00")).date()
            dager = (self.i_dag - opprettet).days
            if dager < self.eskaler_etter_dager:
                continue
            utfall.gamle.append({"pr": int(pr["number"]), "gren": gren, "dager": dager})
            if ETIKETT_ESKALERT in {e.get("name") for e in pr.get("labels", [])}:
                continue
            utfall.eskalert.append(int(pr["number"]))
            if self.torrkjoring:
                continue
            self.gh.etikett(int(pr["number"]), ETIKETT_ESKALERT)
            hvem = f"@{self.eier} " if self.eier and re.fullmatch(r"[A-Za-z0-9-]+", self.eier) else ""
            self.gh.kommenter(
                int(pr["number"]),
                f"{hvem}sats-PR-en har stått åpen i {dager} dager. Satsen når ikke brukerne før den er "
                "kontrollert, merget og sluppet. Den ukentlige jobben ender rød til PR-en er merget eller "
                "lukket. Er avviket villet, lukk PR-en og før det opp i KJENTE_AVVIK.",
            )

    def _dekket(self, forb: Forberedelse, utfall: Utfall) -> list[str]:
        """Nettselskapene der hvert forslag har en åpen PR og ingenting står igjen til issue-flyten."""
        i_issue = {r.get("dso_id") for r in utfall.til_issue}
        per_dso: dict[str, list[bool]] = {}
        for g in utfall.grupper:
            per_dso.setdefault(g.dso_id, []).append(g.dekket)
        med_forslag = {_dso_fra_gren(g) for g in forb.alle_grener}
        return sorted(d for d in med_forslag if d not in i_issue and per_dso.get(d) and all(per_dso[d]))


def nullstillingskommentar(tilstand: Grentilstand, forrige: str | None, eierens: list[str]) -> str:
    """Kommentaren når tallene er endret: hva som skjedde, og hvordan det gamle hentes tilbake."""
    deler = [
        "Tallene i forslaget er endret siden forrige kjøring, så grenen er laget på nytt fra main, og "
        "kontrollen må gjøres på nytt. Kryssene i sjekklisten er tatt bort av samme grunn."
    ]
    if forrige and tilstand.hode:
        deler.append(
            f"Det som sto i grenen før, ligger på commit {tilstand.hode} og på grenen `{forrige}`. "
            f"Hent det med `git fetch origin {forrige}`."
        )
        if eierens:
            deler.append(
                "Endringene som var gjort i grenen, legges tilbake oppå den nye med "
                f"`git cherry-pick {' '.join(eierens)}`, og tallene må da leses mot prislisten igjen."
            )
        else:
            deler.append(
                f"Endringene lå i selve commiten. `git diff HEAD {tilstand.hode} -- {DSO_RELATIV}` viser dem."
            )
    return "\n\n".join(deler)


def _blob_sha(tekst: str) -> str:
    """Git sin blob-SHA for teksten, regnet uten git, så markøren kan skrives før commiten finnes."""
    innhold = tekst.encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(innhold) + innhold, usedforsecurity=False).hexdigest()


# ---------------------------------------------------------------------------
# Sammendrag og utdata


def sammendrag(utfall: Utfall) -> str:
    """Markdown for kjøringens sammendrag i Actions."""
    deler = ["## Sats-PR-er"]
    if utfall.melding:
        # Meldingen er jobbens egen faste tekst.
        deler.append(utfall.melding)
    if utfall.torrkjoring:
        deler.append("Tørrkjøring: ingenting er pushet, opprettet, endret eller lukket.")
    if utfall.grupper:
        linjer = ["| Nettselskap | Fra | Gren | Handling | PR |", "| --- | --- | --- | --- | --- |"]
        for g in utfall.grupper:
            pr = "" if g.pr is None else f"#{g.pr}"
            linjer.append(f"| {kode(g.dso_id)} | {g.gyldig_fra} | {kode(g.gren)} | {g.handling} | {pr} |")
        deler.append("\n".join(linjer))
    elif utfall.aktiv:
        deler.append("Ingen forslag.")
    for overskrift, rader in (("Lukket", utfall.lukket), ("Beholdt uten forslag", utfall.beholdt)):
        if rader:
            deler.append(
                f"{overskrift}:\n"
                + "\n".join(
                    f"- #{r['pr']} {kode(r['gren'])}"
                    + (f": {trygg_tekst(r['grunn'])}" if r.get("grunn") else "")
                    for r in rader
                )
            )
    if utfall.gamle:
        deler.append(
            "Sats-PR-er som har stått åpne lenger enn grensen. Jobben ender rød til de er merget eller lukket:\n"
            + "\n".join(f"- #{r['pr']} {kode(r['gren'])}, {r['dager']} dager" for r in utfall.gamle)
        )
    if utfall.eskalert:
        deler.append(
            "Eskalert for første gang i denne kjøringen: " + ", ".join(f"#{n}" for n in utfall.eskalert)
        )
    if utfall.til_issue:
        deler.append(issue_tekst(utfall))
    if utfall.torrkjoring:
        for g in utfall.grupper:
            if g.tekst:
                deler.append(
                    f"<details><summary>{kode(g.gren)}: {trygg_tekst(g.tittel)}</summary>\n\n{g.tekst}\n"
                    f"```diff\n{g.diff.replace('```', '\u02bc' * 3)}```\n\n</details>"
                )
    return "\n\n".join(deler) + "\n"


def issue_tekst(utfall: Utfall) -> str:
    """Delen av issuet som sier hva som ikke ble sats-PR, og hvorfor."""
    if not utfall.til_issue:
        return ""
    linjer = [
        "### Ikke sats-PR",
        "",
        "Dette kunne ikke bli en ferdig endring i en sats-PR og må ses på for hånd:",
        "",
    ]
    for rad in sorted(utfall.til_issue, key=lambda r: (str(r.get("dso_id")), str(r.get("felt")))):
        hvem = kode(rad["dso_id"]) if rad.get("dso_id") else "fri-nettleie"
        linjer.append(f"- {hvem} ({trygg_tekst(rad.get('felt'), 40)}): {trygg_tekst(rad.get('grunn'))}")
    return "\n".join(linjer) + "\n"


def skriv_utdata(utfall: Utfall, args: argparse.Namespace) -> None:
    if args.utfall:
        args.utfall.write_text(
            json.dumps(utfall.til_json(), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    tekst = sammendrag(utfall)
    if args.sammendrag:
        args.sammendrag.write_text(tekst, encoding="utf-8")
    else:
        sys.stdout.write(tekst)
    if args.issue_tekst:
        args.issue_tekst.write_text(issue_tekst(utfall), encoding="utf-8")
    sti = os.environ.get("GITHUB_OUTPUT")
    if sti:
        with open(sti, "a", encoding="utf-8") as ut:
            ut.write(f"aktiv={'true' if utfall.aktiv else 'false'}\n")
            ut.write(f"dekket={','.join(utfall.dekket)}\n")
            gamle = " ".join("#" + str(r["pr"]) for r in utfall.gamle)
            ut.write(f"gamle_prer={gamle}\n")


def _last_dso_list() -> dict[str, Any]:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import sjekk_mot_fri_nettleie as sjekk

    return dict(sjekk.DSO_LIST)


TOKENVARIABLER = ("GH_TOKEN", "GITHUB_TOKEN", "SATS_PR_TOKEN", "GH_ENTERPRISE_TOKEN")
PLANFIL = "plan.json"


def lag_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    fase = p.add_mutually_exclusive_group()
    fase.add_argument(
        "--forbered",
        type=Path,
        metavar="MAPPE",
        help="bare forberedelsen: skriv planen til MAPPE/plan.json. Kjører uten token og nekter med det.",
    )
    fase.add_argument(
        "--publiser",
        type=Path,
        metavar="MAPPE",
        help="bare publiseringen: les MAPPE/plan.json og push, opprett, endre og lukk. Kjører ikke skriveren.",
    )
    p.add_argument("--forslag", type=Path, help="JSON fra satsforslag.py. Kreves uten --publiser")
    p.add_argument("--mappe", type=Path, help="tariffer/ i klonen av fri-nettleie, for rundturen")
    p.add_argument("--repo", help="eier/navn på GitHub. Kreves uten --dry-run")
    p.add_argument("--base", default="HEAD", help="commiten grenene lages fra (default: HEAD)")
    p.add_argument("--base-gren", default="main", help="grenen PR-ene går mot (default: main)")
    p.add_argument("--dso", help="kommaseparert liste: bare disse nettselskapene røres")
    p.add_argument("--dry-run", action="store_true", help="skriv planen, push og endre ingenting")
    p.add_argument(
        "--dso-fil",
        type=Path,
        default=REPO_ROOT / DSO_RELATIV,
        help="dso.py tørrkjøringen uten --repo skriver inn i (default: repoets). Filen endres ikke.",
    )
    p.add_argument("--utfall", type=Path, help="skriv utfallet som JSON hit")
    p.add_argument("--sammendrag", type=Path, help="skriv sammendraget hit i stedet for til stdout")
    p.add_argument("--issue-tekst", type=Path, help="skriv delen til pris-drift-issuet hit")
    p.add_argument("--eier", help="GitHub-brukeren som nevnes ved eskalering")
    p.add_argument("--eskaler-etter-dager", type=int, default=21)
    return p


def _bruksfeil(args: argparse.Namespace) -> str | None:
    if args.repo is not None and not REPO_MONSTER.fullmatch(args.repo):
        return f"--repo må være eier/navn, ikke {args.repo!r}"
    if args.publiser is not None:
        if args.forslag is not None or args.mappe is not None:
            return "--publiser leser bare planen. --forslag og --mappe hører til forberedelsen"
        if not args.repo:
            return "--publiser krever --repo"
        return None
    if args.forslag is None:
        return "--forslag kreves"
    if args.forbered is not None:
        tokens = [navn for navn in TOKENVARIABLER if os.environ.get(navn)]
        if tokens:
            return f"forberedelsen skal kjøre uten token, men {', '.join(tokens)} er satt"
        return None
    if not args.dry_run and not args.repo:
        return "--repo kreves uten --dry-run"
    if not args.dry_run and args.mappe is None:
        return "--mappe kreves uten --dry-run, for rundturen"
    return None


def main(argv: list[str] | None = None) -> int:
    args = lag_parser().parse_args(argv)
    if feil := _bruksfeil(args):
        print(f"[!] {feil}", file=sys.stderr)
        return EXIT_BRUK
    filter_ids = {d.strip() for d in args.dso.split(",") if d.strip()} if args.dso else None
    data: dict[str, Any] = {}
    forb: Forberedelse | None = None
    try:
        if args.publiser is not None:
            forb = Forberedelse.fra_json(json.loads((args.publiser / PLANFIL).read_text(encoding="utf-8")))
        else:
            data = json.loads(args.forslag.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as feil:
        print(f"[!] kan ikke lese planen eller forslagene: {feil}", file=sys.stderr)
        return EXIT_BRUK
    except Feil as feil:
        print(f"[!] {feil}", file=sys.stderr)
        return EXIT_BRUK

    skal_skrive = args.forbered is None and not args.dry_run
    if skal_skrive and not os.environ.get("GH_TOKEN"):
        utfall = Utfall(
            aktiv=False,
            torrkjoring=False,
            melding=(
                "Tokenet til sats-PR-ene mangler (GitHub-appen er ikke satt opp), så sats-PR-er lages ikke. "
                "Issue-flyten går som før. Oppsettet står i docs/satsvedlikehold.md under «Appen til sats-PR-ene»."
            ),
        )
        print(f"::notice::{utfall.melding}")
        skriv_utdata(utfall, args)
        return EXIT_OK

    med_github = args.repo is not None
    jobb = Satsjobb(
        git=Git(REPO_ROOT) if med_github else None,
        gh=Gh(args.repo, bare_les=args.dry_run) if med_github and args.forbered is None else None,
        skriver=SkriverCli() if args.publiser is None else None,
        rundtur=RundturCli() if args.mappe and args.publiser is None else None,
        dso_list=_last_dso_list() if args.publiser is None else {},
        repo=args.repo or STANDARD_REPO,
        base=args.base,
        base_gren=args.base_gren,
        mappe=args.mappe,
        torrkjoring=args.dry_run,
        eier=args.eier,
        eskaler_etter_dager=args.eskaler_etter_dager,
        dso_fil=args.dso_fil,
    )
    try:
        if args.forbered is not None:
            forb = jobb.forbered(data, filter_ids)
            args.forbered.mkdir(parents=True, exist_ok=True)
            (args.forbered / PLANFIL).write_text(
                json.dumps(forb.til_json(), indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            print(
                f"Planen har {len(forb.poster)} gren(er) og {len(forb.til_issue)} rad(er) til issue-flyten."
            )
            return EXIT_OK
        utfall = jobb.publiser(forb) if forb is not None else jobb.kjor(data, filter_ids)
    except Feil as feil:
        print(f"[!] {feil}", file=sys.stderr)
        return EXIT_FEIL
    skriv_utdata(utfall, args)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
