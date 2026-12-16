"""BKK-forslaget fra fri-nettleie 42d18e8 (CC BY 4.0) og den opprinnelige oppføringen."""

import importlib
import sys
from typing import Any

from tests.satser.grunnlag import ROT, SCRIPTS, SHA

sys.path.insert(0, str(SCRIPTS))
skriver = importlib.import_module("dso_skriver")
DSO_PY = ROT / "custom_components" / "stromkalkulator" / "dso.py"
EKTE = DSO_PY.read_text(encoding="utf-8")

# BKK slik oppføringen sto da forslaget ble laget.
BKK_BLOKK = """\
    "bkk": {
        "name": "BKK",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.2877,
        "energiledd_natt_eks_mva": 0.105,
        "url": "https://www.bkk.no/nettleiepriser/priser-privatkunder",
        # Verifisert mot BKK-fakturaer okt 2025 til apr 2026: hele 24.12 og 31.12
        # behandles som lavtariff (helg-tariff).
        "helligdager_ekstra": ["12-24", "12-31"],
        "kapasitetstrinn": [
            (2, 155),
            (5, 250),
            (10, 415),
            (15, 600),
            (20, 770),
            (25, 940),
            (50, 1800),
            (75, 2650),
            (100, 3500),
            (float("inf"), 6900),
        ],
    },
"""

NYE_TRINN = [200, 325, 550, 1000, 1350, 1700, 2050, 3975, 5950, 9000]
GAMLE_TRINN = [155, 250, 415, 600, 770, 940, 1800, 2650, 3500, 6900]
RAA_TRINN = [1920, 3120, 5280, 9600, 12960, 16320, 19680, 38160, 57120, 86400]


def _aar_til_mnd(raa: int, gammel: int, ny: int, i: int) -> dict[str, Any]:
    return {
        "gammel": gammel,
        "gammel_er_standard": False,
        "kundegruppe": "husholdning",
        "merknad": None,
        "mva_sats": 0.25,
        "ny": ny,
        "omregnet": True,
        "omregning": "kr/år eks. mva til kr/mnd inkl. mva",
        "raaenhet": "kr/år eks. mva",
        "raaverdi": raa,
        "sti": ["kapasitetstrinn", i, 1],
    }


# Utdataene fra satsforslag.py for BKK, kjørt 6. desember 2026 mot
# fri-nettleie 42d18e8 og BKK_BLOKK.
BKK_2027 = {
    "avviste_filer": [],
    "dato": "2026-12-06",
    "forslag": [
        {
            "dso_id": "bkk",
            "endring": "ny_versjon",
            "felt": [
                {
                    "gammel": 22,
                    "gammel_er_standard": True,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 20,
                    "omregnet": True,
                    "omregning": "siste time i vinduet til første time etter",
                    "raaenhet": "time",
                    "raaverdi": 19,
                    "sti": ["dag_slutt_time"],
                },
                {
                    "gammel": 6,
                    "gammel_er_standard": True,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 8,
                    "omregnet": False,
                    "omregning": "ingen",
                    "raaenhet": "time",
                    "raaverdi": 8,
                    "sti": ["dag_start_time"],
                },
                {
                    "gammel": 0.2877,
                    "gammel_er_standard": False,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 0.3968,
                    "omregnet": False,
                    "omregning": "øre/kWh til kr/kWh",
                    "raaenhet": "øre/kWh",
                    "raaverdi": 39.68,
                    "sti": ["energiledd_dag_eks_mva"],
                },
                {
                    "gammel": 0.105,
                    "gammel_er_standard": False,
                    "kundegruppe": "husholdning",
                    "merknad": None,
                    "mva_sats": None,
                    "ny": 0.1568,
                    "omregnet": False,
                    "omregning": "øre/kWh til kr/kWh",
                    "raaenhet": "øre/kWh",
                    "raaverdi": 15.68,
                    "sti": ["energiledd_natt_eks_mva"],
                },
                *(
                    _aar_til_mnd(raa, gammel, ny, i)
                    for i, (raa, gammel, ny) in enumerate(zip(RAA_TRINN, GAMLE_TRINN, NYE_TRINN, strict=True))
                ),
            ],
            "fri_nettleie_sha": SHA,
            "gyldig_fra": "2027-01-01",
            "gyldig_til": None,
            "kilder": [
                "https://www.bkk.no/alt-om-nettleie/nettleiepriser",
                "https://www.bkk.no/nettleiepriser/priser-privatkunder",
                "https://www.bkk.no/alt-om-nettleie/nettleie-for-bedriftskunder",
            ],
            "sist_oppdatert": "2026-12-01",
            "slug": "bkk",
            "tariff_sti": [],
            "tidsregel": {
                "dag_slutt_time": 20,
                "dag_start_time": 8,
                "dager": [{"dager": ["virkedag"], "slag": "dag"}],
                "entydig": True,
                "forklaring": "fri-nettleie skriver timene 8-19, som etter deres beskrivelse betyr fra og "
                "med første til og med siste time, altså dagpris fra 08:00 til 20:00. Dagunntaket 8-19 "
                "gjelder virkedager, så helg og helligdager er natt.",
                "helg_som_natt": True,
                "timer": "8-19",
            },
        }
    ],
    "ikke_forslag": [],
    "ufullstendig": [],
    "ugyldige_filnavn": 0,
}


def _bytt_oppforing(tekst: str, dso_id: str, blokk: str) -> str:
    """Kopi av teksten der oppføringen er byttet med blokken, funnet med ast."""
    katalog = skriver.Katalog.les(tekst)
    nokkel, node = katalog.oppforing(dso_id)
    linjer = tekst.splitlines(keepends=True)
    slutt = node.end_lineno
    assert slutt is not None and linjer[slutt - 1].strip() == "},"
    return "".join([*linjer[: nokkel.lineno - 1], blokk, *linjer[slutt:]])


def _med_frosset_bkk() -> str:
    return _bytt_oppforing(EKTE, "bkk", BKK_BLOKK)
