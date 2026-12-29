"""Historisk Store-format gjennom ekte HAs setup, lagring og reload."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations

from custom_components.stromkalkulator import const
from custom_components.stromkalkulator.const import DOMAIN
from custom_components.stromkalkulator.dso import DSO_LIST, TARIFFELT
from tests_ha._testpakke import MockConfigEntry, async_fire_time_changed


@pytest.mark.parametrize("gammel_dso_nokkel", [True, False], ids=["dso-til-entry", "entry-format-v1"])
async def test_gammel_store_bevarer_maaned_og_migrerer_en_gang(hass, freezer, gammel_dso_nokkel):
    """Ukjent råmåler forkastes; historisk energi og koståpning overlever."""
    freezer.move_to("2026-06-15T10:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set("sensor.migrering_effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.migrering_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    energy_attrs = {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
    hass.states.async_set("sensor.migrering_energi", "9000", energy_attrs)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "har_norgespris": True,
            "power_sensor": "sensor.migrering_effekt",
            "spot_price_sensor": "sensor.migrering_pris",
            "energy_sensor": "sensor.migrering_energi",
            "spotpris_inkl_mva": False,
        },
    )
    old_store = Store(hass, 1, f"{DOMAIN}_{'bkk' if gammel_dso_nokkel else entry.entry_id}")
    await old_store.async_save(
        {
            "current_month": 6,
            "current_date": "2026-06-15",
            "daily_max_power": {"2026-06-12": 4.5, "2026-06-13": 3.5, "2026-06-14": 2.5},
            "monthly_consumption": {"dag": 100.0, "natt": 50.0},
            "monthly_accumulated_cost_strom": 60.0,
            "monthly_accumulated_cost_energiledd": 45.0,
            "monthly_norgespris_compensation": 15.0,
            "previous_month_name": "Mai 2026",
            "previous_month_consumption": {"dag": 200.0, "natt": 80.0},
            "previous_month_top_3": {"2026-05-10": 4.0},
            "previous_month_cost": 321.0,
            "last_tpi_kwh": 123.0,
        }
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.data["current_month"] == "2026-06"
    assert coordinator.data["monthly_consumption_total_kwh"] == 150.0
    assert coordinator.data["monthly_consumption_dag_kwh"] == 100.0
    assert coordinator.data["monthly_consumption_natt_kwh"] == 50.0
    assert coordinator.data["previous_month_consumption_total_kwh"] == 280.0
    assert coordinator.data["previous_month_cost_kr"] is None
    assert coordinator.data["avregning_ufullstendig"] is True
    if gammel_dso_nokkel:
        assert await old_store.async_load() is None

    # The next scheduled observation saves through the integration's real
    # dirty-cycle path. Unloading saves too, see test_lagring_ved_avslutning.
    first_poll = datetime.fromisoformat("2026-06-15T10:01:00+00:00")
    freezer.move_to(first_poll)
    hass.states.async_set("sensor.migrering_energi", "9000.1", energy_attrs)
    async_fire_time_changed(hass, first_poll)
    await hass.async_block_till_done()
    assert coordinator.data["monthly_consumption_total_kwh"] == pytest.approx(150.1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    saved = await store.async_load()
    assert saved["current_month"] == "2026-06"
    assert saved["daily_max_power"]["2026-06-12"] == {"kw": 4.5, "hour": None}
    assert saved["previous_month_top_3"]["2026-05-10"] == {"kw": 4.0, "hour": None}
    # Bevar eldre kroner på disk selv om avtalen som ga beløpet er ukjent.
    assert saved["previous_month_cost"] == 321.0
    assert saved["avtalegrunnlag"]["2026-05"]["ukjent"]
    assert saved["monthly_energiledd_apning"] == 45.0
    assert saved["energi_baseline"]["schema_version"] == 2
    assert saved["energi_baseline"]["value_kwh"] == 9000.1
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data is not coordinator
    assert entry.runtime_data.data["monthly_consumption_total_kwh"] == pytest.approx(150.1)

    # A scheduled HA poll resumes only the new meter delta, never the old
    # untyped raw value, and never imports the old monthly totals twice.
    later = datetime.fromisoformat("2026-06-15T10:02:00+00:00")
    freezer.move_to(later)
    hass.states.async_set("sensor.migrering_energi", "9000.2", energy_attrs)
    async_fire_time_changed(hass, later)
    await hass.async_block_till_done()
    assert entry.runtime_data.data["monthly_consumption_total_kwh"] == pytest.approx(150.2)
    assert entry.runtime_data.data["previous_month_cost_kr"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    lagret = await store.async_load()
    assert lagret["previous_month_cost"] == 321.0
    assert lagret["monthly_energiledd_apning"] == 45.0


@pytest.mark.parametrize("lagret", [[1, 2, 3], {"current_month": ["feil"], "eksportbok": {"pris": []}}])
async def test_skadet_store_hindrer_ikke_ekte_ha_oppstart(hass, freezer, lagret):
    freezer.move_to("2026-06-15T10:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set("sensor.skadet_effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.skadet_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.skadet_effekt",
            "spot_price_sensor": "sensor.skadet_pris",
        },
    )
    await Store(hass, 1, f"{DOMAIN}_{entry.entry_id}").async_save(lagret)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.data["current_month"] == "2026-06"
    assert entry.runtime_data.data["monthly_export_kwh"] == 0
    assert await hass.config_entries.async_unload(entry.entry_id)


VERIFISERINGSFELT = (
    "previous_month_fastledd_metode",
    "previous_month_fastledd_grunnlag_kw",
    "previous_month_toppgrunnlag",
    "previous_month_sikringstrinn",
    "previous_month_satser",
    "previous_month_datakvalitet",
)


async def test_store_uten_verifiseringsgrunnlag_gir_none_og_arkiverer_ved_maanedsskiftet(
    hass, freezer, monkeypatch
):
    """En 1.19-fil har ikke grunnlaget. Neste månedsskifte arkiverer og lagrer det."""
    freezer.move_to("2026-06-30T21:40:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    energi = {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
    hass.states.async_set("sensor.grunnlag_effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.grunnlag_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    hass.states.async_set("sensor.grunnlag_energi", "9000", energi)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.grunnlag_effekt",
            "spot_price_sensor": "sensor.grunnlag_pris",
            "energy_sensor": "sensor.grunnlag_energi",
            "spotpris_inkl_mva": False,
        },
    )
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    await store.async_save(
        {
            "skjema_versjon": 3,
            "current_month": "2026-06",
            "current_date": "2026-06-30",
            "daily_max_power": {
                "2026-06-10": {"kw": 5.4, "hour": 18},
                "2026-06-21": {"kw": 6.6, "hour": 17},
                "2026-06-25": {"kw": 2.0, "hour": 12},
            },
            "monthly_consumption": {"dag": 100.0, "natt": 50.0},
            "previous_month_name": "mai 2026",
            "previous_month_top_3": {"2026-05-14": {"kw": 5.17, "hour": 12}},
            "previous_month_kapasitetsledd": 250,
            "previous_month_kapasitetstrinn": "2-5 kW",
        }
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    assert coordinator.data["previous_month_name"] == "mai 2026"
    for felt in VERIFISERINGSFELT:
        assert coordinator.data[felt] is None, felt

    flagg = ("previous_month_stromstotte_sats_kjent", "previous_month_avgifter_sats_kjent")
    # Eldre filer uten flagg følger den tilgjengelige årstabellen.
    assert all(coordinator.data[felt] is True for felt in flagg)
    juli = datetime.fromisoformat("2026-06-30T22:01:00+00:00")
    # Året mangler i tabellene under bokføringen, men er med igjen ved omstart.
    with monkeypatch.context() as m:
        for navn in ("_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR", "_NASJONALE_AVGIFTER_PER_AAR"):
            m.setattr(const, navn, {2025: getattr(const, navn)[2026]})
        freezer.move_to(juli)
        async_fire_time_changed(hass, juli)
        await hass.async_block_till_done()
    data = coordinator.data
    assert data["previous_month_name"] == "juni 2026"
    assert data["previous_month_fastledd_metode"] == "TRE_DØGNMAX_MND"
    assert data["previous_month_toppgrunnlag"] == [
        {"dato": "2026-06-21", "time": 17, "kw": 6.6},
        {"dato": "2026-06-10", "time": 18, "kw": 5.4},
        {"dato": "2026-06-25", "time": 12, "kw": 2.0},
    ]
    assert data["previous_month_fastledd_grunnlag_kw"] == pytest.approx(4.667, abs=0.001)
    assert data["previous_month_satser"]["tariffmodus"] == "catalog"
    assert data["previous_month_datakvalitet"]["timer_i_maaneden"] == 720

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    lagret = await store.async_load()
    for felt in VERIFISERINGSFELT:
        assert felt in lagret, felt
    assert all(lagret[felt] is False for felt in flagg)
    assert lagret["previous_month_toppgrunnlag"][0] == {"dato": "2026-06-21", "time": 17, "kw": 6.6}

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert all(entry.runtime_data.data[felt] is False for felt in flagg)
    for felt in VERIFISERINGSFELT:
        assert entry.runtime_data.data[felt] == data[felt], felt
    assert await hass.config_entries.async_unload(entry.entry_id)


# Skrevet av utgaven før fastleddet fikk tariffsegmenter: november 2026 er
# lukket for BKK med snapshot uten `segmenter`, og desember har så vidt
# begynt. Filen er laget med den utgavens egen coordinator.
LAGRING_FOER_SEGMENTER = (
    Path(__file__).parent.parent / "tests" / "fixtures" / "lagring_foer_fastleddsegmenter.json"
)


@pytest.fixture
def bkk_med_versjon_fra_november(monkeypatch):
    """BKK med en oppdiktet versjon fra 1. november 2026 med andre trinnpriser.

    Tallene er valgt for prøven og sier ingenting om hva BKK tar. Versjonen
    gjelder også for november, som alt er lukket i lagringsfilen.
    """
    bkk = DSO_LIST["bkk"]
    versjon = {
        **{felt: verdi for felt, verdi in bkk.items() if felt in TARIFFELT},
        "gyldig_fra": "2026-11-01",
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-12-01",
        "kapasitetstrinn": [(2, 1550), (5, 2500), (10, 4150), (float("inf"), 9999)],
    }
    monkeypatch.setitem(DSO_LIST, "bkk", {**bkk, "tariffversjoner": [versjon]})


async def test_lagring_fra_utgaven_foer_segmentene_leses_uten_tap(
    hass, freezer, bkk_med_versjon_fra_november
):
    """Bare nye nøkler kommer til, og den lukkede måneden regnes ikke om med katalogen.

    Ingen config-migrering: entryet står på samme versjon etter oppsettet.
    """
    freezer.move_to("2026-11-30T23:30:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    hass.states.async_set("sensor.segment_effekt", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.segment_pris", "0.8", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "har_norgespris": False,
            "power_sensor": "sensor.segment_effekt",
            "spot_price_sensor": "sensor.segment_pris",
            "spotpris_inkl_mva": False,
        },
    )
    original = json.loads(LAGRING_FOER_SEGMENTER.read_text(encoding="utf-8"))
    assert "segmenter" not in original["previous_month_fastledd_snapshot"]
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    await store.async_save(original)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.version == 6

    data = entry.runtime_data.data
    assert data["previous_month_name"] == "november 2026"
    assert data["previous_month_kapasitetsledd"] == 250
    assert data["previous_month_kapasitetstrinn"] == "2-5 kW"
    assert data["previous_month_fastledd_grunnlag_bekreftet"] is True
    # Desember regnes med versjonen. Ingen topper ennå gir laveste trinn.
    assert data["kapasitetsledd"] == 1550

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    lagret = await store.async_load()
    assert set(original) <= set(lagret)
    for nokkel, verdi in original.items():
        if nokkel.startswith("previous_month_"):
            assert lagret[nokkel] == verdi, nokkel
    assert lagret["previous_month_fastledd_snapshot"] == original["previous_month_fastledd_snapshot"]


@pytest.mark.parametrize("minutter", [1, 6])
async def test_reload_rundt_timeskifte_bevarer_toppens_dato_og_time(hass, freezer, minutter):
    """En lukket 7 kWh-time skal flytte topplisten, men aldri telles to ganger."""
    from datetime import timedelta

    from tests_ha.test_to_entries import _energi, _last

    freezer.move_to("2026-06-15T09:00:00+02:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "maaler", 100)
    freezer.tick(timedelta(minutes=55))
    _energi(hass, "maaler", 107)
    await entry.runtime_data.async_refresh()
    assert await hass.config_entries.async_unload(entry.entry_id)
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    lagret = await store.async_load()
    lagret["daily_max_power"] = {
        "2026-06-02": {"kw": 6.4, "hour": 17},
        "2026-06-05": {"kw": 5.1, "hour": 8},
        "2026-06-09": {"kw": 4.75, "hour": 19},
    }
    await store.async_save(lagret)
    freezer.tick(timedelta(minutes=minutter))
    assert await hass.config_entries.async_setup(entry.entry_id)
    for _ in range(2):
        await hass.async_block_till_done()
        data = entry.runtime_data.data
        assert data["monthly_consumption_total_kwh"] == 7
        topper = [(dato, topp.hour, topp.kw) for dato, topp in data["top_3_days"].items()]
        forventet = [("2026-06-02", 17, 6.4), ("2026-06-05", 8, 5.1), ("2026-06-09", 19, 4.75)]
        if minutter == 6:
            forventet = [("2026-06-15", 9, 7.0), *forventet[:2]]
        assert topper == forventet
        assert await hass.config_entries.async_reload(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_migrering_beholder_dso_ved_taus_skrivefeil(hass, monkeypatch):
    """HA Store kan returnere fra async_save uten at den nye filen finnes."""
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from custom_components.stromkalkulator.coordinator import NettleieCoordinator

    entry = MockConfigEntry(domain=DOMAIN, version=6, data={"tso": "bkk", "tariffmodus": "catalog"})
    gammel = Store(hass, 1, f"{DOMAIN}_bkk")
    data = {"monthly_consumption": {"dag": 100.0, "natt": 50.0}}
    await gammel.async_save(data)
    coordinator = NettleieCoordinator(hass, entry)

    async def skrivefeil(store, verdi):
        assert store.key == f"{DOMAIN}_{entry.entry_id}"
        assert verdi == data

    with monkeypatch.context() as m:
        m.setattr(Store, "async_save", skrivefeil)
        with pytest.raises(UpdateFailed) as feil:
            await coordinator._load_stored_data()
    assert feil.value.translation_domain == DOMAIN
    nokkel = f"component.{DOMAIN}.exceptions.{feil.value.translation_key}.message"
    tekster = [
        (await async_get_translations(hass, sprak, "exceptions", {DOMAIN}))[nokkel] for sprak in ("nb", "en")
    ]
    assert len(set(tekster)) == 2
    assert await gammel.async_load() == data
    assert await coordinator._store.async_load() is None

    await coordinator._load_stored_data()
    assert await coordinator._store.async_load() == data
    assert await Store(hass, 1, f"{DOMAIN}_bkk").async_load() is None
