"""Property-based tests using Hypothesis - overkill edition.

Three tiers of testing:
1. Property tests (Hypothesis) - random inputs, verify invariants
2. Exhaustive tests - brute-force every hour of the year, every DSO
3. Differential tests - two independent implementations must agree

Inspired by SQLite's approach of redundant verification across
multiple strategies to catch bugs that any single approach would miss.

Oracle: alle Hypothesis-tester går mot ekte coordinator-kode
(NettleieCoordinator._is_day_rate, _get_kapasitetsledd,
_calculate_stromstotte, _get_top_3_days) - ikke mot test-fil-lokale
helpers. Dette gjør at fuzz-coverage faktisk fanger bugs i produksjon.
"""

from __future__ import annotations

import importlib
import sys
from datetime import datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from custom_components.stromkalkulator.const import (
    BOLIGTYPE_BOLIG,
    HELLIGDAGER_BEVEGELIGE,
    HELLIGDAGER_FASTE,
    STROMSTOTTE_LEVEL,
    STROMSTOTTE_RATE,
)
from custom_components.stromkalkulator.dso import DSO_LIST
from tests.conftest import _make_entry, _make_hass
from tests.test_katalogversjoner import katalogtariffer


def _load_coordinator_module():
    """Patch HA-base og last coordinator-modulen på nytt.

    conftest mocker DataUpdateCoordinator som MagicMock på sys.modules-nivå.
    Autouse-fixturen erstatter den med en ekte baseklasse, men det skjer FØRST
    når fixturen kjører (per test). Modul-import skjer FØR det. Vi må derfor
    manuelt installere base og reloade coordinator-modulen slik at
    NettleieCoordinator-klassen blir bygget over den ekte basen.
    """
    mod = sys.modules["homeassistant.helpers.update_coordinator"]
    if not hasattr(mod, "DataUpdateCoordinator") or not isinstance(
        getattr(mod, "DataUpdateCoordinator", None), type
    ):

        class FakeDataUpdateCoordinator:
            def __init_subclass__(cls, **kwargs):
                pass

            def __class_getitem__(cls, item):
                return cls

            def __init__(self, hass, logger, *, config_entry=None, name, update_interval):
                self.hass = hass

            async def async_config_entry_first_refresh(self):
                pass

        mod.DataUpdateCoordinator = FakeDataUpdateCoordinator

    if not isinstance(getattr(mod, "UpdateFailed", None), type) or not issubclass(
        mod.UpdateFailed, BaseException
    ):

        class UpdateFailed(Exception):
            pass

        mod.UpdateFailed = UpdateFailed

    coord = importlib.import_module("custom_components.stromkalkulator.coordinator")
    importlib.reload(coord)
    return coord


_coord_module = _load_coordinator_module()
NettleieCoordinator = _coord_module.NettleieCoordinator
DailyMaxEntry = _coord_module.DailyMaxEntry

# Referansenettet er BKKs tariff for 2026, frosset her. Testene prøver
# coordinatorens regler for dagtariff, kapasitetstrinn og toppdøgn, ikke
# katalogens tall. Leste de det ekte BKK, ville en ny tariffversjon (fra 2027 har
# BKK dagtariff 08-20) felle dem uten at noen regel var brutt.
REFERANSE_DSO = "testnett_bkk_2026"
REFERANSE_HELLIGDAGER_EKSTRA = ["12-24", "12-31"]
REFERANSE_KAPASITETSTRINN: list[tuple[float, int]] = [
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
]
REFERANSE_OPPFORING = {
    "name": "Testnett BKK 2026",
    "prisomrade": "NO5",
    "supported": True,
    "energiledd_dag_eks_mva": 0.2877,
    "energiledd_natt_eks_mva": 0.105,
    "url": "",
    "helligdager_ekstra": REFERANSE_HELLIGDAGER_EKSTRA,
    "kapasitetstrinn": REFERANSE_KAPASITETSTRINN,
}


@pytest.fixture(scope="module", autouse=True)
def _referansenett():
    # Modulskop, fordi coordinatoren under bygges én gang og gjenbrukes av
    # Hypothesis-eksemplene.
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(DSO_LIST, REFERANSE_DSO, REFERANSE_OPPFORING)
        yield


def _make_coordinator(dso_id: str = REFERANSE_DSO) -> NettleieCoordinator:
    """Bygg en ekte NettleieCoordinator for bruk som oracle i Hypothesis-tester.

    Bruker conftest sine standard mock-helpers. Coordinator-en er ferdig
    initialisert med DSO-data og kan kalle interne metoder (_is_day_rate,
    _get_kapasitetsledd, _get_top_3_days) direkte uten _async_update_data.
    """
    hass = _make_hass()
    entry = _make_entry(dso_id=dso_id)
    return NettleieCoordinator(hass, entry)


def _avg_top_3_via_coordinator(coordinator: NettleieCoordinator, daily_max: dict[str, float]) -> float:
    """Kjør avg-top-3-logikken via coordinator._get_top_3_days().

    Speiler nøyaktig regnestykket i coordinator._async_update_data:
      top_3 = self._get_top_3_days()
      avg = sum(kw) / 3 if len >= 3 else sum(kw) / max(len, 1)
    """
    coordinator._daily_max_power = {date: DailyMaxEntry(kw=kw, hour=None) for date, kw in daily_max.items()}
    top_3 = coordinator._get_top_3_days()
    kw_values = [entry.kw for entry in top_3.values()]
    if not kw_values:
        return 0.0
    if len(kw_values) >= 3:
        return sum(kw_values) / 3
    return sum(kw_values) / len(kw_values)


# Lazy-initialisert cached coordinator-instans. Bygges ved første kall slik at
# conftest sin autouse-fixture (_patch_update_coordinator) har rukket å erstatte
# DataUpdateCoordinator-MagicMock med en ekte base. Hypothesis kjører 10000
# ganger per test, så vi unngår å bygge en ny coordinator per eksempel.
_REFERANSE_COORDINATOR_CACHE: NettleieCoordinator | None = None


def _referanse_coordinator() -> NettleieCoordinator:
    """Returner cached coordinator for referansenettet, bygg ved første kall."""
    global _REFERANSE_COORDINATOR_CACHE
    if _REFERANSE_COORDINATOR_CACHE is None:
        coordinator = _make_coordinator(REFERANSE_DSO)
        # Et ukjent nettselskap faller stille tilbake til standardnettet. Uten
        # denne sjekken ville en oppføring lagt i feil katalog gitt tester mot
        # det ekte BKK igjen.
        assert coordinator.dso is REFERANSE_OPPFORING
        _REFERANSE_COORDINATOR_CACHE = coordinator
    return _REFERANSE_COORDINATOR_CACHE


def _is_day_rate(dt: datetime) -> bool:
    """Oracle: ekte coordinator._is_day_rate fra produksjonskoden."""
    return _referanse_coordinator()._is_day_rate(dt)


def _get_kapasitetsledd_referanse(power: float) -> tuple[int, int, str]:
    """Oracle: ekte coordinator._get_kapasitetsledd for referansenettets trinn."""
    return _referanse_coordinator()._get_kapasitetsledd(power)


def _calculate_stromstotte(spot_price: float) -> float:
    """Oracle: ekte coordinator._calculate_stromstotte (staticmethod).

    Setter monthly_total_kwh=0 og boligtype=bolig slik at strømstøtte-taket
    aldri slår inn - vi fuzz-tester selve formel-grenen for spot > terskel.
    Terskelen har ingen standardverdi, så den oppgis her.
    """
    return NettleieCoordinator._calculate_stromstotte(spot_price, 0.0, BOLIGTYPE_BOLIG, STROMSTOTTE_LEVEL)


# =============================================================================
# TIER 1: Property tests (Hypothesis) - 1,000 random inputs per test
# =============================================================================

HEAVY = settings(max_examples=1000, deadline=None)


# -- Kapasitetstrinn ----------------------------------------------------------


@given(power=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False))
@HEAVY
def test_kapasitetstrinn_always_returns_valid_tier(power: float) -> None:
    """Any non-negative power value must map to a valid tier."""
    price, tier, range_str = _get_kapasitetsledd_referanse(power)
    assert price > 0
    assert 1 <= tier <= len(REFERANSE_KAPASITETSTRINN)
    assert "kW" in range_str


@given(
    a=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False),
    b=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False),
)
@HEAVY
def test_kapasitetstrinn_monotonic(a: float, b: float) -> None:
    """Higher power must never give a lower price (monotonicity)."""
    price_a, _, _ = _get_kapasitetsledd_referanse(a)
    price_b, _, _ = _get_kapasitetsledd_referanse(b)
    if a <= b:
        assert price_a <= price_b
    else:
        assert price_a >= price_b


@given(power=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False))
@HEAVY
def test_kapasitetstrinn_tier_matches_range_string(power: float) -> None:
    """The range string must describe the tier the power falls into."""
    _price, tier, range_str = _get_kapasitetsledd_referanse(power)
    # Range string should contain "kW"
    assert "kW" in range_str
    # If it starts with ">", it's the last tier
    if range_str.startswith(">"):
        assert tier == len(REFERANSE_KAPASITETSTRINN)
    else:
        # Should contain a dash separator
        assert "-" in range_str


@given(
    power=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False),
    offset=st.floats(min_value=0.001, max_value=100, allow_nan=False, allow_infinity=False),
)
@HEAVY
def test_kapasitetstrinn_adding_power_never_decreases_price(power: float, offset: float) -> None:
    """Adding any positive amount of power must never decrease the price."""
    price_before, _, _ = _get_kapasitetsledd_referanse(power)
    price_after, _, _ = _get_kapasitetsledd_referanse(power + offset)
    assert price_after >= price_before


# -- Top-3 average ------------------------------------------------------------


@given(
    values=st.lists(
        st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=31,
    )
)
@HEAVY
def test_avg_top3_bounded_by_max(values: list[float]) -> None:
    """Average of top 3 can never exceed the maximum value."""
    daily_max = {f"2026-01-{i + 1:02d}": v for i, v in enumerate(values)}
    avg = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    assert avg <= max(values) + 1e-10
    assert avg >= 0


@given(
    values=st.lists(
        st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=31,
    )
)
@HEAVY
def test_avg_top3_between_min_and_max_of_top3(values: list[float]) -> None:
    """Average must lie between the min and max of the top 3 values."""
    daily_max = {f"2026-01-{i + 1:02d}": v for i, v in enumerate(values)}
    avg = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    top3 = sorted(values, reverse=True)[:3]
    assert avg >= min(top3) - 1e-10
    assert avg <= max(top3) + 1e-10


@given(
    values=st.lists(
        st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=31,
    )
)
@HEAVY
def test_avg_top3_ignores_low_values(values: list[float]) -> None:
    """Adding a value below the min of top 3 must not change the average."""
    daily_max = {f"2026-01-{i + 1:02d}": v for i, v in enumerate(values)}
    avg_before = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    top3 = sorted(values, reverse=True)[:3]
    if min(top3) > 0:
        daily_max["2026-02-01"] = 0.0
        avg_after = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
        assert abs(avg_after - avg_before) < 1e-10


@given(
    values=st.lists(
        st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=31,
    ),
    extra=st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
)
@HEAVY
def test_avg_top3_adding_value_never_decreases_when_3_plus(values: list[float], extra: float) -> None:
    """With 3+ existing values, adding a new one can never decrease the top-3 average.

    Note: With <3 values, adding a low value CAN decrease the average since
    the denominator grows. This invariant only holds once we have 3+ values.
    """
    daily_max = {f"2026-01-{i + 1:02d}": v for i, v in enumerate(values)}
    avg_before = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    daily_max["2026-02-01"] = extra
    avg_after = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    assert avg_after >= avg_before - 1e-10


# -- Day/night tariff ---------------------------------------------------------


@given(dt=st.datetimes(min_value=datetime(2026, 1, 1), max_value=datetime(2026, 12, 31)))
@HEAVY
def test_weekends_always_night(dt: datetime) -> None:
    """Weekends must always be night rate."""
    if dt.weekday() >= 5:
        assert _is_day_rate(dt) is False


@given(dt=st.datetimes(min_value=datetime(2026, 1, 1), max_value=datetime(2026, 12, 31)))
@HEAVY
def test_night_hours_always_night(dt: datetime) -> None:
    """Hours outside 06-22 must always be night rate."""
    if dt.hour < 6 or dt.hour >= 22:
        assert _is_day_rate(dt) is False


@given(dt=st.datetimes(min_value=datetime(2026, 1, 1), max_value=datetime(2026, 12, 31)))
@HEAVY
def test_day_rate_implies_weekday_and_day_hours(dt: datetime) -> None:
    """If is_day_rate returns True, it must be a weekday during 06-22 and not a holiday."""
    if _is_day_rate(dt):
        assert dt.weekday() < 5, f"Day rate on weekend: {dt}"
        assert 6 <= dt.hour < 22, f"Day rate during night hours: {dt}"
        mm_dd = dt.strftime("%m-%d")
        yyyy_mm_dd = dt.strftime("%Y-%m-%d")
        assert mm_dd not in HELLIGDAGER_FASTE, f"Day rate on fixed holiday: {dt}"
        assert yyyy_mm_dd not in HELLIGDAGER_BEVEGELIGE, f"Day rate on moving holiday: {dt}"


# -- Strømstøtte --------------------------------------------------------------


@given(price=st.floats(min_value=-10, max_value=100, allow_nan=False, allow_infinity=False))
@HEAVY
def test_stromstotte_never_negative(price: float) -> None:
    """Strømstøtte must never be negative."""
    assert _calculate_stromstotte(price) >= 0


@given(price=st.floats(min_value=-10, max_value=100, allow_nan=False, allow_infinity=False))
@HEAVY
def test_stromstotte_never_exceeds_price_above_threshold(price: float) -> None:
    """Strømstøtte must never exceed the amount above threshold."""
    stotte = _calculate_stromstotte(price)
    if price > STROMSTOTTE_LEVEL:
        assert stotte <= (price - STROMSTOTTE_LEVEL) + 1e-4
    else:
        assert stotte == 0.0


@given(
    a=st.floats(min_value=-10, max_value=100, allow_nan=False, allow_infinity=False),
    b=st.floats(min_value=-10, max_value=100, allow_nan=False, allow_infinity=False),
)
@HEAVY
def test_stromstotte_monotonic(a: float, b: float) -> None:
    """Higher spot price must never give lower strømstøtte."""
    if a <= b:
        assert _calculate_stromstotte(a) <= _calculate_stromstotte(b) + 1e-4
    else:
        assert _calculate_stromstotte(a) >= _calculate_stromstotte(b) - 1e-4


@given(price=st.floats(min_value=-10, max_value=100, allow_nan=False, allow_infinity=False))
@HEAVY
def test_stromstotte_effective_price_never_below_threshold(price: float) -> None:
    """Spot price minus strømstøtte must never go below the threshold."""
    stotte = _calculate_stromstotte(price)
    effective = price - stotte
    if price > STROMSTOTTE_LEVEL:
        # Should pay approximately threshold + 10% of excess
        expected = STROMSTOTTE_LEVEL + (price - STROMSTOTTE_LEVEL) * (1 - STROMSTOTTE_RATE)
        assert abs(effective - expected) < 1e-3
    else:
        assert effective == price  # no change


# -- Total price consistency ---------------------------------------------------


# =============================================================================
# TIER 2: Exhaustive tests - brute-force verification
# =============================================================================


def test_exhaustive_every_hour_of_2026() -> None:
    """Brute-force test coordinator._is_day_rate for all 8,760 hours of 2026.

    Verifies against an independent implementation that uses a completely
    different approach (set lookups instead of string formatting).
    """
    # Build holiday set using a different method than the production code
    holidays: set[tuple[int, int]] = set()
    # Fixed holidays as (month, day) tuples
    for mm_dd in HELLIGDAGER_FASTE:
        m, d = map(int, mm_dd.split("-"))
        holidays.add((m, d))
    # DSO-spesifikke ekstra "helligdager" (BKK behandlet 24.12 og 31.12 som lavtariff i 2026)
    for mm_dd in REFERANSE_HELLIGDAGER_EKSTRA:
        m, d = map(int, mm_dd.split("-"))
        holidays.add((m, d))
    # Moving holidays for 2026
    for yyyy_mm_dd in HELLIGDAGER_BEVEGELIGE:
        if yyyy_mm_dd.startswith("2026"):
            _, m, d = map(int, yyyy_mm_dd.split("-"))
            holidays.add((m, d))

    dt = datetime(2026, 1, 1, 0, 0)
    end = datetime(2027, 1, 1, 0, 0)
    day_count = 0
    night_count = 0

    while dt < end:
        result = _is_day_rate(dt)

        # Independent oracle: compute expected result from scratch
        is_weekend = dt.weekday() >= 5
        is_night_hour = dt.hour < 6 or dt.hour >= 22
        is_holiday = (dt.month, dt.day) in holidays
        expected = not (is_weekend or is_night_hour or is_holiday)

        assert result == expected, (
            f"Mismatch at {dt}: got {result}, expected {expected} "
            f"(weekend={is_weekend}, night={is_night_hour}, holiday={is_holiday})"
        )

        if result:
            day_count += 1
        else:
            night_count += 1

        dt += timedelta(hours=1)

    total_hours = day_count + night_count
    assert total_hours == 8760, f"Expected 8760 hours, got {total_hours}"
    # Sanity: day hours should be roughly 30-40% of total
    day_pct = day_count / total_hours
    assert 0.25 < day_pct < 0.50, f"Day percentage {day_pct:.1%} seems wrong"


def test_exhaustive_every_boundary_of_every_kapasitetstrinn() -> None:
    """Test every exact boundary and boundary+/-epsilon for all DSOs.

    Bygger en ekte coordinator per DSO og slår opp fastleddet i tariffen
    coordinatoren har på datoen til hver tariff i katalogen, toppnivået og hver
    versjon. Datoen settes av testen, ikke av klokken, så en versjon som tar
    over ved et årsskifte verken felles eller hoppes over den dagen den gjelder.
    Fanger eventuelle off-by-one mellom DSO-config og kode.
    """
    for dso_id, dso in DSO_LIST.items():
        if not dso["supported"]:
            continue
        coord = _make_coordinator(dso_id)

        for navn, dato, tariff in katalogtariffer(dso):
            trinn = tariff["kapasitetstrinn"]
            # Skip dict-format kapasitetstrinn
            if trinn and isinstance(trinn[0], dict):
                continue
            fastleddtariff = coord._fastleddtariff_ved(dato)

            def pris(kw: float, fastleddtariff=fastleddtariff) -> float:
                return _coord_module.fastledd_for_grunnlag(fastleddtariff, kw)[0]

            hvor = f"{dso_id} {navn} ({dato})"
            # De fleste DSO-er inkluderer terskelen i trinnet over (eksakt treff = høyere trinn).
            # Et lite mindretall (terskel_inkludert=False) legger eksakt treff i lavere trinn.
            terskel_inkludert = tariff.get("terskel_inkludert", True)

            for i, (threshold, expected_price) in enumerate(trinn):
                if threshold == float("inf"):
                    continue

                # Just below boundary: still this tier
                price_below = pris(threshold - 0.001)
                assert price_below == expected_price, (
                    f"{hvor}: at {threshold}-e expected {expected_price}, got {price_below}"
                )

                if i + 1 < len(trinn):
                    next_price = trinn[i + 1][1]
                    # Exact boundary: next tier when terskel_inkludert, else this tier.
                    boundary_expected = next_price if terskel_inkludert else expected_price
                    price_at = pris(threshold)
                    assert price_at == boundary_expected, (
                        f"{hvor}: at {threshold} kW expected {boundary_expected}, got {price_at}"
                    )
                    # Just above boundary: always the next (higher) tier.
                    price_above = pris(threshold + 0.001)
                    assert price_above == next_price, (
                        f"{hvor}: at {threshold}+e expected {next_price}, got {price_above}"
                    )


def test_terskel_inkludert_true_boundary_goes_to_higher_tier() -> None:
    """DSO med terskel_inkludert=True (default): eksakt grensetreff -> høyere trinn.

    Referansenettet har terskel_inkludert=True. Snitt på nøyaktig 5,0 kW
    (grensen mellom trinn 2 og 3) skal gi trinn 3-prisen.
    """
    coord = _make_coordinator()
    # Finn en endelig grense i trinnene og verifiser at eksakt treff = trinnet over.
    trinn = coord.kapasitetstrinn
    threshold, _ = trinn[1]  # andre trinn-grense
    price_at, _, _ = coord._get_kapasitetsledd(threshold)
    price_above, _, _ = coord._get_kapasitetsledd(threshold + 0.001)
    assert price_at == price_above, "terskel_inkludert=True: eksakt treff skal følge trinnet over"


def test_terskel_inkludert_false_boundary_stays_in_lower_tier() -> None:
    """DSO med terskel_inkludert=False: eksakt grensetreff -> lavere trinn.

    Bindal/Føre/Stram/Sør Aurdal publiserer grensene inklusivt i lavere trinn.
    """
    coord = _make_coordinator("sor_aurdal_energi")
    assert coord._fastleddtariff().terskel_inkludert is False
    trinn = coord.kapasitetstrinn
    # Finn en endelig grense der trinnet under og over har ulik pris.
    for i, (threshold, price) in enumerate(trinn):
        if threshold == float("inf") or i + 1 >= len(trinn):
            continue
        next_price = trinn[i + 1][1]
        if price == next_price:
            continue
        price_at, _, _ = coord._get_kapasitetsledd(threshold)
        assert price_at == price, "terskel_inkludert=False: eksakt treff skal bli i lavere trinn"
        price_below, _, _ = coord._get_kapasitetsledd(threshold - 0.001)
        assert price_below == price
        break


# =============================================================================
# TIER 3: Differential tests -- two independent implementations must agree
# =============================================================================


def _alt_stromstotte(spot: float) -> float:
    """Alternative strømstøtte implementation using max() instead of if."""
    return max(0.0, (spot - STROMSTOTTE_LEVEL)) * STROMSTOTTE_RATE


@given(price=st.floats(min_value=-100, max_value=100, allow_nan=False, allow_infinity=False))
@HEAVY
def test_differential_stromstotte_two_implementations(price: float) -> None:
    """Two independent strømstøtte implementations must agree.

    Coordinator-staticmethod vs. lokal max()-variant. Begge skal gi samme
    verdi uten avrunding.
    """
    impl1 = _calculate_stromstotte(price)
    impl2 = _alt_stromstotte(price)
    assert abs(impl1 - impl2) < 1e-10, f"Implementations disagree at price={price}: {impl1} vs {impl2}"


def _alt_is_day_rate(dt: datetime) -> bool:
    """Alternative day rate implementation using weekday set and range check."""
    weekdays = {0, 1, 2, 3, 4}  # Mon-Fri
    day_hours = range(6, 22)

    if dt.weekday() not in weekdays:
        return False
    if dt.hour not in day_hours:
        return False

    # Check holidays - completely different approach: parse into tuples
    fixed = {(int(h[:2]), int(h[3:])) for h in HELLIGDAGER_FASTE}
    # Inkluder referansenettets ekstra (24.12, 31.12) siden _is_day_rate
    # går mot coordinatoren for det nettet.
    ekstra = {(int(h[:2]), int(h[3:])) for h in REFERANSE_HELLIGDAGER_EKSTRA}
    if (dt.month, dt.day) in fixed or (dt.month, dt.day) in ekstra:
        return False

    moving = set()
    for h in HELLIGDAGER_BEVEGELIGE:
        parts = h.split("-")
        if int(parts[0]) == dt.year:
            moving.add((int(parts[1]), int(parts[2])))
    return (dt.month, dt.day) not in moving


@given(dt=st.datetimes(min_value=datetime(2026, 1, 1), max_value=datetime(2027, 12, 31)))
@HEAVY
def test_differential_day_rate_two_implementations(dt: datetime) -> None:
    """Two independent is_day_rate implementations must agree."""
    impl1 = _is_day_rate(dt)
    impl2 = _alt_is_day_rate(dt)
    assert impl1 == impl2, f"Implementations disagree at {dt}: {impl1} vs {impl2}"


def _alt_kapasitetsledd(avg_power: float, trinn: list) -> int:
    """Alternative kapasitetsledd: linear scan with explicit boundary check."""
    for threshold, price in trinn:
        if avg_power < threshold:
            return price
    return trinn[-1][1]


@given(power=st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False))
@HEAVY
def test_differential_kapasitetsledd_two_implementations(power: float) -> None:
    """Two independent kapasitetsledd implementations must agree on price."""
    price1, _, _ = _get_kapasitetsledd_referanse(power)
    price2 = _alt_kapasitetsledd(power, REFERANSE_KAPASITETSTRINN)
    assert price1 == price2, f"At {power} kW: {price1} vs {price2}"


def _alt_avg_top3(daily_max: dict[str, float]) -> float:
    """Alternative top-3 average: use heapq instead of sort."""
    import heapq

    if not daily_max:
        return 0.0
    values = list(daily_max.values())
    top3 = heapq.nlargest(min(3, len(values)), values)
    if len(values) >= 3:
        return sum(top3) / 3
    return sum(top3) / len(top3)


@given(
    values=st.lists(
        st.floats(min_value=0, max_value=100, allow_nan=False, allow_infinity=False),
        min_size=0,
        max_size=31,
    )
)
@HEAVY
def test_differential_avg_top3_two_implementations(values: list[float]) -> None:
    """Two independent top-3 average implementations must agree."""
    daily_max = {f"2026-01-{i + 1:02d}": v for i, v in enumerate(values)}
    result1 = _avg_top_3_via_coordinator(_referanse_coordinator(), daily_max)
    result2 = _alt_avg_top3(daily_max)
    assert abs(result1 - result2) < 1e-10, f"Implementations disagree: {result1} vs {result2} for {values}"
