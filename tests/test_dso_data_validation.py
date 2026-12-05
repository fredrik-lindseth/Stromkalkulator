"""Validation tests for all DSO (nettselskap) entries in DSO_LIST.

Ensures that every DSO entry has valid structure, correct value ranges,
properly sorted kapasitetstrinn, and avgifts-consistent pricing.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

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

    def test_energiledd_dag_is_positive(self, dso_entry):
        dso_id, data = dso_entry
        val = data["energiledd_dag_eks_mva"]
        assert isinstance(val, (int, float)), f"{dso_id}: energiledd_dag_eks_mva er ikke et tall"
        assert val > 0, f"{dso_id}: energiledd_dag_eks_mva skal være positiv, fikk {val}"

    def test_energiledd_natt_is_positive(self, dso_entry):
        dso_id, data = dso_entry
        val = data["energiledd_natt_eks_mva"]
        assert isinstance(val, (int, float)), f"{dso_id}: energiledd_natt_eks_mva er ikke et tall"
        assert val > 0, f"{dso_id}: energiledd_natt_eks_mva skal være positiv, fikk {val}"

    def test_dag_greater_than_or_equal_to_natt(self, dso_entry):
        """Day rate should normally be >= night rate."""
        dso_id, data = dso_entry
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
        if dso_id == DSO_EGENDEFINERT:
            pytest.skip("Egendefinert har ingen prisliste; trinnene kommer fra brukeren")
        if hent_fastledd_metode(data) not in FASTLEDD_TRINNBASERTE:
            pytest.skip(f"{dso_id} har ikke kW-trinn ({hent_fastledd_metode(data)})")

    def test_has_at_least_one_trinn(self, dso_entry):
        dso_id, data = dso_entry
        self._krev_trinn(dso_id, data)
        assert len(data["kapasitetstrinn"]) >= 1, f"{dso_id}: kapasitetstrinn skal ha minst ett trinn"

    def test_last_trinn_has_inf_or_high_max(self, dso_entry):
        """Last tier must have float('inf') threshold (tuple) or high max (dict)."""
        dso_id, data = dso_entry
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

    def test_trinn_sorted_ascending(self, dso_entry):
        """Kapasitetstrinn thresholds must be sorted ascending."""
        dso_id, data = dso_entry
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

    def test_trinn_prices_are_positive(self, dso_entry):
        """Capacity tier prices retain published ore and must be positive numbers."""
        dso_id, data = dso_entry
        for i, t in enumerate(data["kapasitetstrinn"]):
            if isinstance(t, dict):
                price = t["pris"]
            else:
                price = t[1]
            assert isinstance(price, (int, float)), (
                f"{dso_id}: trinn {i + 1} pris skal være et tall, fikk {type(price).__name__}"
            )
            assert price > 0, f"{dso_id}: trinn {i + 1} pris skal være positiv, fikk {price}"

    def test_trinn_prices_non_decreasing(self, dso_entry):
        """Capacity tier prices should generally not decrease (higher tier = higher price)."""
        dso_id, data = dso_entry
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

    def test_eks_mva_within_reasonable_range(self, dso_entry):
        """eks_mva-verdier skal være positive og under en rimelig grense.

        Norske husholdningsenergiledd ligger typisk i området 0.001-0.6 NOK/kWh
        eks. mva. Verdier utenfor området tyder på at gammel inkl-mva-verdi har
        sneket seg inn i den nye strukturen.
        """
        dso_id, data = dso_entry
        if dso_id == "custom":
            pytest.skip("custom DSO har brukervalgte priser")

        for label in ("energiledd_dag_eks_mva", "energiledd_natt_eks_mva"):
            val = data[label]
            assert val > 0, f"{dso_id}: {label} må være positiv, fikk {val}"
            assert val < 0.65, (
                f"{dso_id}: {label}={val} virker for høyt for ren nettleie. "
                f"Mulig feil: inkl-mva-verdi ikke konvertert til eks-mva."
            )

    def test_dag_natt_diff_makes_sense(self, dso_entry):
        """Hvis dag og natt er forskjellig, skal forskjellen ha rimelig størrelse."""
        dso_id, data = dso_entry
        if dso_id == "custom":
            pytest.skip("custom DSO har brukervalgte priser")

        dag = data["energiledd_dag_eks_mva"]
        natt = data["energiledd_natt_eks_mva"]
        if dag == natt:
            pytest.skip("flat sats")

        # Differansen skal være positiv og rimelig (under 30 øre/kWh).
        diff = dag - natt
        assert diff > 0, f"{dso_id}: dag-natt-diff må være positiv, fikk {diff}"
        assert diff < 0.30, f"{dso_id}: dag-natt-forskjell {diff} virker urimelig stor for eks-mva-verdier."

    def test_inkl_mva_matches_legacy_formula(self, dso_entry):
        """Inkl-mva-verdien (utledet fra eks-mva via coordinator-formelen) skal
        fortsatt ligge i et rimelig område for norske nettselskap.
        """
        dso_id, data = dso_entry
        if dso_id == "custom":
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

    def test_helg_som_natt_false_requires_dag_natt_diff(self):
        """DSO-er med helg_som_natt=False bor ha dag != natt.

        Hvis dag == natt (flat sats), gir flagget ingen mening.
        """
        for dso_id, data in DSO_LIST.items():
            if data.get("helg_som_natt") is False:
                assert data["energiledd_dag_eks_mva"] != data["energiledd_natt_eks_mva"], (
                    f"{dso_id}: har helg_som_natt=False men dag == natt (flat sats). "
                    f"Flagget har ingen effekt."
                )

    def test_helg_som_natt_only_bool_or_absent(self):
        """helg_som_natt skal vaere bool eller ikke satt."""
        for dso_id, data in DSO_LIST.items():
            val = data.get("helg_som_natt")
            if val is not None:
                assert isinstance(val, bool), (
                    f"{dso_id}: helg_som_natt skal vaere bool, fikk {type(val).__name__}"
                )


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
TILLATT_FJERNET: dict[tuple[str, str, str], str] = {}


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

    datoer: list[date] = []
    for versjon in versjoner:
        gyldig_fra = versjon.get("gyldig_fra")
        navn = f"{dso_id} {gyldig_fra}"
        if not isinstance(gyldig_fra, str) or not ISO_DATO.match(gyldig_fra):
            feil.append(f"{navn}: gyldig_fra skal være ÅÅÅÅ-MM-DD")
        else:
            try:
                datoer.append(date.fromisoformat(gyldig_fra))
            except ValueError:
                feil.append(f"{navn}: gyldig_fra er ingen dato")
        kontrollert = versjon.get("kontrollert")
        if kontrollert is not None and (not isinstance(kontrollert, str) or not ISO_DATO.match(kontrollert)):
            feil.append(f"{navn}: kontrollert skal være ÅÅÅÅ-MM-DD")
        if not str(versjon.get("kilde", "")).strip():
            feil.append(f"{navn}: mangler kilde")
        mangler = PAKREVD_I_VERSJON - set(versjon)
        if mangler:
            feil.append(f"{navn}: delvis versjon, mangler {sorted(mangler)}. En versjon er en hel tariff.")
        ukjente = set(versjon) - TARIFFELT - VERSJONSMETADATA
        if ukjente:
            feil.append(f"{navn}: {sorted(ukjente)} er ikke tariffelt og kan ikke dateres")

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

    for navn, tariff in tariffer:
        start = tariff.get("dag_start_time", DAY_RATE_START_HOUR)
        slutt = tariff.get("dag_slutt_time", DAY_RATE_END_HOUR)
        if not (isinstance(start, int) and isinstance(slutt, int) and 0 <= start < slutt <= 24):
            feil.append(f"{dso_id}: dagvinduet i {navn} skal være hele timer med 0 <= start < slutt <= 24")
    return feil


class TestTariffversjoner:
    """Daterte tariffer i katalogen er hele, sorterte og etterprøvbare."""

    def test_katalogens_versjoner_er_gyldige(self, dso_entry):
        dso_id, data = dso_entry
        assert feil_i_tariffversjoner(dso_id, dict(data)) == []

    def test_tillatt_fjernet_peker_pa_ekte_versjoner(self):
        for dso_id, gyldig_fra, felt in TILLATT_FJERNET:
            datoer = [v["gyldig_fra"] for v in DSO_LIST[dso_id].get("tariffversjoner", [])]
            assert gyldig_fra in datoer, f"{dso_id} har ingen versjon fra {gyldig_fra}"
            assert felt in TARIFFELT, f"{felt} er ikke et tariffelt"

    def test_versjonen_dekker_hele_tariffen(self):
        """En versjon krever de samme tariffeltene som toppnivået."""
        assert Tariffgrunnlag.__required_keys__ <= PAKREVD_I_VERSJON
        assert {"gyldig_fra", "kilde"} <= PAKREVD_I_VERSJON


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
        "tariffversjoner": [{"kilde": "https://example.invalid/prisliste", **grunn, **v} for v in versjoner],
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
