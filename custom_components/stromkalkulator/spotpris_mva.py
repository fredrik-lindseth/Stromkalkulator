"""Mva.-valg for godkjente spotprisprøver i dag, denne og forrige måned."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .avregning import OSLO, prisrutestart


@dataclass
class _Periode:
    foerste_rute: datetime
    inkl_mva: bool
    endret: datetime | None = None

    def registrer(self, naa: datetime, rute: datetime, inkl_mva: bool) -> None:
        # Bare siste godkjente verdi i et kvarter teller. En rettelse i
        # første rute erstatter hele grunnlaget, og en rettelse tilbake i
        # den første avvikende ruten kan fjerne den eneste forskjellen.
        if rute == self.foerste_rute:
            self.inkl_mva = inkl_mva
        elif self.endret is None and self.inkl_mva != inkl_mva:
            self.endret = naa
        elif self.endret and prisrutestart(self.endret) == rute and self.inkl_mva == inkl_mva:
            self.endret = None


def _perioder(naa: datetime) -> tuple[str, str, str]:
    dato = naa.astimezone(OSLO).date()
    forrige = dato.replace(day=1) - timedelta(days=1)
    return dato.isoformat(), dato.strftime("%Y-%m"), forrige.strftime("%Y-%m")


class SpotprisMva:
    """Spor endret avgiftsbehandling uten å endre priser eller bokførte kroner.

    To kilder kan ha forskjellige mva.-vilkår. Endringen er et forbehold
    om grunnlaget, ikke bevis for at innstillingen var feil. Kildenavn og
    identitet trengs ikke for å følge behandlingen av selve prisprøvene.
    """

    def __init__(self) -> None:
        self._perioder: dict[str, _Periode] = {}

    def registrer(self, naa: datetime, inkl_mva: bool) -> None:
        """Kalles når en ny pris tas inn i boken i en sone med mva."""
        perioder = _perioder(naa)
        self._perioder = {k: p for k, p in self._perioder.items() if k in perioder}
        rute = prisrutestart(naa)
        for navn in perioder[:2]:
            if navn not in self._perioder:
                self._perioder[navn] = _Periode(rute, inkl_mva)
            else:
                self._perioder[navn].registrer(naa, rute, inkl_mva)

    def endret(self, periode: str) -> str | None:
        p = self._perioder.get(periode)
        return p.endret.astimezone(OSLO).isoformat() if p and p.endret else None

    def til_lagring(self) -> dict[str, object]:
        return {
            navn: {
                "foerste_rute": p.foerste_rute.isoformat(),
                "inkl_mva": p.inkl_mva,
                "endret": p.endret.isoformat() if p.endret else None,
            }
            for navn, p in self._perioder.items()
        }

    @classmethod
    def fra_lagring(cls, data: object, naa: datetime) -> SpotprisMva:
        historikk = cls()
        if not isinstance(data, dict):
            return historikk
        for navn in _perioder(naa):
            p = data.get(navn)
            if not isinstance(p, dict) or not isinstance(p.get("inkl_mva"), bool):
                continue
            try:
                rute = prisrutestart(datetime.fromisoformat(p["foerste_rute"]))
                endret = datetime.fromisoformat(p["endret"]) if p.get("endret") else None
                if navn not in _perioder(rute)[:2] or rute > naa:
                    continue
                if endret and (
                    prisrutestart(endret) <= rute or endret > naa or navn not in _perioder(endret)[:2]
                ):
                    continue
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            historikk._perioder[navn] = _Periode(rute, p["inkl_mva"], endret)
        return historikk
