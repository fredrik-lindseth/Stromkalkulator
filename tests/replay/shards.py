"""Deling av unit-suiten i deler som kan kjøres hver for seg og settes sammen.

Hver referansemåned gjennom coordinatoren koster like mye, og listen får én
måned til for hver faktura. Kjørt etter hverandre vokser tiden med listen.
Kjørt som egne deler tar suiten like lang tid som den tregeste delen.

Delingen leses av samlingen selv, ikke av en liste ved siden av: en test merket
`full_replay` som er parametrisert på `navn`, hører til delen med månedens navn,
og alt annet hører til `ovrige`. En ny måned i testene blir dermed en ny del
uten at noe annet må endres.

Planen er hele samlingen med delen hver test hører til. Hver del skriver
planens kontrollsum i beviset sitt, og sammenslåingen regner den samme summen
av det delene faktisk kjørte. Mangler en del, er en test kjørt to ganger, eller
har delene samlet ulike tester, stemmer ikke summen.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

#: Delen for alt som ikke er et helt månedsløp.
REST = "ovrige"

# Navnet brukes i filstier og artefaktnavn, så det holdes til tegn som er
# trygge begge steder.
_GYLDIG_NAVN = re.compile(r"[a-z0-9_]+")


class ShardError(ValueError):
    """Samlingen kan ikke deles, eller delene utgjør ikke hele suiten."""


def shard_for(item) -> str:
    """Delen en samlet test hører til."""
    if item.get_closest_marker("full_replay") is None:
        return REST
    callspec = getattr(item, "callspec", None)
    navn = callspec.params.get("navn") if callspec is not None else None
    if navn is None:
        return REST
    if not isinstance(navn, str) or not _GYLDIG_NAVN.fullmatch(navn) or navn == REST:
        raise ShardError(f"{item.nodeid}: månedsnavnet {navn!r} kan ikke brukes som navn på en del")
    return navn


def plan_for(items: Iterable) -> dict[str, str]:
    """Node-ID til del, for hele samlingen."""
    return {item.nodeid: shard_for(item) for item in items}


def shard_names(plan: Mapping[str, str]) -> list[str]:
    """Delene i planen: `ovrige` først, så månedene i den rekkefølgen de samles."""
    return [REST, *dict.fromkeys(navn for navn in plan.values() if navn != REST)]


def shard_sizes(plan: Mapping[str, str]) -> dict[str, int]:
    sizes = dict.fromkeys(shard_names(plan), 0)
    for navn in plan.values():
        sizes[navn] += 1
    return sizes


def plan_digest(plan: Mapping[str, str]) -> str:
    """Kontrollsum av hvilke tester som finnes og hvilken del hver hører til."""
    return hashlib.sha256(json.dumps(sorted(plan.items())).encode()).hexdigest()
