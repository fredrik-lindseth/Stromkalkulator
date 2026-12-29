"""Flytt avsluttede døgn ut av hovedfilen uten å utsette en målerstand.

Bare hovedfilen bestemmer hvilket av to arkiver som gjelder. En ny
arkivplass kan tas i bruk først etter at den er lest tilbake fra disk.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta
from itertools import takewhile
from typing import TYPE_CHECKING, Any

from .avregning import OSLO

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.helpers.storage import Store

    from .norgespris_etterberegning import Avtalegrunnlag

_LOGGER = logging.getLogger(__name__)
VERSJON = 1
PLASSER = ("a", "b")
JANUAR = "norgespris_januargrunnlag"


def _sum(arkiv: dict[str, Any]) -> str:
    tekst = json.dumps(arkiv, allow_nan=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(tekst.encode()).hexdigest()


def _midnatt(dato: str) -> datetime:
    return datetime.fromisoformat(dato).replace(tzinfo=OSLO).astimezone(UTC)


def _antall(maaned: str, dato: str) -> int:
    """Månedsindeks i UTC, også på døgn med 23 eller 25 timer."""
    return max(0, (_midnatt(dato) - _midnatt(maaned + "-01")) // timedelta(hours=1))


def _sett_sammen(eldre: list[Any], rad: dict[str, Any]) -> list[Any]:
    dagens = rad.pop("dagstimer")
    endret = rad.pop("rettelser")
    if not isinstance(dagens, list) or not isinstance(endret, dict):
        raise ValueError("Ugyldige dagstimer eller rettelser")
    komplett = eldre + dagens
    for indeks, post in endret.items():
        nr = int(indeks)
        if str(nr) != indeks or not 0 <= nr < len(eldre) or post is None:
            raise ValueError("Ugyldig rettelse i timearkivet")
        komplett[nr] = post
    return komplett


def _del_januar(data: dict[str, Any], eldre: list[Any]) -> None:
    """Januarpostene har egne prisprøver og målekvalitet. Behold rekkefølgen."""
    if eldre:
        alle = data[JANUAR]
        data[JANUAR] = {
            "dagstimer": alle[len(eldre) :],
            "rettelser": {
                str(i): ny for i, (ny, gammel) in enumerate(zip(alle, eldre, strict=False)) if ny != gammel
            },
        }


def samle(data: dict[str, Any], arkiv: dict[str, Any], entry_id: str) -> dict[str, Any]:
    """Gjenopprett vanlig månedsformat før validering av de enkelte postene."""
    ref = data["timearkiv"]
    if (
        ref["versjon"] != VERSJON
        or arkiv["versjon"] != VERSJON
        or ref["plass"] not in PLASSER
        or arkiv["entry_id"] != entry_id
        or ref["sha256"] != _sum(arkiv)
    ):
        raise ValueError("Feil versjon, eier eller kontrollsum i timearkivet")
    timer = arkiv["timer"]
    grunnlag = data["avtalegrunnlag"].copy()
    if (
        not isinstance(timer, dict)
        or (not timer and not arkiv.get("januar"))
        or set(timer) != set(ref["antall"])
        or not set(timer) <= set(grunnlag)
    ):
        raise ValueError("Feil måneder i timearkivet")
    for m, eldre in timer.items():
        rad = dict(grunnlag[m])
        if (
            "timer" in rad
            or not isinstance(eldre, list)
            or not 0 < len(eldre) == ref["antall"][m] <= _antall(m, ref["dato"])
        ):
            raise ValueError("Feil antall timer i timearkivet")
        samlet = _sett_sammen(eldre, rad)
        grunnlag[m] = {**rad, "timer": samlet}
    resultat = {**data, "avtalegrunnlag": grunnlag}
    if len(arkiv.get("januar", [])) != ref.get("januar", 0):
        raise ValueError("Feil antall timer i januargrunnlaget")
    if "januar" in arkiv:
        resultat[JANUAR] = _sett_sammen(arkiv["januar"], data[JANUAR].copy())
    elif isinstance(data.get(JANUAR), dict):
        raise ValueError("Januargrunnlag mangler i timearkivet")
    del resultat["timearkiv"]
    return resultat


class Timearkiv:
    """Én instans per anlegg. Coordinatoren låser omkring hver lagring."""

    def __init__(self, entry_id: str, fil: Callable[[str], Store[dict[str, Any]]]) -> None:
        self._entry_id = entry_id
        self._fil = fil
        self._ref: dict[str, Any] | None = None
        self._dato: str | None = None
        self._januar: list[Any] = []
        self.skadet: set[str] = set()
        self.skrivefeil = False

    async def les(self, data: dict[str, Any]) -> dict[str, Any]:
        """Les aldri en annen generasjon som reserve for et skadet arkiv."""
        grunnlag = data.get("avtalegrunnlag")
        if not isinstance(grunnlag, dict):
            grunnlag = {}
        delte = {m for m, g in grunnlag.items() if isinstance(g, dict) and "dagstimer" in g}
        if "timearkiv" not in data and not delte and not isinstance(data.get(JANUAR), dict):
            self.skadet = {
                m for m, g in grunnlag.items() if isinstance(g, dict) and g.get("arkivskade") is True
            }
            return data
        try:
            ref = data["timearkiv"]
            if ref["plass"] not in PLASSER or set(ref["antall"]) != delte:
                raise ValueError("Ugyldig arkivreferanse")
            arkiv = await self._fil(ref["plass"]).async_load()
            if not isinstance(arkiv, dict):
                raise ValueError("Arkivet mangler")
            samlet = samle(data, arkiv, self._entry_id)
        except Exception:
            # HA kan også avvise filen før vi får se innholdet.
            _LOGGER.warning("Kan ikke lese timearkivet. Beholder målerstand og nettleie")
            if isinstance(data.get(JANUAR), dict):
                delte.update(m for m in grunnlag if m.endswith("-01"))
            self.skadet = delte or set(grunnlag)
            for m in self.skadet:
                grunnlag = {**grunnlag, m: None}
            return {**data, "avtalegrunnlag": grunnlag}
        self._ref = ref
        self._dato = ref["dato"]
        self._januar = arkiv.get("januar", [])
        return samlet

    def koble(self, grunnlag: dict[str, Avtalegrunnlag], data: dict[str, Any]) -> None:
        """Knytt kun validerte måneder til lagrede indekser."""
        if self._ref is None:
            return
        for m, antall in self._ref["antall"].items():
            rettelser = {int(i) for i in data["avtalegrunnlag"][m]["rettelser"]}
            if m not in grunnlag or not grunnlag[m].koble_arkiv(antall, rettelser):
                self.skadet.add(m)

    async def _skriv_arkiv(
        self, dato: str, fulle: dict[str, Any], januar: list[Any]
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        eldre = {}
        for m, g in fulle.items():
            rader = g["timer"][: _antall(m, dato)]
            if any(rad is not None for rad in rader):
                eldre[m] = rader
        if not eldre and not januar:
            return None, {}
        arkiv = {"versjon": VERSJON, "entry_id": self._entry_id, "timer": eldre}
        if januar:
            arkiv["januar"] = januar
        sha = _sum(arkiv)
        # En stille skrivefeil i forrige runde kan ha etterlatt den
        # tidligere plassen som den eneste hovedfilen fortsatt bruker.
        hoved = await self._fil("").async_load()
        if (hoved or {}).get("timearkiv") != self._ref:
            raise ValueError("Hovedfilen peker på et annet timearkiv")
        if self._ref and self._ref["sha256"] == sha:
            return self._ref, eldre
        plass = "b" if self._ref and self._ref["plass"] == "a" else "a"
        await self._fil(plass).async_save(arkiv)
        kontroll = await self._fil(plass).async_load()
        if kontroll is None or _sum(kontroll) != sha:
            raise ValueError("Kunne ikke bekrefte nytt timearkiv")
        ref = {
            "versjon": VERSJON,
            "plass": plass,
            "dato": dato,
            "sha256": sha,
            "antall": {m: len(t) for m, t in eldre.items()},
        }
        if januar:
            ref["januar"] = len(januar)
        return ref, eldre

    async def lagre(
        self,
        hoved: Store[dict[str, Any]],
        data: dict[str, Any],
        grunnlag: dict[str, Avtalegrunnlag],
        *,
        stopper: bool,
    ) -> None:
        """Lag begge utgaver fra samme tilstand før første ventepunkt."""
        dato = data["current_date"]
        self.skadet.intersection_update(grunnlag)
        # Ved månedsskifte kan det gamle arkivet inneholde en utløpt
        # måned. Da må også reserveutgaven kunne leses uten det arkivet.
        delt = bool(
            self._ref
            and not self.skadet
            and self._ref["antall"].keys() <= grunnlag.keys()
            and len(self._januar) <= len(data.get(JANUAR, []))
        )
        bytt = not stopper and not self.skadet and dato != self._dato
        vanlig = {m: g.til_lagring(delt=delt) for m, g in grunnlag.items()}
        for m in self.skadet:
            vanlig[m]["arkivskade"] = True
        data["avtalegrunnlag"] = vanlig
        alle_januar = data.get(JANUAR, [])
        if delt:
            _del_januar(data, self._januar)
            data["timearkiv"] = self._ref
        if not bytt:
            await hoved.async_save(data)
            if not stopper and (self.skrivefeil or (self._ref and not delt)):
                self.skrivefeil = not await self._bekreft_hovedfil(data, grunnlag, {})
            return

        fulle: dict[str, dict[str, Any]] = {m: g.til_lagring() for m, g in grunnlag.items()}
        # Listen har tidsstempler og kan ha hull. Bare et sammenhengende
        # prefiks flyttes, så sene målinger aldri bytter posisjon.
        try:
            grense = _midnatt(dato).timestamp()
            januar = list(takewhile(lambda post: post[0] < grense, alle_januar))
            ref, eldre = await self._skriv_arkiv(dato, fulle, januar)
        except Exception:
            # Gammel referanse + endringer er fortsatt et komplett grunnlag.
            _LOGGER.warning("Kunne ikke lagre timearkivet. Beholder historikken i hovedfilen")
            self.skrivefeil = True
            await hoved.async_save(data)
            if self._ref and not delt:
                await self._bekreft_hovedfil(data, grunnlag, {})
            return
        ny = {**data, "avtalegrunnlag": fulle}
        ny.pop("timearkiv", None)
        if JANUAR in data:
            ny[JANUAR] = alle_januar
        if ref:
            _del_januar(ny, januar)
            ny["timearkiv"] = ref
            for m, rader in eldre.items():
                rad = fulle[m]
                rad["dagstimer"] = rad.pop("timer")[len(rader) :]
                rad["rettelser"] = {}
        await hoved.async_save(ny)
        if ref != self._ref or self.skrivefeil:
            self.skrivefeil = not await self._bekreft_hovedfil(ny, grunnlag, eldre, januar)
            if self.skrivefeil:
                return
        self._dato = dato

    async def _bekreft_hovedfil(
        self,
        data: dict[str, Any],
        grunnlag: dict[str, Avtalegrunnlag],
        eldre: dict[str, Any],
        januar: list[Any] | None = None,
    ) -> bool:
        """Frigi gammel plass først når en uavhengig leser ser den nye referansen."""
        try:
            kontroll = await self._fil("").async_load()
        except Exception:
            _LOGGER.warning("Kunne ikke bekrefte hovedfilen etter lagring")
            return False
        ref = data.get("timearkiv")
        if (
            not kontroll
            or kontroll.get("timearkiv") != ref
            or kontroll.get("sist_observert") != data.get("sist_observert")
        ):
            return False
        if self._ref != ref:
            for m, g in grunnlag.items():
                g.bekreft_arkiv(eldre.get(m, []))
            self._ref = ref
            self._januar = januar if ref and januar else []
            self._dato = None
        return True
