"""Testene som går gjennom hele dso.py, skal tåle at et nettselskap får tariffversjoner.

En katalogomfattende test må prøve hver tariff i oppføringen, toppnivået og
hver versjon, på en dato testen selv velger. Leser den bare toppnivået, eller
spør coordinatoren om tariffen «i dag», blir den rød av seg selv den dagen en
versjon tar over, eller den dagen en versjon med `gyldig_fra` i fortiden føres
inn, uten at noen regel er brutt.

Vakten legger syntetiske versjoner på BKK med monkeypatch og kjører de
katalogomfattende testene mot oppføringen. Versjonene ligger på hver side av
datoene testene kan stå på: før dagen coordinator-mocken i conftest står på
(2026-06-15), på dagens dato og fram i tid. Trinnene og terskelregelen skiller
seg fra toppnivåets, så en test som leser toppnivået der en versjon gjelder,
feller vakten. Tallene er oppdiktet og finnes ikke hos noe nettselskap.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping

    import pytest


def katalogtariffer(oppforing: Mapping[str, Any]) -> list[tuple[str, date, Mapping[str, Any]]]:
    """Toppnivået og hver tariffversjon i oppføringen, med en dato der hver gjelder.

    Leses rett fra katalogen, uten oppslaget i tariff.py, så testene som bruker
    den har et uavhengig svar å sammenligne med. En versjon arver ingenting og
    er en hel tariff. Toppnivået gjelder til dagen før første versjon, og uten
    versjoner på alle datoer; da velges en fast dato.
    """
    versjoner = sorted(oppforing.get("tariffversjoner", []), key=lambda v: v["gyldig_fra"])
    if versjoner:
        topp_dato = date.fromisoformat(versjoner[0]["gyldig_fra"]) - timedelta(days=1)
    else:
        topp_dato = date(2026, 6, 15)
    return [("toppnivå", topp_dato, oppforing)] + [
        (f"versjon {v['gyldig_fra']}", date.fromisoformat(v["gyldig_fra"]), v) for v in versjoner
    ]


def _syntetiske_versjoner() -> list[dict[str, Any]]:
    idag = date.today()
    datoer = (date(2026, 1, 1), idag, idag + timedelta(days=200))
    return [
        {
            "gyldig_fra": dato.isoformat(),
            "kilde": "https://example.invalid/prisliste",
            "energiledd_dag_eks_mva": 0.11 + i / 100,
            "energiledd_natt_eks_mva": 0.05,
            "kapasitetstrinn": [(3, 1111 + i), (7, 2222 + i), (float("inf"), 3333 + i)],
            # Vekslende terskelregel, så en test som tar regelen fra toppnivået, også ryker.
            "terskel_inkludert": i % 2 == 1,
        }
        for i, dato in enumerate(datoer)
    ]


def _med_versjoner(monkeypatch: pytest.MonkeyPatch, katalog: dict[str, Any]) -> dict[str, Any]:
    """Legg de syntetiske versjonene på BKK i katalogen testmodulen leser."""
    ekte = katalog["bkk"]
    oppforing = {**ekte, "tariffversjoner": _syntetiske_versjoner()}
    for _, _, versjon in katalogtariffer(oppforing)[1:]:
        # Ellers ville en test som leste toppnivået, sluppet gjennom vakten.
        assert versjon["kapasitetstrinn"] != ekte["kapasitetstrinn"]
    monkeypatch.setitem(katalog, "bkk", oppforing)
    return oppforing


def test_trinngrensene_i_hver_versjon(monkeypatch):
    """Grensetesten i test_property.py slår opp hver versjon på datoen den gjelder."""
    import tests.test_property as egenskap

    oppforing = _med_versjoner(monkeypatch, egenskap.DSO_LIST)
    klasse = egenskap._coord_module.NettleieCoordinator
    ekte_oppslag = klasse._fastleddtariff_ved
    spurt: list[date] = []

    def oppslag(self, dato):
        if self.dso is oppforing:
            spurt.append(dato)
        return ekte_oppslag(self, dato)

    monkeypatch.setattr(klasse, "_fastleddtariff_ved", oppslag)
    egenskap.test_exhaustive_every_boundary_of_every_kapasitetstrinn()
    assert spurt == [dato for _, dato, _ in katalogtariffer(oppforing)]


def test_trinntabellene_i_hver_versjon(monkeypatch):
    """Nøytralitetstestene i test_tariffversjoner.py dekker versjonene og toppnivået før dem."""
    import tests.test_tariffversjoner as tariffversjoner

    _med_versjoner(monkeypatch, tariffversjoner.DSO_LIST)
    noytralitet = tariffversjoner.TestNoytralitet()
    noytralitet.test_toppnivaaet_paa_enhver_dato("bkk")
    noytralitet.test_trinn_per_boligtype_som_coordinatoren("bkk")
