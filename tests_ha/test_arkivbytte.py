"""Gjenopprett avtale, målinger og beløp ved arkivbytte i ekte HA Store."""

import asyncio
import errno
import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store

from custom_components.stromkalkulator.const import DOMAIN
from tests_ha._arkivbytte import ANLEGG, AVBRUTT, HOVEDFIL, MIDNATT, foer_bytte, lab, maal, ny

ROOT = Path(__file__).resolve().parents[1]
JUNI = "2026-06"


@pytest.fixture(autouse=True)
def _enable_custom():
    """Bruk en isolert HA med disk, uten conftests implisitte hass_storage-stubb."""


async def _les(hass, navn=HOVEDFIL):
    # Ny leser hver gang, slik at en ventende skriving i minnet ikke teller.
    return await Store(hass, 1, navn).async_load()


def _arkiv(data, navn=HOVEDFIL):
    return f"{navn}_avtale_{data['timearkiv']['plass']}"


def _sjekk_oppgjor(data):
    # 2 kWh ved 1,50 kr/kWh inkl. mva., hvor Norgespris er 0,50 kr/kWh.
    assert data["monthly_consumption_total_kwh"] == 2
    assert data["monthly_accumulated_cost_strom_kr"] == 1
    assert data["monthly_stromstotte_kr"] == 0
    assert data["monthly_norgespris_compensation_kr"] == -2
    assert data["monthly_norgespris_diff_kr"] == 1.03
    assert data["monthly_accumulated_cost_kr"] == 11.7991


@pytest.mark.parametrize("fase", ["foer_arkiv", "etter_arkiv", "foer_hovedfil", "etter_hovedfil"])
async def test_braa_stopp_ved_bytte(tmp_path, fase):
    resultat = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "tests_ha._arkivbytte", str(tmp_path), fase],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert resultat.returncode == AVBRUTT, f"{fase}\n{resultat.stdout}\n{resultat.stderr}"
    async with lab(tmp_path) as (hass, klokke):
        lagret = await _les(hass)
        stand = 102 if fase == "etter_hovedfil" else 101
        assert lagret["sist_observert"]["value_kwh"] == stand
        assert await _les(hass, _arkiv(lagret))
        # Samme stand etter omstart skal hverken bli borte eller telles dobbelt.
        coord = ny(hass)
        _sjekk_oppgjor(await maal(coord, klokke, MIDNATT, 102))
        neste = await maal(coord, klokke, MIDNATT + timedelta(minutes=10), 102.5)
        assert neste["monthly_consumption_total_kwh"] == 2.5
        assert neste["monthly_accumulated_cost_strom_kr"] == 1.25


async def test_ordnet_stopp_beholder_arkiv_og_nye_maalinger(tmp_path):
    async with lab(tmp_path) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        ref = (await _les(hass))["timearkiv"]

        async def siste_poll(_):
            await maal(coord, klokke, MIDNATT, 102)

        # Store utsetter skriving til final_write når HA allerede stopper.
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, siste_poll)

    async with lab(tmp_path) as (hass, klokke):
        siste = await _les(hass)
        assert siste["timearkiv"] == ref
        assert siste["sist_observert"]["value_kwh"] == 102
        _sjekk_oppgjor(await maal(ny(hass), klokke, MIDNATT, 102))


@pytest.mark.parametrize("taus", [False, True], ids=["full_disk", "taus_skrivefeil"])
@pytest.mark.parametrize("fil", ["arkiv", "hovedfil"])
async def test_skrivefeil_ved_bytte(tmp_path, monkeypatch, fil, taus):
    async with lab(tmp_path) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        gammel = await _les(hass)
        arkiv = _arkiv(gammel)
        poster = await _les(hass, arkiv)
        lagre = Store.async_save
        avvist = []

        async def feil(store, data):
            arkivfil = store.key.startswith(f"{HOVEDFIL}_avtale_")
            if (fil == "hovedfil" and store.key == HOVEDFIL) or (fil == "arkiv" and arkivfil):
                avvist.append(store.key)
                if not taus:
                    raise OSError(errno.ENOSPC, "full disk")
                return
            await lagre(store, data)

        with monkeypatch.context() as m:
            m.setattr(Store, "async_save", feil)
            await maal(coord, klokke, MIDNATT, 102)
            assert avvist
            assert ir.async_get(hass).async_get_issue(DOMAIN, f"timearkiv_{ANLEGG}") is not None
            # Nytt forsøk må heller ikke overskrive den bekreftede plassen.
            avvist.clear()
            await coord._save_stored_data()
            assert avvist
        assert await _les(hass, arkiv) == poster
        etter = await _les(hass)
        if fil == "hovedfil":
            assert etter == gammel
        else:
            # Den nye timen må bli med selv om arkivet ikke kunne byttes.
            assert etter["sist_observert"]["value_kwh"] == 102
        _sjekk_oppgjor(await maal(ny(hass), klokke, MIDNATT, 102))
        assert ir.async_get(hass).async_get_issue(DOMAIN, f"timearkiv_{ANLEGG}") is None


async def test_oppgrader_hel_fil_og_bytt_plass(tmp_path, monkeypatch):
    async with lab(tmp_path) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        # Gjenskap forrige format med hele månedens poster i én fil.
        data = await _les(hass)
        arkiv = _arkiv(data)
        data.pop("timearkiv")
        data["avtalegrunnlag"] = {m: g.til_lagring() for m, g in coord._avtalegrunnlag.items()}
        await Store(hass, 1, HOVEDFIL).async_save(data)
        await Store(hass, 1, arkiv).async_remove()
        foerste_doegn = (await _les(hass))["avtalegrunnlag"][JUNI]["timer"][:24]
        # Første forsøk når ikke frem til arkivet. Den gamle filen må
        # fortsatt inneholde alle postene, også fra det avsluttede døgnet.
        lagre = Store.async_save

        async def bare_hovedfil(store, payload):
            if not store.key.startswith(f"{HOVEDFIL}_avtale_"):
                await lagre(store, payload)

        with monkeypatch.context() as m:
            m.setattr(Store, "async_save", bare_hovedfil)
            await maal(ny(hass), klokke, MIDNATT - timedelta(minutes=2), 101)
        fortsatt_hel = await _les(hass)
        assert "timearkiv" not in fortsatt_hel
        assert fortsatt_hel["avtalegrunnlag"][JUNI]["timer"][:24] == foerste_doegn
        assert ir.async_get(hass).async_get_issue(DOMAIN, f"timearkiv_{ANLEGG}") is not None
        coord = ny(hass)
        await maal(coord, klokke, MIDNATT - timedelta(minutes=1), 101)
        foerste = await _les(hass)
        assert "timer" not in foerste["avtalegrunnlag"][JUNI]
        _sjekk_oppgjor(await maal(coord, klokke, MIDNATT, 102))
        andre = await _les(hass)
        assert {_arkiv(foerste), _arkiv(andre)} == {f"{HOVEDFIL}_avtale_a", f"{HOVEDFIL}_avtale_b"}
        _sjekk_oppgjor(await maal(ny(hass), klokke, MIDNATT, 102))


async def test_avbestilling_og_ny_registrering_etter_arkivbytte(tmp_path):
    async with lab(tmp_path) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        _sjekk_oppgjor(await maal(coord, klokke, MIDNATT, 102))
        ref = (await _les(hass))["timearkiv"]
        # Avbestill, og kontroller etter enda en omstart.
        for _ in range(2):
            spot = await maal(ny(hass, norgespris=False), klokke, MIDNATT, 102)
            assert spot["monthly_stromstotte_kr"] == 0.9675
            assert spot["monthly_accumulated_cost_strom_kr"] == 2.0325
            assert spot["monthly_norgespris_diff_kr"] == -1.03
        assert (await _les(hass))["timearkiv"] == ref
        _sjekk_oppgjor(await maal(ny(hass), klokke, MIDNATT, 102))


@pytest.mark.parametrize("feil", ["mangler", "endret", "annet_anlegg"])
async def test_ugyldig_arkiv_bevarer_maalinger_og_nettleie(tmp_path, feil):
    async with lab(tmp_path) as (hass, klokke):
        coord = ny(hass)
        await foer_bytte(coord, klokke)
        kontroll = await maal(coord, klokke, MIDNATT, 102)
        hovedfil = await _les(hass)
        aktiv = _arkiv(hovedfil)
        original = await _les(hass, aktiv)
        fil = Store(hass, 1, aktiv)
        if feil == "mangler":
            await fil.async_remove()
        elif feil == "endret":
            skadet = await _les(hass, aktiv)
            skadet["timer"][JUNI][23][0] += 1
            await fil.async_save(skadet)
        else:
            annet = ny(hass, "hytte")
            await foer_bytte(annet, klokke)
            await maal(annet, klokke, MIDNATT, 102)
            hytte = f"{DOMAIN}_hytte"
            await fil.async_save(await _les(hass, _arkiv(await _les(hass, hytte), hytte)))

        skadet = await _les(hass, aktiv)
        gjenopptatt = ny(hass)
        data = await maal(gjenopptatt, klokke, MIDNATT, 102)
        assert data["monthly_consumption_total_kwh"] == 2
        for felt in ("monthly_accumulated_cost_energiledd_kr", "monthly_avgifter_kr", "kapasitetsledd"):
            assert data[felt] == kontroll[felt]
        assert data["monthly_norgespris_compensation_kr"] is None
        assert data["monthly_accumulated_cost_strom_kr"] is None
        assert data["monthly_stromstotte_kr"] is None
        await gjenopptatt._save_stored_data()
        etter_omstart = await maal(ny(hass, norgespris=False), klokke, MIDNATT, 102)
        assert etter_omstart["monthly_consumption_total_kwh"] == 2
        assert etter_omstart["monthly_stromstotte_kr"] is None
        assert ir.async_get(hass).async_get_issue(DOMAIN, f"timearkiv_{ANLEGG}") is not None
        assert await _les(hass, aktiv) == skadet
        # Kontroller at sikkerhetskopien fortsatt kan gjenopprettes.
        await fil.async_save(original)
        await Store(hass, 1, HOVEDFIL).async_save(hovedfil)
        _sjekk_oppgjor(await maal(ny(hass), klokke, MIDNATT, 102))
        assert ir.async_get(hass).async_get_issue(DOMAIN, f"timearkiv_{ANLEGG}") is None
