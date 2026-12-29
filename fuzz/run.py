# /// script
# requires-python = "==3.13.*"
# dependencies = [
#     "atheris==3.1.0; sys_platform == 'linux' and platform_machine == 'x86_64'",
#     "hypothesis==6.151.11",
#     "pytest==8.3.4",
# ]
# ///
"""Kjør Hypothesis-testene i én testfil under Atheris. Bruk `just fuzz <mål>`.

Hypothesis trekker verdier tilfeldig. Atheris velger dem etter hvilken kode de
når, og kan dermed lete videre i minutter og timer der testkjøringen stopper
etter noen hundre forsøk. Testene er de samme, så det finnes bare ett sett
regler å holde ved like.

Atheris har hjul bare for Linux på x86-64, så `just fuzz` bruker en container
ellers. Avhengighetene er låst i run.py.lock. Oppdater med
`uv lock --script fuzz/run.py`.
"""

from __future__ import annotations

import inspect
import sys
from importlib import import_module

import atheris

# Navnet på målet er testfilen uten «test_».
MAAL = ("avregning_property", "inputadapter", "property")


def egenskapstester(navn_paa_modul: str) -> list:
    """Testene med @given som ikke trenger fixturer fra pytest."""
    modul = import_module(f"tests.test_{navn_paa_modul}")
    # Det en autouse-fixtur ellers setter opp.
    getattr(modul, "klargjor_fuzz", lambda: None)()
    funnet = [
        test
        for navn, test in sorted(vars(modul).items())
        if navn.startswith("test_")
        and getattr(test, "is_hypothesis_test", False)
        and not inspect.signature(test).parameters
    ]
    if not funnet:
        sys.exit(f"tests/test_{navn_paa_modul}.py har ingen egenskapstester å kjøre")
    return funnet


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in MAAL:
        sys.exit(f"Bruk: just fuzz <{'|'.join(MAAL)}> [sekunder]")
    with atheris.instrument_imports(include=["stromkalkulator", "custom_components.stromkalkulator"]):
        import_module("tests.conftest")  # Stubber Home Assistant før koden lastes.
        tester = egenskapstester(sys.argv.pop(1))
    print("Tester:", ", ".join(test.__name__ for test in tester), flush=True)

    def ett_forsok(data: bytes) -> None:
        # Første byte velger testen, resten er verdiene Hypothesis bygger av.
        if data:
            tester[data[0] % len(tester)].hypothesis.fuzz_one_input(data[1:])

    atheris.Setup(sys.argv, ett_forsok)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
