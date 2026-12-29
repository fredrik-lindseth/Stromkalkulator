#!/usr/bin/env python3
"""Feil når én modul har for lite testdekning.

`coverage report --fail-under` ser bare på summen, og store moduler med høy
dekning skjuler små med lav. Kravet i Home Assistants kvalitetsskala gjelder
hver modul: over 95 prosent, og 100 for config_flow.py.

Bruk: dekningskrav.py coverage.json   (fra `coverage json`)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

PAKKEN = Path("custom_components/stromkalkulator")
KRAV = 95.0
# config_flow.py mangler noen linjer på kravet om 100. Fram til de er testet,
# skal tallet i hvert fall ikke falle. Settes til 100 sammen med regelen
# config-flow-test-coverage i quality_scale.yaml.
EGNE_KRAV = {"config_flow.py": 97.0}


def mangler(rapport: dict[str, Any], moduler: set[str]) -> list[str]:
    """Én linje per modul under kravet, og per modul rapporten ikke har målt."""
    dekning = {
        Path(sti).relative_to(PAKKEN).as_posix(): data["summary"]["percent_covered"]
        for sti, data in rapport["files"].items()
        if Path(sti).is_relative_to(PAKKEN)
    }
    funn = [f"{navn} er ikke målt" for navn in sorted(moduler - set(dekning))]
    for navn, prosent in sorted(dekning.items()):
        if navn in EGNE_KRAV:
            if prosent < EGNE_KRAV[navn]:
                funn.append(f"{navn} har {prosent:.2f} %, kravet er {EGNE_KRAV[navn]:g} %")
        elif prosent <= KRAV:
            funn.append(f"{navn} har {prosent:.2f} %, kravet er over {KRAV:g} %")
    return funn


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    rot = Path(__file__).resolve().parents[1] / PAKKEN
    moduler = {sti.relative_to(rot).as_posix() for sti in rot.rglob("*.py")}
    funn = mangler(json.loads(Path(argv[0]).read_text(encoding="utf-8")), moduler)
    for linje in funn:
        print(f"For lav dekning: {linje}", file=sys.stderr)
    if not funn:
        print(f"Alle {len(moduler)} modulene oppfyller dekningskravet.")
    return 1 if funn else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
