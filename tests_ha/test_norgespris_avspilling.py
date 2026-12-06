"""Ekte BKK-målinger gjennom HA med styrt klokke ved Norgespris-overgangen."""

import json
import logging
from datetime import UTC, datetime, timedelta
from statistics import fmean

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.stromkalkulator import const
from custom_components.stromkalkulator.config_flow import CONF_NORGESPRIS_STARTVALG
from custom_components.stromkalkulator.dso import DSO_LIST, TARIFFELT
from custom_components.stromkalkulator.sensor import AkkumulertKostnadSensor
from tests_e2e.fixture import ROOT

ENERGI = "sensor.avspilling_energi"
EFFEKT = "sensor.avspilling_effekt"
SPOT = "sensor.avspilling_spotpris"
ENERGI_ATTR = {"unit_of_measurement": "kWh", "state_class": "total_increasing"}
PRIS_ATTR = {"unit_of_measurement": "NOK/kWh"}
START = datetime(2026, 12, 31, 23, tzinfo=UTC)  # 1. januar 2027 lokal tid.


async def test_etterberegn_januar_fra_ekte_bkk_maalinger(hass, freezer, monkeypatch, caplog):
    caplog.set_level(logging.ERROR, logger="asyncio")
    # Målt timesforbruk og publiserte kvarterpriser fra 6. til 9. juni 2026.
    # I testen dekker de nyttårshelgen og mandag morgen, med syntetiske satser.
    fixtures = ROOT / "tests/fixtures"
    vindu = slice(5 * 24, 5 * 24 + 82)
    forbrukstimer = json.loads((fixtures / "elhub_juni_2026.json").read_text())["hours"][vindu]
    pristimer = json.loads((fixtures / "final_pris_juni_2026.json").read_text())["hours"][vindu]
    timer = []
    for forbruk, pris in zip(forbrukstimer, pristimer, strict=True):
        assert pris["start_local"] == forbruk["start_local"]
        assert len(pris["kvarter"]) == 4
        timer.append((forbruk["kwh"], pris["kvarter"]))
    assert len(timer) == 82
    fastpris = 0.60
    terskel = 0.77
    mva_faktor = 1.25
    monkeypatch.setitem(const._NORGESPRIS_EKS_MVA_PER_AAR, 2027, fastpris)
    monkeypatch.setitem(const._STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR, 2027, terskel)
    monkeypatch.setattr(AkkumulertKostnadSensor, "_attr_entity_registry_enabled_default", True)
    # Testtariffen har dag fra 08 til 20 fra nyttår, som en oppdiktet versjon
    # av BKKs tariff. Satsene er de samme som før, bare tidsvinduet byttes.
    bkk = DSO_LIST["bkk"]
    testversjon = {
        **{felt: verdi for felt, verdi in bkk.items() if felt in TARIFFELT},
        "gyldig_fra": "2027-01-01",
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-12-01",
        "dag_start_time": 8,
        "dag_slutt_time": 20,
    }
    monkeypatch.setitem(DSO_LIST, "bkk", {**bkk, "tariffversjoner": [testversjon]})

    assert any(len(set(kvarter)) == 4 for _, kvarter in timer)
    timepriser = [(energi, fmean(kvarter)) for energi, kvarter in timer]
    assert min(pris for _, pris in timepriser) < fastpris < terskel < max(pris for _, pris in timepriser)
    kwh = sum(energi for energi, _ in timer)
    avgiftsfri_spotkostnad = sum(energi * pris for energi, pris in timepriser)
    stotte = sum(energi * max(0, pris - terskel) for energi, pris in timepriser) * 0.90 * mva_faktor
    spot_med_stotte = avgiftsfri_spotkostnad * mva_faktor - stotte
    norgespris = kwh * fastpris * mva_faktor
    kompensasjon = norgespris - avgiftsfri_spotkostnad * mva_faktor

    # Start med et anlegg som hadde Norgespris i 2026 og la HA migrere det.
    freezer.move_to(START)
    await hass.config.async_update(time_zone="Europe/Oslo")
    teller = 10000.0
    hass.states.async_set(ENERGI, str(teller), ENERGI_ATTR)
    hass.states.async_set(EFFEKT, "1000", {"unit_of_measurement": "W"})
    hass.states.async_set(SPOT, str(timer[0][1][0]), PRIS_ATTR)
    innstillinger = {
        "tso": "bkk",
        "boligtype": "bolig",
        "avgiftssone": "standard",
        "power_sensor": EFFEKT,
        "spot_price_sensor": SPOT,
        "energy_sensor": ENERGI,
        "spotpris_inkl_mva": False,
    }
    entry = MockConfigEntry(domain=const.DOMAIN, version=5, data={**innstillinger, "har_norgespris": True})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    def entitet(suffiks):
        entity_id = er.async_get(hass).async_get_entity_id(
            "sensor", const.DOMAIN, f"{entry.entry_id}_{suffiks}"
        )
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        return state

    # Energien fordeles jevnt i timen, slik at sluttstanden er målt timesum.
    for time, (energi, kvarterpriser) in enumerate(timer):
        for kvarter, pris in enumerate(kvarterpriser):
            # Prissensoren leses etter at publiseringen ved kvartersskiftet har stabilisert seg.
            prisprove = START + timedelta(hours=time, minutes=kvarter * 15 + 2)
            freezer.move_to(prisprove)
            hass.states.async_set(SPOT, str(pris), PRIS_ATTR)
            async_fire_time_changed(hass, prisprove)
            await hass.async_block_till_done()

            tidspunkt = START + timedelta(hours=time, minutes=(kvarter + 1) * 15)
            freezer.move_to(tidspunkt)
            teller += energi / 4
            hass.states.async_set(ENERGI, str(teller), ENERGI_ATTR)
            async_fire_time_changed(hass, tidspunkt)
            await hass.async_block_till_done()

    forbruk = entitet("maanedlig_forbruk_total")
    foer = entitet("akkumulert_kostnad")
    nettleie_foer = foer.attributes["energiledd_kr"]
    assert float(forbruk.state) == pytest.approx(kwh, abs=0.001)
    # Første dagtimer i testtariffen er mandag 4. januar kl. 08 og 09 norsk tid.
    dag_kwh = sum(energi for energi, _ in timer[80:])
    assert float(entitet("maanedlig_forbruk_dag").state) == pytest.approx(dag_kwh, abs=0.001)
    assert float(entitet("maanedlig_forbruk_natt").state) == pytest.approx(kwh - dag_kwh, abs=0.001)
    assert foer.attributes["strompris_kr"] == pytest.approx(spot_med_stotte, abs=0.01)
    assert entitet("maanedlig_total").attributes["stromstotte_kr"] == pytest.approx(stotte, abs=0.01)

    # Hele avspillingen er eldre enn de tre timene som normalt lagres.
    # Bekreft deretter virkning fra 1. januar gjennom HAs options-flow.
    freezer.move_to(START + timedelta(days=5))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    async def velg(modus):
        manager = hass.config_entries.options
        skjema = await manager.async_init(entry.entry_id)
        resultat = await manager.async_configure(
            skjema["flow_id"], user_input={**innstillinger, CONF_NORGESPRIS_STARTVALG: modus}
        )
        assert resultat["type"] == "create_entry"
        await hass.async_block_till_done()

    await velg("fra_nyttaar")
    etter = entitet("akkumulert_kostnad")
    assert etter.attributes["strompris_kr"] == pytest.approx(norgespris, abs=0.01)
    assert etter.attributes["energiledd_kr"] == nettleie_foer
    assert entitet("maanedlig_forbruk_total").state == forbruk.state
    assert entitet("maanedlig_total").attributes["stromstotte_kr"] == 0
    assert float(entitet("maanedlig_norgespris_kompensasjon").state) == pytest.approx(kompensasjon, abs=0.01)
    assert float(entitet("maanedlig_norgespris_diff").state) == pytest.approx(
        spot_med_stotte - norgespris, abs=0.01
    )

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entitet("akkumulert_kostnad").state == etter.state

    await velg("av")
    assert entitet("akkumulert_kostnad").attributes["strompris_kr"] == pytest.approx(
        spot_med_stotte, abs=0.01
    )
    assert entitet("maanedlig_total").attributes["stromstotte_kr"] == pytest.approx(stotte, abs=0.01)
    # Kompensasjonssensoren viser også hva Norgespris ville gitt uten aktiv avtale.
    assert float(entitet("maanedlig_norgespris_kompensasjon").state) == pytest.approx(kompensasjon, abs=0.01)
    assert float(entitet("maanedlig_norgespris_diff").state) == pytest.approx(
        norgespris - spot_med_stotte, abs=0.01
    )
    assert entitet("maanedlig_forbruk_total").state == forbruk.state
