"""Tests for coverage gaps found by test-my-tests review.

Covers 10 gaps identified in the v1.1.0 release cycle where bugfixes
were committed but corresponding tests were missing:

1. UpdateFailed when both sensors are None (e26ac3a)
2. Dict-format kapasitetstrinn normalization (405f7ee)
3. MaanedligStromstotteSensor native_value
4. Backward compat integer month format in storage (2c9d844)
5. Corrupt storage exception handler (cb8e9ec)
6. Power reading validation: NaN, >500kW clamping (142bb3e)
7. get_default_avgiftssone() for all price areas
8. EnergileddDag/NattSensor reverse calculation in attributes
9. _save_stored_data OSError handler (cb8e9ec)
10. Coordinator __init__ fallback for invalid config (fc9d193)
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update

_real_datetime = datetime


# ===========================================================================
# 1. Manglende input-entiteter feller ikke oppdateringen (kontrakt §1)
# ===========================================================================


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


# ===========================================================================
# 2. Dict-format kapasitetstrinn normalization (405f7ee)
# ===========================================================================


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


# ===========================================================================
# 3. MaanedligStromstotteSensor (no test existed)
# ===========================================================================


class TestMaanedligStromstotteSensor:
    """MaanedligStromstotteSensor: total_kwh * stromstotte_per_kwh."""

    @pytest.fixture(autouse=True)
    def _setup_ha_mocks(self):
        """Set up HA module mocks for sensor imports."""
        _sensor_mod = sys.modules["homeassistant.components.sensor"]
        _sensor_mod.SensorDeviceClass = type(
            "SensorDeviceClass",
            (),
            {
                "MONETARY": "monetary",
                "POWER": "power",
                "ENERGY": "energy",
            },
        )
        _sensor_mod.SensorEntity = type("SensorEntity", (), {})
        _sensor_mod.SensorStateClass = type(
            "SensorStateClass",
            (),
            {
                "MEASUREMENT": "measurement",
                "TOTAL": "total",
                "TOTAL_INCREASING": "total_increasing",
            },
        )
        _const_mod = sys.modules["homeassistant.const"]
        _const_mod.EntityCategory = type(
            "EntityCategory",
            (),
            {
                "DIAGNOSTIC": "diagnostic",
                "CONFIG": "config",
            },
        )
        _entity_mod = sys.modules["homeassistant.helpers.entity"]
        _entity_mod.EntityCategory = _const_mod.EntityCategory
        _coord_mod = sys.modules["homeassistant.helpers.update_coordinator"]

        class FakeCoordinatorEntity:
            def __init__(self, coordinator):
                self.coordinator = coordinator

        _coord_mod.CoordinatorEntity = FakeCoordinatorEntity

    def _make_sensor(self, data):
        from stromkalkulator.sensor import MaanedligStromstotteSensor

        coord = MagicMock()
        coord.data = data
        entry = MagicMock()
        entry.entry_id = "test"
        entry.data = {"tso": "bkk"}
        return MaanedligStromstotteSensor(coord, entry)

    def test_normal_calculation(self):
        """Leser bokført støtte, ikke forbruk ganget med gjeldende sats."""
        sensor = self._make_sensor(
            {
                "monthly_stromstotte_kr": 200.0,
                "monthly_consumption_total_kwh": 400.0,
                "stromstotte": 0.50,
            }
        )
        assert sensor.native_value == 200.0

    def test_ignorerer_gjeldende_sats(self):
        """Satsen endrer seg time for time; den bokførte summen gjør ikke det."""
        sensor = self._make_sensor(
            {
                "monthly_stromstotte_kr": 42.0,
                "monthly_consumption_total_kwh": 400.0,
                "stromstotte": 0.50,
            }
        )
        assert sensor.native_value == 42.0

    def test_zero_stromstotte(self):
        """No subsidy -> 0 kr."""
        sensor = self._make_sensor(
            {
                "monthly_consumption_total_kwh": 400.0,
                "stromstotte": 0,
            }
        )
        assert sensor.native_value == 0.0

    def test_zero_consumption(self):
        """No consumption -> 0 kr."""
        sensor = self._make_sensor(
            {
                "monthly_consumption_total_kwh": 0,
                "stromstotte": 0.50,
            }
        )
        assert sensor.native_value == 0.0

    def test_returns_none_when_no_data(self):
        sensor = self._make_sensor(None)
        assert sensor.native_value is None

    def test_attributes_include_merknad(self):
        sensor = self._make_sensor(
            {
                "monthly_consumption_total_kwh": 100.0,
                "stromstotte": 0.30,
                "har_norgespris": False,
            }
        )
        attrs = sensor.extra_state_attributes
        assert "merknad" in attrs
        assert attrs["stromstotte_per_kwh"] == 0.30
        assert attrs["har_norgespris"] is False


# ===========================================================================
# 4. Backward compat: integer month format in storage (2c9d844)
# ===========================================================================


class TestIntegerMonthBackwardCompat:
    """Old storage format stored month as integer (e.g., 3), not "2026-03"."""

    def test_integer_month_converted_to_string(self, coord_module):
        """Loading stored_month=3 should set _current_month to "YYYY-03"."""
        stored_data = {
            "daily_max_power": {"2026-03-01": 5.0},
            "monthly_consumption": {"dag": 100.0, "natt": 50.0},
            "current_month": 3,  # Old integer format
        }

        def make_store(hass, version, key):
            store = MagicMock()
            store.async_load = AsyncMock(return_value=stored_data)
            store.async_save = AsyncMock()
            store.async_remove = AsyncMock()
            return store

        coord_module.Store = MagicMock(side_effect=make_store)

        hass = MagicMock()
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())
        asyncio.run(coordinator._load_stored_data())

        # Should be converted to "YYYY-03" string
        assert isinstance(coordinator._current_month, str)
        assert coordinator._current_month.endswith("-03")
        assert len(coordinator._current_month) == 7  # "YYYY-MM"


# Korrupt-storage-tester ligger i test_persistens.py::TestCorruptStorageData
# (kanonisk plassering).


# ===========================================================================
# 6. Power reading validation: NaN, >500kW clamping (142bb3e)
# ===========================================================================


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


# ===========================================================================
# 7. get_default_avgiftssone() for all price areas
# ===========================================================================


class TestGetDefaultAvgiftssone:
    """get_default_avgiftssone maps price areas to tax zones."""

    @pytest.mark.parametrize(
        ("prisomrade", "expected"),
        [
            ("NO1", "standard"),
            ("NO2", "standard"),
            ("NO3", "standard"),  # NO3 = Trøndelag/Møre og Romsdal, HAR mva
            ("NO4", "nord_norge"),
            ("NO5", "standard"),
        ],
        ids=["NO1_sor", "NO2_sor", "NO3_standard", "NO4_nord", "NO5_sor"],
    )
    def test_price_area_to_avgiftssone(self, prisomrade, expected):
        from stromkalkulator.const import get_default_avgiftssone

        assert get_default_avgiftssone(prisomrade) == expected


# ===========================================================================
# 8. EnergileddDag/NattSensor reverse calculation in attributes
# ===========================================================================


class TestEnergileddReverseCalculation:
    """Verify the eks_avgifter_mva reverse calculation in attributes."""

    @pytest.fixture(autouse=True)
    def _setup_ha_mocks(self):
        _sensor_mod = sys.modules["homeassistant.components.sensor"]
        _sensor_mod.SensorDeviceClass = type(
            "SensorDeviceClass",
            (),
            {
                "MONETARY": "monetary",
                "POWER": "power",
                "ENERGY": "energy",
            },
        )
        _sensor_mod.SensorEntity = type("SensorEntity", (), {})
        _sensor_mod.SensorStateClass = type(
            "SensorStateClass",
            (),
            {
                "MEASUREMENT": "measurement",
                "TOTAL": "total",
                "TOTAL_INCREASING": "total_increasing",
            },
        )
        _const_mod = sys.modules["homeassistant.const"]
        _const_mod.EntityCategory = type(
            "EntityCategory",
            (),
            {
                "DIAGNOSTIC": "diagnostic",
                "CONFIG": "config",
            },
        )
        _entity_mod = sys.modules["homeassistant.helpers.entity"]
        _entity_mod.EntityCategory = _const_mod.EntityCategory
        _coord_mod = sys.modules["homeassistant.helpers.update_coordinator"]

        class FakeCoordinatorEntity:
            def __init__(self, coordinator):
                self.coordinator = coordinator

        _coord_mod.CoordinatorEntity = FakeCoordinatorEntity

    def _make_dag_sensor(self, avgiftssone="standard"):
        from stromkalkulator.sensor import EnergileddDagSensor

        coord = MagicMock()
        coord.data = {"energiledd_dag": 0.4613}
        entry = MagicMock()
        entry.entry_id = "test"
        entry.data = {"tso": "bkk", "avgiftssone": avgiftssone}
        return EnergileddDagSensor(coord, entry)

    def _make_natt_sensor(self, avgiftssone="standard"):
        from stromkalkulator.sensor import EnergileddNattSensor

        coord = MagicMock()
        coord.data = {"energiledd_natt": 0.2329}
        entry = MagicMock()
        entry.entry_id = "test"
        entry.data = {"tso": "bkk", "avgiftssone": avgiftssone}
        return EnergileddNattSensor(coord, entry)

    def test_dag_eks_avgifter_standard(self):
        """Standard zone: energiledd / 1.25 - forbruksavgift - enova."""
        from stromkalkulator.const import ENOVA_AVGIFT, FORBRUKSAVGIFT_ALMINNELIG

        sensor = self._make_dag_sensor("standard")
        attrs = sensor.extra_state_attributes
        expected = round(0.4613 / 1.25 - FORBRUKSAVGIFT_ALMINNELIG - ENOVA_AVGIFT, 4)
        assert attrs["eks_avgifter_mva"] == expected

    def test_natt_eks_avgifter_standard(self):
        from stromkalkulator.const import ENOVA_AVGIFT, FORBRUKSAVGIFT_ALMINNELIG

        sensor = self._make_natt_sensor("standard")
        attrs = sensor.extra_state_attributes
        expected = round(0.2329 / 1.25 - FORBRUKSAVGIFT_ALMINNELIG - ENOVA_AVGIFT, 4)
        assert attrs["eks_avgifter_mva"] == expected

    def test_dag_eks_avgifter_nord_norge(self):
        """Nord-Norge: no MVA, so divide by 1.0, same forbruksavgift from 2026."""
        from stromkalkulator.const import ENOVA_AVGIFT, FORBRUKSAVGIFT_ALMINNELIG

        sensor = self._make_dag_sensor("nord_norge")
        attrs = sensor.extra_state_attributes
        # mva_sats = 0.0 for nord_norge
        expected = round(0.4613 / 1.0 - FORBRUKSAVGIFT_ALMINNELIG - ENOVA_AVGIFT, 4)
        assert attrs["eks_avgifter_mva"] == expected

    def test_dag_eks_avgifter_tiltakssone(self):
        """Tiltakssone: no MVA, no forbruksavgift."""
        from stromkalkulator.const import ENOVA_AVGIFT

        sensor = self._make_dag_sensor("tiltakssone")
        attrs = sensor.extra_state_attributes
        # mva_sats=0, forbruksavgift=0
        expected = round(0.4613 / 1.0 - 0.0 - ENOVA_AVGIFT, 4)
        assert attrs["eks_avgifter_mva"] == expected

    def test_bkk_dag_matches_faktura(self):
        """BKK dag: reverse should match BKK invoice value (~35.963 øre inkl. mva)."""
        # The sensor shows eks_avgifter_mva which strips public fees
        # BKK faktura: 35.963 øre/kWh inkl. mva -> 28.770 øre eks. mva
        sensor = self._make_dag_sensor("standard")
        attrs = sensor.extra_state_attributes
        # eks_avgifter_mva should be the pure energiledd without public fees
        # BKK invoice: 35.963 øre/kWh = 0.35963 NOK/kWh (energiledd inkl. mva, eks. avgifter)
        # Our value: 0.4613 / 1.25 - 0.0713 - 0.01 = 0.2877
        faktura_eks_mva = 35.963 / 100 / 1.25  # 0.28770
        assert attrs["eks_avgifter_mva"] == pytest.approx(faktura_eks_mva, abs=0.001)


# ===========================================================================
# 9. _save_stored_data OSError handler (cb8e9ec)
# ===========================================================================


class TestSaveOSErrorHandler:
    """_save_stored_data must survive disk errors."""

    def test_oserror_does_not_raise(self, coord_module):
        """When async_save raises OSError, _save_stored_data should not propagate."""

        def make_store_oserror(hass, version, key):
            store = MagicMock()
            store.async_load = AsyncMock(return_value=None)
            store.async_save = AsyncMock(side_effect=OSError("No space left on device"))
            store.async_remove = AsyncMock()
            return store

        coord_module.Store = MagicMock(side_effect=make_store_oserror)

        hass = MagicMock()
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        # Should not raise
        asyncio.run(coordinator._save_stored_data())

    def test_update_continues_after_disk_error(self, coord_module):
        """Full update cycle should work even when saving fails."""
        save_calls = []

        def make_store_failing(hass, version, key):
            store = MagicMock()
            store.async_load = AsyncMock(return_value=None)

            async def failing_save(data):
                save_calls.append(data)
                raise OSError("Disk full")

            store.async_save = AsyncMock(side_effect=failing_save)
            store.async_remove = AsyncMock()
            return store

        coord_module.Store = MagicMock(side_effect=make_store_failing)

        hass = _make_hass(power_w=5000, spot_price=1.20)
        coordinator = coord_module.NettleieCoordinator(hass, _make_entry())

        # First update sets _last_update; second accumulates energy → triggers save
        now = _real_datetime(2026, 4, 9, 12, 0)
        _run_update(coord_module, coordinator, now=now)
        result = _run_update(coord_module, coordinator, now=now + timedelta(minutes=1))
        assert result["spot_price"] == 1.20
        assert len(save_calls) > 0  # Save was attempted


# ===========================================================================
# 10. Coordinator __init__ fallback for invalid config (fc9d193)
# ===========================================================================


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


# ===========================================================================
# Nord-Norge avgiftssone i coordinator update (from test_quality_r3)
# ===========================================================================


class TestNordNorgeAvgiftssone:
    """Forbruksavgift uten MVA (nord_norge: full avgift, 0% mva)."""

    def test_nord_norge_forbruksavgift_no_mva(self, coord_module):
        hass = _make_hass()
        entry = _make_entry(extra_data={"avgiftssone": "nord_norge"})
        entry.data["avgiftssone"] = "nord_norge"
        coordinator = coord_module.NettleieCoordinator(hass, entry)

        result = _run_update(coord_module, coordinator)
        # forbruksavgift: 0.0713 * (1 + 0.0) = 0.0713 (no MVA)
        assert result["forbruksavgift_inkl_mva"] == round(0.0713, 4)
        # enova: 0.01 * (1 + 0.0) = 0.01 (no MVA)
        assert result["enova_inkl_mva"] == round(0.01, 4)
        # total avgifter: 0.0713 + 0.01 = 0.0813
        assert result["offentlige_avgifter"] == round(0.0813, 4)


# ===========================================================================
# Electricity company price, bad values (from test_quality_r3)
# ===========================================================================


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


# ===========================================================================
# 5000 kWh strømstøtte-tak boundary (from test_quality_r3)
# ===========================================================================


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


# Negative-verdi-tester for validators ligger i
# test_coordinator_robustness.py::TestValidateDailyMaxPower og
# ::TestValidateConsumption (kanonisk plassering).
