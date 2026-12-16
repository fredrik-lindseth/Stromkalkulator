"""Fakturakontroll med Elhub og endelige kvarterpriser for BKK i juni 2026."""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from homeassistant.helpers.storage import Store
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.stromkalkulator import panel
from custom_components.stromkalkulator.const import DOMAIN
from tests_ha.test_konfig import _frontend_forhaandsutfylling
from tests_ha.test_panel import med_frontend as med_frontend
from tests_ha.test_to_entries import _energi, _last

START = datetime(2026, 5, 31, 22, tzinfo=UTC)


async def registrer(hass, entry, start="2026-06-01T00:00:00"):
    """Samme avtalestart hver gang. Gå gjennom HAs innstillingsskjema."""
    options = hass.config_entries.options
    flow = await options.async_init(entry.entry_id)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg["norgespris_startvalg"] = "velg_tid"
    svar = await options.async_configure(flow["flow_id"], user_input=valg)
    assert svar["step_id"] == "norgespris_start"
    svar = await options.async_configure(flow["flow_id"], user_input={"norgespris_fra": start})
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()


def les(kilde):
    fil = Path("tests/fixtures") / f"{kilde}_juni_2026.json"
    return json.loads(fil.read_text(), parse_float=Decimal)["hours"]


@pytest.mark.parametrize(("registrering", "sen_maaler"), [(0, False), (360, False), (720, False), (0, True)])
async def test_juni(hass, med_frontend, freezer, registrering, sen_maaler, caplog):
    caplog.set_level(logging.ERROR)
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    teller = Decimal(100)
    komp = Decimal(0)
    timer = list(zip(les("elhub"), les("final_pris"), strict=True))
    assert len(timer) == 720
    for n, (energi, pris) in enumerate(timer):
        assert energi["start_local"] == pris["start_local"]
        time = START + timedelta(hours=n)
        assert time == datetime.fromisoformat(energi["start_local"])
        if n == registrering:
            await registrer(hass, entry)
        assert len(pris["kvarter"]) == 4
        for j, verdi in enumerate(pris["kvarter"]):
            freezer.move_to(time + timedelta(minutes=j * 15 + 2))
            hass.states.async_set("sensor.bolig_spot", str(verdi), {"unit_of_measurement": "NOK/kWh"})
            await entry.runtime_data.async_refresh()
        kwh = energi["kwh"]
        komp += kwh * (Decimal("0.50") - sum(pris["kvarter"]) * Decimal("1.25") / 4)
        if n == 719 and sen_maaler:
            # Bare en tidel av siste times forbruk er registrert 23.48.
            freezer.move_to(time + timedelta(minutes=48))
            _energi(hass, "bolig", float(teller + kwh / 10))
            await entry.runtime_data.async_refresh()
        teller += kwh
        freezer.move_to(time + timedelta(hours=1))
        if n != 719 or not sen_maaler:
            _energi(hass, "bolig", float(teller))
        await entry.runtime_data.async_refresh()
    if registrering == 720:
        await registrer(hass, entry)
        # Ny oppstart med uendret avtale må ikke føre korreksjonen to ganger.
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
    foer = panel._anlegg(entry)
    if sen_maaler:
        # Tolv av fjorten minutter i tellerdeltaet hører til juni.
        freezer.move_to(START + timedelta(hours=720, minutes=2))
        _energi(hass, "bolig", float(teller + kwh * Decimal("0.9") / 6))
        await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert data["previous_month_consumption_total_kwh"] == float(teller - 100) == 1033.628
    assert data["forrige_dekning"]["bokforte_intervaller"] == 720
    if sen_maaler:
        assert foer["forrige_kompensasjon_status"] != "komplett"
        assert foer["forrige_dekning"]["sluttmaaling"] is False
    assert data["forrige_dekning"]["sluttmaaling"] is True
    assert data["forrige_kompensasjon_status"] == "komplett"
    assert data["forrige_kompensasjon"] == pytest.approx(float(komp), abs=0.005)
    assert data["forrige_ledd"]["stromstotte_kr"] == 0
    assert data["forrige_nettleie"] == pytest.approx(625.59, abs=0.011)


async def test_aapen_time_uten_spot(hass, med_frontend, freezer):
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.tick(timedelta(minutes=30))
    _energi(hass, "bolig", 105)
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert data["lukket_uten_pris"] == 0
    assert data["kwh_uten_pris"] == 5
    assert not data["komplett"]
    assert data["kostnad"] is data["kraftkostnad"] is data["daily_cost_kr"] is data["estimat"] is None


@pytest.mark.parametrize("minutt", [0, 60, 90])
async def test_bytte_midten(hass, med_frontend, freezer, minutt):
    start = datetime(2026, 6, 30, 20, tzinfo=UTC)
    freezer.move_to(start)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    for n in range(121):
        freezer.move_to(start + timedelta(minutes=n))
        if n and n % 30 == 0:
            _energi(hass, "bolig", 100 + n / 6)
        await entry.runtime_data.async_refresh()
        if n == minutt:
            await registrer(hass, entry, "2026-06-30T23:00:00")
        if n == 119:
            aktiv = panel._anlegg(entry)
    arkiv = panel._anlegg(entry)
    komp = entry.runtime_data.data["previous_month_norgespris_compensation_kr"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert aktiv["byttet_i_maaneden"]
    assert aktiv["kraftkostnad"] == pytest.approx(12.66, abs=0.01)
    assert arkiv["forrige_kompensasjon_status"] == "avtalebytte"
    assert arkiv["forrige_kompensasjon"] is None
    # Første 10 kWh får bare strømstøtte. Neste 10 får bare Norgespris.
    stotte = 10 * (1.20 - 0.77) * 1.25 * 0.90
    assert komp == pytest.approx(10 * (0.50 - 1.20 * 1.25))
    assert arkiv["forrige_ledd"]["stromstotte_kr"] == pytest.approx(stotte, abs=0.005)


async def test_etterregistrert_besparelse_og_avbestilling(hass, med_frontend, freezer):
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    for n in range(1, 49):
        freezer.move_to(START + timedelta(minutes=15 * n - 2))
        await entry.runtime_data.async_refresh()
        if n % 4 == 0:
            freezer.move_to(START + timedelta(minutes=15 * n))
            _energi(hass, "bolig", 100 + n / 4)
            await entry.runtime_data.async_refresh()
        if n == 44:
            await registrer(hass, entry)
    data = panel._anlegg(entry)
    assert data["komplett"]
    assert data["kraftkostnad"] == 6
    assert data["besparelse"] == 6.19
    assert data["kompensasjon"] == -12
    options = hass.config_entries.options
    flow = await options.async_init(entry.entry_id)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg["norgespris_startvalg"] = "av"
    svar = await options.async_configure(flow["flow_id"], user_input=valg)
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()
    data = panel._anlegg(entry)
    assert data["kraftkostnad"] == pytest.approx(12.195)
    assert data["besparelse"] == -6.19
    assert data["monthly_stromstotte_kr"] == pytest.approx(5.805)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_ingen_ny_maaling_i_foerste_time(hass, med_frontend, freezer):
    freezer.move_to(START - timedelta(minutes=10))
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    await registrer(hass, entry, "2026-05-01T00:00:00")
    freezer.move_to(START + timedelta(minutes=10))
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert data["avsluttede_timer"] == data["bokforte_timer"] == 0
    assert data["kompensasjon"] is None
    assert data["kompensasjon_status"] == "ukjent"
    assert not data["komplett"]


async def test_opprettet_med_norgespris_midt_i_maaneden(hass, med_frontend, freezer):
    start = datetime(2026, 6, 30, 21, tzinfo=UTC)
    freezer.move_to(start)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    await registrer(hass, entry, "2026-06-30T23:00:00")
    for n in range(1, 5):
        freezer.move_to(start + timedelta(minutes=15 * n - 2))
        await entry.runtime_data.async_refresh()
        freezer.move_to(start + timedelta(minutes=15 * n))
        _energi(hass, "bolig", 100 + n)
        await entry.runtime_data.async_refresh()
        if n == 2:
            aktiv = panel._anlegg(entry)
    arkiv = panel._anlegg(entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert aktiv["opprettet_i_maaneden"] and not aktiv["byttet_i_maaneden"]
    assert aktiv["kompensasjon_status"] == "delvis"
    assert aktiv["kompensasjon"] == -2
    assert arkiv["forrige_kompensasjon_status"] == "delvis"
    assert arkiv["forrige_kompensasjon"] == -4


async def test_avtale_gjaldt_ved_oppsett(hass, med_frontend, freezer):
    """Alt målt forbruk er etter avtalestart, også i den første timen."""
    t = START + timedelta(days=3, minutes=35)
    freezer.move_to(t)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    try:
        await registrer(hass, entry, "2026-06-04T00:30:00")
        for minutt in (2, 17, 25):
            freezer.move_to(t + timedelta(minutes=minutt))
            if minutt == 25:
                _energi(hass, "bolig", 104)
            await entry.runtime_data.async_refresh()
        d = panel._anlegg(entry)
        assert d["har_norgespris"] and not d["byttet_i_maaneden"]
        assert d["monthly_consumption_total_kwh"] == 4
        assert (d["kraftkostnad"], d["monthly_stromstotte_kr"], d["kompensasjon"]) == (2, 0, -4)
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_ikke_bekreft_null_foer_timeprisen_er_kjent(hass, med_frontend, freezer):
    """En første pris lik Norgespris gir null bare til neste kvarter kommer."""
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    try:
        await registrer(hass, entry)
        for minutt, pris in [(10, "0.40"), (17, "1.20")]:
            freezer.move_to(START + timedelta(minutes=minutt))
            hass.states.async_set("sensor.bolig_spot", pris, {"unit_of_measurement": "NOK/kWh"})
            if minutt == 10:
                _energi(hass, "bolig", 101)
            await entry.runtime_data.async_refresh()
            if minutt == 10:
                foer = panel._anlegg(entry)
        etter = panel._anlegg(entry)
        assert foer["lukket_delvis_pris"] == 0 and foer["kwh_delvis_pris"] == 1
        assert foer["kompensasjon"] == 0 and etter["kompensasjon"] == -0.5
        assert foer["kompensasjon_status"] != "komplett"
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.parametrize("variant", ["kontroll", "start", "fall", "omstart"])
async def test_juni_krever_sammenhengende_maalinger(hass, med_frontend, freezer, caplog, variant):
    caplog.set_level(logging.ERROR)
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 0 if variant == "start" else 100)
    await registrer(hass, entry)
    teller = Decimal(100)
    try:
        for i, (energi, pris) in enumerate(zip(les("elhub"), les("final_pris"), strict=True)):
            time = START + timedelta(hours=i)
            for j, verdi in enumerate(pris["kvarter"]):
                freezer.move_to(time + timedelta(minutes=15 * j + 2))
                hass.states.async_set("sensor.bolig_spot", str(verdi), {"unit_of_measurement": "NOK/kWh"})
                await entry.runtime_data.async_refresh()
                if i == 0 and j < 3:
                    freezer.move_to(time + timedelta(minutes=15 * (j + 1)))
                    if variant == "start" and j == 0:
                        continue
                    if j == 1 and variant in ("fall", "omstart"):
                        teller -= 90
                    restart = j == 2 and variant == "omstart"
                    if restart:
                        assert await hass.config_entries.async_unload(entry.entry_id)
                    _energi(hass, "bolig", float(teller + energi["kwh"] * (j + 1) / 4))
                    if restart:
                        assert await hass.config_entries.async_setup(entry.entry_id)
                        await hass.async_block_till_done()
                    else:
                        await entry.runtime_data.async_refresh()
            teller += energi["kwh"]
            freezer.move_to(time + timedelta(hours=1))
            _energi(hass, "bolig", float(teller))
            await entry.runtime_data.async_refresh()
        d = panel._anlegg(entry)
        if variant == "kontroll":
            assert d["previous_month_consumption_total_kwh"] == 1033.628
            assert d["forrige_kompensasjon"] == -363.53
            assert d["forrige_kompensasjon_status"] == "komplett"
        else:
            assert d["forrige_dekning"]["bokforte_intervaller"] == 720
            assert d["forrige_dekning"]["sluttmaaling"] is True
            assert d["forrige_dekning"]["avregning_ufullstendig"]
            assert d["forrige_kompensasjon_status"] != "komplett"
            if variant in ("fall", "omstart"):
                assert d["previous_month_consumption_total_kwh"] == 1033.334
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_etterregistrert_hytteavtale_fra_120(hass, freezer, med_frontend):
    data = json.loads(Path("tests/fixtures/lagring_120_hytte.json").read_text())["stromkalkulator_test_entry"]
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        data={
            "tso": "bkk",
            "boligtype": "fritidsbolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.power",
            "spot_price_sensor": "sensor.spot_price",
            "energy_sensor": "sensor.tpi",
            "spotpris_inkl_mva": False,
            "norgespris_avtaler": {"2026": "2026-06-01T00:00:00+02:00"},
        },
    )
    freezer.move_to(START + timedelta(hours=12, minutes=2))
    hass.states.async_set("sensor.power", "1000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.spot_price", "0.80", {"unit_of_measurement": "NOK/kWh"})
    hass.states.async_set(
        "sensor.tpi",
        str(data["sist_observert"]["value_kwh"]),
        {"unit_of_measurement": "kWh", "state_class": "total_increasing"},
    )
    store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}")
    await store.async_save(data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        d = panel._anlegg(entry)
        assert d["komplett"] is False
        assert d["kraftkostnad"] is None
        assert d["besparelse"] is None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


@pytest.mark.parametrize(("avtale", "oppsett"), [(10, 12), (30, 35)])
@pytest.mark.parametrize("eldre_stand", [False, True])
async def test_avtale_folger_maaletid_ikke_oppsett(hass, freezer, med_frontend, avtale, oppsett, eldre_stand):
    """Første tellerstand kan være fra før eller etter avtalestart i samme time."""
    start = START + timedelta(days=29, hours=22)
    await hass.config.async_update(time_zone="Europe/Oslo")
    freezer.move_to(start if eldre_stand else start + timedelta(minutes=oppsett))
    _energi(hass, "hus", 100)
    freezer.move_to(start + timedelta(minutes=oppsett))
    hass.states.async_set("sensor.hus_effekt", "1500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.hus_spot", "1.20", {"unit_of_measurement": "NOK/kWh"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=6,
        title="hus",
        data={
            "tso": "bkk",
            "boligtype": "bolig",
            "avgiftssone": "standard",
            "tariffmodus": "catalog",
            "power_sensor": "sensor.hus_effekt",
            "energy_sensor": "sensor.hus_energi",
            "spot_price_sensor": "sensor.hus_spot",
            "spotpris_inkl_mva": False,
            "norgespris_avtaler": {"2026": (start + timedelta(minutes=avtale)).isoformat()},
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        for minute in (47, 60):
            freezer.move_to(start + timedelta(minutes=minute))
            if minute == 60:
                _energi(hass, "hus", 104)
            await entry.runtime_data.async_refresh()
        aktiv = panel._anlegg(entry)
        assert aktiv["monthly_consumption_total_kwh"] == 4
        assert (aktiv["monthly_stromstotte_kr"] > 0) is eldre_stand
        assert aktiv["byttet_i_maaneden"] is eldre_stand
        assert await hass.config_entries.async_reload(entry.entry_id)
        freezer.move_to(start + timedelta(hours=2))
        _energi(hass, "hus", 105)
        await entry.runtime_data.async_refresh()
        arkiv = panel._anlegg(entry)
        assert not arkiv["byttet_i_maaneden"]
        assert (arkiv["forrige_kompensasjon_status"] == "avtalebytte") is eldre_stand
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()
