"""Kildestier og syntetiske nettselskaper for satsforslagene."""

from pathlib import Path

ROT = Path(__file__).resolve().parents[2]
SCRIPTS = ROT / "scripts"
FIXTURER = ROT / "tests" / "fixtures" / "fri_nettleie"
UTSNITT = FIXTURER / "utsnitt"
SHA = "42d18e8dc4bda4c38faf2ecff1ba6129c7712363"

# BKKs tariff fra 2027-01-01 i utsnittet, regnet om til katalogens enheter.
BKK_2027: dict = {
    "gyldig_fra": "2027-01-01",
    "kilde": "https://example.invalid/bkk-2027",
    "energiledd_dag_eks_mva": 0.3968,
    "energiledd_natt_eks_mva": 0.1568,
    # Høylast 8-19 på virkedager er dag fra 08 til 20, helg og helligdager natt.
    "dag_start_time": 8,
    "dag_slutt_time": 20,
    "kapasitetstrinn": [
        (2, 200),
        (5, 325),
        (10, 550),
        (15, 1000),
        (20, 1350),
        (25, 1700),
        (50, 2050),
        (75, 3975),
        (100, 5950),
        (float("inf"), 9000),
    ],
}

# Stemmer med utsnittene på 2026-12-05, også med BKKs kommende tariff.
KATALOG: dict = {
    "bkk": {
        "name": "BKK",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid/bkk",
        "energiledd_dag_eks_mva": 0.2877,
        "energiledd_natt_eks_mva": 0.105,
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
        "tariffversjoner": [BKK_2027],
    },
    "alut": {
        "name": "Alut",
        "prisomrade": "NO4",
        "supported": True,
        "url": "https://example.invalid/alut",
        "energiledd_dag_eks_mva": 0.121,
        "energiledd_natt_eks_mva": 0.121,
        "fastledd_metode": "OV_TREFASE",
        "fastledd_sikringstrinn": [
            {"id": "inntil", "label": "Inntil 3 x 125 A", "kr_mnd": 292},
            {"id": "over", "label": "Over 3 x 125 A", "kr_mnd": 375},
        ],
        "kapasitetstrinn": [],
    },
    "fjellnett": {
        "name": "Fjellnett",
        "prisomrade": "NO1",
        "supported": True,
        "url": "https://example.invalid/fjellnett",
        "energiledd_dag_eks_mva": 0.148,
        "energiledd_natt_eks_mva": 0.148,
        "fastledd_metode": "FEM_VEKTET_ÅR",
        "fastledd_lineaer": {"grunnbelop_aar_eks_mva": 2000, "sats_kw_aar_eks_mva": 589},
        "kapasitetstrinn": [],
    },
    "midtnett": {
        "name": "Midtnett",
        "prisomrade": "NO1",
        "supported": True,
        "url": "https://example.invalid/midtnett",
        "energiledd_dag_eks_mva": 0.31,
        "energiledd_natt_eks_mva": 0.26,
        "kapasitetstrinn": [
            (5, 275),
            (10, 413),
            (15, 625),
            (20, 938),
            (25, 1250),
            (50, 1746),
            (75, 2620),
            (100, 3250),
            (float("inf"), 3750),
        ],
        "kapasitetstrinn_per_boligtype": {
            "fritidsbolig": [
                (5, 330),
                (10, 495),
                (15, 750),
                (20, 1125),
                (25, 1500),
                (50, 2096),
                (75, 3144),
                (100, 3900),
                (float("inf"), 4500),
            ],
        },
    },
    "nettselskapet": {
        "name": "Nettselskapet",
        "prisomrade": "NO3",
        "supported": True,
        "url": "https://example.invalid/nettselskapet",
        "energiledd_dag_eks_mva": 0.127,
        "energiledd_natt_eks_mva": 0.027,
        "energiledd_perioder": [
            {"fra": "11-01", "til": "04-30", "dag_eks_mva": 0.127, "natt_eks_mva": 0.027},
            {"fra": "05-01", "til": "10-31", "dag_eks_mva": 0.116, "natt_eks_mva": 0.016},
        ],
        "kapasitetstrinn": [
            (2, 163),
            (5, 300),
            (10, 513),
            (15, 763),
            (20, 988),
            (25, 1238),
            (50, 2125),
            (float("inf"), 3325),
        ],
    },
}
