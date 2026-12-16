"""Tests for sensor class definitions and behavior.

Verifies that all sensor classes have correct device_class, state_class,
unit_of_measurement, and that native_value reads the correct key from
coordinator.data. Also tests extra_state_attributes where applicable.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from stromkalkulator.const import STROMSTOTTE_LEVEL
from stromkalkulator.sensor import (
    AkkumulertKostnadSensor,
    ElectricityCompanyTotalSensor,
    EnergileddDagSensor,
    EnergileddNattSensor,
    EnergileddSensor,
    EnovaavgiftSensor,
    ForbruksavgiftSensor,
    ForrigeMaanedForbrukDagSensor,
    ForrigeMaanedNorgesprisKompensasjonSensor,
    ForrigeMaanedToppforbrukSensor,
    KapasitetstrinnSensor,
    MaanedligForbrukDagSensor,
    MaanedligForbrukNattSensor,
    MaanedligForbrukTotalSensor,
    MaanedligNettleieSensor,
    MaanedligNettokostnadSensor,
    MaanedligNorgesprisDifferanseSensor,
    MaanedligTotalSensor,
    MaksForbrukSensor,
    MarginNesteTrinnSensor,
    OffentligeAvgifterSensor,
    PrisforskjellNorgesprisSensor,
    SpotprisEtterStotteSensor,
    StromprisNorgesprisSensor,
    StromprisPerKwhEtterStotteSensor,
    StromprisPerKwhSensor,
    StromstotteGjenstaaendeSensor,
    StromstotteSensor,
    TariffSensor,
    TotalPriceSensor,
    TotalPrisEtterStotteSensor,
    TotalPrisInklAvgifterSensor,
    TotalPrisNorgesprisSensor,
)

from tests.vakter import ganget_med

# --- Fixtures ---


@pytest.mark.parametrize("ukjent", [False, True])
@pytest.mark.parametrize("prisdekning", [False, True])
def test_nettokostnad_krever_kjent_fastledd_og_viser_eksportdekning(ukjent, prisdekning):
    coordinator = MagicMock()
    coordinator.data = {
        "monthly_net_cost_kr": -0.07,
        "monthly_cost_kr": 0.33,
        "monthly_export_revenue_kr": 0.4,
        "monthly_export_kwh_uten_pris": 0 if prisdekning else 0.1,
        "fastledd_ukjent": ukjent,
        "monthly_export_price_complete": prisdekning,
    }
    entry = MagicMock()
    entry.entry_id = "bolig"
    entry.data = {"tso": "egendefinert"}
    sensor = MaanedligNettokostnadSensor(coordinator, entry)
    # Prisgapet i eksporten gjør ikke nettokostnaden ukjent: den er kjent
    # delsum, og dekningen står i attributtene.
    assert sensor.native_value == (None if ukjent else -0.07)
    attrs = sensor.extra_state_attributes
    assert bool(attrs.get("fastledd_ukjent")) is ukjent
    assert attrs["eksportinntekt_kr"] == 0.4
    assert attrs["eksport_kwh_uten_pris"] == (0 if prisdekning else 0.1)
    assert attrs["eksport_prisdekning_fullstendig"] is prisdekning


SAMPLE_DATA = {
    "energiledd": 0.4613,
    "energiledd_dag": 0.4613,
    "energiledd_natt": 0.2329,
    "kapasitetsledd": 415,
    "kapasitetstrinn_nummer": 3,
    "kapasitetstrinn_intervall": "5-10 kW",
    "kapasitetsledd_per_kwh": 0.0576,
    "spot_price": 1.20,
    "stromstotte": 0.2138,
    "spotpris_etter_stotte": 0.9862,
    "norgespris": 0.50,
    "norgespris_stromstotte": 0,
    "strompris_norgespris": 0.50,
    "total_pris_norgespris": 1.0189,
    "kroner_spart_per_kwh": 0.25,
    "total_price": 1.5051,
    "total_price_uten_stotte": 1.7189,
    "total_price_inkl_avgifter": 1.8205,
    "strompris_per_kwh": 1.6613,
    "strompris_per_kwh_etter_stotte": 1.4475,
    "forbruksavgift_inkl_mva": 0.0891,
    "enova_inkl_mva": 0.0125,
    "offentlige_avgifter": 0.1016,
    "electricity_company_price": 0.85,
    "electricity_company_total": 1.3689,
    "current_power_kw": 7.50,
    "avg_top_3_kw": 8.33,
    "top_3_days": {
        "2026-04-01": SimpleNamespace(kw=10.0, hour=16),
        "2026-04-02": SimpleNamespace(kw=8.0, hour=8),
        "2026-04-03": SimpleNamespace(kw=7.0, hour=20),
    },
    "is_day_rate": True,
    "dso": "BKK",
    "har_norgespris": False,
    "avgiftssone": "standard",
    "monthly_consumption_dag_kwh": 250.5,
    "monthly_consumption_natt_kwh": 150.3,
    "monthly_consumption_total_kwh": 400.8,
    "previous_month_consumption_dag_kwh": 300.0,
    "previous_month_consumption_natt_kwh": 200.0,
    "previous_month_consumption_total_kwh": 500.0,
    "previous_month_top_3": {
        "2026-03-01": SimpleNamespace(kw=12.0, hour=16),
        "2026-03-10": SimpleNamespace(kw=10.0, hour=8),
        "2026-03-20": SimpleNamespace(kw=8.0, hour=20),
    },
    "previous_month_avg_top_3_kw": 10.0,
    "previous_month_name": "mars 2026",
    "stromstotte_tak_naadd": False,
    "stromstotte_gjenstaaende_kwh": 4599.2,
    "margin_neste_trinn_kw": 1.67,
    "naavarende_trinn_pris": 475,
    "neste_trinn_pris": 600,
    "kwh_uten_pris": 1.5,
    "kwh_delvis_pris": 0.25,
    "kapasitet_varsel": True,
    "monthly_norgespris_diff_kr": 12.50,
}


def test_ukjent_norgespris_vises_uten_a_gjenbruke_fjorarets_sats(mock_coordinator, mock_entry):
    mock_coordinator.data.update(
        norgespris=None,
        kroner_spart_per_kwh=None,
        monthly_norgespris_diff_kr=0.0,
        norgespris_sats_kjent=False,
    )
    direkte = PrisforskjellNorgesprisSensor(mock_coordinator, mock_entry)
    maaned = MaanedligNorgesprisDifferanseSensor(mock_coordinator, mock_entry)
    assert direkte.native_value is None
    assert direkte.extra_state_attributes["note"] == "Vedtatt Norgespris mangler for perioden"
    assert maaned.native_value is None


def test_akkumulert_kostnad_skjuler_delbelop_med_ukjent_norgespris(mock_coordinator, mock_entry):
    mock_coordinator.data.update(
        current_month="2027-01",
        monthly_accumulated_cost_kr=20.0,
        monthly_accumulated_cost_strom_kr=2.0,
        monthly_net_cost_kr=15.0,
        kwh_uten_norgespris_sats=30.0,
        norgespris_sats_kjent=False,
        norgespris_januargrunnlag={"mangler_timer": 5},
    )
    for sensorklasse, kraftfelt in (
        (AkkumulertKostnadSensor, "strompris_kr"),
        (MaanedligNettokostnadSensor, "forbrukskostnad_kr"),
    ):
        sensor = sensorklasse(mock_coordinator, mock_entry)
        assert sensor.native_value is None
        assert sensor.extra_state_attributes[kraftfelt] is None
        assert sensor.extra_state_attributes["kwh_uten_norgespris_sats"] == 30.0
        assert sensor.extra_state_attributes["norgespris_januargrunnlag"]["mangler_timer"] == 5


def test_forrige_maaned_bruker_egen_satsdekning(mock_coordinator, mock_entry):
    mock_coordinator.data.update(
        current_month="2027-01",
        norgespris_sats_kjent=False,
        previous_month_norgespris_sats_kjent=True,
        previous_month_norgespris_compensation_kr=-21.0,
        norgespris_januargrunnlag={"mangler_timer": 5},
    )
    sensor = ForrigeMaanedNorgesprisKompensasjonSensor(mock_coordinator, mock_entry)
    assert sensor.native_value == -21.0
    assert sensor.extra_state_attributes["norgespris_sats_kjent"] is True
    assert "norgespris_januargrunnlag" not in sensor.extra_state_attributes


@pytest.fixture
def mock_coordinator():
    """Create a mock coordinator with sample data."""
    coordinator = MagicMock()
    coordinator.data = SAMPLE_DATA.copy()
    coordinator.kapasitetstrinn = [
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
    return coordinator


@pytest.fixture
def mock_entry():
    """Create a mock config entry."""
    entry = MagicMock()
    entry.entry_id = "test_entry_123"
    entry.data = {
        "tso": "bkk",
        "avgiftssone": "standard",
    }
    return entry


# --- Test sensor native_value reads correct key ---


class TestSensorNoneWhenNoData:
    """Sensors should return None when coordinator.data is None/empty."""

    @pytest.mark.parametrize(
        "sensor_class",
        [
            EnergileddSensor,
            KapasitetstrinnSensor,
            MarginNesteTrinnSensor,
            TotalPriceSensor,
            StromstotteSensor,
            SpotprisEtterStotteSensor,
            TotalPrisEtterStotteSensor,
            TotalPrisInklAvgifterSensor,
            TotalPrisNorgesprisSensor,
            StromprisNorgesprisSensor,
            PrisforskjellNorgesprisSensor,
            TariffSensor,
            StromprisPerKwhSensor,
            StromprisPerKwhEtterStotteSensor,
            StromstotteGjenstaaendeSensor,
            ElectricityCompanyTotalSensor,
        ],
    )
    def test_returns_none_without_data(self, sensor_class, mock_entry):
        coordinator = MagicMock()
        coordinator.data = None
        sensor = sensor_class(coordinator, mock_entry)
        assert sensor.native_value is None


class TestSensorAttributes:
    """Verify extra_state_attributes contain expected keys."""

    def test_energiledd_attributes(self, mock_coordinator, mock_entry):
        sensor = EnergileddSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert attrs is not None
        assert "is_day_rate" in attrs
        assert "rate_type" in attrs
        assert "energiledd_dag" in attrs
        assert "energiledd_natt" in attrs
        assert "dso" in attrs

    def test_kapasitetstrinn_attributes(self, mock_coordinator, mock_entry):
        sensor = KapasitetstrinnSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert attrs is not None
        assert "trinn" in attrs
        assert "intervall" in attrs
        assert "gjennomsnitt_kw" in attrs
        assert "current_power_kw" in attrs

    def test_kapasitetstrinn_has_top_3_dates(self, mock_coordinator, mock_entry):
        """Top 3 dates should be in attributes."""
        sensor = KapasitetstrinnSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "maks_1_dato" in attrs
        assert "maks_1_kw" in attrs

    def test_margin_neste_trinn_attributes(self, mock_coordinator, mock_entry):
        sensor = MarginNesteTrinnSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert attrs["naavarende_trinn_pris"] == 475
        assert "neste_trinn_pris" in attrs

    def test_stromstotte_attributes(self, mock_coordinator, mock_entry):
        sensor = StromstotteSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert attrs["terskel"] == STROMSTOTTE_LEVEL
        assert attrs["dekningsgrad"] == "90%"

    def test_total_pris_inkl_avgifter_attributes(self, mock_coordinator, mock_entry):
        sensor = TotalPrisInklAvgifterSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "forbruksavgift_inkl_mva" in attrs
        assert "enova_inkl_mva" in attrs
        assert "offentlige_avgifter" in attrs

    def test_tariff_attributes(self, mock_coordinator, mock_entry):
        sensor = TariffSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "dag_periode" in attrs
        assert "natt_periode" in attrs

    def test_maks_forbruk_attributes(self, mock_coordinator, mock_entry):
        sensor = MaksForbrukSensor(mock_coordinator, mock_entry, 1)
        attrs = sensor.extra_state_attributes
        assert "dato" in attrs

    def test_monthly_total_attributes(self, mock_coordinator, mock_entry):
        sensor = MaanedligForbrukTotalSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "dag_kwh" in attrs
        assert "natt_kwh" in attrs

    def test_forrige_maaned_forbruk_attributes(self, mock_coordinator, mock_entry):
        sensor = ForrigeMaanedForbrukDagSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert attrs is not None
        assert "maaned" in attrs

    def test_forrige_maaned_toppforbruk_attributes(self, mock_coordinator, mock_entry):
        sensor = ForrigeMaanedToppforbrukSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "maaned" in attrs
        assert "topp_1_dato" in attrs
        assert "topp_1_kw" in attrs

    def test_norgespris_diff_attributes(self, mock_coordinator, mock_entry):
        sensor = MaanedligNorgesprisDifferanseSensor(mock_coordinator, mock_entry)
        attrs = sensor.extra_state_attributes
        assert "sammenligner_med" in attrs
        assert attrs["kwh_uten_pris"] == 1.5
        assert attrs["kwh_delvis_pris"] == 0.25

    def test_attributes_none_when_no_data(self, mock_entry):
        coordinator = MagicMock()
        coordinator.data = None
        sensor = EnergileddSensor(coordinator, mock_entry)
        assert sensor.extra_state_attributes is None


class TestSensorUniqueId:
    """Verify unique_id uses entry_id."""

    def test_unique_id_contains_entry_id(self, mock_coordinator, mock_entry):
        sensor = EnergileddSensor(mock_coordinator, mock_entry)
        assert "test_entry_123" in sensor._attr_unique_id

    def test_unique_ids_differ_per_sensor_type(self, mock_coordinator, mock_entry):
        s1 = EnergileddSensor(mock_coordinator, mock_entry)
        s2 = KapasitetstrinnSensor(mock_coordinator, mock_entry)
        assert s1._attr_unique_id != s2._attr_unique_id


class TestSensorDeviceClassAndUnit:
    """Verify sensors have correct device class, state class and unit."""

    @pytest.mark.parametrize(
        "sensor_class,expected_unit",
        [
            (EnergileddSensor, "NOK/kWh"),
            (KapasitetstrinnSensor, "kr/mnd"),
            (TotalPriceSensor, "NOK/kWh"),
            (StromstotteSensor, "NOK/kWh"),
            (SpotprisEtterStotteSensor, "NOK/kWh"),
            (TotalPrisEtterStotteSensor, "NOK/kWh"),
            (TotalPrisInklAvgifterSensor, "NOK/kWh"),
            (TotalPrisNorgesprisSensor, "NOK/kWh"),
            (StromprisNorgesprisSensor, "NOK/kWh"),
            (PrisforskjellNorgesprisSensor, "NOK/kWh"),
            (StromprisPerKwhSensor, "NOK/kWh"),
            (StromprisPerKwhEtterStotteSensor, "NOK/kWh"),
            (ElectricityCompanyTotalSensor, "NOK/kWh"),
            (MarginNesteTrinnSensor, "kW"),
            (StromstotteGjenstaaendeSensor, "kWh"),
            (MaanedligForbrukDagSensor, "kWh"),
            (MaanedligForbrukNattSensor, "kWh"),
            (MaanedligForbrukTotalSensor, "kWh"),
            (MaanedligNettleieSensor, "NOK"),
            (MaanedligTotalSensor, "NOK"),
        ],
    )
    def test_unit_of_measurement(self, sensor_class, expected_unit, mock_coordinator, mock_entry):
        sensor = sensor_class(mock_coordinator, mock_entry)
        assert sensor._attr_native_unit_of_measurement == expected_unit

    # NOK/kWh og kr/mnd er per-enhet-satser, ikke pengebeløp. HA reserverer
    # MONETARY for ISO 4217-beløp og holder MONETARY-sensorer utenfor
    # measurement-statistikken. Satsene skal derfor ikke ha device_class, men
    # state_class MEASUREMENT så de fortsatt får statistikk (min/snitt/maks).
    @pytest.mark.parametrize(
        "sensor_class",
        [
            EnergileddSensor,
            EnergileddDagSensor,
            EnergileddNattSensor,
            KapasitetstrinnSensor,
            OffentligeAvgifterSensor,
            ForbruksavgiftSensor,
            EnovaavgiftSensor,
            TotalPriceSensor,
            ElectricityCompanyTotalSensor,
            StromprisPerKwhSensor,
            StromprisPerKwhEtterStotteSensor,
            StromstotteSensor,
            SpotprisEtterStotteSensor,
            TotalPrisEtterStotteSensor,
            TotalPrisInklAvgifterSensor,
            TotalPrisNorgesprisSensor,
            StromprisNorgesprisSensor,
            PrisforskjellNorgesprisSensor,
        ],
    )
    def test_rate_sensors_are_measurement_not_monetary(self, sensor_class, mock_coordinator, mock_entry):
        sensor = sensor_class(mock_coordinator, mock_entry)
        assert getattr(sensor, "_attr_device_class", None) is None
        assert sensor._attr_state_class == "measurement"

    # Faktiske kronebeløp (månedskostnader, differanser, inntekter) er ekte
    # pengeverdier med MONETARY device_class og enhet "NOK" (ISO 4217). Satser
    # hører ikke hjemme her, se docs/domain-rules.md.
    @pytest.mark.parametrize(
        "sensor_class",
        [
            MaanedligNettleieSensor,
            MaanedligTotalSensor,
            MaanedligNorgesprisDifferanseSensor,
        ],
    )
    def test_amount_sensors_stay_monetary(self, sensor_class, mock_coordinator, mock_entry):
        sensor = sensor_class(mock_coordinator, mock_entry)
        assert sensor._attr_device_class == "monetary"
        assert sensor._attr_native_unit_of_measurement == "NOK"


class TestEnumStateSensors:
    """Tariff-sensoren bruker ENUM device_class med definerte options.

    Strømstøtte-aktiv og Norgespris-aktiv var tidligere tekst-sensorer med
    "Ja"/"Nei" (kunne ikke være ENUM fordi hassfest krever [a-z0-9-_]+ og
    "Ja"/"Nei" er ugyldige). De er nå binary_sensor-entiteter, se
    tests/test_binary_sensor.py.
    """

    def test_tariff_enum_device_class_and_options(self, mock_coordinator, mock_entry):
        sensor = TariffSensor(mock_coordinator, mock_entry)
        assert sensor._attr_device_class == "enum"
        assert sensor._attr_options == ["dag", "natt"]
        assert getattr(sensor, "_attr_native_unit_of_measurement", None) is None
        assert getattr(sensor, "_attr_state_class", None) is None

    def test_tariff_native_value_is_a_declared_option(self, mock_coordinator, mock_entry):
        sensor = TariffSensor(mock_coordinator, mock_entry)
        assert sensor.native_value in sensor._attr_options


class TestHandleCoordinatorUpdateDedup:
    """_handle_coordinator_update skriver kun state når noe faktisk endret seg."""

    @staticmethod
    def _parent_of_base(sensor):
        """Klassen super()._handle_coordinator_update peker på (mocked CoordinatorEntity).

        Utledes fra selve instansen for å være robust mot modul-reload i suiten:
        NettleieBaseSensor er mro[1], og super-kallet treffer mro[2].
        """
        return type(sensor).__mro__[2]

    def test_dedups_unchanged_and_writes_on_change(self, mock_entry, monkeypatch):
        coordinator = MagicMock()
        coordinator.data = {"energiledd": 0.5}
        sensor = EnergileddSensor(coordinator, mock_entry)

        writes: list[int] = []
        monkeypatch.setattr(
            self._parent_of_base(sensor),
            "_handle_coordinator_update",
            lambda self: writes.append(1),
            raising=False,
        )
        # available finnes ikke i test-stubben; sett den som instans-attributt.
        sensor.available = True

        sensor._handle_coordinator_update()
        assert len(writes) == 1  # første refresh skriver

        sensor._handle_coordinator_update()
        assert len(writes) == 1  # uendret verdi -> ingen ny skriv

        coordinator.data = {"energiledd": 0.9}
        sensor._handle_coordinator_update()
        assert len(writes) == 2  # endret verdi -> ny skriv

    def test_write_when_availability_changes(self, mock_entry, monkeypatch):
        coordinator = MagicMock()
        coordinator.data = {"energiledd": 0.5}
        sensor = EnergileddSensor(coordinator, mock_entry)

        writes: list[int] = []
        monkeypatch.setattr(
            self._parent_of_base(sensor),
            "_handle_coordinator_update",
            lambda self: writes.append(1),
            raising=False,
        )

        sensor.available = True
        sensor._handle_coordinator_update()
        assert len(writes) == 1

        # Kun tilgjengeligheten endres; verdi/attributter er like -> skal skrive.
        sensor.available = False
        sensor._handle_coordinator_update()
        assert len(writes) == 2


class TestFastleddUkjent:
    """Egendefinert uten trinntabell: ukjent fastledd forplanter seg ærlig.

    Kontrakt §9. Sensorene som bygger på et månedsbeløp blir Ukjent, de som
    regner per kWh regnes uten fastledd og sier fra i et attributt, og resten
    er uberørt. Se test_egendefinert_fastledd.py for coordinatoren.
    """

    @pytest.fixture
    def ukjent_coordinator(self, mock_coordinator):
        mock_coordinator.data = {
            **SAMPLE_DATA,
            "fastledd_ukjent": True,
            "kapasitetsledd": 0,
            "kapasitetstrinn_nummer": None,
            "kapasitetstrinn_intervall": "fastledd ukjent",
            "kapasitetsledd_per_kwh": 0.0,
            "margin_neste_trinn_kw": 0.0,
        }
        mock_coordinator.kapasitetstrinn = []
        return mock_coordinator

    @pytest.mark.parametrize(
        "sensor_class",
        [KapasitetstrinnSensor, MarginNesteTrinnSensor],
    )
    def test_trinnsensorer_er_ukjent(self, sensor_class, ukjent_coordinator, mock_entry):
        sensor = sensor_class(ukjent_coordinator, mock_entry)
        assert sensor.native_value is None

    def test_kapasitetstrinn_sier_fra_i_attributt(self, ukjent_coordinator, mock_entry):
        sensor = KapasitetstrinnSensor(ukjent_coordinator, mock_entry)
        assert sensor.extra_state_attributes["fastledd_ukjent"] is True

    @pytest.mark.parametrize(
        "sensor_class",
        [
            StromprisPerKwhSensor,
            TotalPriceSensor,
            TotalPrisEtterStotteSensor,
            TotalPrisInklAvgifterSensor,
            TotalPrisNorgesprisSensor,
            StromprisNorgesprisSensor,
            ElectricityCompanyTotalSensor,
        ],
    )
    def test_prissensorer_har_tall_og_flagg(self, sensor_class, ukjent_coordinator, mock_entry):
        """Per-kWh-prisene regnes uten fastledd, men skjuler ikke at de gjør det."""
        sensor = sensor_class(ukjent_coordinator, mock_entry)
        assert sensor.native_value is not None
        assert sensor.extra_state_attributes["fastledd_ukjent"] is True

    @pytest.mark.parametrize(
        "sensor_class",
        [
            EnergileddSensor,
            EnergileddDagSensor,
            EnergileddNattSensor,
            StromstotteSensor,
            OffentligeAvgifterSensor,
            MaanedligForbrukTotalSensor,
            TariffSensor,
        ],
    )
    def test_uavhengige_sensorer_er_uberoert(self, sensor_class, ukjent_coordinator, mock_entry):
        sensor = sensor_class(ukjent_coordinator, mock_entry)
        assert sensor.native_value is not None
        attrs = sensor.extra_state_attributes or {}
        assert "fastledd_ukjent" not in attrs

    @pytest.mark.parametrize(
        "sensor_class",
        [KapasitetstrinnSensor, MarginNesteTrinnSensor, TotalPriceSensor, StromprisPerKwhSensor],
    )
    def test_kjent_fastledd_gir_ingen_flagg(self, sensor_class, mock_coordinator, mock_entry):
        """Motsatt retning: et vanlig oppsett skal ikke se noe av dette."""
        sensor = sensor_class(mock_coordinator, mock_entry)
        assert sensor.native_value is not None
        assert "fastledd_ukjent" not in (sensor.extra_state_attributes or {})


# ---------------------------------------------------------------------------
# Vakt: månedssensorene regner ikke lenger selv (L3c)
# ---------------------------------------------------------------------------

#: Satser og forbrukstall i data-dicten som hører til inneværende måned. De er
#: riktige å vise, og gale å gange med hverandre: gjør sensoren det, har vi to
#: sannheter om samme krone, en i kostnadskjernen og en her.
MAANEDENS_SATSER_OG_FORBRUK = (
    "energiledd_dag",
    "energiledd_natt",
    "stromstotte",
    "stromstotte_per_kwh",
    "forbruksavgift_inkl",
    "forbruksavgift_inkl_mva",
    "enova_inkl",
    "enova_inkl_mva",
    "kapasitetsledd",
    "monthly_consumption_dag_kwh",
    "monthly_consumption_natt_kwh",
    "monthly_consumption_total_kwh",
    "previous_month_consumption_dag_kwh",
    "previous_month_consumption_natt_kwh",
    "previous_month_consumption_total_kwh",
    "previous_month_energiledd_dag",
    "previous_month_energiledd_natt",
)

#: Sensoren skrevet i seks stiler som alle regner kroner selv. De tre første
#: gikk grønt gjennom den tekstbaserte utgaven av vakten, den øverste er stilen
#: sensor.py faktisk er skrevet i. De står her for at mutasjonsprøven skal være
#: ærlig neste gang noen rører skanneren.
SKRIVEMAATER_SOM_SKAL_FELLES = (
    'kr = _tall(data, "monthly_consumption_dag_kwh") * _tall(data, "energiledd_dag")',
    'kr = data.get("monthly_consumption_total_kwh", 0) * data.get("stromstotte", 0)',
    "kr = total_kwh * stromstotte_per_kwh",
    "kr = dag_kwh * energiledd_dag",
    "kr = energiledd_natt * natt_kwh",
    "kr = kwh * self.energiledd_dag",
)


class TestSensorerRegnerIkkeSelv:
    """sensor.py leser bokførte kroner. Den lager dem ikke."""

    @staticmethod
    def _kilde() -> str:
        from pathlib import Path

        sti = Path(__file__).resolve().parent.parent / "custom_components" / "stromkalkulator" / "sensor.py"
        return sti.read_text(encoding="utf-8")

    @classmethod
    def _treff(cls, kilde: str) -> list[str]:
        return ganget_med(kilde, MAANEDENS_SATSER_OG_FORBRUK)

    def test_ingen_maanedssats_ganges_med_noe(self):
        assert self._treff(self._kilde()) == []

    @pytest.mark.parametrize("skrivemaate", SKRIVEMAATER_SOM_SKAL_FELLES)
    def test_vakten_feller_alle_skrivemaater(self, skrivemaate):
        """Mutasjonsprøven: hver stil sensoren kan skrives i skal bli rød."""
        assert self._treff(skrivemaate)

    def test_arkivsensoren_regner_heller_ikke_selv(self):
        assert self._treff('kr = kwh * _tall(data, "previous_month_energiledd_dag")')

    def test_visning_uten_ganging_gaar_fri(self):
        """Å lese en sats og vise den er greit. Det er gangingen som er feilen."""
        assert not self._treff('sats = _tall(data, "energiledd_dag")')

    def test_hjelperen_som_ganget_satser_er_borte(self):
        import stromkalkulator.sensor as sensor_mod

        assert not hasattr(sensor_mod, "_beregn_nettleie")


class TestEnergileddReverseCalculation:
    """Verify the eks_avgifter_mva reverse calculation in attributes."""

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
