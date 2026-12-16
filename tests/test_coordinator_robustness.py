"""Tests for coordinator robustness: caching, clamping, validation.

P2 hull 6-8: Tests spotpris-caching branches, elapsed_hours clamping,
and the three static validation methods.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update

_real_datetime = datetime


# ===========================================================================
# P2.6, Spotpris-caching
# ===========================================================================


class TestSpotprisCaching:
    """Four branches in spot price reading (lines 229-243)."""

    def test_valid_spot_price_is_stored_and_used(self, coord_module):
        """Branch 1: Valid spot price -> stored and used."""
        hass = _make_hass(spot_price=1.50)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 1.50
        assert coordinator._last_spot_price == 1.50

    def test_invalid_spot_with_cache_uses_cache(self, coord_module):
        """Branch 2: ValueError on spot parse with existing cache -> cache used."""
        hass = _make_hass(spot_price=1.50)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        # First update: populate cache
        _run_update(coord_module, coordinator)
        assert coordinator._last_spot_price == 1.50

        # Now make spot sensor return garbage
        garbage_state = MagicMock()
        garbage_state.state = "not_a_number"

        def get_state_garbage(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return garbage_state
            return None

        hass.states.get = MagicMock(side_effect=get_state_garbage)

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 1.50  # cached value

    def test_unavailable_sensor_with_cache_uses_cache(self, coord_module):
        """Branch 3: Sensor unavailable with cache -> cache used."""
        hass = _make_hass(spot_price=2.00)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        # First update: populate cache
        _run_update(coord_module, coordinator)
        assert coordinator._last_spot_price == 2.00

        # Now make sensor unavailable
        unavailable_state = MagicMock()
        unavailable_state.state = "unavailable"

        def get_state_unavailable(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return unavailable_state
            return None

        hass.states.get = MagicMock(side_effect=get_state_unavailable)

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 2.00  # cached value

    def test_unavailable_sensor_without_cache_uses_zero(self, coord_module):
        """Branch 4: Sensor unavailable, no cache -> spot_price = 0."""
        unavailable_state = MagicMock()
        unavailable_state.state = "unavailable"
        hass = MagicMock()

        def get_state(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return unavailable_state
            return None

        hass.states.get = MagicMock(side_effect=get_state)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 0

    def test_invalid_spot_does_not_accumulate_phantom_savings(self, coord_module):
        """Når spot er ugyldig (cache utløpt) skal vi ikke akkumulere falsk
        Norgespris-besparelse eller eksportinntekt. Accountant-funn #8."""
        unavailable_state = MagicMock()
        unavailable_state.state = "unavailable"
        hass = MagicMock()

        def get_state(eid):
            if "export" in eid:
                return _make_state(3000)
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return unavailable_state
            return None

        hass.states.get = MagicMock(side_effect=get_state)
        entry = _make_entry(har_norgespris=True, export_power_sensor="sensor.export_power")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # To kall for å akkumulere energi
        t0 = _real_datetime(2026, 6, 15, 12, 0)
        t1 = t0 + timedelta(minutes=1)
        _run_update(coord_module, coordinator, now=t0)
        result = _run_update(coord_module, coordinator, now=t1)

        # Selv med Norgespris skal vi ikke akkumulere besparelse mot 0.0-spot
        assert result["monthly_norgespris_diff_kr"] == 0.0
        # Eksportenergi bevares; inntekten er kjent delsum, her ingenting.
        assert result["monthly_export_revenue_kr"] == 0.0
        assert result["monthly_export_kwh_uten_pris"] == 0.05
        assert result["monthly_export_kwh"] == 0.05
        assert result["monthly_export_price_complete"] is False

    def test_slettet_spotsensor_gir_ugyldig_pris_ikke_updatefailed(self, coord_module):
        """En slettet spotsensor skal melde seg, ikke felle hele oppdateringen.

        Energien fra energisensoren og energileddet trenger ikke spotprisen, og
        de skal akkumulere videre. Bare de spotavhengige beløpene står stille.
        """
        hass = MagicMock()

        def get_state(eid):
            if "power" in eid:
                return _make_state(5000)
            return None  # spot-sensoren finnes ikke

        hass.states.get = MagicMock(side_effect=get_state)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        resultat = _run_update(coord_module, coordinator)

        assert resultat["spot_price_valid"] is False
        assert resultat["current_power_kw"] == 5.0
        assert resultat["energiledd"] > 0

    def test_nan_spot_with_cache_uses_cache(self, coord_module):
        """NaN spot value should fall back to cache."""
        hass = _make_hass(spot_price=1.80)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        _run_update(coord_module, coordinator)

        # Now return NaN
        nan_state = MagicMock()
        nan_state.state = "nan"

        def get_state_nan(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return nan_state
            return None

        hass.states.get = MagicMock(side_effect=get_state_nan)

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 1.80


# ===========================================================================
# P2.7, Elapsed time clamping
# ===========================================================================


class TestSpotprisCacheTTL:
    """Spot price cache expires after 2 hours."""

    def test_cache_expires_after_2_hours(self, coord_module):
        """Cached spot price should not be used after 2 hours."""
        hass = _make_hass(spot_price=1.50)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        # First update: populate cache
        t0 = _real_datetime(2026, 4, 9, 10, 0)
        _run_update(coord_module, coordinator, now=t0)
        assert coordinator._last_spot_price == 1.50

        # Make spot sensor unavailable
        unavail = MagicMock()
        unavail.state = "unavailable"

        def get_state_unavail(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return unavail
            return None

        hass.states.get = MagicMock(side_effect=get_state_unavail)

        # 1 hour later: cache should still work
        t1 = _real_datetime(2026, 4, 9, 11, 0)
        result1 = _run_update(coord_module, coordinator, now=t1)
        assert result1["spot_price"] == 1.50

        # 3 hours later: cache should have expired, fallback to 0.0
        t2 = _real_datetime(2026, 4, 9, 13, 1)
        result2 = _run_update(coord_module, coordinator, now=t2)
        assert result2["spot_price"] == 0.0


class TestElapsedTimeClamping:
    """elapsed_hours = max(0.0, min(elapsed_hours, 0.1))"""

    def test_normal_1_minute_interval(self, coord_module):
        """Normal 1-minute update interval -> ~0.0167 hours."""
        now = _real_datetime(2026, 4, 9, 12, 0)
        later = now + timedelta(minutes=1)

        hass = _make_hass(power_w=6000)  # 6 kW
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=later)

        # 6 kW * (1/60 h) ≈ 0.1 kWh
        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert abs(total - 0.1) < 0.01

    def test_large_clock_jump_forkastes(self, coord_module):
        """Et vindu på en time bokføres ikke i det hele tatt.

        Avregningskontrakten B1: er vinduet lengre enn `MAX_ELAPSED_HOURS`,
        holder ikke antakelsen om konstant effekt gjennom det, og energien
        forkastes framfor å gjettes. Timene i gapet er «uten data», ikke null
        forbruk. Den gamle koden kappet vinduet til seks minutter og bokførte
        0,6 kWh den ikke hadde sett.
        """
        now = _real_datetime(2026, 4, 9, 12, 0)
        much_later = now + timedelta(hours=1)

        hass = _make_hass(power_w=6000)  # 6 kW
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=much_later)

        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert total == 0.0

    def test_clock_jump_backward_clamped_to_zero(self, coord_module):
        """Negative elapsed time (clock jump back) -> clamped to 0.0."""
        now = _real_datetime(2026, 4, 9, 12, 0)
        earlier = now - timedelta(minutes=5)

        hass = _make_hass(power_w=6000)  # 6 kW
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=earlier)

        # Should accumulate 0 kWh due to clamp
        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert total == 0.0

    def test_exactly_6_minutes_not_clamped(self, coord_module):
        """6 minutes = 0.1 hours exactly, should not be clamped."""
        now = _real_datetime(2026, 4, 9, 12, 0)
        later = now + timedelta(minutes=6)

        hass = _make_hass(power_w=6000)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=later)

        # 6 kW * 0.1 h = 0.6 kWh
        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert abs(total - 0.6) < 0.01


# ===========================================================================
# P2.8, Storage validation static methods
# ===========================================================================


class TestValidateFloat:
    """NettleieCoordinator._validate_float()"""

    @pytest.fixture
    def validate(self, coord_module):
        return coord_module.NettleieCoordinator._validate_float

    def test_valid_float(self, validate):
        assert validate(3.14) == 3.14

    def test_valid_int(self, validate):
        assert validate(42) == 42.0

    def test_string_abc(self, validate):
        assert validate("abc") == 0.0

    def test_none(self, validate):
        assert validate(None) == 0.0

    def test_nan(self, validate):
        assert validate(float("nan")) == 0.0

    def test_inf(self, validate):
        assert validate(float("inf")) == 0.0

    def test_negative_inf(self, validate):
        assert validate(float("-inf")) == 0.0

    def test_negative_float(self, validate):
        assert validate(-5.5) == -5.5

    def test_zero(self, validate):
        assert validate(0.0) == 0.0

    def test_string_number(self, validate):
        """Numeric string should be converted."""
        assert validate("3.14") == 3.14


class TestValidateDailyMaxPower:
    """NettleieCoordinator._validate_daily_max_power()"""

    @pytest.fixture
    def validate(self, coord_module):
        return coord_module.NettleieCoordinator._validate_daily_max_power

    def test_valid_dict(self, validate, coord_module):
        data = {"2026-04-01": {"kw": 10.0, "hour": 8}, "2026-04-02": {"kw": 8.5, "hour": 16}}
        result = validate(data)
        assert result == {
            "2026-04-01": coord_module.DailyMaxEntry(kw=10.0, hour=8),
            "2026-04-02": coord_module.DailyMaxEntry(kw=8.5, hour=16),
        }

    def test_dict_with_nan_values_skipped(self, validate):
        data = {"2026-04-01": {"kw": 10.0, "hour": 8}, "2026-04-02": float("nan")}
        result = validate(data)
        assert "2026-04-01" in result
        assert "2026-04-02" not in result

    def test_dict_with_inf_values_skipped(self, validate):
        data = {"2026-04-01": float("inf"), "2026-04-02": {"kw": 5.0, "hour": 10}}
        result = validate(data)
        assert "2026-04-01" not in result
        assert result["2026-04-02"].kw == 5.0

    def test_list_returns_empty(self, validate):
        """Wrong type (list) -> empty dict."""
        assert validate([1, 2, 3]) == {}

    def test_none_returns_empty(self, validate):
        assert validate(None) == {}

    def test_string_values_converted(self, validate, coord_module):
        """String values that can be floats should be migrated to dict format."""
        result = validate({"2026-04-01": "10.5"})
        assert result["2026-04-01"] == coord_module.DailyMaxEntry(kw=10.5)

    def test_invalid_string_values_skipped(self, validate):
        result = validate({"2026-04-01": "not_a_number"})
        assert result == {}

    def test_empty_dict(self, validate):
        assert validate({}) == {}

    def test_string_input_returns_empty(self, validate):
        """Non-dict (string) -> empty dict."""
        assert validate("not a dict") == {}

    def test_int_input_returns_empty(self, validate):
        """Non-dict (int) -> empty dict."""
        assert validate(42) == {}

    def test_dict_format_missing_kw_key(self, validate, coord_module):
        """Dict without 'kw' key should default kw to 0."""
        result = validate({"2026-04-01": {"hour": 14}})
        assert result == {"2026-04-01": coord_module.DailyMaxEntry(kw=0.0, hour=14)}

    def test_dict_format_non_numeric_kw_skipped(self, validate):
        """Dict with non-numeric 'kw' should be skipped."""
        result = validate({"2026-04-01": {"kw": "abc", "hour": 14}})
        assert result == {}

    def test_dict_format_invalid_hour_set_to_none(self, validate):
        """Hour outside 0-23 should be set to None."""
        result = validate({"2026-04-01": {"kw": 5.0, "hour": 25}})
        assert result["2026-04-01"].hour is None

    def test_dict_format_non_numeric_hour_set_to_none(self, validate):
        """Non-numeric hour should be set to None."""
        result = validate({"2026-04-01": {"kw": 5.0, "hour": "abc"}})
        assert result["2026-04-01"].hour is None

    def test_dict_format_negative_kw_skipped(self, validate):
        """Negative kw in dict format should be skipped."""
        result = validate({"2026-04-01": {"kw": -3.0, "hour": 10}})
        assert result == {}

    def test_old_float_format_migrated(self, validate, coord_module):
        """Old bare-float format (not string) should be migrated to dict format."""
        result = validate({"2026-04-01": 5.0, "2026-04-02": 3.5})
        assert result == {
            "2026-04-01": coord_module.DailyMaxEntry(kw=5.0, hour=None),
            "2026-04-02": coord_module.DailyMaxEntry(kw=3.5, hour=None),
        }

    def test_negative_bare_float_skipped(self, validate, coord_module):
        """Negative bare-float values should be skipped, positive kept."""
        result = validate({"2026-04-01": -5.0, "2026-04-02": 3.0})
        assert "2026-04-01" not in result
        assert result["2026-04-02"] == coord_module.DailyMaxEntry(kw=3.0)


class TestValidateConsumption:
    """NettleieCoordinator._validate_consumption()"""

    @pytest.fixture
    def validate(self, coord_module):
        return coord_module.NettleieCoordinator._validate_consumption

    def test_valid_dict(self, validate, coord_module):
        data = {"dag": 100.0, "natt": 50.0}
        result = validate(data)
        assert result == coord_module.ConsumptionData(dag=100.0, natt=50.0)

    def test_missing_keys_default_to_zero(self, validate, coord_module):
        """Dict without dag/natt should default both to 0."""
        result = validate({"other": 42})
        assert result == coord_module.ConsumptionData()

    def test_not_dict_returns_defaults(self, validate, coord_module):
        result = validate("not_a_dict")
        assert result == coord_module.ConsumptionData()

    def test_none_returns_defaults(self, validate, coord_module):
        result = validate(None)
        assert result == coord_module.ConsumptionData()

    def test_nan_values_replaced_with_zero(self, validate):
        result = validate({"dag": float("nan"), "natt": 50.0})
        assert result.dag == 0.0
        assert result.natt == 50.0

    def test_inf_values_replaced_with_zero(self, validate):
        result = validate({"dag": float("inf"), "natt": float("-inf")})
        assert result.dag == 0.0
        assert result.natt == 0.0

    def test_string_number_converted(self, validate):
        result = validate({"dag": "100.5", "natt": "50.0"})
        assert result.dag == 100.5
        assert result.natt == 50.0

    def test_invalid_string_replaced(self, validate):
        result = validate({"dag": "abc", "natt": 50.0})
        assert result.dag == 0.0
        assert result.natt == 50.0

    def test_partial_keys(self, validate):
        """Only dag present -> natt defaults to 0."""
        result = validate({"dag": 100.0})
        assert result.dag == 100.0
        assert result.natt == 0.0

    def test_negative_values_clamped_to_zero(self, validate):
        """Negative values should be clamped to 0, positive kept."""
        result = validate({"dag": -100.0, "natt": 50.0})
        assert result.dag == 0.0
        assert result.natt == 50.0


class TestManglendeSensorerFellerIkkeOppdateringen:
    """En slettet sensor er en måling som uteble, ikke en feilkonfigurasjon.

    Før kastet coordinatoren UpdateFailed før vaktholdet hadde sagt fra, og
    stoppet samtidig energi og energiledd som ikke trengte den sensoren i det
    hele tatt.
    """

    def test_begge_sensorene_borte_gir_data(self, coord_module):
        hass = MagicMock()
        hass.states.get = MagicMock(return_value=None)

        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        resultat = _run_update(coord_module, coordinator)

        assert resultat["current_power_kw"] is None
        assert resultat["spot_price_valid"] is False

    def test_power_borte_spot_gyldig(self, coord_module):
        hass = MagicMock()

        def get_state(eid):
            if "spot" in eid:
                return _make_state(1.20)
            return None

        hass.states.get = MagicMock(side_effect=get_state)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        resultat = _run_update(coord_module, coordinator)

        assert resultat["current_power_kw"] is None
        assert resultat["spot_price_valid"] is True

    def test_spot_borte_power_gyldig(self, coord_module):
        hass = MagicMock()

        def get_state(eid):
            if "power" in eid:
                return _make_state(5000)
            return None

        hass.states.get = MagicMock(side_effect=get_state)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        resultat = _run_update(coord_module, coordinator)

        assert resultat["current_power_kw"] == 5.0
        assert resultat["spot_price_valid"] is False


class TestPowerReadingValidation:
    """Ekstreme effektverdier skal forkastes, ikke bli til 0.

    En 0 er en måling som sier at anlegget ikke bruker noe. Et avvist tall er
    fravær av måling, og de to skal ikke se like ut.
    """

    def test_nan_power_er_ingen_maaling(self, coord_module):
        """NaN er ikke et tall vi kan regne på, og ingen 0 heller."""
        hass = _make_hass(power_w=float("nan"))
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["current_power_kw"] is None

    def test_inf_power_er_ingen_maaling(self, coord_module):
        hass = _make_hass(power_w=float("inf"))
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["current_power_kw"] is None

    def test_over_500kw_avvises(self, coord_module):
        """Over 500 kW er ingen husinstallasjon, og avlesningen forkastes."""
        hass = _make_hass(power_w=600_000)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["current_power_kw"] is None

    def test_exactly_500kw_not_clamped(self, coord_module):
        """Power exactly at 500,000 W should pass through."""
        hass = _make_hass(power_w=500_000)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        result = _run_update(coord_module, coordinator)
        assert result["current_power_kw"] == 500.0


class TestCoordinatorInitFallbacks:
    """Invalid config values in entry.data should fall back to DSO defaults."""

    # Satsen under er BKKs tariff på den låste testdatoen 2026-06-15 i
    # tests/conftest.py. Flyttes datoen forbi en ny BKK-tariff, eller får BKK en
    # tariffversjon som gjelder før den, er det tallet her som skal følge med.
    def test_invalid_energiledd_dag_falls_back(self, coord_module):
        """Non-numeric energiledd_dag should fall back to DSO default."""
        hass = MagicMock()
        entry = _make_entry(extra_data={"energiledd_dag": "invalid", "tariffmodus": "manual"})
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # BKK default eks-mva = 0.28770; coordinator regner inkl-mva fra det.
        assert coordinator.energiledd_dag_eks_mva == pytest.approx(0.28770)

    # Samme forutsetning som testen over: BKKs nattsats på testdatoen 2026-06-15.
    def test_invalid_energiledd_natt_falls_back(self, coord_module):
        """Non-numeric energiledd_natt should fall back to DSO default."""
        hass = MagicMock()
        entry = _make_entry(extra_data={"energiledd_natt": None, "tariffmodus": "manual"})
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        assert coordinator.energiledd_natt_eks_mva == pytest.approx(0.10500)

    def test_invalid_kapasitet_varsel_terskel_falls_back(self, coord_module):
        """Non-numeric terskel should fall back to default 2.0."""
        hass = MagicMock()
        entry = _make_entry(extra_data={"kapasitet_varsel_terskel": "abc"})
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        assert coordinator.kapasitet_varsel_terskel == 2.0

    def test_valid_custom_energiledd_used(self, coord_module):
        """En overstyring gjelder når entryet står i manual.

        Brukerens override er eks-mva. Coordinator beregner inkl-mva fra sone.
        Uten `tariffmodus: manual` ville katalogen gjeldt: et tall på entryet er
        ikke lenger nok til å slå dso.py (kontrakt §6).
        """
        hass = MagicMock()
        entry = _make_entry(
            extra_data={
                "energiledd_dag": 0.40,
                "energiledd_natt": 0.20,
                "tariffmodus": "manual",
            }
        )
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        assert coordinator.energiledd_dag_eks_mva == 0.40
        assert coordinator.energiledd_natt_eks_mva == 0.20
        # BKK = standard sone (mva 25%, forbruksavgift 7.13)
        # inkl_dag = (0.40 + 0.0713 + 0.01) * 1.25 = 0.601625
        assert coordinator.energiledd_dag == pytest.approx(0.601625, abs=1e-5)
        assert coordinator.energiledd_natt == pytest.approx(0.351625, abs=1e-5)


class TestElectricityCompanyPriceBadValues:
    """coordinator.py caching av strømleverandør-pris."""

    def test_unavailable_elco_price_uses_cache(self, coord_module):
        """Cache survives when sensor becomes unavailable."""
        hass = MagicMock()

        def get_state_valid(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return _make_state(1.20)
            if "elco" in eid:
                return _make_state(0.85)
            return None

        hass.states.get = MagicMock(side_effect=get_state_valid)

        entry = _make_entry(
            extra_data={
                "electricity_provider_price_sensor": "sensor.elco",
                "spot_price_sensor": "sensor.spot_price",
                "spotpris_inkl_mva": True,
            }
        )
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        _run_update(coord_module, coordinator)  # cache 0.85

        # Now make sensor unavailable
        unavailable_state = MagicMock()
        unavailable_state.state = "unavailable"

        def get_state_unavail(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return _make_state(1.20)
            if "elco" in eid:
                return unavailable_state
            return None

        hass.states.get = MagicMock(side_effect=get_state_unavail)

        result = _run_update(coord_module, coordinator)
        assert result["electricity_company_price"] == 0.85

    def test_garbage_elco_price_without_cache_returns_none(self, coord_module):
        """ValueError on parse, no cache → None."""
        garbage_state = MagicMock()
        garbage_state.state = "abc"

        hass = MagicMock()

        def get_state(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return _make_state(1.20)
            if "elco" in eid:
                return garbage_state
            return None

        hass.states.get = MagicMock(side_effect=get_state)

        entry = _make_entry(
            extra_data={
                "electricity_provider_price_sensor": "sensor.elco",
                "spot_price_sensor": "sensor.spot_price",
                "spotpris_inkl_mva": True,
            }
        )
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["electricity_company_price"] is None

    def test_nan_elco_price_not_cached(self, coord_module):
        """NaN parses as float but isfinite() rejects it → None (not cached)."""
        nan_state = MagicMock()
        nan_state.state = "nan"

        hass = MagicMock()

        def get_state(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return _make_state(1.20)
            if "elco" in eid:
                return nan_state
            return None

        hass.states.get = MagicMock(side_effect=get_state)

        entry = _make_entry(
            extra_data={
                "electricity_provider_price_sensor": "sensor.elco",
                "spot_price_sensor": "sensor.spot_price",
                "spotpris_inkl_mva": True,
            }
        )
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["electricity_company_price"] is None
