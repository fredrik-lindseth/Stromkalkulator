"""Validation tests for all DSO (nettselskap) entries in DSO_LIST.

Ensures that every DSO entry has valid structure, correct value ranges,
properly sorted kapasitetstrinn, and avgifts-consistent pricing.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from itertools import pairwise
from typing import Any
from urllib.parse import urlsplit

import pytest
from stromkalkulator.const import (
    DAY_RATE_END_HOUR,
    DAY_RATE_START_HOUR,
    DSO_EGENDEFINERT,
    ENOVA_AVGIFT,
    FORBRUKSAVGIFT_ALMINNELIG,
    MVA_SATS,
    resolve_avgiftssone,
)
from stromkalkulator.dso import (
    DSO_LIST,
    FASTLEDD_FEM_VEKTET_AR,
    FASTLEDD_METODER,
    FASTLEDD_OV_TREFASE,
    FASTLEDD_TRINNBASERTE,
    TARIFFELT,
    DSOEntry,
    Tariffgrunnlag,
    Tariffversjon,
    hent_fastledd_metode,
)
from stromkalkulator.tariff import tariff_ved

VALID_PRISOMRADER = {"NO1", "NO2", "NO3", "NO4", "NO5"}
REQUIRED_FIELDS = {
    "name",
    "prisomrade",
    "energiledd_dag_eks_mva",
    "energiledd_natt_eks_mva",
    "kapasitetstrinn",
    "url",
}


@pytest.fixture(params=list(DSO_LIST.keys()), ids=list(DSO_LIST.keys()))
def dso_entry(request) -> tuple[str, DSOEntry]:
    """Parametrized fixture yielding (dso_id, dso_data) for each DSO."""
    return request.param, DSO_LIST[request.param]


# Feltene som ikke er tariff, og som en versjon låner av oppføringen sin. Uten
# dem kan ikke avgiftssonen avgjøres, og innholdskravene under trenger den.
_IDENTITET = (
    frozenset(DSOEntry.__required_keys__ | DSOEntry.__optional_keys__) - TARIFFELT - {"tariffversjoner"}
)


def _som_tariff(oppforing: Any, versjon: Any) -> dict[str, Any]:
    """En versjon med identitetsfeltene fra oppføringen, så den kan valideres alene."""
    return {**{felt: oppforing[felt] for felt in _IDENTITET if felt in oppforing}, **versjon}


def _alle_tariffer() -> list[tuple[str, dict[str, Any]]]:
    """Toppnivået og hver versjon i katalogen, merket `dso_id` og `dso_id@gyldig_fra`."""
    tariffer: list[tuple[str, dict[str, Any]]] = []
    for dso_id, oppforing in DSO_LIST.items():
        tariffer.append((dso_id, dict(oppforing)))
        tariffer.extend(
            (f"{dso_id}@{versjon.get('gyldig_fra')}", _som_tariff(oppforing, versjon))
            for versjon in oppforing.get("tariffversjoner", [])
        )
    return tariffer


def _oppforing_id(navn: str) -> str:
    """Nettselskapets id, uten datoen en versjon er merket med."""
    return navn.split("@", 1)[0]


@pytest.fixture(params=_alle_tariffer(), ids=[navn for navn, _ in _alle_tariffer()])
def tariff_entry(request) -> tuple[str, dict[str, Any]]:
    """Hver tariff i katalogen: toppnivået og hver daterte versjon.

    Innholdskravene gjelder en tariff, ikke en oppføring. En versjon med
    usorterte trinn eller negativ sats er like feil som et toppnivå med det.
    """
    return request.param


class TestDSORequiredFields:
    """Every DSO entry must have all required fields."""

    def test_has_required_fields(self, dso_entry):
        dso_id, data = dso_entry
        missing = REQUIRED_FIELDS - set(data.keys())
        assert not missing, f"{dso_id} mangler felt: {missing}"

    def test_has_supported_flag(self, dso_entry):
        dso_id, data = dso_entry
        assert "supported" in data, f"{dso_id} mangler 'supported' flagg"
        assert isinstance(data["supported"], bool), f"{dso_id}: supported er ikke bool"

    def test_name_is_nonempty_string(self, dso_entry):
        dso_id, data = dso_entry
        assert isinstance(data["name"], str) and len(data["name"]) > 0, (
            f"{dso_id}: name skal være en ikke-tom streng"
        )


class TestDSOPrisomrade:
    """prisomrade must be valid (NO1-NO5)."""

    def test_prisomrade_is_valid(self, dso_entry):
        dso_id, data = dso_entry
        assert data["prisomrade"] in VALID_PRISOMRADER, (
            f"{dso_id}: ugyldig prisomrade '{data['prisomrade']}', forventet {VALID_PRISOMRADER}"
        )


class TestDSOAvgiftssone:
    """avgiftssone field (if present) must be a valid value."""

    VALID_AVGIFTSSONER: frozenset[str] = frozenset({"standard", "nord_norge", "tiltakssone"})

    def test_avgiftssone_is_valid_string(self, dso_entry):
        dso_id, data = dso_entry
        if "avgiftssone" in data:
            assert data["avgiftssone"] in self.VALID_AVGIFTSSONER, (
                f"{dso_id}: ugyldig avgiftssone '{data['avgiftssone']}'"
            )


class TestDSOEnergiledd:
    """energiledd_*_eks_mva must be positive numbers."""

    def test_energiledd_dag_is_positive(self, tariff_entry):
        dso_id, data = tariff_entry
        val = data["energiledd_dag_eks_mva"]
        assert isinstance(val, (int, float)), f"{dso_id}: energiledd_dag_eks_mva er ikke et tall"
        assert val > 0, f"{dso_id}: energiledd_dag_eks_mva skal være positiv, fikk {val}"

    def test_energiledd_natt_is_positive(self, tariff_entry):
        dso_id, data = tariff_entry
        val = data["energiledd_natt_eks_mva"]
        assert isinstance(val, (int, float)), f"{dso_id}: energiledd_natt_eks_mva er ikke et tall"
        assert val > 0, f"{dso_id}: energiledd_natt_eks_mva skal være positiv, fikk {val}"

    def test_dag_greater_than_or_equal_to_natt(self, tariff_entry):
        """Day rate should normally be >= night rate."""
        dso_id, data = tariff_entry
        dag = data["energiledd_dag_eks_mva"]
        natt = data["energiledd_natt_eks_mva"]
        assert dag >= natt, (
            f"{dso_id}: energiledd_dag_eks_mva ({dag}) er lavere enn energiledd_natt_eks_mva ({natt})"
        )


class TestDSOKapasitetstrinn:
    """Kapasitetstrinn must be sorted, with valid structure.

    Gjelder bare nettselskap som faktisk har kW-trinn. Alut og Netera fakturerer
    etter sikringsstørrelse og Fjellnett etter en lineær sats, så de har tomme
    lister med vilje. Strukturen deres testes i test_fastledd_metoder.py.
    Egendefinert har tom liste av en tredje grunn: det finnes ingen prisliste å
    ha trinn fra, og brukeren oppgir sine egne. Se
    test_egendefinert_fastledd.py, som vokter at listen blir stående tom.
    """

    @staticmethod
    def _krev_trinn(dso_id, data):
        if _oppforing_id(dso_id) == DSO_EGENDEFINERT:
            pytest.skip("Egendefinert har ingen prisliste; trinnene kommer fra brukeren")
        if hent_fastledd_metode(data) not in FASTLEDD_TRINNBASERTE:
            pytest.skip(f"{dso_id} har ikke kW-trinn ({hent_fastledd_metode(data)})")

    def test_has_at_least_one_trinn(self, tariff_entry):
        dso_id, data = tariff_entry
        self._krev_trinn(dso_id, data)
        assert len(data["kapasitetstrinn"]) >= 1, f"{dso_id}: kapasitetstrinn skal ha minst ett trinn"

    def test_last_trinn_has_inf_or_high_max(self, tariff_entry):
        """Last tier must have float('inf') threshold (tuple) or high max (dict)."""
        dso_id, data = tariff_entry
        self._krev_trinn(dso_id, data)
        last = data["kapasitetstrinn"][-1]
        if isinstance(last, dict):
            # Dict format: check max is very high (catch-all)
            assert last["max"] >= 999, f"{dso_id}: siste trinn (dict) skal ha høy max, fikk {last['max']}"
        else:
            # Tuple format: last threshold must be inf
            assert last[0] == float("inf"), (
                f"{dso_id}: siste trinn skal ha float('inf') som grense, fikk {last[0]}"
            )

    def test_trinn_sorted_ascending(self, tariff_entry):
        """Kapasitetstrinn thresholds must be sorted ascending."""
        dso_id, data = tariff_entry
        trinn = data["kapasitetstrinn"]
        thresholds = []
        for t in trinn:
            if isinstance(t, dict):
                thresholds.append(t["max"])
            else:
                thresholds.append(t[0])
        for i in range(1, len(thresholds)):
            assert thresholds[i] > thresholds[i - 1], (
                f"{dso_id}: kapasitetstrinn er ikke sortert stigende ved indeks {i}: "
                f"{thresholds[i - 1]} >= {thresholds[i]}"
            )

    def test_trinn_prices_are_positive(self, tariff_entry):
        """Capacity tier prices retain published ore and must be positive numbers."""
        dso_id, data = tariff_entry
        for i, t in enumerate(data["kapasitetstrinn"]):
            if isinstance(t, dict):
                price = t["pris"]
            else:
                price = t[1]
            assert isinstance(price, (int, float)), (
                f"{dso_id}: trinn {i + 1} pris skal være et tall, fikk {type(price).__name__}"
            )
            assert price > 0, f"{dso_id}: trinn {i + 1} pris skal være positiv, fikk {price}"

    def test_trinn_prices_non_decreasing(self, tariff_entry):
        """Capacity tier prices should generally not decrease (higher tier = higher price)."""
        dso_id, data = tariff_entry
        prices = []
        for t in data["kapasitetstrinn"]:
            if isinstance(t, dict):
                prices.append(t["pris"])
            else:
                prices.append(t[1])
        for i in range(1, len(prices)):
            assert prices[i] >= prices[i - 1], (
                f"{dso_id}: kapasitetstrinn-pris synker ved trinn {i + 1}: {prices[i - 1]} -> {prices[i]}"
            )


class TestDSOUrl:
    """URL field validation."""

    def test_url_is_string(self, dso_entry):
        dso_id, data = dso_entry
        assert isinstance(data["url"], str), f"{dso_id}: url er ikke en streng"

    def test_supported_dso_has_url(self, dso_entry):
        """Supported DSOs should have a non-empty URL."""
        dso_id, data = dso_entry
        if data.get("supported") and dso_id != "custom":
            assert len(data["url"]) > 0, f"{dso_id}: støttet nettselskap mangler URL"


class TestDSOAvgiftskonsistens:
    """Sanity-sjekk av energiledd_*_eks_mva-verdier.

    Etter refactor lagrer vi ren nettleie eks. mva og avgifter direkte. Da er
    avgiftskonsistens en triviell sjekk (verdiene er positive og rimelige), og
    inkl-mva-pris bygges deterministisk i coordinator.
    """

    def test_eks_mva_within_reasonable_range(self, tariff_entry):
        """eks_mva-verdier skal være positive og under en rimelig grense.

        Norske husholdningsenergiledd ligger typisk i området 0.001-0.6 NOK/kWh
        eks. mva. Verdier utenfor området tyder på at gammel inkl-mva-verdi har
        sneket seg inn i den nye strukturen.
        """
        dso_id, data = tariff_entry
        if _oppforing_id(dso_id) == DSO_EGENDEFINERT:
            pytest.skip("custom DSO har brukervalgte priser")

        for label in ("energiledd_dag_eks_mva", "energiledd_natt_eks_mva"):
            val = data[label]
            assert val > 0, f"{dso_id}: {label} må være positiv, fikk {val}"
            assert val < 0.65, (
                f"{dso_id}: {label}={val} virker for høyt for ren nettleie. "
                f"Mulig feil: inkl-mva-verdi ikke konvertert til eks-mva."
            )

    def test_dag_natt_diff_makes_sense(self, tariff_entry):
        """Hvis dag og natt er forskjellig, skal forskjellen ha rimelig størrelse."""
        dso_id, data = tariff_entry
        if _oppforing_id(dso_id) == DSO_EGENDEFINERT:
            pytest.skip("custom DSO har brukervalgte priser")

        dag = data["energiledd_dag_eks_mva"]
        natt = data["energiledd_natt_eks_mva"]
        if dag == natt:
            pytest.skip("flat sats")

        # Differansen skal være positiv og rimelig (under 30 øre/kWh).
        diff = dag - natt
        assert diff > 0, f"{dso_id}: dag-natt-diff må være positiv, fikk {diff}"
        assert diff < 0.30, f"{dso_id}: dag-natt-forskjell {diff} virker urimelig stor for eks-mva-verdier."

    def test_inkl_mva_matches_legacy_formula(self, tariff_entry):
        """Inkl-mva-verdien (utledet fra eks-mva via coordinator-formelen) skal
        fortsatt ligge i et rimelig område for norske nettselskap.
        """
        dso_id, data = tariff_entry
        if _oppforing_id(dso_id) == DSO_EGENDEFINERT:
            pytest.skip("custom DSO har brukervalgte priser")

        sone = resolve_avgiftssone(data)
        if sone == "tiltakssone":
            mva = 0.0
            forbruksavgift = 0.0
        elif sone == "nord_norge":
            mva = 0.0
            forbruksavgift = FORBRUKSAVGIFT_ALMINNELIG
        else:
            mva = MVA_SATS
            forbruksavgift = FORBRUKSAVGIFT_ALMINNELIG

        for label in ("energiledd_dag_eks_mva", "energiledd_natt_eks_mva"):
            inkl = (data[label] + forbruksavgift + ENOVA_AVGIFT) * (1 + mva)
            # Norske husholdningsledd ligger typisk 0.05-0.65 NOK/kWh inkl. mva
            assert 0.04 < inkl < 0.70, (
                f"{dso_id}: utledet inkl-mva ({inkl:.4f}) for {label} ({data[label]}) "
                f"i sone {sone} ligger utenfor rimelig område."
            )


class TestDSOHelgSomNatt:
    """Verify helg_som_natt flag consistency."""

    def test_helg_som_natt_false_requires_dag_natt_diff(self, tariff_entry):
        """DSO-er med helg_som_natt=False bor ha dag != natt.

        Hvis dag == natt (flat sats), gir flagget ingen mening.
        """
        dso_id, data = tariff_entry
        if data.get("helg_som_natt") is False:
            assert data["energiledd_dag_eks_mva"] != data["energiledd_natt_eks_mva"], (
                f"{dso_id}: har helg_som_natt=False men dag == natt (flat sats). Flagget har ingen effekt."
            )

    def test_helg_som_natt_only_bool_or_absent(self, tariff_entry):
        """helg_som_natt skal vaere bool eller ikke satt."""
        dso_id, data = tariff_entry
        val = data.get("helg_som_natt")
        if val is not None:
            assert isinstance(val, bool), (
                f"{dso_id}: helg_som_natt skal vaere bool, fikk {type(val).__name__}"
            )


class TestTariffinnhold:
    """Fastleddmetoden, sesongperiodene og helligdagene i hver tariff."""

    def test_fastledd_metoden_er_kjent_og_har_dataene_sine(self, tariff_entry):
        dso_id, data = tariff_entry
        metode = hent_fastledd_metode(data)
        assert metode in FASTLEDD_METODER, f"{dso_id}: ukjent fastledd_metode {metode!r}"
        if metode == FASTLEDD_OV_TREFASE:
            assert data.get("fastledd_sikringstrinn"), f"{dso_id}: OV_TREFASE krever fastledd_sikringstrinn"
        elif metode == FASTLEDD_FEM_VEKTET_AR:
            lineaer = data.get("fastledd_lineaer")
            assert lineaer, f"{dso_id}: FEM_VEKTET_ÅR krever fastledd_lineaer"
            assert lineaer["grunnbelop_aar_eks_mva"] > 0 and lineaer["sats_kw_aar_eks_mva"] > 0, (
                f"{dso_id}: fastledd_lineaer skal ha positive satser"
            )
            faktorer = data.get("fastledd_sesongfaktor")
            assert faktorer and set(faktorer) == set(range(1, 13)), (
                f"{dso_id}: FEM_VEKTET_ÅR krever sesongfaktor for alle tolv månedene"
            )

    def test_sesongperiodene_er_gyldige(self, tariff_entry):
        dso_id, data = tariff_entry
        for periode in data.get("energiledd_perioder", []):
            for grense in (periode["fra"], periode["til"]):
                assert _er_mm_dd(grense), f"{dso_id}: sesonggrensen {grense!r} er ingen dato på formen MM-DD"
            for felt in ("dag_eks_mva", "natt_eks_mva"):
                verdi = periode[felt]
                assert isinstance(verdi, (int, float)) and verdi > 0, (
                    f"{dso_id}: {felt} i perioden {periode['fra']} til {periode['til']} skal være positiv"
                )

    def test_sesongperiodene_dekker_aaret_uten_hull_og_overlapp(self, tariff_entry):
        """Hver dag i året ligger i nøyaktig én sesongperiode, også 29. februar.

        Et hull gir grunnsatsen den dagen uten at noe sier fra, og en overlapp
        gir den perioden som står først. Ingen av delene er en tariff.
        """
        dso_id, data = tariff_entry
        perioder = data.get("energiledd_perioder", [])
        if not perioder or not all(_er_mm_dd(p["fra"]) and _er_mm_dd(p["til"]) for p in perioder):
            return
        dag = date(2024, 1, 1)
        while dag.year == 2024:
            mm_dd = f"{dag:%m-%d}"
            treff = [
                f"{p['fra']} til {p['til']}"
                for p in perioder
                if (p["fra"] <= mm_dd <= p["til"])
                or (p["fra"] > p["til"] and (mm_dd >= p["fra"] or mm_dd <= p["til"]))
            ]
            assert treff, f"{dso_id}: sesongperiodene har hull, {mm_dd} ligger ikke i noen periode"
            assert len(treff) == 1, f"{dso_id}: sesongperiodene overlapper på {mm_dd}: {treff}"
            dag += timedelta(days=1)

    def test_ekstra_helligdager_er_gyldige(self, tariff_entry):
        dso_id, data = tariff_entry
        for dag in data.get("helligdager_ekstra", []):
            assert _er_mm_dd(dag), f"{dso_id}: helligdagen {dag!r} er ingen dato på formen MM-DD"


def _er_mm_dd(verdi: object) -> bool:
    """Om verdien er en ekte kalenderdag på formen MM-DD. 29. februar teller."""
    if not isinstance(verdi, str) or not re.fullmatch(r"\d{2}-\d{2}", verdi):
        return False
    try:
        date.fromisoformat(f"2000-{verdi}")
    except ValueError:
        return False
    return True


# Klassene som stiller krav til innholdet i én tariff. Valideringen av
# versjonene kjører de samme testene på hver versjon, så et krav som legges
# til her, gjelder toppnivået og versjonene likt.
INNHOLDSKLASSER = (
    TestDSOEnergiledd,
    TestDSOKapasitetstrinn,
    TestDSOAvgiftskonsistens,
    TestDSOHelgSomNatt,
    TestTariffinnhold,
)


def feil_i_tariffinnhold(navn: str, tariff: dict[str, Any]) -> list[str]:
    """Innholdsfeilene i én tariff, fra de samme testene som går over katalogen."""
    feil: list[str] = []
    for klasse in INNHOLDSKLASSER:
        for metode in sorted(navn_ for navn_ in vars(klasse) if navn_.startswith("test_")):
            try:
                getattr(klasse(), metode)((navn, tariff))
            except pytest.skip.Exception:
                continue
            except AssertionError as feilen:
                feil.append(f"{navn}: {metode}: {str(feilen).splitlines()[0]}")
            except (KeyError, IndexError, TypeError, ValueError) as feilen:
                feil.append(f"{navn}: {metode}: {type(feilen).__name__} {feilen}")
    return feil


class TestDSOListIntegrity:
    """Overall DSO_LIST integrity checks."""

    def test_dso_list_is_not_empty(self):
        assert len(DSO_LIST) > 0

    def test_bkk_exists_as_default(self):
        """BKK is the default DSO and must exist."""
        assert "bkk" in DSO_LIST

    def test_all_keys_are_lowercase(self):
        for key in DSO_LIST:
            assert key == key.lower(), f"DSO key '{key}' bør være lowercase"

    def test_no_duplicate_names(self):
        """No two DSOs should have the same display name."""
        names = [entry["name"] for entry in DSO_LIST.values()]
        duplicates = [n for n in names if names.count(n) > 1]
        assert not duplicates, f"Dupliserte DSO-navn: {set(duplicates)}"

    def test_ingen_utilsiktet_delte_kapasitetstrinn(self):
        """Identiske trinn-lister på tvers av nettselskap er et mal-symptom.

        Fjorten nettselskap delte én oppdiktet mal (200/300/450/... kr/mnd) fra
        april til juli 2026 uten at noen test fanget det. Se incident 006. Ekte
        deling må føres opp i TILLATT_DELT med begrunnelse.
        """
        # Nettselskap som med rette har samme tariff, med grunn.
        TILLATT_DELT = {
            frozenset({"glitre", "norgesnett"}): "Felles Glitre-tariff fra oktober 2026",
            frozenset({"elvia", "rakkestad_energi"}): "Rakkestad er del av Elvia",
            frozenset({"area_nett", "area_nett_omrade2"}): (
                "Utfaset area_nett bruker område 2 som interim til brukeren velger område, se delt_i i dso.py"
            ),
        }

        etter_trinn: dict[tuple, set[str]] = {}
        for dso_id, data in DSO_LIST.items():
            if dso_id == "custom":
                continue
            trinn = data["kapasitetstrinn"]
            if not trinn:
                # Sikringsbasert og lineært fastledd har ingen trinn å dele.
                # Prisene deres sammenlignes i test_fastledd_metoder.py.
                continue
            if isinstance(trinn[0], dict):
                nøkkel = tuple((t["min"], t["max"], t["pris"]) for t in trinn)
            else:
                nøkkel = tuple((g, p) for g, p in trinn)
            etter_trinn.setdefault(nøkkel, set()).add(dso_id)

        uventet = [
            gruppe
            for gruppe in etter_trinn.values()
            if len(gruppe) > 1 and frozenset(gruppe) not in TILLATT_DELT
        ]
        assert not uventet, (
            f"Nettselskap deler identiske kapasitetstrinn uten begrunnelse: {uventet}. "
            "Hent trinnene fra nettselskapets prisliste eller fri-nettleie, eller "
            "før opp delingen i TILLATT_DELT."
        )


# ---------------------------------------------------------------------------
# Tariffversjoner

ISO_DATO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VERSJONSMETADATA = (Tariffversjon.__required_keys__ | Tariffversjon.__optional_keys__) - TARIFFELT
PAKREVD_I_VERSJON = Tariffversjon.__required_keys__

# Et tariffelt som forsvinner fra én versjon til den neste, får standardverdien
# sin. Det er riktig når nettselskapet har sluttet med noe, men det er også det
# som skjer om feltet er glemt. Hver fjerning føres derfor opp her med
# begrunnelse, på samme måte som delte kapasitetstrinn. Nøkkelen er
# (dso_id, gyldig_fra for versjonen der feltet mangler, feltnavn).
TILLATT_FJERNET: dict[tuple[str, str, str], str] = {
    (
        f"area_nett_omrade{nr}",
        "2027-01-01",
        "kapasitetstrinn_per_boligtype",
    ): "Area har felles prisliste for husholdninger og hytter fra 2027."
    for nr in (1, 2, 3)
}

# Det eieren skal føre inn i `kilde`. Står i feilmeldingen, så en rød sats-PR
# sier hva som mangler uten at noen må lese testen.
KILDEKRAV = (
    "Før inn https-adressen til nettselskapets egen prisliste i kilde. Satsjobbens referanse til "
    "fri-nettleie står i forslag_fra og er ingen kilde."
)
# Satsjobbens referanse, slik dso_skriver.py skriver den: slug og hele commit-SHA-en.
FORSLAG_FRA = re.compile(r"fri-nettleie:[a-z0-9]+(?:-[a-z0-9]+)*@[0-9a-f]{40}")
# Der fri-nettleie ligger: i organisasjonen kraftsystemet på GitHub og på
# kraftsystemet.no. En adresse dit er en avskrift av prislisten, ikke
# nettselskapets egen side, og gir ingen uavhengig kontroll av tallene.
FRI_NETTLEIE_GITHUB = ("github.com", "raw.githubusercontent.com")
FRI_NETTLEIE_ORGANISASJON = "kraftsystemet"
FRI_NETTLEIE_DOMENER = ("kraftsystemet.no", "kraftsystemet.github.io")


def _peker_paa_fri_nettleie(vert: str, sti: str) -> bool:
    """Om adressen ligger hos fri-nettleie, også skrevet med www, punktum til slutt eller doble skråstreker."""
    vert = vert.lower().rstrip(".").removeprefix("www.")
    if any(vert == domene or vert.endswith("." + domene) for domene in FRI_NETTLEIE_DOMENER):
        return True
    ledd = [del_ for del_ in sti.lower().split("/") if del_]
    return vert in FRI_NETTLEIE_GITHUB and ledd[:1] == [FRI_NETTLEIE_ORGANISASJON]


def _feil_i_kilde(kilde: object) -> str | None:
    """Hvorfor kilden ikke er en https-adresse til nettselskapets egen prisliste, eller None."""
    if not isinstance(kilde, str) or not kilde.strip():
        return "mangler kilde"
    try:
        adresse = urlsplit(kilde)
        vert = adresse.hostname
    except ValueError:
        # urlsplit kaster på en vert som ikke lar seg lese, som «https://[».
        return f"kilde {kilde!r} er ikke en https-adresse"
    if adresse.scheme != "https" or not vert or any(tegn.isspace() for tegn in kilde):
        return f"kilde {kilde!r} er ikke en https-adresse"
    if _peker_paa_fri_nettleie(vert, adresse.path):
        return f"kilde {kilde!r} peker på fri-nettleie"
    return None


def _iso_dato(verdi: object) -> date | None:
    """Datoen i en streng skrevet ÅÅÅÅ-MM-DD, eller None. «2027-02-30» er ingen dato."""
    if not isinstance(verdi, str) or not ISO_DATO.match(verdi):
        return None
    try:
        return date.fromisoformat(verdi)
    except ValueError:
        return None


def _tariffer_i_rekkefolge(oppforing: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Toppnivået og versjonene, merket med navnet som brukes i feilmeldingene."""
    return [("toppnivået", oppforing)] + [
        (f"versjonen fra {v.get('gyldig_fra')}", v) for v in oppforing.get("tariffversjoner", [])
    ]


def feil_i_tariffversjoner(
    dso_id: str, oppforing: dict[str, Any], tillatt_fjernet: dict[tuple[str, str, str], str] | None = None
) -> list[str]:
    """Alt som er galt med tariffversjonene til én oppføring. Tom liste er gyldig."""
    tillatt = TILLATT_FJERNET if tillatt_fjernet is None else tillatt_fjernet
    versjoner = oppforing.get("tariffversjoner", [])
    feil: list[str] = []
    if not isinstance(versjoner, list):
        return [f"{dso_id}: tariffversjoner skal være en liste"]

    if versjoner and dso_id == DSO_EGENDEFINERT:
        feil.append(f"{dso_id}: Egendefinert har ingen katalog og kan ikke ha tariffversjoner")

    datoer: list[date] = []
    for versjon in versjoner:
        gyldig_fra = versjon.get("gyldig_fra")
        navn = f"{dso_id} {gyldig_fra}"
        if (dato := _iso_dato(gyldig_fra)) is None:
            feil.append(f"{navn}: gyldig_fra skal være en dato skrevet ÅÅÅÅ-MM-DD")
        else:
            datoer.append(dato)
        # Datoen eieren kontrollerte versjonen mot kilden. Påkrevd, så en
        # versjon ingen har sett over, ikke kan slippes med grønne tester.
        kontrollert = _iso_dato(versjon.get("kontrollert"))
        if kontrollert is None:
            feil.append(
                f"{navn}: kontrollert skal være datoen versjonen ble kontrollert mot kilden, skrevet ÅÅÅÅ-MM-DD"
            )
        elif kontrollert > date.today():
            feil.append(f"{navn}: kontrollert {kontrollert} er fram i tid, og en kontroll har skjedd")
        if (grunn := _feil_i_kilde(versjon.get("kilde"))) is not None:
            feil.append(f"{navn}: {grunn}. {KILDEKRAV}")
        if "forslag_fra" in versjon and not (
            isinstance(versjon["forslag_fra"], str) and FORSLAG_FRA.fullmatch(versjon["forslag_fra"])
        ):
            feil.append(
                f"{navn}: forslag_fra skal være satsjobbens referanse fri-nettleie:<slug>@<sha> med hele "
                "commit-SHA-en, eller utelates"
            )
        mangler = PAKREVD_I_VERSJON - set(versjon)
        if mangler:
            feil.append(f"{navn}: delvis versjon, mangler {sorted(mangler)}. En versjon er en hel tariff.")
        ukjente = set(versjon) - TARIFFELT - VERSJONSMETADATA
        if ukjente:
            feil.append(f"{navn}: {sorted(ukjente)} er ikke tariffelt og kan ikke dateres")
        if not mangler:
            feil.extend(feil_i_tariffinnhold(navn, _som_tariff(oppforing, versjon)))

    if len(datoer) == len(versjoner) and datoer != sorted(set(datoer)):
        feil.append(f"{dso_id}: tariffversjoner skal stå stigende på gyldig_fra, uten like datoer")
    if feil:
        # Resten sammenligner versjoner, og det gir bare følgefeil når selve
        # listen er ugyldig.
        return feil

    for dato in datoer:
        if tariff_ved(oppforing, dato) == tariff_ved(oppforing, dato - timedelta(days=1)):
            feil.append(f"{dso_id} {dato}: versjonen er lik tariffen før den")

    tariffer = _tariffer_i_rekkefolge(oppforing)
    for (_, forrige), (navn, neste) in pairwise(tariffer):
        for felt in sorted((set(forrige) & TARIFFELT) - set(neste)):
            if (dso_id, neste["gyldig_fra"], felt) not in tillatt:
                feil.append(
                    f"{dso_id}: {felt} forsvinner i {navn}. Før det opp i TILLATT_FJERNET med begrunnelse "
                    "om nettselskapet har sluttet med det."
                )

    # Sikringstrinn-id-en er lagret i brukerens config. Samme id må vise til
    # samme rad i alle versjoner, og samme rad må beholde id-en sin, ellers
    # peker en lagret id på feil sikring eller ingen.
    label_for_id: dict[str, str] = {}
    id_for_label: dict[str, str] = {}
    for navn, tariff in tariffer:
        for trinn in tariff.get("fastledd_sikringstrinn", []):
            trinn_id, label = trinn["id"], trinn["label"]
            if label_for_id.setdefault(trinn_id, label) != label:
                feil.append(
                    f"{dso_id}: sikringstrinn {trinn_id!r} betyr {label!r} i {navn}, før {label_for_id[trinn_id]!r}"
                )
            if id_for_label.setdefault(label, trinn_id) != trinn_id:
                feil.append(
                    f"{dso_id}: raden {label!r} har id {trinn_id!r} i {navn}, før {id_for_label[label]!r}"
                )

    # En lagret id som forsvinner, gir «ikke valgt» hos brukeren og ukjent
    # fastledd fra den datoen. Kravet gjelder bare tariffer som faktisk
    # fakturerer etter sikring; går nettselskapet bort fra metoden, leses
    # ikke id-en der.
    ider_foer: set[str] = set()
    for navn, tariff in tariffer:
        if hent_fastledd_metode(tariff) != FASTLEDD_OV_TREFASE:
            continue
        ider = {trinn["id"] for trinn in tariff.get("fastledd_sikringstrinn", [])}
        for trinn_id in sorted(ider_foer - ider):
            feil.append(
                f"{dso_id}: sikringstrinn {trinn_id!r} forsvinner i {navn}, og en lagret id ville pekt på ingenting"
            )
        ider_foer |= ider

    for navn, tariff in tariffer:
        start = tariff.get("dag_start_time", DAY_RATE_START_HOUR)
        slutt = tariff.get("dag_slutt_time", DAY_RATE_END_HOUR)
        if not (isinstance(start, int) and isinstance(slutt, int) and 0 <= start < slutt <= 24):
            feil.append(f"{dso_id}: dagvinduet i {navn} skal være hele timer med 0 <= start < slutt <= 24")
    return feil


# Kilder utenfor nettselskapets domene, godkjent for én versjon om gangen.
# Tinfos publiserer ikke prisene sine. NVE er myndigheten de rapporteres til.
GODKJENT_EKSTERN_KILDE: dict[tuple[str, str], str] = {
    ("tinfos", "2026-01-01"): "nettleietariffer.dataplattform.nve.no",
    ("tinfos", "2027-01-01"): "nettleietariffer.dataplattform.nve.no",
}


def _egen_prisside(url: str, kilde: str) -> bool:
    """Godta nettselskapets eget domene og underdomener for prisfiler."""
    domene = (urlsplit(url).hostname or "").rstrip(".").removeprefix("www.")
    vert = (urlsplit(kilde).hostname or "").rstrip(".")
    return bool(domene) and (vert == domene or vert.endswith("." + domene))


class TestTariffversjoner:
    """Daterte tariffer i katalogen er hele, sorterte og etterprøvbare."""

    def test_katalogens_versjoner_er_gyldige(self, dso_entry):
        dso_id, data = dso_entry
        assert feil_i_tariffversjoner(dso_id, dict(data)) == []
        for versjon in data.get("tariffversjoner", []):
            godkjent = GODKJENT_EKSTERN_KILDE.get((dso_id, versjon["gyldig_fra"]))
            if godkjent and urlsplit(versjon["kilde"]).hostname == godkjent:
                continue
            assert _egen_prisside(data["url"], versjon["kilde"]), (
                f"{dso_id}: kilden {versjon['kilde']} ligger utenfor nettselskapets domene. "
                "Kontroller eieren før en ekstern prisliste eventuelt får et begrunnet unntak."
            )

    @pytest.mark.parametrize(
        ("vert", "egen"),
        [
            ("www.testnett.no", True),
            ("testnett.no", True),
            ("filer.testnett.no", True),
            ("annettestnett.no", False),
            ("testnett.no.annet.no", False),
            ("annet.no", False),
        ],
    )
    def test_prisside_tilhorer_nettselskapet(self, vert, egen):
        assert _egen_prisside("https://www.testnett.no/priser", f"https://{vert}/priser.pdf") is egen

    def test_tillatt_fjernet_peker_pa_ekte_versjoner(self):
        for dso_id, gyldig_fra, felt in TILLATT_FJERNET:
            datoer = [v["gyldig_fra"] for v in DSO_LIST[dso_id].get("tariffversjoner", [])]
            assert gyldig_fra in datoer, f"{dso_id} har ingen versjon fra {gyldig_fra}"
            assert felt in TARIFFELT, f"{felt} er ikke et tariffelt"

    def test_versjonen_dekker_hele_tariffen(self):
        """En versjon krever de samme tariffeltene som toppnivået."""
        assert Tariffgrunnlag.__required_keys__ <= PAKREVD_I_VERSJON
        assert {"gyldig_fra", "kilde"} <= PAKREVD_I_VERSJON

    def test_robotens_referanse_er_valgfri_metadata(self):
        assert "forslag_fra" in VERSJONSMETADATA
        assert "forslag_fra" not in PAKREVD_I_VERSJON


def _syntetisk(*versjoner: dict[str, Any], **toppniva: Any) -> dict[str, Any]:
    """Oppføring med oppdiktede tall, bare for å prøve valideringen."""
    grunn = {
        "energiledd_dag_eks_mva": 0.30,
        "energiledd_natt_eks_mva": 0.20,
        "kapasitetstrinn": [(5, 100), (float("inf"), 400)],
    }
    return {
        "name": "Testnett",
        "prisomrade": "NO5",
        "supported": True,
        "url": "https://example.invalid",
        **grunn,
        **toppniva,
        "tariffversjoner": [
            {"kilde": "https://example.invalid/prisliste", "kontrollert": "2026-12-05", **grunn, **v}
            for v in versjoner
        ],
    }


class TestTariffversjonValidering:
    """Valideringen fanger feilene den skal, på syntetiske oppføringer."""

    def test_gyldig_oppforing_passerer(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, "kontrollert": "2026-12-05"},
            {"gyldig_fra": "2027-07-01", "energiledd_dag_eks_mva": 0.40},
        )
        assert feil_i_tariffversjoner("testnett", oppforing) == []

    def test_usortert_liste_avvises(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-07-01", "energiledd_dag_eks_mva": 0.40},
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35},
        )
        assert any("stigende" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_like_datoer_avvises(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35},
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.40},
        )
        assert any("stigende" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    @pytest.mark.parametrize("dato", ["2027-1-1", "01.01.2027", "20270101", "2027-02-30"])
    def test_dato_som_ikke_er_iso_avvises(self, dato):
        oppforing = _syntetisk({"gyldig_fra": dato, "energiledd_dag_eks_mva": 0.35})
        assert any("gyldig_fra" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_delvis_versjon_avvises(self):
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35})
        del oppforing["tariffversjoner"][0]["kapasitetstrinn"]
        assert any(
            "delvis versjon" in f and "kapasitetstrinn" in f
            for f in feil_i_tariffversjoner("testnett", oppforing)
        )

    def test_versjon_uten_kilde_avvises(self):
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, "kilde": ""})
        assert any("mangler kilde" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_identitetsfelt_kan_ikke_dateres(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, "prisomrade": "NO1"}
        )
        assert any("prisomrade" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_versjon_lik_forrige_avvises(self):
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01"})
        assert any("lik tariffen før" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_endret_betydning_av_sikringstrinn_avvises(self):
        rad = {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}
        oppforing = _syntetisk(
            {
                "gyldig_fra": "2027-01-01",
                "kapasitetstrinn": [],
                "fastledd_metode": "OV_TREFASE",
                "fastledd_sikringstrinn": [{**rad, "label": "Inntil 3 x 80 A", "kr_mnd": 320}],
            },
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[rad],
        )
        assert any("betyr" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_ny_id_for_samme_rad_avvises(self):
        rad = {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}
        oppforing = _syntetisk(
            {
                "gyldig_fra": "2027-01-01",
                "kapasitetstrinn": [],
                "fastledd_metode": "OV_TREFASE",
                "fastledd_sikringstrinn": [{**rad, "id": "opptil_63a", "kr_mnd": 320}],
            },
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[rad],
        )
        assert any("har id" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_sikringstrinn_som_forsvinner_avvises(self):
        rad = {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}
        annen = {"id": "inntil_80a", "label": "Inntil 3 x 80 A", "kr_mnd": 400}
        oppforing = _syntetisk(
            {
                "gyldig_fra": "2027-01-01",
                "kapasitetstrinn": [],
                "fastledd_metode": "OV_TREFASE",
                "fastledd_sikringstrinn": [{**annen, "kr_mnd": 420}],
            },
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[rad, annen],
        )
        assert any("'inntil_63a' forsvinner" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_sikringstrinn_kan_vente_mens_metoden_er_en_annen(self):
        """En versjon uten sikringsmetode leser ingen id, og den kommer tilbake etterpå."""
        rad = {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01"},
            {
                "gyldig_fra": "2028-01-01",
                "kapasitetstrinn": [],
                "fastledd_metode": "OV_TREFASE",
                "fastledd_sikringstrinn": [{**rad, "kr_mnd": 320}],
            },
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[rad],
        )
        tillatt = {
            ("testnett", "2027-01-01", "fastledd_metode"): "syntetisk",
            ("testnett", "2027-01-01", "fastledd_sikringstrinn"): "syntetisk",
        }
        assert feil_i_tariffversjoner("testnett", oppforing, tillatt_fjernet=tillatt) == []

    def test_ny_pris_pa_samme_sikringstrinn_er_lov(self):
        rad = {"id": "inntil_63a", "label": "Inntil 3 x 63 A", "kr_mnd": 300}
        oppforing = _syntetisk(
            {
                "gyldig_fra": "2027-01-01",
                "kapasitetstrinn": [],
                "fastledd_metode": "OV_TREFASE",
                "fastledd_sikringstrinn": [{**rad, "kr_mnd": 320}],
            },
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=[rad],
        )
        assert feil_i_tariffversjoner("testnett", oppforing) == []

    def test_felt_som_forsvinner_krever_begrunnelse(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35},
            helligdager_ekstra=["12-24"],
        )
        feil = feil_i_tariffversjoner("testnett", oppforing, tillatt_fjernet={})
        assert any("helligdager_ekstra forsvinner" in f for f in feil)
        tillatt = {
            ("testnett", "2027-01-01", "helligdager_ekstra"): "Nettselskapet sluttet med julaften som natt"
        }
        assert feil_i_tariffversjoner("testnett", oppforing, tillatt_fjernet=tillatt) == []

    def test_ugyldig_dagvindu_avvises(self):
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "dag_start_time": 22, "dag_slutt_time": 6},
        )
        assert any("dagvinduet" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    @pytest.mark.parametrize("kontrollert", [None, "", "2027-02-30", "05.12.2026", 20261205])
    def test_versjon_uten_gyldig_kontrolldato_avvises(self, kontrollert):
        versjon = {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, "kontrollert": kontrollert}
        oppforing = _syntetisk(versjon)
        if kontrollert is None:
            del oppforing["tariffversjoner"][0]["kontrollert"]
        assert any("kontrollert" in f for f in feil_i_tariffversjoner("testnett", oppforing))

    def test_kontrolldato_fram_i_tid_avvises(self):
        fram = (date.today() + timedelta(days=1)).isoformat()
        oppforing = _syntetisk(
            {"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, "kontrollert": fram}
        )
        assert any("fram i tid" in f for f in feil_i_tariffversjoner("testnett", oppforing))
        oppforing["tariffversjoner"][0]["kontrollert"] = date.today().isoformat()
        assert feil_i_tariffversjoner("testnett", oppforing) == []

    def test_egendefinert_kan_ikke_ha_versjoner(self):
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35})
        assert any("Egendefinert" in f for f in feil_i_tariffversjoner(DSO_EGENDEFINERT, oppforing))


class TestKontrollporten:
    """En tariffversjon slik satsjobben skriver den, er rød til eieren har kontrollert den.

    Jobben skriver robotens referanse i `forslag_fra`, lar `kilde` stå tom og
    fyller aldri ut `kontrollert`. Begge feilene står til noen har lest
    nettselskapets prisliste og ført inn datoen og adressen.
    """

    ROBOTKILDE = "fri-nettleie:bkk@42d18e8dc4bda4c38faf2ecff1ba6129c7712363"
    PRISLISTE = "https://www.bkk.no/nettleiepriser/priser-privatkunder"

    def _som_jobben_skriver(self) -> dict[str, Any]:
        oppforing = _syntetisk(
            {
                "gyldig_fra": "2027-01-01",
                "energiledd_dag_eks_mva": 0.35,
                "kilde": "",
                "forslag_fra": self.ROBOTKILDE,
            }
        )
        del oppforing["tariffversjoner"][0]["kontrollert"]
        return oppforing

    def test_versjon_slik_jobben_skriver_den_er_rod_paa_dato_og_kilde(self):
        feil = feil_i_tariffversjoner("testnett", self._som_jobben_skriver())
        assert len(feil) == 2, feil
        assert "testnett 2027-01-01: kontrollert" in feil[0]
        assert feil[1].startswith("testnett 2027-01-01: mangler kilde")
        assert KILDEKRAV in feil[1]

    def test_bare_kontrolldato_er_ikke_nok(self):
        """Eieren kan ikke godkjenne versjonen uten å føre inn prislistens adresse."""
        oppforing = self._som_jobben_skriver()
        oppforing["tariffversjoner"][0]["kontrollert"] = "2026-12-05"
        feil = feil_i_tariffversjoner("testnett", oppforing)
        assert len(feil) == 1, feil
        assert KILDEKRAV in feil[0]

    def test_robotens_referanse_som_kilde_avvises(self):
        oppforing = self._som_jobben_skriver()
        oppforing["tariffversjoner"][0].update(kontrollert="2026-12-05", kilde=self.ROBOTKILDE)
        feil = feil_i_tariffversjoner("testnett", oppforing)
        assert len(feil) == 1, feil
        assert "ikke en https-adresse" in feil[0] and KILDEKRAV in feil[0]

    def test_bare_https_kilde_er_ikke_nok(self):
        oppforing = self._som_jobben_skriver()
        oppforing["tariffversjoner"][0]["kilde"] = self.PRISLISTE
        feil = feil_i_tariffversjoner("testnett", oppforing)
        assert len(feil) == 1, feil
        assert "testnett 2027-01-01: kontrollert" in feil[0]

    def test_versjon_med_kontrolldato_og_prisliste_er_gronn(self):
        oppforing = self._som_jobben_skriver()
        oppforing["tariffversjoner"][0].update(kontrollert="2026-12-05", kilde=self.PRISLISTE)
        assert oppforing["tariffversjoner"][0]["forslag_fra"] == self.ROBOTKILDE
        assert feil_i_tariffversjoner("testnett", oppforing) == []


class TestKildeIVersjonen:
    """`kilde` er nettselskapets egen prisliste som https-adresse, ikke fri-nettleie."""

    @staticmethod
    def _feil(kilde: Any, **ekstra: Any) -> list[str]:
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01", "energiledd_dag_eks_mva": 0.35, **ekstra})
        oppforing["tariffversjoner"][0]["kilde"] = kilde
        return feil_i_tariffversjoner("testnett", oppforing)

    @pytest.mark.parametrize(
        "kilde",
        [
            pytest.param("https://www.bkk.no/nettleiepriser/priser-privatkunder", id="prisside"),
            pytest.param("https://www.elvia.no/nettleie/alt-om-nettleiepriser/", id="skraastrek-til-slutt"),
            pytest.param("https://example.no/prisliste.pdf?versjon=2027#side=2", id="pdf-med-spoerring"),
        ],
    )
    def test_https_adresse_godtas(self, kilde):
        assert self._feil(kilde) == []

    @pytest.mark.parametrize(
        ("kilde", "grunn"),
        [
            pytest.param("", "mangler kilde", id="tom"),
            pytest.param("   ", "mangler kilde", id="bare-mellomrom"),
            pytest.param(None, "mangler kilde", id="null"),
            pytest.param("fri-nettleie:bkk@" + "4" * 40, "ikke en https-adresse", id="robotreferanse"),
            pytest.param("http://www.bkk.no/nettleiepriser", "ikke en https-adresse", id="http"),
            pytest.param("www.bkk.no/nettleiepriser", "ikke en https-adresse", id="uten-skjema"),
            pytest.param("https://", "ikke en https-adresse", id="uten-vert"),
            pytest.param("https://www.bkk.no/priser og vilkår", "ikke en https-adresse", id="mellomrom"),
            pytest.param(" https://www.bkk.no/nettleiepriser", "ikke en https-adresse", id="mellomrom-foran"),
            pytest.param("BKK prisliste 2027", "ikke en https-adresse", id="fritekst"),
            pytest.param(
                "https://github.com/kraftsystemet/fri-nettleie/blob/main/tariffer/bkk.yml",
                "peker på fri-nettleie",
                id="fri-nettleie-paa-github",
            ),
            pytest.param(
                "https://raw.githubusercontent.com/kraftsystemet/fri-nettleie/main/tariffer/bkk.yml",
                "peker på fri-nettleie",
                id="fri-nettleie-raafil",
            ),
            pytest.param(
                "https://GitHub.com/Kraftsystemet/fri-nettleie", "peker på fri-nettleie", id="store-bokstaver"
            ),
            pytest.param(
                "https://www.github.com/kraftsystemet/fri-nettleie/blob/main/tariffer/bkk.yml",
                "peker på fri-nettleie",
                id="fri-nettleie-med-www",
            ),
            pytest.param(
                "https://github.com//kraftsystemet/fri-nettleie",
                "peker på fri-nettleie",
                id="dobbel-skraastrek",
            ),
            pytest.param(
                "https://github.com./kraftsystemet", "peker på fri-nettleie", id="punktum-etter-vert"
            ),
            pytest.param(
                "https://kraftsystemet.no/fri-nettleie/innsamler/",
                "peker på fri-nettleie",
                id="fri-nettleies-nettsted",
            ),
            pytest.param("https://[", "ikke en https-adresse", id="vert-som-ikke-kan-leses"),
        ],
    )
    def test_kilde_som_ikke_er_nettselskapets_https_adresse_avvises(self, kilde, grunn):
        feil = self._feil(kilde)
        assert len(feil) == 1, feil
        assert feil[0].startswith("testnett 2027-01-01: ") and grunn in feil[0], feil
        assert feil[0].endswith(KILDEKRAV)

    def test_forslag_fra_er_valgfritt_og_staar_ved_siden_av_kilden(self):
        robot = "fri-nettleie:bkk@" + "4" * 40
        assert self._feil("https://www.bkk.no/nettleiepriser", forslag_fra=robot) == []

    @pytest.mark.parametrize(
        "forslag_fra",
        ["", "https://www.bkk.no/nettleiepriser", "fri-nettleie:bkk@42d18e8", "fri-nettleie:BKK@" + "4" * 40],
    )
    def test_forslag_fra_har_robotens_form(self, forslag_fra):
        feil = self._feil("https://www.bkk.no/nettleiepriser", forslag_fra=forslag_fra)
        assert len(feil) == 1, feil
        assert "forslag_fra" in feil[0]


class TestInnholdIVersjonen:
    """Innholdskravene til toppnivået gjelder hver versjon, på syntetiske oppføringer."""

    @staticmethod
    def _feil(**versjon: Any) -> list[str]:
        oppforing = _syntetisk({"gyldig_fra": "2027-01-01", **versjon})
        return feil_i_tariffversjoner("testnett", oppforing)

    def test_gyldig_versjon_har_ingen_innholdsfeil(self):
        assert self._feil(energiledd_dag_eks_mva=0.35) == []

    @pytest.mark.parametrize(
        ("versjon", "regel"),
        [
            pytest.param(
                {"kapasitetstrinn": [(10, 200), (5, 100), (float("inf"), 400)]},
                "sorted",
                id="usorterte-trinn",
            ),
            pytest.param(
                {"kapasitetstrinn": [(5, 100), (float("inf"), 50)]}, "non_decreasing", id="synkende-pris"
            ),
            pytest.param({"kapasitetstrinn": [(5, 100), (10, 400)]}, "inf_or_high_max", id="uten-topptrinn"),
            pytest.param({"kapasitetstrinn": []}, "at_least_one_trinn", id="tom-trinntabell-uten-metode"),
            pytest.param({"energiledd_natt_eks_mva": -0.1}, "natt_is_positive", id="negativ-sats"),
            pytest.param({"energiledd_dag_eks_mva": 0.1}, "dag_greater_than_or_equal", id="dag-under-natt"),
            pytest.param({"energiledd_dag_eks_mva": 0.9}, "reasonable_range", id="inkl-mva-sats"),
            pytest.param({"fastledd_metode": "SNITT_AV_ALT"}, "fastledd_metoden", id="ukjent-metode"),
            pytest.param(
                {"fastledd_metode": "FEM_VEKTET_ÅR", "kapasitetstrinn": []},
                "fastledd_metoden",
                id="fem-vektet-uten-lineaer",
            ),
            pytest.param(
                {"fastledd_metode": "OV_TREFASE", "kapasitetstrinn": []},
                "fastledd_metoden",
                id="sikring-uten-rader",
            ),
            pytest.param(
                {
                    "energiledd_perioder": [
                        {"fra": "01-01", "til": "13-40", "dag_eks_mva": 0.3, "natt_eks_mva": 0.2},
                    ]
                },
                "sesongperiodene",
                id="ugyldig-sesongperiode",
            ),
            pytest.param(
                {
                    "energiledd_perioder": [
                        {"fra": "01-01", "til": "06-30", "dag_eks_mva": 0.3, "natt_eks_mva": 0.2},
                    ]
                },
                "hull",
                id="sesongperioder-med-hull",
            ),
            pytest.param(
                {
                    "energiledd_perioder": [
                        {"fra": "11-01", "til": "04-30", "dag_eks_mva": 0.3, "natt_eks_mva": 0.2},
                        {"fra": "04-01", "til": "10-31", "dag_eks_mva": 0.25, "natt_eks_mva": 0.15},
                    ]
                },
                "overlapper",
                id="sesongperioder-som-overlapper",
            ),
            pytest.param({"helligdager_ekstra": ["24.12"]}, "helligdager", id="ugyldig-helligdag"),
            pytest.param(
                {"helg_som_natt": False, "energiledd_dag_eks_mva": 0.2},
                "helg_som_natt_false",
                id="helgeregel-uten-forskjell",
            ),
        ],
    )
    def test_ugyldig_innhold_i_en_versjon_avvises(self, versjon, regel):
        feil = self._feil(**versjon)
        assert any(regel in f for f in feil), feil

    def test_innholdsfeil_peker_paa_versjonen(self):
        feil = self._feil(kapasitetstrinn=[(10, 200), (5, 100), (float("inf"), 400)])
        assert feil and all(f.startswith("testnett 2027-01-01") for f in feil), feil


@pytest.mark.parametrize(
    ("perioder", "regel"),
    [
        pytest.param([("01-01", "06-30")], "hull", id="hull"),
        pytest.param([("11-01", "04-30"), ("04-01", "10-31")], "overlapper", id="overlapp"),
        pytest.param([("03-01", "02-28")], "hull", id="mangler-skuddaarsdagen"),
    ],
)
def test_sesongperioder_paa_toppnivaaet_valideres_likt(perioder, regel):
    """Samme krav gjelder toppnivået, som har perioder uten å ha versjoner."""
    toppniva = _syntetisk(
        energiledd_perioder=[
            {"fra": fra, "til": til, "dag_eks_mva": 0.3, "natt_eks_mva": 0.2} for fra, til in perioder
        ]
    )
    del toppniva["tariffversjoner"]
    feil = feil_i_tariffinnhold("testnett", toppniva)
    assert any(regel in f for f in feil), feil
