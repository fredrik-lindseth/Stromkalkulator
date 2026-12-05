#!/usr/bin/env python3
"""Kalendervakt for de nasjonale satsene: står neste års satser i const.py?

Forbruksavgift, Enova-påslag, mva, strømstøtteterskel og Norgespris vedtas for
ett år om gangen. Glemmes et år, regner integrasjonen videre med fjorårets
avgifter og terskel og viser Norgespris som ukjent, og det merkes først av
brukerne etter nyttår. Vakten sier fra mens det ennå er tid.

Hver sats for hvert kontrollerte år får én av tre tilstander:

    ført      året står i tabellen i const.py
    venter    året mangler, men står i VENTER_PAA_VEDTAK med hvor vedtaket
              skal leses og en utløpsdato
    mangler   året mangler, og ingen har skrevet ned at det venter, eller
              oppføringen har løpt ut

Året som går kontrolleres alltid. Fra 1. november kontrolleres også neste år.
«Mangler» er en feil for begge. «Venter» er en feil fra året har begynt.
Exit 0 når ingenting er feil, 1 ellers.

Vakten lister i tillegg unntakene i drift-vakten mot fri-nettleie som løper ut
innen 30 dager, og sier fra når en ordning nærmer seg sluttåret i forskriften.
Det er merknader og endrer ikke exit-koden.

Bruk:
    python3 scripts/sjekk_aarssatser.py
    python3 scripts/sjekk_aarssatser.py --dato 2026-12-05
    python3 scripts/sjekk_aarssatser.py --json-ut resultat.json

Bare standardbiblioteket, så vakten kan kjøres med hvilken som helst python3.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import sys
import types
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
FRI_NETTLEIE_VAKT = REPO_ROOT / "scripts" / "sjekk_mot_fri_nettleie.py"

# Samme syntetiske pakke som drift-vakten mot fri-nettleie bruker: const.py
# importerer dso relativt, og pakkens __init__.py krever Home Assistant.
if "_sk" not in sys.modules:
    _pkg = types.ModuleType("_sk")
    _pkg.__path__ = [str(REPO_ROOT / "custom_components" / "stromkalkulator")]  # type: ignore[attr-defined]
    sys.modules["_sk"] = _pkg
const = importlib.import_module("_sk.const")

# Neste år kontrolleres fra denne datoen. Statsbudsjettet legges fram i oktober
# og vedtas i desember, så november gir en måned til å se hva som kommer.
NESTE_AAR_FRA_MAANED = 11
UNNTAK_VARSEL_DAGER = 30


class Tilstand(StrEnum):
    FORT = "ført"
    VENTER = "venter"
    MANGLER = "mangler"
    UTENFOR = "utenfor ordningen"


@dataclass(frozen=True)
class Sats:
    """Én tabell i const.py, lest gjennom det offentlige oppslaget.

    Vakten spør `kjent` og aldri tabellen direkte, så den tåler at tabellene
    slås sammen eller skifter form så lenge oppslagene består.

    `gjelder_fra` og `gjelder_til` er perioden satsen skal finnes for. Utenfor
    den er et manglende år ikke en feil: avgiftstabellen begynner med vilje i
    2026, og ordningene har et sluttår i forskriften.
    """

    navn: str
    tittel: str
    kilder: tuple[str, ...]
    kjent: Callable[[date], bool]
    gjelder_fra: date
    gjelder_til: date | None = None

    def kontrolldato(self, aar: int) -> date:
        """Første dag i året satsen skal gjelde. Den må ha en sats."""
        return max(date(aar, 1, 1), self.gjelder_fra)

    def i_ordningen(self, aar: int) -> bool:
        if aar < self.gjelder_fra.year:
            return False
        return self.gjelder_til is None or aar <= self.gjelder_til.year


# Lambdaene slår opp i `const` når de kalles, ikke når modulen lastes. Det er det
# som lar testene bytte et oppslag med monkeypatch uten å røre de ekte tabellene.
SATSER: tuple[Sats, ...] = (
    Sats(
        navn="nasjonale_avgifter",
        tittel="Forbruksavgift, Enova-påslag og mva",
        kilder=(
            # Forbruksavgiften: Stortingets avgiftsvedtak, gjengitt per år her.
            "https://www.skatteetaten.no/satser/elektrisk-kraft/",
            # Enova-påslaget: forskrift om Energifondet § 3.
            "https://lovdata.no/dokument/SF/forskrift/2001-12-10-1377",
            # Mva: alminnelig sats, Stortingets vedtak om merverdiavgift.
            "https://www.skatteetaten.no/satser/merverdiavgift/",
        ),
        kjent=lambda dato: bool(const.nasjonale_avgifter_kjent(dato)),
        # Tabellen begynner med 2026. 2025 hadde egen vintersats og står ikke der.
        gjelder_fra=date(2026, 1, 1),
    ),
    Sats(
        navn="stromstotte_terskel",
        tittel="Strømstøtteterskel",
        # Forskrift om strømstønad § 5 setter terskelen per år.
        kilder=("https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791",),
        kjent=lambda dato: bool(const.stromstotte_terskel_kjent(dato)),
        # Forskriften § 2: forbruk fra 15. september 2025 til 31. desember 2029.
        gjelder_fra=date(2025, 9, 15),
        gjelder_til=date(2029, 12, 31),
    ),
    Sats(
        navn="norgespris",
        tittel="Norgespris",
        # Forskrift om Norgespris § 10 setter referanseprisen.
        kilder=("https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790",),
        kjent=lambda dato: const.get_norgespris_eks_mva_ved(dato) is not None,
        # Forskriften § 2: forbruk fra 1. oktober 2025 til 31. desember 2029.
        gjelder_fra=date(2025, 10, 1),
        gjelder_til=date(2029, 12, 31),
    ),
)


@dataclass(frozen=True)
class Venter:
    """Et år som er sjekket og ennå ikke vedtatt, med utløpsdato.

    En oppføring sier at noen har lest kilden og sett at satsen ikke er fastsatt
    ennå, og hvor vedtaket skal leses når det kommer. Den demper vakten i
    november og desember. Fra 1. januar i året demper den ingenting, og etter
    `gyldig_til` (eksklusiv) heller ikke før: stillheten er lånt, ikke gitt.
    """

    sats: str
    aar: int
    vedtak: str
    gyldig_til: date


# Ingen oppføring her betyr at ingen har sjekket. Legg inn en oppføring først
# når kilden er lest og satsen ikke står der ennå. Fjern den når satsen er ført.
#
# 2027, lest 5. desember 2026: forskrift om strømstønad § 5 har terskel til og
# med 31. desember 2026, forskrift om Norgespris § 10 har referansepris til
# 31. desember 2026, og Skatteetatens side for elektrisk kraft har ikke 2027.
# Statsbudsjettet er til behandling i Stortinget. Forrige endring av § 5 er
# datert 18. desember 2025, så oppføringene løper ut mandag 21. desember og
# kildene må leses på nytt da.
VENTER_PAA_VEDTAK: tuple[Venter, ...] = (
    Venter(
        sats="nasjonale_avgifter",
        aar=2027,
        vedtak="https://www.skatteetaten.no/satser/elektrisk-kraft/",
        gyldig_til=date(2026, 12, 21),
    ),
    Venter(
        sats="stromstotte_terskel",
        aar=2027,
        vedtak="https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791",
        gyldig_til=date(2026, 12, 21),
    ),
    Venter(
        sats="norgespris",
        aar=2027,
        vedtak="https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790",
        gyldig_til=date(2026, 12, 21),
    ),
)


@dataclass(frozen=True)
class Funn:
    sats: Sats
    aar: int
    tilstand: Tilstand
    feil: bool
    venter: Venter | None = None
    utlopt_venter: Venter | None = None


@dataclass(frozen=True)
class UnntakFrist:
    dso_id: str
    felt: str
    gyldig_til: date


@dataclass(frozen=True)
class Resultat:
    dato: date
    funn: tuple[Funn, ...]
    overflodige_venter: tuple[Venter, ...]
    utlopende_unntak: tuple[UnntakFrist, ...]
    merknader: tuple[str, ...]

    @property
    def feil(self) -> tuple[Funn, ...]:
        return tuple(f for f in self.funn if f.feil)


def kontrollerte_aar(dato: date) -> tuple[int, ...]:
    """Året som går, og fra 1. november også neste år."""
    if dato.month >= NESTE_AAR_FRA_MAANED:
        return (dato.year, dato.year + 1)
    return (dato.year,)


def _finn_venter(venteliste: Sequence[Venter], sats: Sats, aar: int) -> Venter | None:
    return next((v for v in venteliste if v.sats == sats.navn and v.aar == aar), None)


def vurder_sats(sats: Sats, aar: int, dato: date, venteliste: Sequence[Venter]) -> Funn:
    """Tilstanden til én sats for ett år, sett fra `dato`."""
    if not sats.i_ordningen(aar):
        return Funn(sats, aar, Tilstand.UTENFOR, feil=False)
    if sats.kjent(sats.kontrolldato(aar)):
        return Funn(sats, aar, Tilstand.FORT, feil=False)
    venter = _finn_venter(venteliste, sats, aar)
    if venter is None:
        return Funn(sats, aar, Tilstand.MANGLER, feil=True)
    if dato >= venter.gyldig_til:
        return Funn(sats, aar, Tilstand.MANGLER, feil=True, utlopt_venter=venter)
    # Året har begynt: brukerne regner nå uten satsen, og det er en feil
    # uansett hva ventelisten sier.
    return Funn(sats, aar, Tilstand.VENTER, feil=dato.year >= aar, venter=venter)


def valider_venteliste(venteliste: Sequence[Venter], satser: Sequence[Sats]) -> None:
    kjente = {s.navn for s in satser}
    for venter in venteliste:
        if venter.sats not in kjente:
            raise ValueError(
                f"VENTER_PAA_VEDTAK nevner satsen {venter.sats!r}, som ikke finnes. "
                f"Kjente satser: {', '.join(sorted(kjente))}."
            )


def _konstanter(tre: ast.Module) -> dict[str, object]:
    verdier: dict[str, object] = {}
    for node in tre.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and isinstance(node.value, ast.Constant)
        ):
            verdier[node.targets[0].id] = node.value.value
    return verdier


def les_kjente_avvik(sti: Path = FRI_NETTLEIE_VAKT) -> tuple[UnntakFrist, ...]:
    """Unntakene i KJENTE_AVVIK, lest som syntakstre.

    Drift-vakten importerer pyyaml, og denne vakten skal gå med en ren python3.
    Derfor leses filen i stedet for å importeres. Testene holder lesningen opp
    mot den importerte listen, så de to ikke kan skli fra hverandre.
    """
    tre = ast.parse(sti.read_text(encoding="utf-8"))
    konstanter = _konstanter(tre)

    def verdi(node: ast.expr) -> Any:
        if isinstance(node, ast.Name) and node.id in konstanter:
            return konstanter[node.id]
        return ast.literal_eval(node)

    for node in tre.body:
        if isinstance(node, ast.AnnAssign):
            mal, tabell = node.target, node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            mal, tabell = node.targets[0], node.value
        else:
            continue
        if not (isinstance(mal, ast.Name) and mal.id == "KJENTE_AVVIK"):
            continue
        if not isinstance(tabell, ast.Dict):
            break
        frister: list[UnntakFrist] = []
        try:
            for nokkel, unntak in zip(tabell.keys, tabell.values, strict=True):
                if nokkel is None or not isinstance(unntak, ast.Tuple):
                    raise ValueError("oppføringen er ikke en tuple med Unntak")
                dso_id = verdi(nokkel)
                for kall in unntak.elts:
                    if not isinstance(kall, ast.Call):
                        raise ValueError(f"{dso_id}: oppføringen er ikke et Unntak-kall")
                    argumenter = {kw.arg: kw.value for kw in kall.keywords}
                    gyldig = argumenter["gyldig_til"]
                    if not isinstance(gyldig, ast.Call):
                        raise ValueError(f"{dso_id}: gyldig_til er ikke date(...)")
                    frister.append(
                        UnntakFrist(
                            dso_id=dso_id,
                            felt=verdi(argumenter["felt"]),
                            gyldig_til=date(*(verdi(a) for a in gyldig.args)),
                        )
                    )
        except (KeyError, ValueError) as feil:
            raise ValueError(f"KJENTE_AVVIK i {sti.name} har en form vakten ikke kan lese: {feil}") from feil
        return tuple(frister)
    raise ValueError(f"Fant ikke KJENTE_AVVIK som en dict i {sti.name}.")


def utlopende_unntak(frister: Sequence[UnntakFrist], dato: date) -> tuple[UnntakFrist, ...]:
    """Unntak som har løpt ut, eller løper ut innen 30 dager."""
    grense = dato + timedelta(days=UNNTAK_VARSEL_DAGER)
    return tuple(
        sorted((f for f in frister if f.gyldig_til <= grense), key=lambda f: (f.gyldig_til, f.dso_id))
    )


def sluttaarsmerknader(satser: Sequence[Sats], dato: date) -> tuple[str, ...]:
    """Merknader om ordninger som er inne i, eller forbi, sitt siste år."""
    merknader: list[str] = []
    siste_kontrollerte = max(kontrollerte_aar(dato))
    for sats in satser:
        if sats.gjelder_til is None or siste_kontrollerte < sats.gjelder_til.year:
            continue
        slutt = sats.gjelder_til.isoformat()
        if dato <= sats.gjelder_til:
            merknader.append(
                f"{sats.tittel}: ordningen gjelder til {slutt} etter forskriften. "
                f"Se etter forlengelse i {sats.kilder[0]}."
            )
        else:
            merknader.append(
                f"{sats.tittel}: ordningen opphørte {slutt} etter forskriften, og vakten "
                f"kontrollerer ikke senere år. Er den forlenget, flytt gjelder_til i {Path(__file__).name}."
            )
    return tuple(merknader)


def kontroller(
    dato: date,
    satser: Sequence[Sats] = SATSER,
    venteliste: Sequence[Venter] | None = None,
    unntak: Sequence[UnntakFrist] | None = None,
) -> Resultat:
    venteliste = VENTER_PAA_VEDTAK if venteliste is None else venteliste
    valider_venteliste(venteliste, satser)
    unntak = les_kjente_avvik() if unntak is None else unntak
    funn = tuple(
        vurder_sats(sats, aar, dato, venteliste) for aar in kontrollerte_aar(dato) for sats in satser
    )
    brukte = {id(f.venter) for f in funn if f.venter} | {id(f.utlopt_venter) for f in funn if f.utlopt_venter}
    overflodige = tuple(v for v in venteliste if id(v) not in brukte)
    return Resultat(
        dato=dato,
        funn=funn,
        overflodige_venter=overflodige,
        utlopende_unntak=utlopende_unntak(unntak, dato),
        merknader=sluttaarsmerknader(satser, dato),
    )


def skriv_rapport(resultat: Resultat) -> None:
    print(f"# Årssatser kontrollert {resultat.dato.isoformat()}")
    for aar in kontrollerte_aar(resultat.dato):
        print(f"\n## {aar}")
        for f in (f for f in resultat.funn if f.aar == aar):
            merke = "FEIL" if f.feil else "ok"
            print(f"[{merke:4s}] {f.sats.tittel}: {f.tilstand}")
            if f.tilstand in (Tilstand.MANGLER, Tilstand.VENTER):
                for kilde in f.sats.kilder:
                    print(f"       kilde: {kilde}")
            if f.venter:
                print(f"       vedtaket leses i: {f.venter.vedtak} (venter til {f.venter.gyldig_til})")
            if f.utlopt_venter:
                print(f"       ventet til {f.utlopt_venter.gyldig_til}, oppføringen har løpt ut")

    if resultat.overflodige_venter:
        print("\n# Oppføringer i VENTER_PAA_VEDTAK som ikke trengs lenger, og kan fjernes:")
        for v in resultat.overflodige_venter:
            print(f"#   {v.sats} {v.aar}")
    if resultat.utlopende_unntak:
        print(f"\n# Unntak i KJENTE_AVVIK som løper ut innen {UNNTAK_VARSEL_DAGER} dager:")
        for u in resultat.utlopende_unntak:
            verb = "løp ut" if u.gyldig_til <= resultat.dato else "løper ut"
            print(f"#   {u.dso_id} [{u.felt}] {verb} {u.gyldig_til}")
    if resultat.merknader:
        print("\n# Merknader:")
        for m in resultat.merknader:
            print(f"#   {m}")

    antall = len(resultat.feil)
    print(f"\n# {'Ingen feil.' if antall == 0 else f'{antall} feil.'}")


def _funn_som_json(f: Funn) -> dict[str, Any]:
    venter = f.venter or f.utlopt_venter
    return {
        "sats": f.sats.navn,
        "tittel": f.sats.tittel,
        "aar": f.aar,
        "tilstand": str(f.tilstand),
        "feil": f.feil,
        "kilder": list(f.sats.kilder),
        "vedtak": venter.vedtak if venter else None,
    }


def json_sammendrag(resultat: Resultat) -> dict[str, Any]:
    return {
        "dato": resultat.dato.isoformat(),
        "status": "feil" if resultat.feil else "ok",
        "satser": [_funn_som_json(f) for f in resultat.funn],
        "overflodige_venter": [{"sats": v.sats, "aar": v.aar} for v in resultat.overflodige_venter],
        "utlopende_unntak": [
            {"dso": u.dso_id, "felt": u.felt, "gyldig_til": u.gyldig_til.isoformat()}
            for u in resultat.utlopende_unntak
        ],
        "merknader": list(resultat.merknader),
    }


def i_dag_i_norge() -> date:
    # Kalenderåret skifter ved midnatt norsk tid, ikke UTC.
    return datetime.now(ZoneInfo("Europe/Oslo")).date()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dato", type=date.fromisoformat, default=None, help="Kontrolldato ÅÅÅÅ-MM-DD (standard: i dag)"
    )
    parser.add_argument("--json-ut", type=Path, default=None, help="Skriv sammendraget som JSON hit")
    args = parser.parse_args(argv)

    resultat = kontroller(args.dato or i_dag_i_norge())
    skriv_rapport(resultat)
    if args.json_ut:
        args.json_ut.write_text(json.dumps(json_sammendrag(resultat), ensure_ascii=False, indent=2) + "\n")
    return 1 if resultat.feil else 0


if __name__ == "__main__":
    sys.exit(main())
