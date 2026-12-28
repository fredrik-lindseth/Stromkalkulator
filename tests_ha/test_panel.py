"""Panelet er felles, mens tall og rettigheter må være avgrenset."""

import json
from asyncio import gather
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.auth.permissions import PolicyPermissions
from homeassistant.components import frontend, panel_custom
from homeassistant.helpers import entity_registry as er

from custom_components.stromkalkulator import panel, sensor
from custom_components.stromkalkulator.const import DOMAIN
from tests_ha.test_to_entries import _energi, _last


@pytest.fixture
def med_frontend(hass, monkeypatch):
    hass.config.components.add("frontend")
    registrer = AsyncMock()
    monkeypatch.setattr(hass, "http", MagicMock(async_register_static_paths=registrer))
    return registrer


async def test_to_anlegg_og_reload(hass, med_frontend):
    bolig, hytte = await gather(_last(hass, "bolig", 100), _last(hass, "hytte", 400))
    assert hass.data[frontend.DATA_PANELS][DOMAIN].sidebar_title == "Strøm"
    med_frontend.assert_awaited_once()
    assert (DOMAIN + "/panel") in hass.data["websocket_api"]
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{bolig.entry_id}_akkumulert_kostnad"
    )
    assert entity_id is not None
    assert hass.states.get(entity_id) is None
    registry = er.async_get(hass)
    energiledd = registry.async_get_entity_id("sensor", DOMAIN, f"{bolig.entry_id}_energiledd")
    registry.async_update_entity(energiledd, new_entity_id="sensor.min_egen_tariff")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.min_egen_tariff") is not None
    conn = MagicMock()
    conn.user.is_admin = False
    conn.user.permissions.access_all_entities.return_value = True
    panel._oversikt(hass, conn, {"id": 1})
    data = conn.send_result.call_args.args[1]
    assert {a["id"] for a in data} == {bolig.entry_id, hytte.entry_id}
    assert all(a["kostnad"] is not None and a["pris"] is not None for a in data)
    assert next(a["energiledd"] for a in data if a["id"] == bolig.entry_id) == float(
        hass.states.get("sensor.min_egen_tariff").state
    )
    assert "forrige_nettleie" not in data[0]
    assert "sensor." not in str(data)
    assert await hass.config_entries.async_unload(hytte.entry_id)
    assert DOMAIN in hass.data[frontend.DATA_PANELS]
    assert await hass.config_entries.async_reload(bolig.entry_id)
    assert DOMAIN in hass.data[frontend.DATA_PANELS]
    med_frontend.assert_awaited_once()
    panel._oversikt(hass, conn, {"id": 2})
    assert [a["id"] for a in conn.send_result.call_args.args[1]] == [bolig.entry_id]
    assert await hass.config_entries.async_unload(bolig.entry_id)
    assert DOMAIN not in hass.data[frontend.DATA_PANELS]


async def test_paneladressen_folger_versjonen(hass, med_frontend):
    """Ny versjon skal gi ny adresse, så nettleseren ikke bruker en gammel panel.js."""
    manifest = json.loads(Path(panel.__file__).with_name("manifest.json").read_text())
    ventet = f"/{DOMAIN}/panel.js?v={manifest['version']}"

    def adresse():
        return hass.data[frontend.DATA_PANELS][DOMAIN].config["_panel_custom"]["module_url"]

    entry = await _last(hass, "bolig", 100)
    assert adresse() == ventet
    # Ruten registreres uten versjon, for spørredelen inngår ikke i rutevalget.
    assert med_frontend.await_args.args[0][0].url_path == f"/{DOMAIN}/panel.js"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert DOMAIN not in hass.data[frontend.DATA_PANELS]
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert adresse() == ventet
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("har_parameter", [True, False])
async def test_panelet_ordner_luften_rundt_hakket_selv(hass, med_frontend, monkeypatch, har_parameter):
    """HA skal ikke legge luft utenpå panelets egen, heller ikke i 2026.8 uten parameteren."""
    ekte = panel_custom.async_register_panel
    mottatt = {}

    async def med_parameter(hass, *, handle_safe_area=False, **kwargs):
        mottatt["handle_safe_area"] = handle_safe_area
        await ekte(hass, **kwargs)
        hass.data[frontend.DATA_PANELS][DOMAIN].config["_panel_custom"]["handle_safe_area"] = handle_safe_area

    async def uten_parameter(
        hass, frontend_url_path, webcomponent_name, sidebar_title, sidebar_icon, module_url
    ):
        await ekte(
            hass,
            frontend_url_path,
            webcomponent_name,
            sidebar_title=sidebar_title,
            sidebar_icon=sidebar_icon,
            module_url=module_url,
        )

    monkeypatch.setattr(
        panel_custom, "async_register_panel", med_parameter if har_parameter else uten_parameter
    )
    entry = await _last(hass, "bolig", 100)
    svar = hass.data[frontend.DATA_PANELS][DOMAIN].to_response()
    assert svar["config"]["_panel_custom"]["handle_safe_area"] is True
    assert mottatt == ({"handle_safe_area": True} if har_parameter else {})
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_kildenavn_folger_sensorene_uten_aa_dele_entitets_id(hass, med_frontend):
    entry = await _last(hass, "bolig", 100)
    for felt, navn in (("energi", "AMS Total"), ("effekt", "AMS Effekt"), ("spot", "Nord Pool NO5")):
        entity_id = f"sensor.bolig_{felt}"
        state = hass.states.get(entity_id)
        hass.states.async_set(entity_id, state.state, {**state.attributes, "friendly_name": navn})
    d = panel._anlegg(entry)
    assert d["stromstotte_tak"] == 5000
    assert d["forbrukskilde_navn"] == "AMS Total"
    assert d["spotpriskilde_navn"] == "Nord Pool NO5"
    entry.runtime_data.energy_sensor = None
    hass.states.async_set("sensor.bolig_spot", "unavailable", {"friendly_name": "Dagens pris"})
    d = panel._anlegg(entry)
    assert d["forbrukskilde_navn"] == "AMS Effekt"
    assert d["spotpriskilde_navn"] == "Dagens pris"
    hass.states.async_remove("sensor.bolig_spot")
    assert panel._anlegg(entry)["spotpriskilde_navn"] is None
    assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(
    ("admin", "policy", "tillatt"),
    [
        (True, {}, True),
        (False, {"all": True}, True),
        (False, {"all": {"read": True}}, True),
        (False, {"entity_ids": {"sensor.bolig_spot": True}}, False),
        (False, {}, False),
    ],
)
async def test_lesetilgang(hass, med_frontend, admin, policy, tillatt):
    entry = await _last(hass, "bolig", 100)
    conn = MagicMock()
    conn.user.is_admin = admin
    conn.user.permissions = PolicyPermissions({"entities": policy}, MagicMock())
    panel._oversikt(hass, conn, {"id": 3})
    if tillatt:
        conn.send_error.assert_not_called()
        assert conn.send_result.call_args.args[1][0]["id"] == entry.entry_id
    else:
        conn.send_result.assert_not_called()
        assert conn.send_error.call_args.args[:2] == (3, "unauthorized")
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_mislykket_oppdatering_beholder_anlegget_uten_gamle_belop(hass, med_frontend):
    entry = await _last(hass, "bolig", 100)
    assert panel._anlegg(entry)["pris"] is not None
    entry.runtime_data.async_set_update_error(ValueError("Mangler målinger"))
    assert panel._anlegg(entry) == {"id": entry.entry_id, "title": entry.title}
    await entry.runtime_data.async_refresh()
    assert panel._anlegg(entry)["pris"] is not None
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_kollisjon_bevarer_opprinnelig_panel(hass, med_frontend):
    await panel_custom.async_register_panel(hass, DOMAIN, "annet-panel", module_url="/annet.js")
    annet = hass.data[frontend.DATA_PANELS][DOMAIN]
    entry = await _last(hass, "bolig", 100)
    assert entry.runtime_data.last_update_success
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.data[frontend.DATA_PANELS][DOMAIN] is annet


async def test_prishull_og_ukjent_fastledd(hass, med_frontend):
    entry = await _last(hass, "bolig", 100)
    coordinator = entry.runtime_data
    coordinator.async_set_updated_data(
        {
            **coordinator.data,
            "spot_price_valid": False,
            "kwh_uten_pris": 2.5,
            "fastledd_ukjent": True,
            "previous_month_name": "mai 2026",
            "previous_month_bokforte_kroner": False,
            "input_problemer": [{"input": "spotpris", "entity_id": "sensor.privat"}],
        }
    )
    data = panel._anlegg(entry)
    assert data["pris"] is data["estimat"] is data["kostnad"] is data["forrige_nettleie"] is None
    assert data["spotpris"] is data["stromstotte"] is None
    assert data["kwh_uten_pris"] == 2.5
    assert data["problemer"] == ["spotpris"]
    assert "sensor.privat" not in str(data)


async def test_faktura_bruker_ordningen_i_avsluttet_maaned(hass, med_frontend):
    entry = await _last(hass, "bolig", 100)
    coordinator = entry.runtime_data
    coordinator.async_set_updated_data(
        {
            **coordinator.data,
            "previous_month_name": "mai 2026",
            "previous_month_bokforte_kroner": True,
            "previous_month_fastledd_grunnlag_bekreftet": True,
            "previous_month_energiledd_dag_kr": 100,
            "previous_month_energiledd_natt_kr": 40,
            "previous_month_avgifter_kr": 60,
            "previous_month_kapasitetsledd": 250,
            "previous_month_har_norgespris": True,
            "previous_month_norgespris_compensation_kr": -90.25,
            "previous_month_consumption_total_kwh": 100,
            "previous_month_datakvalitet": {
                "kwh_uten_pris": 1.25,
                "bokforte_intervaller": 700,
                "timer_i_maaneden": 744,
            },
        }
    )
    data = panel._anlegg(entry)
    assert not data["har_norgespris"]
    assert data["forrige_nettleie"] == 450
    assert data["forrige_kompensasjon"] == -90.25
    assert data["forrige_kompensasjon_status"] == "delvis"
    assert data["forrige_dekning"]["kwh_uten_pris"] == 1.25
    assert data["forrige_dekning"]["bokforte_intervaller"] == 700
    assert data["forrige_dekning"]["timer_i_maaneden"] == 744
    coordinator.async_set_updated_data(
        {**coordinator.data, "har_norgespris": True, "previous_month_har_norgespris": False}
    )
    assert panel._anlegg(entry)["forrige_kompensasjon"] is None


@pytest.mark.parametrize(
    ("start", "timer"),
    [("2026-03-30T10:30:00+00:00", 29 * 24 + 12 - 1), ("2026-10-26T11:30:00+00:00", 25 * 24 + 12 + 1)],
)
async def test_timer_med_data_utelater_aapen_time_og_foelger_sommertid(
    hass, med_frontend, freezer, start, timer
):
    freezer.move_to(start)
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    freezer.tick(timedelta(minutes=5))
    _energi(hass, "bolig", 101)
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["opprettet_i_maaneden"]
    assert data["opprettet"] == entry.created_at.astimezone(panel.OSLO).isoformat()
    assert data["fra_energimaaler"]
    assert data["avregning_sist_observert"]
    assert data["avsluttede_timer"] == timer
    assert data["bokforte_timer"] == 0
    freezer.tick(timedelta(hours=1))
    _energi(hass, "bolig", 102)
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["avsluttede_timer"] == timer + 1
    assert data["bokforte_timer"] == 1


async def test_bytte_midt_i_maaneden_merkes_i_sammenligningen(hass, med_frontend, freezer):
    # Anlegget må ha vært i drift før overgangen til Norgespris.
    freezer.move_to("2026-05-12T06:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    for minute in (2, 17, 32, 47):
        freezer.move_to(f"2026-05-12T06:{minute:02d}:00+00:00")
        await entry.runtime_data.async_refresh()
    freezer.move_to("2026-05-12T07:00:00+00:00")
    _energi(hass, "bolig", 101)
    await entry.runtime_data.async_refresh()
    assert not panel._anlegg(entry)["byttet_i_maaneden"]
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "norgespris_avtaler": {"2026": "2026-05-12T09:00:00+02:00"}}
    )
    await hass.async_block_till_done()
    coordinator = entry.runtime_data
    coordinator.async_set_updated_data(
        {
            **coordinator.data,
            "current_month": "2026-05",
            "har_norgespris": True,
            "monthly_accumulated_cost_strom_kr": 305.0,
        }
    )
    assert panel._anlegg(entry)["byttet_i_maaneden"]
    assert panel._anlegg(entry)["kraftkostnad"] == 305
    coordinator.async_set_updated_data({**coordinator.data, "current_month": "2026-06"})
    assert not panel._anlegg(entry)["byttet_i_maaneden"]


async def test_pris_na_skiller_kraft_nett_og_avgifter(hass, med_frontend):
    entry = await _last(hass, "bolig", 100)
    coordinator = entry.runtime_data
    data = panel._anlegg(entry)
    assert data["stromstotte"] > 0
    assert data["spotpris"] - data["stromstotte"] == pytest.approx(data["spot_etter_stotte"], abs=0.0001)
    assert data["pris"] == pytest.approx(data["spot_etter_stotte"] + data["energiledd"], abs=0.0001)
    assert data["energiledd"] == pytest.approx(
        data["energiledd_uten_avgifter"] + data["forbruksavgift_inkl_mva"] + data["enova_inkl_mva"]
    )
    coordinator.async_set_updated_data(
        {
            **coordinator.data,
            "har_norgespris": True,
            "norgespris_over_tak": False,
            "spot_price_valid": False,
            "strompris_norgespris": 0.5,
            "strompris_per_kwh_etter_stotte": 0.5 + data["energiledd"],
        }
    )
    fast = panel._anlegg(entry)
    assert fast["spotpris"] is fast["stromstotte"] is None
    assert fast["pris"] == fast["norgespris"] + fast["energiledd"]
    coordinator.async_set_updated_data({**coordinator.data, "norgespris_over_tak": True})
    assert panel._anlegg(entry)["pris"] is None


async def test_historikk_kobler_bare_lik_maaned_og_forbruk(hass, med_frontend, freezer, monkeypatch):
    from custom_components.stromkalkulator.avregning import Manedssum

    freezer.move_to("2026-12-11T10:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    coordinator = entry.runtime_data
    sums = {
        "2026-00": Manedssum("2026-00", intervaller=1, kwh_total=1),
        "2026-10": Manedssum("2026-10", intervaller=400, kwh_total=145),
        "2026-11": Manedssum("2026-11", intervaller=720, kwh_total=216.2342, kwh_delvis_pris=2),
        "2026-12": Manedssum("2026-12", intervaller=1, kwh_total=1),
    }
    monkeypatch.setattr(coordinator._bok, "arkiverte_maneder", lambda: sums.copy())
    base = {
        **coordinator.data,
        "previous_month_name": "november 2026",
        "previous_month_consumption_total_kwh": 216.234,
        "previous_month_datakvalitet": None,
    }
    coordinator.async_set_updated_data(base)
    data = panel._anlegg(entry)
    assert data["forrige_dekning"]["bokforte_intervaller"] == 720
    assert data["forrige_dekning"]["kwh_delvis_pris"] == 2
    assert [m["navn"] for m in data["historikk"]] == ["oktober 2026"]
    assert data["historikk"][0]["timer_i_maaneden"] == 745
    for change in ({"previous_month_name": "oktober 2026"}, {"previous_month_consumption_total_kwh": 300}):
        coordinator.async_set_updated_data({**base, **change})
        assert panel._anlegg(entry)["forrige_dekning"]["bokforte_intervaller"] is None


async def test_estimat_bruker_samme_klokke_som_bokfoeringen(hass, med_frontend, freezer):
    freezer.move_to("2026-06-30T21:59:45+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    c = entry.runtime_data
    c.async_set_updated_data(
        {
            **c.data,
            "monthly_accumulated_cost_energiledd_kr": 350,
            "monthly_stromstotte_kr": 50,
            "kapasitetsledd": 155,
        }
    )
    freezer.tick(timedelta(seconds=30))
    assert panel._anlegg(entry)["estimat"] == 455
    assert sensor.EstimertMaanedskostnadSensor(c, entry).native_value == 455


@pytest.mark.parametrize("ved_start", [False, True])
async def test_avtale_registrert_underveis(hass, med_frontend, freezer, ved_start):
    freezer.move_to("2026-06-30T20:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)

    async def registrer():
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "norgespris_avtaler": {"2026": "2026-06-30T23:00:00+02:00"}}
        )
        await hass.async_block_till_done()

    if not ved_start:
        await registrer()
    for n in range(1, 121):
        freezer.tick(timedelta(minutes=1))
        if n in (60, 90, 120):
            _energi(hass, "bolig", 100 + n / 60)
        await entry.runtime_data.async_refresh()
        if n == 60 and ved_start:
            assert entry.runtime_data.data["monthly_norgespris_compensation_kr"] == -1
            await registrer()
        if n == 90:
            assert entry.runtime_data.data["monthly_norgespris_compensation_kr"] == -0.5
            data = panel._anlegg(entry)
            assert data["kompensasjon"] is None
            assert data["kompensasjon_status"] == "avtalebytte"
    assert entry.runtime_data.data["previous_month_norgespris_compensation_kr"] == -1
    data = panel._anlegg(entry)
    assert data["forrige_kompensasjon"] is None
    assert data["forrige_kompensasjon_status"] == "avtalebytte"


async def test_aapen_time_og_siste_kjente_pris(hass, med_frontend, freezer):
    freezer.move_to("2026-06-01T22:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    freezer.tick(timedelta(minutes=5))
    _energi(hass, "bolig", 100.45)
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["kwh_delvis_pris"] == pytest.approx(0.45)
    assert data["lukket_delvis_pris"] == 0
    assert data["spotpris_alder_minutter"] is None
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.tick(timedelta(minutes=47))
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["spotpris_alder_minutter"] == 47
    freezer.tick(timedelta(minutes=8))
    await entry.runtime_data.async_refresh()
    assert panel._anlegg(entry)["lukket_delvis_pris"] == pytest.approx(0.45)


async def test_forsinket_maaler_blir_igjen_i_forrige_maaned(hass, med_frontend, freezer):
    freezer.move_to("2026-05-31T21:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    freezer.tick(timedelta(minutes=55))
    _energi(hass, "bolig", 100.6)
    await entry.runtime_data.async_refresh()
    assert panel._anlegg(entry)["kwh_uten_pris"] == pytest.approx(0.6)
    freezer.tick(timedelta(minutes=10))
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data._bok.aktiv_maned == "2026-05"
    data = panel._anlegg(entry)
    assert data["kwh_uten_pris"] == data["kwh_delvis_pris"] == data["bokforte_timer"] == 0
    assert data["forrige_dekning"]["kwh_uten_pris"] == pytest.approx(0.6)


async def test_uten_spotpris_er_kompensasjon_ukjent_ogsaa_etter_maanedsskifte(hass, med_frontend, freezer):
    freezer.move_to("2026-06-30T19:00:00+00:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    hass.states.async_set("sensor.bolig_spot", "unavailable")
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, "norgespris_avtaler": {"2026": "2026-04-01T00:00:00+02:00"}}
    )
    await hass.async_block_till_done()
    freezer.tick(timedelta(hours=2))
    _energi(hass, "bolig", 106)
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["har_norgespris"] and data["kwh_uten_pris"] == 6
    assert data["kompensasjon"] is None
    assert data["kompensasjon_status"] == "ukjent"
    freezer.tick(timedelta(hours=1))
    await entry.runtime_data.async_refresh()
    data = panel._anlegg(entry)
    assert data["previous_month_har_norgespris"]
    assert data["forrige_kompensasjon"] is None
    assert data["forrige_kompensasjon_status"] == "ukjent"


async def test_feil_i_ett_anlegg_bevarer_valget_og_viser_de_andre(hass, med_frontend):
    bolig, hytte = await gather(_last(hass, "bolig", 100), _last(hass, "hytte", 400))
    hytte.runtime_data.async_set_updated_data({**hytte.runtime_data.data, "current_month": "ugyldig"})
    conn = MagicMock()
    conn.user.is_admin = True
    panel._oversikt(hass, conn, {"id": 1})
    anlegg = {rad["id"]: rad for rad in conn.send_result.call_args.args[1]}
    assert anlegg[hytte.entry_id] == {"id": hytte.entry_id, "title": hytte.title}
    assert anlegg[bolig.entry_id]["pris"] is not None
    assert await hass.config_entries.async_unload(hytte.entry_id)
    assert await hass.config_entries.async_unload(bolig.entry_id)


async def test_panel_og_sensorer_bruker_samme_grunnlag(hass, med_frontend, freezer, monkeypatch):
    freezer.move_to("2026-06-01T00:00:00+02:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    c = entry.runtime_data
    for minutt in (2, 17, 32, 47):
        freezer.move_to(f"2026-06-01T00:{minutt:02}:00+02:00")
        await c.async_refresh()
    freezer.move_to("2026-06-01T01:00:00+02:00")
    _energi(hass, "bolig", 104)
    await c.async_refresh()

    verdier = {
        "pris": sensor.StromprisPerKwhEtterStotteSensor,
        "stromstotte": sensor.StromstotteSensor,
        "spot_etter_stotte": sensor.SpotprisEtterStotteSensor,
        "norgespris": sensor.StromprisNorgesprisSensor,
        "fastledd": sensor.KapasitetstrinnSensor,
        "nettleie": sensor.MaanedligTotalSensor,
        "estimat": sensor.EstimertMaanedskostnadSensor,
        "besparelse": sensor.MaanedligNorgesprisDifferanseSensor,
        "kostnad": sensor.AkkumulertKostnadSensor,
    }
    med_sensorer = {felt: klasse(c, entry).native_value for felt, klasse in verdier.items()}
    ledd = sensor.MaanedligNettleieSensor(c, entry).extra_state_attributes
    kraft = sensor.AkkumulertKostnadSensor(c, entry).extra_state_attributes["strompris_kr"]
    assert all(verdi is not None for verdi in med_sensorer.values())
    with monkeypatch.context() as patch:
        patch.setattr(sensor.NettleieBaseSensor, "__init__", MagicMock(side_effect=AssertionError))
        paneldata = panel._anlegg(entry)
    assert {felt: paneldata[felt] for felt in verdier} == med_sensorer
    assert paneldata["ledd"] == ledd
    assert paneldata["kraftkostnad"] == paneldata["sammenligning"]["spot"] == kraft
    assert paneldata["sammenligning"]["norgespris"] == pytest.approx(2, abs=0.005)
    assert paneldata["sammenligning"]["billigst"] == "norgespris"
    assert paneldata["sammenligning"]["status"] == "beregnet"


async def test_mva_forbehold_foelger_perioden(hass, med_frontend, freezer):
    freezer.move_to("2026-06-01T00:00:00+02:00")
    await hass.config.async_update(time_zone="Europe/Oslo")
    entry = await _last(hass, "bolig", 100)
    c = entry.runtime_data
    grunnlag = {
        **c.data,
        "monthly_consumption_total_kwh": 4,
        "previous_month_name": "mai 2026",
        "previous_month_har_norgespris": True,
        "previous_month_consumption_total_kwh": 150,
        "previous_month_norgespris_compensation_kr": -45,
        "previous_month_norgespris_sats_kjent": True,
        "previous_month_datakvalitet": {
            "sluttmaaling": True,
            "timer_i_maaneden": 744,
            "bokforte_intervaller": 744,
            "avregning_ufullstendig": False,
            "avvist_kwh": 0,
            "kwh_uten_pris": 0,
            "kwh_delvis_pris": 0,
        },
    }
    c.async_set_updated_data(grunnlag)
    dag = sensor.DagskostnadSensor(c, entry)
    maaned = sensor.MaanedligNorgesprisDifferanseSensor(c, entry)
    forrige = sensor.ForrigeMaanedNorgesprisKompensasjonSensor(c, entry)
    assert dag.extra_state_attributes is None
    assert "spotpris_mva_endret" not in maaned.extra_state_attributes
    assert "previous_month_spotpris_mva_endret" not in forrige.extra_state_attributes
    assert panel._anlegg(entry)["komplett"]
    assert panel._anlegg(entry)["forrige_kompensasjon_status"] == "komplett"
    mai = "2026-05-15T13:12:00+02:00"
    juni = "2026-06-01T00:00:00+02:00"
    c.async_set_updated_data(
        {**grunnlag, "spotpris_mva_endret": juni, "previous_month_spotpris_mva_endret": mai}
    )
    d = panel._anlegg(entry)
    assert not d["komplett"] and d["dagens_komplett"]
    assert d["sammenligning"] == {"status": "mva_endret"}
    assert d["forrige_kompensasjon_status"] == "delvis"
    assert d["forrige_kompensasjon"] == forrige.native_value == -45
    assert d["spotpris_mva_endret"] == maaned.extra_state_attributes["spotpris_mva_endret"] == juni
    assert (
        d["previous_month_spotpris_mva_endret"]
        == forrige.extra_state_attributes["previous_month_spotpris_mva_endret"]
        == mai
    )
    assert dag.extra_state_attributes is None
    c.async_set_updated_data({**c.data, "dagens_spotpris_mva_endret": juni})
    d = panel._anlegg(entry)
    assert not d["dagens_komplett"]
    assert d["dagens_spotpris_mva_endret"] == dag.extra_state_attributes["dagens_spotpris_mva_endret"] == juni

    # Fast pris under taket påvirkes ikke, men kompensasjonen beregnes mot spot.
    c.async_set_updated_data(
        {
            **c.data,
            "har_norgespris": True,
            "monthly_norgespris_compensation_kr": -2,
        }
    )
    d = panel._anlegg(entry)
    assert d["komplett"] and d["dagens_komplett"]
    assert d["sammenligning"] == {"status": "mva_endret"}
    assert d["kompensasjon_status"] == "delvis"
    c.async_set_updated_data({**c.data, "norgespris_over_tak": True})
    d = panel._anlegg(entry)
    assert not d["komplett"] and not d["dagens_komplett"]
