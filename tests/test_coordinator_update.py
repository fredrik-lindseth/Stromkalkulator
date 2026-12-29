"""End-to-end tests for NettleieCoordinator._async_update_data().

Tests the main calculation method with mocked HA state objects,
verifying correct values for day/night rates, strømstøtte,
Norgespris, electricity company price, energy accumulation,
and month transitions.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update

# Keep a reference to the real datetime class before any patching
_real_datetime = datetime


class TestBasicUpdate:
    """Basic _async_update_data scenarios."""

    def test_returns_all_expected_keys(self, coord_module):
        hass = _make_hass(power_w=5000, spot_price=1.20)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)

        expected_keys = {
            "energiledd",
            "energiledd_dag",
            "energiledd_natt",
            "kapasitetsledd",
            "kapasitetstrinn_nummer",
            "kapasitetstrinn_intervall",
            "kapasitetsledd_per_kwh",
            "spot_price",
            "stromstotte",
            "spotpris_etter_stotte",
            "norgespris",
            "strompris_norgespris",
            "total_pris_norgespris",
            "kroner_spart_per_kwh",
            "total_price",
            "total_price_uten_stotte",
            "total_price_inkl_avgifter",
            "strompris_per_kwh",
            "strompris_per_kwh_etter_stotte",
            "forbruksavgift_inkl_mva",
            "enova_inkl_mva",
            "offentlige_avgifter",
            "electricity_company_price",
            "electricity_company_total",
            "current_power_kw",
            "avg_top_3_kw",
            "top_3_days",
            "is_day_rate",
            "dso",
            "har_norgespris",
            "avgiftssone",
            "monthly_consumption_dag_kwh",
            "monthly_consumption_natt_kwh",
            "monthly_consumption_total_kwh",
            "previous_month_consumption_dag_kwh",
            "previous_month_consumption_natt_kwh",
            "previous_month_consumption_total_kwh",
            "previous_month_top_3",
            "previous_month_avg_top_3_kw",
            "previous_month_name",
            "previous_month_kapasitetsledd",
            "previous_month_kapasitetstrinn",
            "previous_month_energiledd_dag",
            "previous_month_energiledd_natt",
            "previous_month_energiledd_dag_kr",
            "previous_month_energiledd_natt_kr",
            "previous_month_avgifter_kr",
            "previous_month_stromstotte_kr",
            "previous_month_bokforte_kroner",
            "stromstotte_tak_naadd",
            "norgespris_over_tak",
            "boligtype",
            "stromstotte_gjenstaaende_kwh",
            "margin_neste_trinn_kw",
            "neste_trinn_pris",
            "kapasitet_varsel",
            "monthly_norgespris_diff_kr",
            "previous_month_norgespris_diff_kr",
            "daily_cost_kr",
            "eksport_konfigurert",
            "monthly_export_kwh",
            "monthly_export_revenue_kr",
            "monthly_cost_kr",
            "monthly_net_cost_kr",
            "previous_month_export_kwh",
            "previous_month_export_revenue_kr",
            "previous_month_cost_kr",
            "previous_month_net_cost_kr",
        }
        assert expected_keys.issubset(set(result.keys())), (
            f"Mangler nøkler: {expected_keys - set(result.keys())}"
        )

    def test_current_power_kw_converts_from_watts(self, coord_module):
        hass = _make_hass(power_w=7500)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["current_power_kw"] == 7.5

    def test_ingen_effekt_naar_sensoren_er_unavailable(self, coord_module):
        """Uteblitt måling er None, ikke 0.

        En 0 sier at anlegget ikke bruker noe, og det er en annen påstand enn
        at vi ikke vet.
        """
        hass = MagicMock()
        unavailable = MagicMock()
        unavailable.state = "unavailable"
        spot = _make_state(1.0)
        hass.states.get = MagicMock(side_effect=lambda eid: unavailable if "power" in eid else spot)

        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator)

        assert result["current_power_kw"] is None

    def test_spot_price_passthrough(self, coord_module):
        hass = _make_hass(spot_price=1.50)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["spot_price"] == 1.50

    def test_dso_name_in_result(self, coord_module):
        hass = _make_hass()
        entry = _make_entry(dso_id="bkk")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["dso"] == "BKK"


class TestDayNightRate:
    """Day vs night rate selection."""

    def test_weekday_daytime_uses_day_rate(self, coord_module):
        """Weekday at 12:00 should use day rate (energiledd_dag)."""
        # 2026-04-09 is a Thursday, not a holiday
        day_noon = _real_datetime(2026, 4, 9, 12, 0)
        hass = _make_hass()
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=day_noon)

        assert result["is_day_rate"] is True
        # result["energiledd"] er rundet til 4 desimaler i _build_data_dict
        assert result["energiledd"] == pytest.approx(coordinator.energiledd_dag, abs=1e-4)

    def test_weekend_uses_night_rate(self, coord_module):
        """Saturday should always use night rate."""
        saturday_noon = _real_datetime(2026, 4, 11, 12, 0)  # Saturday
        hass = _make_hass()
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=saturday_noon)

        assert result["is_day_rate"] is False
        assert result["energiledd"] == pytest.approx(coordinator.energiledd_natt, abs=1e-4)

    def test_late_night_uses_night_rate(self, coord_module):
        """Weekday at 23:00 should use night rate."""
        late_night = _real_datetime(2026, 4, 9, 23, 0)  # Thursday 23:00
        hass = _make_hass()
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=late_night)
        assert result["is_day_rate"] is False

    def test_early_morning_uses_night_rate(self, coord_module):
        """Weekday at 05:00 should use night rate."""
        early = _real_datetime(2026, 4, 9, 5, 0)  # Thursday 05:00
        hass = _make_hass()
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=early)
        assert result["is_day_rate"] is False


class TestStromstotte:
    """Strømstøtte calculation in update loop."""

    def test_no_stromstotte_under_threshold(self, coord_module):
        """Spot price under threshold -> no strømstøtte."""
        hass = _make_hass(spot_price=0.50)  # Under threshold
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["stromstotte"] == 0.0

    def test_stromstotte_over_threshold(self, coord_module):
        """Spot price over threshold -> 90% of excess."""
        from stromkalkulator.const import STROMSTOTTE_RATE

        from tests.satser_2026 import STROMSTOTTE_LEVEL

        spot = 2.00
        hass = _make_hass(spot_price=spot)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        expected = round((spot - STROMSTOTTE_LEVEL) * STROMSTOTTE_RATE, 4)
        assert result["stromstotte"] == expected

    def test_spotpris_etter_stotte(self, coord_module):
        """spotpris_etter_stotte = spot - strømstøtte."""
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["spotpris_etter_stotte"] == round(result["spot_price"] - result["stromstotte"], 4)

    def test_stromstotte_calculated_with_norgespris(self, coord_module):
        """Strømstøtte is always calculated from spot price, even with Norgespris.

        This enables comparison between Norgespris and spot+støtte.
        """
        from stromkalkulator.const import STROMSTOTTE_RATE

        from tests.satser_2026 import STROMSTOTTE_LEVEL

        hass = _make_hass(spot_price=2.00)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        expected = round((2.00 - STROMSTOTTE_LEVEL) * STROMSTOTTE_RATE, 4)
        assert result["stromstotte"] == expected

    def test_no_stromstotte_at_cap(self, coord_module):
        """When monthly consumption >= 5000 kWh, no strømstøtte."""
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        # Simulate having consumed >= 5000 kWh already
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=3000.0, natt=2500.0)

        result = _run_update(coord_module, coordinator)
        assert result["stromstotte"] == 0.0
        assert result["stromstotte_tak_naadd"] is True


class TestStromstotteTakBoundary:
    """coordinator.py >= 5000 kWh grense."""

    def test_4999_9_kwh_still_gets_stromstotte(self, coord_module):
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=3000.0, natt=1999.9)

        result = _run_update(coord_module, coordinator)
        assert result["stromstotte"] > 0
        assert result["stromstotte_tak_naadd"] is False

    def test_5000_kwh_no_stromstotte(self, coord_module):
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=3000.0, natt=2000.0)

        result = _run_update(coord_module, coordinator)
        assert result["stromstotte"] == 0.0
        assert result["stromstotte_tak_naadd"] is True

    def test_5001_kwh_no_stromstotte(self, coord_module):
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=3000.0, natt=2001.0)

        result = _run_update(coord_module, coordinator)
        assert result["stromstotte"] == 0.0
        assert result["stromstotte_tak_naadd"] is True


class TestNorgespris:
    """Norgespris calculation in update loop."""

    def test_norgespris_active_total_price(self, coord_module):
        """With Norgespris, total_price uses norgespris instead of spot."""
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)

        assert result["har_norgespris"] is True
        # total_price should be norgespris + energiledd + fastledd
        assert result["total_price"] == result["total_price_uten_stotte"]
        # total_price should NOT include spot_price
        assert result["norgespris"] == 0.50  # Standard avgiftssone

    def test_norgespris_inactive_uses_spot(self, coord_module):
        """Without Norgespris, total_price uses spot price."""
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry(har_norgespris=False)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)

        assert result["har_norgespris"] is False
        # kroner_spart_per_kwh should be non-zero
        # (compares current price to norgespris)
        assert result["kroner_spart_per_kwh"] != 0.0

    def test_norgespris_kroner_spart_compares_to_spot(self, coord_module):
        """With Norgespris, kroner_spart compares to spot etter støtte."""
        from stromkalkulator.const import STROMSTOTTE_RATE

        from tests.satser_2026 import STROMSTOTTE_LEVEL

        hass = _make_hass(spot_price=2.00)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        # kroner_spart = spot_total_etter_stotte - norgespris_total
        # Positiv = du sparer med nåværende avtale (Norgespris)
        stromstotte = (2.00 - STROMSTOTTE_LEVEL) * STROMSTOTTE_RATE
        spot_etter = 2.00 - stromstotte
        expected = round(spot_etter - result["norgespris"], 4)
        assert result["kroner_spart_per_kwh"] == pytest.approx(expected, abs=0.0002)
        # With spot=2.00 and norgespris=0.50, Norgespris is cheaper = positive (you save)
        assert result["kroner_spart_per_kwh"] > 0

    def test_norgespris_nord_norge_avgiftssone(self, coord_module):
        """Nord-Norge gets lower norgespris (mva-fritak)."""
        hass = _make_hass(spot_price=1.00)
        entry = _make_entry(har_norgespris=True, avgiftssone="nord_norge")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["norgespris"] == 0.40  # 40 øre, no mva

    def test_norgespris_comparison_chain_regression(self, coord_module):
        """Regression: all comparison sensors must work with Norgespris.

        When har_norgespris=True, the user needs to compare their Norgespris
        total with what spot+støtte would cost. This requires:
        1. strømstøtte calculated from spot (not forced to 0)
        2. spotpris_etter_stotte = spot - strømstøtte (not raw spot)
        3. kroner_spart_per_kwh != 0 (actual comparison)
        4. total_price uses norgespris (not spot)
        """
        from tests.satser_2026 import STROMSTOTTE_LEVEL

        hass = _make_hass(spot_price=2.00)  # Well above strømstøtte threshold
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)

        # 1. Strømstøtte must be calculated (not 0)
        assert result["stromstotte"] > 0, "strømstøtte must be calculated for comparison"

        # 2. Spotpris etter støtte must be lower than raw spot
        assert result["spotpris_etter_stotte"] < result["spot_price"], (
            "spotpris_etter_stotte must deduct strømstøtte"
        )

        # 3. Comparison must be non-zero
        assert result["kroner_spart_per_kwh"] != 0.0, (
            "kroner_spart_per_kwh must compare norgespris vs spot+støtte"
        )

        # 4. Total price must use norgespris (not spot)
        assert result["spot_price"] > STROMSTOTTE_LEVEL  # sanity
        assert result["total_price"] < result["spot_price"], (
            "total_price should use norgespris (0.50), not spot (2.00)"
        )


class TestKronerSpartSignConvention:
    """kroner_spart_per_kwh sign: positive = you save with current plan."""

    def test_spot_user_saves_when_spot_is_cheap(self, coord_module):
        """Spot user with cheap spot: Norgespris would cost more, positive kroner_spart."""
        hass = _make_hass(spot_price=0.30)  # Below Norgespris (0.50)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        result = _run_update(coord_module, coordinator)
        # Norgespris (0.50) > spot (0.30), so spot user saves: positive
        assert result["kroner_spart_per_kwh"] > 0

    def test_spot_user_loses_when_spot_is_expensive(self, coord_module):
        """Spot user with expensive spot: Norgespris would be cheaper, negative kroner_spart."""
        hass = _make_hass(spot_price=2.00)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        result = _run_update(coord_module, coordinator)
        # Even after stromstotte, spot user pays more than Norgespris: negative
        assert result["kroner_spart_per_kwh"] < 0


class TestStromprisPerKwh:
    """strompris_per_kwh calculations."""

    def test_strompris_per_kwh_standard(self, coord_module):
        """Without Norgespris: strompris = spot + energiledd."""
        # 2026-04-09 is a Thursday, not a holiday
        day_noon = _real_datetime(2026, 4, 9, 12, 0)
        hass = _make_hass(spot_price=1.50)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=day_noon)

        expected = round(1.50 + coordinator.energiledd_dag, 4)
        assert result["strompris_per_kwh"] == expected

    def test_strompris_per_kwh_etter_stotte(self, coord_module):
        """strompris_per_kwh_etter_stotte = spot - stromstotte + energiledd."""
        day_noon = _real_datetime(2026, 4, 9, 12, 0)
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=day_noon)

        # NB: result["stromstotte"] er rundet til 4 desimaler. Coordinator bruker
        # uavrundet verdi internt, så vi reproduserer den nøyaktige beregningen
        # for å unngå banker's-rounding-mismatch på 4. desimal.
        from custom_components.stromkalkulator.const import STROMSTOTTE_RATE
        from tests.satser_2026 import STROMSTOTTE_LEVEL

        unrounded_stotte = (2.00 - STROMSTOTTE_LEVEL) * STROMSTOTTE_RATE
        expected = round(2.00 - unrounded_stotte + coordinator.energiledd_dag, 4)
        assert result["strompris_per_kwh_etter_stotte"] == expected

    def test_strompris_per_kwh_norgespris(self, coord_module):
        """With Norgespris: strompris = norgespris + energiledd."""
        day_noon = _real_datetime(2026, 4, 9, 12, 0)
        hass = _make_hass(spot_price=2.00)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator, now=day_noon)

        expected = round(0.50 + coordinator.energiledd_dag, 4)
        assert result["strompris_per_kwh"] == expected


class TestElectricityCompanyPrice:
    """electricity_company_price sensor integration."""

    def test_no_sensor_configured(self, coord_module):
        hass = _make_hass()
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["electricity_company_price"] is None
        assert result["electricity_company_total"] is None

    def test_sensor_configured_with_value(self, coord_module):
        hass = _make_hass(electricity_company_price=0.85)
        entry = _make_entry(electricity_company_price_sensor="sensor.elco_price")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["electricity_company_price"] == 0.85
        assert result["electricity_company_total"] is not None
        # total = elco_price + energiledd + kapasitetsledd_per_kwh
        expected = round(0.85 + result["energiledd"] + result["kapasitetsledd_per_kwh"], 4)
        assert result["electricity_company_total"] == expected

    def test_cached_price_survives_api_outage(self, coord_module):
        """If sensor goes unavailable, last known price is used."""
        hass = _make_hass(electricity_company_price=0.85)
        entry = _make_entry(electricity_company_price_sensor="sensor.elco_price")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # First call: populate cache
        _run_update(coord_module, coordinator)

        # Now make sensor unavailable
        unavailable = MagicMock()
        unavailable.state = "unavailable"

        def get_state_unavailable(eid):
            if "power" in eid:
                return _make_state(5000)
            if "spot" in eid:
                return _make_state(1.20)
            if "elco" in eid:
                return unavailable
            return None

        hass.states.get = MagicMock(side_effect=get_state_unavailable)

        result = _run_update(coord_module, coordinator)
        # Should use cached price
        assert result["electricity_company_price"] == 0.85


class TestEnergyAccumulation:
    """Riemann sum energy consumption tracking."""

    def test_no_accumulation_on_first_call(self, coord_module):
        """First call should not accumulate energy (no previous timestamp)."""
        hass = _make_hass(power_w=10000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["monthly_consumption_total_kwh"] == 0.0

    def test_accumulates_energy_on_second_call(self, coord_module):
        """Second call should accumulate energy based on elapsed time."""
        now = _real_datetime(2026, 4, 9, 12, 0)  # Thursday noon (not a holiday)
        later = now + timedelta(minutes=1)

        hass = _make_hass(power_w=6000)  # 6 kW
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=later)

        # 6 kW * (1 minute / 60 minutes) = 0.1 kWh
        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert abs(total - 0.1) < 0.01

    def test_no_accumulation_at_zero_power(self, coord_module):
        """Zero power should not accumulate energy."""
        now = _real_datetime(2026, 4, 9, 12, 0)
        later = now + timedelta(minutes=10)

        hass = _make_hass(power_w=0)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=later)

        assert result["monthly_consumption_total_kwh"] == 0.0


class TestMonthTransition:
    """Month change behavior in update loop."""

    def test_month_change_resets_consumption(self, coord_module):
        """Changing month should reset current month data."""
        april_1 = _real_datetime(2026, 4, 1, 0, 1)

        hass = _make_hass(power_w=5000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._current_month = "2026-03"  # March
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=500.0, natt=300.0)
        coordinator._daily_max_power = {
            "2026-03-01": coord_module.DailyMaxEntry(kw=8.0, hour=10),
            "2026-03-15": coord_module.DailyMaxEntry(kw=10.0, hour=16),
            "2026-03-20": coord_module.DailyMaxEntry(kw=9.0, hour=8),
        }
        coordinator._monthly_norgespris_diff = 42.5

        result = _run_update(coord_module, coordinator, now=april_1)

        # Previous month data should be saved
        assert result["previous_month_consumption_dag_kwh"] == 500.0
        assert result["previous_month_consumption_natt_kwh"] == 300.0
        assert result["previous_month_name"] == "mars 2026"
        assert len(result["previous_month_top_3"]) == 3
        assert result["previous_month_bokforte_kroner"] is True

        # Current month should be reset
        assert result["monthly_consumption_dag_kwh"] == 0.0
        assert result["monthly_consumption_natt_kwh"] == 0.0
        assert result["monthly_norgespris_diff_kr"] == 0.0

    def test_year_boundary_transition(self, coord_module):
        """Desember til januar skal oppføre seg som vanlig månedsskifte."""
        jan_1 = _real_datetime(2026, 1, 1, 0, 1)

        hass = _make_hass(power_w=5000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._current_month = "2025-12"
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=200.0, natt=100.0)

        result = _run_update(coord_module, coordinator, now=jan_1)

        assert result["previous_month_name"] == "desember 2025"
        assert result["previous_month_consumption_dag_kwh"] == 200.0
        assert result["previous_month_consumption_natt_kwh"] == 100.0
        assert result["monthly_consumption_dag_kwh"] == 0.0
        assert result["monthly_consumption_natt_kwh"] == 0.0

    def test_month_change_saves_top_3(self, coord_module):
        """Month change should preserve previous month top 3."""
        april_1 = _real_datetime(2026, 4, 1, 0, 1)

        hass = _make_hass(power_w=5000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._current_month = "2026-03"
        coordinator._daily_max_power = {
            "2026-03-01": coord_module.DailyMaxEntry(kw=8.0, hour=10),
            "2026-03-10": coord_module.DailyMaxEntry(kw=12.0, hour=16),
            "2026-03-15": coord_module.DailyMaxEntry(kw=10.0, hour=8),
            "2026-03-20": coord_module.DailyMaxEntry(kw=6.0, hour=20),
        }

        result = _run_update(coord_module, coordinator, now=april_1)

        # Top 3 should be the 3 highest
        top_3 = result["previous_month_top_3"]
        assert len(top_3) == 3
        assert max(e.kw for e in top_3.values()) == 12.0

    def test_last_cycle_energy_goes_to_old_month(self, coord_module):
        """Energy accumulated in the boundary cycle should go to the old month."""
        hass = _make_hass(power_w=6000, spot_price=1.50)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._current_month = "2026-06"

        # Build up June data
        june_30_2358 = _real_datetime(2026, 6, 30, 23, 58)
        _run_update(coord_module, coordinator, now=june_30_2358)

        june_30_2359 = june_30_2358 + timedelta(minutes=1)
        result_june = _run_update(coord_module, coordinator, now=june_30_2359)
        june_consumption = result_june["monthly_consumption_total_kwh"]
        june_cost = result_june["monthly_cost_kr"]

        # Cross to July: this cycle's energy should go to June before rollover
        july_1_0001 = _real_datetime(2026, 7, 1, 0, 1)
        result_july = _run_update(coord_module, coordinator, now=july_1_0001)

        # Previous month should include the boundary cycle
        assert result_july["previous_month_consumption_total_kwh"] > june_consumption
        assert result_july["previous_month_cost_kr"] > june_cost
        # Juli har det som ble målt etter midnatt, ikke null: vinduet
        # 23:59-00:01 deles ved månedsgrensen, og minuttet etter midnatt hører
        # til juli (avregningskontrakten C6). Det gamle svaret var at hele
        # vinduet havnet i juni og juli sto på null.
        assert result_july["monthly_consumption_total_kwh"] == pytest.approx(0.1, abs=0.01)

    def test_multi_month_gap_clears_previous_month(self, coord_module):
        """If HA was down for months, previous_month should be cleared, not mislabeled."""
        hass = _make_hass(power_w=5000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        # Simulate: stored month is January, current time is April
        coordinator._current_month = "2026-01"
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=500.0, natt=300.0)

        april_1 = _real_datetime(2026, 4, 1, 0, 1)
        result = _run_update(coord_module, coordinator, now=april_1)

        # Previous month should be cleared (not January's data labeled as March)
        assert result["previous_month_name"] is None
        assert result["previous_month_consumption_total_kwh"] == 0.0

    def test_no_reset_within_same_month(self, coord_module):
        """Update within the same month should not reset anything."""
        hass = _make_hass(power_w=5000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        coordinator._monthly_consumption = coord_module.ConsumptionData(dag=100.0, natt=50.0)

        result = _run_update(coord_module, coordinator)
        # Consumption should not be reset, values >= what we set
        total = result["monthly_consumption_dag_kwh"] + result["monthly_consumption_natt_kwh"]
        assert total >= 150.0


class TestDailyCost:
    """Daily cost accumulation."""

    def test_daily_cost_kr_in_result(self, coord_module):
        """daily_cost_kr should exist in coordinator result after update."""
        hass = _make_hass(power_w=5000, spot_price=1.20)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert "daily_cost_kr" in result
        assert isinstance(result["daily_cost_kr"], float)

    def test_daily_cost_accumulates(self, coord_module):
        """Daily cost should accumulate when energy is consumed."""
        now = _real_datetime(2026, 4, 9, 12, 0)  # Thursday noon
        later = now + timedelta(minutes=1)

        hass = _make_hass(power_w=6000, spot_price=1.50)  # 6 kW
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Første kall har ingen energi bak seg, men fastleddet påløper uansett:
        # det er et periodebeløp, og klokken er tolv på dagen.
        result1 = _run_update(coord_module, coordinator, now=now)
        assert result1["daily_cost_kr"] > 0.0

        # Andre kall legger energien oppå.
        result2 = _run_update(coord_module, coordinator, now=later)
        assert result2["daily_cost_kr"] > result1["daily_cost_kr"]

    def test_daily_cost_resets_on_date_change(self, coord_module):
        """Daily cost should reset to 0 when the date changes."""
        day1_noon = _real_datetime(2026, 4, 9, 12, 0)  # Thursday
        day1_later = day1_noon + timedelta(minutes=1)

        hass = _make_hass(power_w=6000, spot_price=1.50)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Build up some cost on day 1
        _run_update(coord_module, coordinator, now=day1_noon)
        result_day1 = _run_update(coord_module, coordinator, now=day1_later)
        assert result_day1["daily_cost_kr"] > 0.0

        # Simulate date change: set _current_date to yesterday so next update
        # triggers the reset. Use zero power so no new cost accumulates.
        coordinator._current_date = "2026-04-08"
        hass.states.get = MagicMock(
            side_effect=lambda eid: _make_state(0) if "power" in eid else _make_state(1.50)
        )
        day2_time = day1_later + timedelta(minutes=1)
        result_day2 = _run_update(coord_module, coordinator, now=day2_time)

        # Energidelen er nullstilt, og det som står igjen er fastleddets andel.
        # Klokken er fortsatt tolv på dagen i testen, bare datoen er dyttet, så
        # andelen er tolv timer av måneden.
        fastledd_i_dag = result_day2["kapasitetsledd"] * (12 * 3600 + 120) / (30 * 24 * 3600)
        assert result_day2["daily_cost_kr"] == pytest.approx(fastledd_i_dag, abs=0.01)
        assert result_day2["daily_cost_kr"] < result_day1["daily_cost_kr"]


class TestDailyMaxPower:
    """Daily max power tracking (hourly average, not instantaneous)."""

    def test_hourly_average_recorded_at_hour_boundary(self, coord_module):
        """Max power uses hourly average kW, not instantaneous peak.

        Simuler 10 kW i en hel time (60 oppdateringer à 1 min).
        Ved timeskifte skal daily_max_power = 10 kWh/h = 10 kW snitt.
        """
        hass = _make_hass(power_w=10000)  # 10 kW
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Simuler oppdateringer gjennom en time (12:00-12:59)
        for minute in range(60):
            now = _real_datetime(2026, 6, 15, 12, minute)
            _run_update(coord_module, coordinator, now=now)

        # Inneværende time er ikke fullført ennå, ingen daily max registrert
        today = "2026-06-15"
        assert coordinator._daily_max_power.get(today) is None

        # Kryss timegrense → time 12 fullføres
        now_next_hour = _real_datetime(2026, 6, 15, 13, 0)
        result = _run_update(coord_module, coordinator, now=now_next_hour)

        # 10 kW * (59/60) timer ≈ 9.83 kWh (≈ 9.83 kW snitt for timen)
        assert coordinator._daily_max_power.get(today) is not None
        assert coordinator._daily_max_power[today].kw > 9.0
        assert len(result["top_3_days"]) == 1

    def test_keeps_highest_hourly_average(self, coord_module):
        """Høyeste times-snitt per dag skal beholdes."""
        hass = _make_hass(power_w=6000)  # 6 kW
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        today = "2026-06-15"

        # Time 1: 6 kW i en time
        for minute in range(60):
            _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 10, minute))

        # Kryss timegrense for å fullføre time 10
        _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 11, 0))
        entry_after_hour1 = coordinator._daily_max_power.get(today)
        assert entry_after_hour1 is not None
        assert entry_after_hour1.kw > 5.0  # ~6 kW snitt

        # Time 2: 3 kW (lavere) - kjør gjennom en hel time
        hass.states.get = MagicMock(
            side_effect=lambda eid: _make_state(3000) if "power" in eid else _make_state(1.0)
        )
        for minute in range(60):
            _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 11, minute))
        _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 12, 0))

        # Max skal fortsatt være ~6 kW fra time 1, ikke 3 kW fra time 2
        assert coordinator._daily_max_power[today].kw == entry_after_hour1.kw

    def test_no_daily_max_without_hour_boundary(self, coord_module):
        """Uten timeskifte registreres ingen daily max (kun ufullstendig time)."""
        hass = _make_hass(power_w=10000)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Bare noen oppdateringer, ingen timeskifte
        _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 12, 0))
        _run_update(coord_module, coordinator, now=_real_datetime(2026, 6, 15, 12, 1))

        # current_power_kw skal vises (instantan), men daily_max_power er tom
        assert coordinator._daily_max_power.get("2026-06-15") is None
        # Energien akkumuleres i _current_hour_energy
        assert coordinator._current_hour_energy > 0


class TestOffentligeAvgifter:
    """Public fees calculation."""

    def test_standard_avgiftssone(self, coord_module):
        """Standard zone: forbruksavgift + enova, both with 25% mva."""
        hass = _make_hass()
        entry = _make_entry(avgiftssone="standard")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        # forbruksavgift: 0.0713 * 1.25 = 0.089125
        # enova: 0.01 * 1.25 = 0.0125
        # total: 0.101625 -> rounded to 0.1016
        assert result["forbruksavgift_inkl_mva"] == round(0.0713 * 1.25, 4)
        assert result["enova_inkl_mva"] == round(0.01 * 1.25, 4)

    def test_tiltakssone_no_avgifter(self, coord_module):
        """Tiltakssone: no forbruksavgift, no mva."""
        hass = _make_hass()
        entry = _make_entry(avgiftssone="tiltakssone")
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["forbruksavgift_inkl_mva"] == 0.0
        # Enova with no mva
        assert result["enova_inkl_mva"] == round(0.01, 4)

    def test_total_price_inkl_avgifter_equals_total_price(self, coord_module):
        """total_price_inkl_avgifter == total_price (avgifter allerede i energiledd).

        Regresjonstest: energiledd fra dso.py inkluderer forbruksavgift + enova.
        Hvis total_price_inkl_avgifter legger til avgifter separat, er det dobbelttelling.
        """
        hass = _make_hass(power_w=5000, spot_price=1.20)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["total_price_inkl_avgifter"] == result["total_price"], (
            f"total_price_inkl_avgifter={result['total_price_inkl_avgifter']} != "
            f"total_price={result['total_price']}. "
            "Avgifter er allerede i energiledd, ikke legg dem til på nytt."
        )

    def test_total_price_inkl_avgifter_norgespris(self, coord_module):
        """Norgespris: total_price_inkl_avgifter == total_price."""
        hass = _make_hass(power_w=5000, spot_price=1.20)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        assert result["total_price_inkl_avgifter"] == result["total_price"]


class TestDailyCostCorrectness:
    """Verify daily_cost uses total_price without double-counting."""

    def test_daily_cost_er_energi_pluss_dagens_andel_av_fastleddet(self, coord_module):
        """daily_cost = energikroner + dagens andel av månedens fastledd.

        Regresjonstest i to retninger. Den gamle var at avgifter ble telt to
        ganger og strømstøtte trukket fra to ganger. Den nye er at fastleddet
        ikke lenger ganges inn som en kr/kWh-sats: det er et periodebeløp, og
        dagens andel av det legges til som kroner.
        """
        now = _real_datetime(2026, 4, 9, 12, 0)  # Thursday noon
        later = now + timedelta(minutes=1)

        spot_price = 1.50
        power_w = 6000  # 6 kW
        hass = _make_hass(power_w=power_w, spot_price=spot_price)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # First call: sets _last_update
        _run_update(coord_module, coordinator, now=now)

        # Second call: 1 minute later, accumulates cost
        result = _run_update(coord_module, coordinator, now=later)

        # energy_kwh = 6 kW * (1/60) hours = 0.1 kWh
        energy_kwh = (power_w / 1000) * (1 / 60)
        energi_kr = result["strompris_per_kwh_etter_stotte"] * energy_kwh
        # 9. april kl. 12: tolv timer inn i et døgn, i en måned på 30 dager.
        fastledd_i_dag = result["kapasitetsledd"] * (12 * 3600) / (30 * 24 * 3600)
        expected_cost = energi_kr + fastledd_i_dag

        # daily_cost_kr rundes til 2 desimaler, bruk abs-toleranse
        assert result["daily_cost_kr"] == pytest.approx(expected_cost, abs=0.01), (
            f"daily_cost={result['daily_cost_kr']}, expected={expected_cost}."
        )
        # Og ikke den gamle dimensjonsfeilen: fastledd per kWh ganget med kWh.
        assert result["daily_cost_kr"] != pytest.approx(result["total_price"] * energy_kwh, abs=0.01)

    def test_daily_cost_norgespris_no_stromstotte_subtraction(self, coord_module):
        """Norgespris-kunde: daily_cost skal IKKE trekke fra strømstøtte.

        Regresjonstest: gammel kode trakk fra strømstøtte beregnet fra spot
        for Norgespris-kunder som ikke mottar strømstøtte.
        """
        now = _real_datetime(2026, 4, 9, 12, 0)
        later = now + timedelta(minutes=1)

        spot_price = 2.00  # Over strømstøtte-terskel
        hass = _make_hass(power_w=6000, spot_price=spot_price)
        entry = _make_entry(har_norgespris=True)
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=later)

        energy_kwh = (6000 / 1000) * (1 / 60)
        fastledd_i_dag = result["kapasitetsledd"] * (12 * 3600) / (30 * 24 * 3600)
        expected_cost = result["strompris_per_kwh"] * energy_kwh + fastledd_i_dag

        # daily_cost_kr rundes til 2 desimaler, bruk abs-toleranse
        assert result["daily_cost_kr"] == pytest.approx(expected_cost, abs=0.01), (
            "Norgespris daily_cost skal regne med norgesprisen, ikke trekke fra strømstøtte de ikke mottar."
        )


# =============================================================================
# Kapasitetsvarsel: høyeste trinn
# =============================================================================


class TestDictFormatKapasitetstrinn:
    """Coordinator must normalize dict-format kapasitetstrinn to tuples."""

    def test_barents_nett_dict_format_normalized(self, coord_module):
        """Barents Nett uses dict-format, should be converted to tuples."""
        hass = _make_hass()
        entry = _make_entry(dso_id="barents_nett")

        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Should be list of tuples, not dicts
        assert isinstance(coordinator.kapasitetstrinn, list)
        for item in coordinator.kapasitetstrinn:
            assert isinstance(item, tuple), f"Expected tuple, got {type(item)}: {item}"
            assert len(item) == 2

    def test_barents_nett_values_correct(self, coord_module):
        """Verify dict->tuple conversion preserves correct values."""
        hass = _make_hass()
        entry = _make_entry(dso_id="barents_nett")

        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Published household prices from 1 October 2026.
        # First tier: {"min": 0, "max": 2, "pris": 491} -> (2, 491)
        assert coordinator.kapasitetstrinn[0] == (2, 491)
        # Last tier: {"min": 20, "max": 999, "pris": 884} -> (999, 884)
        assert coordinator.kapasitetstrinn[-1] == (999, 884)

    def test_barents_nett_update_runs(self, coord_module):
        """Full update with dict-format DSO should not crash."""
        hass = _make_hass()
        entry = _make_entry(dso_id="barents_nett", avgiftssone="tiltakssone")

        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator)

        assert result["kapasitetsledd"] > 0
        assert result["dso"] == "Barents Nett"


class TestKapasitetVarselHighestTier:
    """When in the highest tier, varsel should be False (no next tier to warn about)."""

    def test_highest_tier_no_warning(self, coord_module):
        """At 150 kW (well into highest BKK tier), varsel should be False."""
        hass = _make_hass(power_w=150_000, spot_price=1.20)
        entry = _make_entry()
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        # Need two updates: first sets _last_update, second accumulates
        now = _real_datetime(2026, 6, 15, 12, 0)
        _run_update(coord_module, coordinator, now=now)

        # Manually set high daily max to force highest tier
        coordinator._daily_max_power = {
            "2026-06-01": coord_module.DailyMaxEntry(kw=150.0, hour=12),
            "2026-06-02": coord_module.DailyMaxEntry(kw=140.0, hour=14),
            "2026-06-03": coord_module.DailyMaxEntry(kw=130.0, hour=10),
        }

        later = now + timedelta(minutes=5)
        result = _run_update(coord_module, coordinator, now=later)

        assert result["kapasitetstrinn_nummer"] == 10
        assert result["kapasitet_varsel"] is False
        assert result["margin_neste_trinn_kw"] == 0.0
        assert result["trinnforskjell_kr_mnd"] is None


class TestHelgSomNatt:
    """Weekend/holiday tariff behavior per DSO."""

    def test_weekend_uses_night_rate_by_default(self, coord_module):
        """Default behavior: Saturday midday uses night rate."""
        saturday_noon = _real_datetime(2026, 4, 11, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="bkk")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=saturday_noon)
        assert result["is_day_rate"] is False

    def test_weekend_uses_day_rate_when_helg_som_natt_false(self, coord_module):
        """Glitre Nett: Saturday midday during 06-22 uses day rate."""
        saturday_noon = _real_datetime(2026, 4, 11, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="glitre")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=saturday_noon)
        assert result["is_day_rate"] is True

    def test_weekend_night_still_uses_night_rate_when_helg_som_natt_false(self, coord_module):
        """Glitre: Saturday at 23:00 still uses night rate (time-based)."""
        saturday_night = _real_datetime(2026, 4, 11, 23, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="glitre")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=saturday_night)
        assert result["is_day_rate"] is False

    def test_holiday_uses_day_rate_when_helg_som_natt_false(self, coord_module):
        """Glitre: Christmas Day at noon uses day rate (no holiday override)."""
        christmas_noon = _real_datetime(2026, 12, 25, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="glitre")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=christmas_noon)
        assert result["is_day_rate"] is True

    def test_holiday_uses_night_rate_by_default(self, coord_module):
        """BKK: Christmas Day at noon uses night rate."""
        christmas_noon = _real_datetime(2026, 12, 25, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="bkk")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=christmas_noon)
        assert result["is_day_rate"] is False

    def test_bkk_julaften_uses_night_rate(self, coord_module):
        """BKK: 24.12 (Thursday 2026) uses night rate via helligdager_ekstra."""
        julaften_noon = _real_datetime(2026, 12, 24, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="bkk")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=julaften_noon)
        assert result["is_day_rate"] is False

    def test_bkk_nyttarsaften_uses_night_rate(self, coord_module):
        """BKK: 31.12 (Thursday 2026) uses night rate via helligdager_ekstra."""
        nyttarsaften_noon = _real_datetime(2026, 12, 31, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="bkk")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=nyttarsaften_noon)
        assert result["is_day_rate"] is False

    def test_julaften_uses_day_rate_for_dso_without_extra(self, coord_module):
        """Elvia (no helligdager_ekstra): 24.12 weekday at noon uses day rate."""
        julaften_noon = _real_datetime(2026, 12, 24, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="elvia")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=julaften_noon)
        assert result["is_day_rate"] is True

    def test_nyttarsaften_uses_day_rate_for_dso_without_extra(self, coord_module):
        """Elvia (no helligdager_ekstra): 31.12 weekday at noon uses day rate."""
        nyttarsaften_noon = _real_datetime(2026, 12, 31, 12, 0)
        hass = _make_hass()
        entry = _make_entry(dso_id="elvia")
        coordinator = coord_module.NettleieCoordinator(hass, entry)
        result = _run_update(coord_module, coordinator, now=nyttarsaften_noon)
        assert result["is_day_rate"] is True


def test_visningspriser_med_fersk_bufret_og_utlopt_spotpris(coord_module):
    """Både støtte og alternativ følger visningsprisen fram til bufferen utløper."""
    hass = _make_hass(power_w=0, spot_price=1.23456, electricity_company_price=1.07654)
    entry = _make_entry(electricity_company_price_sensor="sensor.elco_price")
    coordinator = coord_module.NettleieCoordinator(hass, entry)
    start = _real_datetime(2026, 6, 15, 12)
    fersk = _run_update(coord_module, coordinator, now=start)
    hass.states.get = _make_hass(power_w=0, spot_price="unavailable").states.get
    bufret = _run_update(coord_module, coordinator, now=start + timedelta(minutes=47))
    utlopt = _run_update(coord_module, coordinator, now=start + timedelta(hours=2))

    for data, alder in ((fersk, None), (bufret, 47)):
        assert data["spot_price_valid"] is True
        assert data["spotpris_alder_minutter"] == alder
        assert data["spot_price"] == 1.2346
        assert data["stromstotte"] == 0.2449
        assert data["total_price"] == data["total_price_inkl_avgifter"] == 1.6662
        assert data["total_price_uten_stotte"] == 1.9111
        assert data["electricity_company_total"] == 1.7531
        assert data["kroner_spart_per_kwh"] == -0.4897

    assert utlopt["spot_price_valid"] is False
    assert utlopt["spotpris_alder_minutter"] is None
    assert utlopt["spot_price"] == utlopt["stromstotte"] == 0.0
    assert utlopt["electricity_company_total"] is None
    assert utlopt["total_price"] == utlopt["total_price_uten_stotte"] == 0.6765
