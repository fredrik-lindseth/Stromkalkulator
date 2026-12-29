"""Tariffmodus, config v6 og tømte valgfrie felt mot ekte Home Assistant.

Unit-testene under `tests/` stubber bort `homeassistant.*`, så de kan ikke
bevise at `async_migrate_entry` faktisk kalles av HA, at options- og
reconfigure-flowene oppfører seg slik når HA selv bygger skjemaet, eller at
entitetene beholder unique-id-ene sine gjennom en reload. Det kjøres her.

Kjøres av `just test-ha target=minimum` og `target=current`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import InvalidData
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.selector import SelectSelector
from homeassistant.util import dt as dt_util

from custom_components.stromkalkulator import NORGESPRIS_ISSUE_PREFIX
from custom_components.stromkalkulator.config_flow import CONF_NORGESPRIS_STARTVALG
from custom_components.stromkalkulator.const import (
    CONF_AVGIFTSSONE,
    CONF_BOLIGTYPE,
    CONF_DSO,
    CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR,
    CONF_ENERGILEDD_DAG,
    CONF_ENERGILEDD_NATT,
    CONF_ENERGY_SENSOR,
    CONF_EXPORT_POWER_SENSOR,
    CONF_HAR_NORGESPRIS,
    CONF_KAPASITET_VARSEL_TERSKEL,
    CONF_POWER_SENSOR,
    CONF_SIKRINGSTRINN,
    CONF_SPOT_PRICE_SENSOR,
    CONF_SPOTPRIS_INKL_MVA,
    CONF_TARIFFMODUS,
    DOMAIN,
    TARIFF_ISSUE_PREFIX,
)
from custom_components.stromkalkulator.dso import DSO_LIST
from custom_components.stromkalkulator.norgespris_avtale import (
    CONF_NORGESPRIS_AVTALER,
    CONF_NORGESPRIS_FRA,
    har_norgespris_ved,
)
from custom_components.stromkalkulator.tariff import tariff_ved
from tests_ha._testpakke import MockConfigEntry

POWER_SENSOR = "sensor.konfig_power"
SPOT_SENSOR = "sensor.konfig_spot_price"
ENERGY_SENSOR = "sensor.konfig_energy"
EKSPORT_SENSOR = "sensor.konfig_export"
LEVERANDOR_SENSOR = "sensor.konfig_leverandorpris"

BKK = DSO_LIST["bkk"]


def _bkk_dagsats_i_dag() -> float:
    """BKKs dagsats i tariffen som gjelder i dag, slik coordinatoren slår den opp.

    Toppnivået i katalogen er bare tariffen før første versjon. Testene som
    sjekker at katalogen gjelder, må spørre etter tariffen på dagens dato,
    ellers ryker de av seg selv den dagen BKK får en ny versjon.
    """
    idag = dt_util.now().astimezone(ZoneInfo("Europe/Oslo")).date()
    return tariff_ved(DSO_LIST["bkk"], idag).energiledd_dag_eks_mva


@pytest.fixture(params=["som_katalogen_staar", "med_versjoner"])
def bkk_katalog(request, monkeypatch) -> None:
    """BKK slik katalogen står, og med syntetiske versjoner før og etter i dag.

    Den andre varianten er vakten for testene som sjekker at katalogen gjelder:
    en versjon har tatt over, så en test som leser toppnivået, ryker. Tallene
    er oppdiktet og finnes ikke hos noe nettselskap.
    """
    if request.param == "med_versjoner":
        fram = (date.today() + timedelta(days=200)).isoformat()
        versjoner = [
            {
                "gyldig_fra": gyldig_fra,
                "kilde": "https://example.invalid/prisliste",
                "energiledd_dag_eks_mva": dag,
                "energiledd_natt_eks_mva": 0.05,
                "kapasitetstrinn": [(5, 111), (float("inf"), 222)],
            }
            for gyldig_fra, dag in (("2026-01-01", 0.123), (fram, 0.234))
        ]
        monkeypatch.setitem(DSO_LIST, "bkk", {**BKK, "tariffversjoner": versjoner})
        assert _bkk_dagsats_i_dag() == 0.123


def _sett_states(hass: HomeAssistant) -> None:
    hass.states.async_set(POWER_SENSOR, "1500", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(EKSPORT_SENSOR, "0", {"unit_of_measurement": "W", "device_class": "power"})
    hass.states.async_set(SPOT_SENSOR, "1.20", {"unit_of_measurement": "NOK/kWh"})
    hass.states.async_set(LEVERANDOR_SENSOR, "0.05", {"unit_of_measurement": "NOK/kWh"})
    hass.states.async_set(
        ENERGY_SENSOR,
        "1000",
        {
            "unit_of_measurement": "kWh",
            "device_class": "energy",
            "state_class": "total_increasing",
        },
    )


def _basisdata(**overstyr) -> dict:
    data = {
        CONF_DSO: "bkk",
        CONF_BOLIGTYPE: "bolig",
        CONF_HAR_NORGESPRIS: False,
        CONF_POWER_SENSOR: POWER_SENSOR,
        CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
        CONF_SPOTPRIS_INKL_MVA: False,
        CONF_AVGIFTSSONE: "standard",
        CONF_KAPASITET_VARSEL_TERSKEL: 2.0,
    }
    data.update(overstyr)
    return data


async def _last(hass: HomeAssistant, entry: MockConfigEntry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry.runtime_data


# ---------------------------------------------------------------------------
# Migrering
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("bkk_katalog")
async def test_v1_migreres_helt_fram_til_v6(hass: HomeAssistant) -> None:
    """Hele kjeden skal komme fram når HA selv kaller migreringen.

    v1-entryet har energiledd lagret inkl. mva, slik feltet så ut den gangen.
    Underveis konverteres det til eks. mva, spotpris-flagget settes, unique_id
    blir entry_id, og til slutt får entryet en tariffmodus.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        data={
            CONF_DSO: "bkk",
            CONF_BOLIGTYPE: "bolig",
            CONF_NORGESPRIS_STARTVALG: "av",
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_AVGIFTSSONE: "standard",
            CONF_ENERGILEDD_DAG: 0.50,
            CONF_ENERGILEDD_NATT: 0.30,
        },
        unique_id="stromkalkulator_sensor.gammel",
    )

    await _last(hass, entry)

    assert entry.version == 6
    assert entry.unique_id == entry.entry_id
    assert entry.data[CONF_SPOTPRIS_INKL_MVA] is False
    # 0,50 inkl. mva blir 0,3187 eks. mva, og det er en annen sats enn BKKs
    # 0,2877. Brukeren skal få velge, og imens gjelder katalogen.
    assert entry.data[CONF_TARIFFMODUS] == "legacy_unconfirmed"
    assert entry.runtime_data.energiledd_dag_eks_mva == _bkk_dagsats_i_dag()


async def test_katalogsats_paa_v4_gir_catalog_uten_varsel(hass: HomeAssistant) -> None:
    """Den som allerede ligger riktig skal ikke merke noe som helst."""
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data=_basisdata(
            **{
                CONF_ENERGILEDD_DAG: BKK["energiledd_dag_eks_mva"],
                CONF_ENERGILEDD_NATT: BKK["energiledd_natt_eks_mva"],
            }
        ),
    )

    await _last(hass, entry)

    assert entry.data[CONF_TARIFFMODUS] == "catalog"
    assert CONF_ENERGILEDD_DAG not in entry.data
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}") is None


@pytest.mark.usefixtures("bkk_katalog")
async def test_avvikende_sats_gir_varsel_og_katalogberegning(hass: HomeAssistant) -> None:
    """Varselet reises der satsene spriker, og katalogen gjelder mens vi venter."""
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data=_basisdata(**{CONF_ENERGILEDD_DAG: 0.40, CONF_ENERGILEDD_NATT: 0.30}),
    )

    coordinator = await _last(hass, entry)

    assert entry.data[CONF_TARIFFMODUS] == "legacy_unconfirmed"
    assert entry.data[CONF_ENERGILEDD_DAG] == 0.40
    assert coordinator.energiledd_dag_eks_mva == _bkk_dagsats_i_dag()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}")
    assert issue is not None
    assert issue.is_fixable is True


# ---------------------------------------------------------------------------
# Options og reconfigure
# ---------------------------------------------------------------------------


async def test_options_fjerner_tomte_valgfrie_felt(hass: HomeAssistant) -> None:
    """Tømt energisensor, eksportmåler og leverandørpris skal forsvinne.

    Coordinatoren skal falle til riktig fallback etterpå: uten energisensor
    regnes forbruket fra effektsensoren, og baselinen er nullstilt.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{
                CONF_TARIFFMODUS: "catalog",
                CONF_ENERGY_SENSOR: ENERGY_SENSOR,
                CONF_EXPORT_POWER_SENSOR: EKSPORT_SENSOR,
                CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: LEVERANDOR_SENSOR,
            }
        ),
    )
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        resultat["flow_id"],
        user_input={
            CONF_DSO: "bkk",
            CONF_BOLIGTYPE: "bolig",
            CONF_AVGIFTSSONE: "standard",
            CONF_NORGESPRIS_STARTVALG: "av",
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_SPOTPRIS_INKL_MVA: False,
            CONF_KAPASITET_VARSEL_TERSKEL: 2.0,
        },
    )
    await hass.async_block_till_done()

    assert CONF_ENERGY_SENSOR not in entry.data
    assert CONF_EXPORT_POWER_SENSOR not in entry.data
    assert CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR not in entry.data
    coordinator = entry.runtime_data
    assert coordinator.energy_sensor is None
    assert coordinator._baseline is None


async def test_reconfigure_fjerner_tomte_valgfrie_felt(hass: HomeAssistant) -> None:
    """Samme regel gjennom reconfigure-inngangen."""
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{
                CONF_TARIFFMODUS: "catalog",
                CONF_ENERGY_SENSOR: ENERGY_SENSOR,
                CONF_EXPORT_POWER_SENSOR: EKSPORT_SENSOR,
                CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR: LEVERANDOR_SENSOR,
            }
        ),
    )
    await _last(hass, entry)

    resultat = await entry.start_reconfigure_flow(hass)
    await hass.config_entries.flow.async_configure(
        resultat["flow_id"],
        user_input={
            CONF_DSO: "bkk",
            CONF_BOLIGTYPE: "bolig",
            CONF_AVGIFTSSONE: "standard",
            CONF_NORGESPRIS_STARTVALG: "av",
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_SPOTPRIS_INKL_MVA: False,
            CONF_KAPASITET_VARSEL_TERSKEL: 2.0,
        },
    )
    await hass.async_block_till_done()

    assert CONF_ENERGY_SENSOR not in entry.data
    assert CONF_EXPORT_POWER_SENSOR not in entry.data
    assert CONF_ELECTRICITY_PROVIDER_PRICE_SENSOR not in entry.data


@pytest.mark.parametrize("inngang", ["reconfigure", "options"])
@pytest.mark.parametrize("endret", [False, True])
async def test_konfigurasjonsendring_har_en_reload_eier(
    hass: HomeAssistant, freezer, inngang: str, endret: bool
) -> None:
    """En virkelig endring lastes én gang; identisk lagring lastes ikke.

    Spionen lar HAs ekte reload kjøre, slik at både listeneren, coordinatoren
    og entitetsregisteret inngår. Første lagring normaliserer skjemastandardene.
    """
    freezer.move_to("2026-10-09T12:00:00+00:00")
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        title="Hjemme",
        unique_id="boligens_stabile_id",
        data=_basisdata(**{CONF_TARIFFMODUS: "catalog", "bevart_felt": "behold meg"}),
    )
    await _last(hass, entry)

    async def aapne():
        if inngang == "reconfigure":
            return await entry.start_reconfigure_flow(hass)
        return await hass.config_entries.options.async_init(entry.entry_id)

    manager = hass.config_entries.flow if inngang == "reconfigure" else hass.config_entries.options
    resultat = await aapne()
    await manager.async_configure(
        resultat["flow_id"], user_input=_frontend_forhaandsutfylling(resultat["data_schema"])
    )
    await hass.async_block_till_done()

    data_foer = dict(entry.data)
    coordinator_foer = entry.runtime_data
    registry = er.async_get(hass)
    ider_foer = {
        (e.entity_id, e.unique_id) for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    }
    assert ider_foer
    resultat = await aapne()
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    if endret:
        utfylt[CONF_NORGESPRIS_STARTVALG] = "fra_naa"

    with patch.object(hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload) as reload:
        resultat = await manager.async_configure(resultat["flow_id"], user_input=utfylt)
        await hass.async_block_till_done()

        if endret:
            reload.assert_awaited_once_with(entry.entry_id)
        else:
            reload.assert_not_awaited()

    if inngang == "reconfigure":
        assert resultat["type"] == "abort"
        assert resultat["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == "boligens_stabile_id"
    assert entry.title == "Hjemme"
    assert entry.version == 6
    forventet_avtale = {"2026": "2026-10-09T14:00:00+02:00"} if endret else {}
    assert entry.data == {**data_foer, CONF_HAR_NORGESPRIS: endret, "norgespris_avtaler": forventet_avtale}
    assert entry.data["bevart_felt"] == "behold meg"
    assert (entry.runtime_data is not coordinator_foer) is endret
    assert {
        (e.entity_id, e.unique_id) for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    } == ider_foer


@pytest.mark.parametrize("inngang", ["reconfigure", "options"])
@pytest.mark.parametrize(
    ("feil", "tilstand"),
    [
        (ConfigEntryNotReady("venter på sensor"), ConfigEntryState.SETUP_RETRY),
        (ConfigEntryError("oppsettet feilet"), ConfigEntryState.SETUP_ERROR),
    ],
)
@pytest.mark.parametrize("endret", [False, True])
async def test_lagring_laster_et_anlegg_som_ikke_kjorer(
    hass: HomeAssistant,
    freezer,
    inngang: str,
    feil: Exception,
    tilstand: ConfigEntryState,
    endret: bool,
) -> None:
    """Et anlegg som venter eller feilet har ingen listener som laster det om.

    Brukeren som retter valget, eller lagrer det samme etter å ha fikset
    sensoren, skal få anlegget i gang med en gang, ikke etter neste
    tilbakeoppringing eller aldri.
    """
    freezer.move_to("2026-10-09T12:00:00+00:00")
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata(**{CONF_TARIFFMODUS: "catalog"}))
    entry.add_to_hass(hass)
    with patch(
        "custom_components.stromkalkulator.NettleieCoordinator.async_config_entry_first_refresh",
        side_effect=feil,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is tilstand

    if inngang == "reconfigure":
        manager = hass.config_entries.flow
        resultat = await entry.start_reconfigure_flow(hass)
    else:
        manager = hass.config_entries.options
        resultat = await hass.config_entries.options.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    if endret:
        utfylt[CONF_NORGESPRIS_STARTVALG] = "fra_naa"
    await manager.async_configure(resultat["flow_id"], user_input=utfylt)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.data["har_norgespris"] is endret


async def test_energiledd_er_valgfritt_i_options(hass: HomeAssistant) -> None:
    """Skjemaet skal ikke kreve et energiledd på et kjent nettselskap.

    Var feltet påkrevd, ville hver lagring fryst katalogens sats på entryet,
    og da er vi tilbake til feilen dette retter.
    """
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata(**{CONF_TARIFFMODUS: "catalog"}))
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)

    felter = {str(nokkel): nokkel for nokkel in resultat["data_schema"].schema}
    assert type(felter[CONF_ENERGILEDD_DAG]).__name__ == "Optional"
    assert type(felter[CONF_ENERGILEDD_NATT]).__name__ == "Optional"
    # Negativ prøve på samme skjema: effektsensoren er fortsatt påkrevd, så
    # testen kan ikke gå grønn på at alt er valgfritt.
    assert type(felter[CONF_POWER_SENSOR]).__name__ == "Required"


async def test_utfylt_energiledd_gir_manual(hass: HomeAssistant) -> None:
    """Et tall i overstyringsfeltet er et bevisst valg og skal bli stående."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata(**{CONF_TARIFFMODUS: "catalog"}))
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        resultat["flow_id"],
        user_input={
            CONF_DSO: "bkk",
            CONF_BOLIGTYPE: "bolig",
            CONF_AVGIFTSSONE: "standard",
            CONF_NORGESPRIS_STARTVALG: "av",
            CONF_POWER_SENSOR: POWER_SENSOR,
            CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR,
            CONF_SPOTPRIS_INKL_MVA: False,
            CONF_ENERGILEDD_DAG: 0.42,
            CONF_KAPASITET_VARSEL_TERSKEL: 2.0,
        },
    )
    await hass.async_block_till_done()

    assert entry.data[CONF_TARIFFMODUS] == "manual"
    assert entry.data[CONF_ENERGILEDD_DAG] == 0.42
    assert entry.runtime_data.energiledd_dag_eks_mva == 0.42


# ---------------------------------------------------------------------------
# Reload
# ---------------------------------------------------------------------------


def _frontend_forhaandsutfylling(data_schema) -> dict:
    """Det HA-frontenden legger i feltene når skjemaet åpnes.

    Frontenden viser `suggested_value` der den finnes, ellers feltets `default`,
    og sender verdien tilbake ved lagring selv om brukeren ikke rørte feltet. Et
    felt uten begge deler står tomt og utelates fra `user_input`, bortsett fra
    påkrevde nedtrekk: der velger frontenden det første alternativet. En tom
    streng som forslag gir et tomt felt også der. Å regne det ut
    fra det ekte skjemaet, framfor å skrive opp en ordbok for hånd, er hele
    poenget: en test som fyller inn feltene selv kan aldri se hva skjemaet
    foreslo.
    """
    utfylt: dict = {}
    for nokkel, felt in data_schema.schema.items():
        foreslatt = (getattr(nokkel, "description", None) or {}).get("suggested_value")
        if foreslatt is not None:
            if foreslatt != "":
                utfylt[str(nokkel)] = foreslatt
            continue
        standard = getattr(nokkel, "default", None)
        if standard is not None and standard is not vol.UNDEFINED:
            verdi = standard()
            if verdi is not vol.UNDEFINED:
                utfylt[str(nokkel)] = verdi
        elif isinstance(nokkel, vol.Required) and isinstance(felt, SelectSelector):
            foerste = felt.config["options"][0]
            utfylt[str(nokkel)] = foerste if isinstance(foerste, str) else foerste["value"]
    return utfylt


async def test_legacy_skjema_foreslaar_ikke_den_utdaterte_satsen(hass: HomeAssistant) -> None:
    """Energiledd-feltet skal stå tomt for en entry som venter på svar.

    Sto den utdaterte satsen som `suggested_value`, ville frontenden sendt den
    tilbake ved en helt vanlig lagring, og `_sett_tariffmodus` ville lest et
    utfylt felt som et bevisst valg.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{
                CONF_TARIFFMODUS: "legacy_unconfirmed",
                CONF_ENERGILEDD_DAG: 0.40,
                CONF_ENERGILEDD_NATT: 0.30,
            }
        ),
    )
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])

    assert CONF_ENERGILEDD_DAG not in utfylt
    assert CONF_ENERGILEDD_NATT not in utfylt
    # Negativ prøve på samme skjema: de andre feltene er fortsatt fylt ut, så
    # testen kan ikke gå grønn på at skjemaet er tomt.
    assert utfylt[CONF_POWER_SENSOR] == POWER_SENSOR
    assert utfylt[CONF_DSO] == "bkk"


async def test_manual_skjema_foreslaar_brukerens_egen_sats(hass: HomeAssistant) -> None:
    """Den andre retningen: den som har skrevet et tall skal se det igjen.

    Uten forslaget måtte en manual-bruker skrive satsen på nytt hver gang han
    var innom innstillingene for å endre noe annet, ellers falt han til
    katalogen.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(**{CONF_TARIFFMODUS: "manual", CONF_ENERGILEDD_DAG: 0.42}),
    )
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])

    assert utfylt[CONF_ENERGILEDD_DAG] == 0.42


@pytest.mark.usefixtures("bkk_katalog")
async def test_lagring_uten_endring_laaser_ikke_den_utdaterte_satsen(hass: HomeAssistant) -> None:
    """Åpne innstillingene, trykk lagre, ikke rør noe: katalogen skal fortsatt gjelde.

    Dette er hele poenget med tariffmodusen. Sendte skjemaet den utdaterte
    satsen tilbake, ble entryet stående i `manual` med den gamle satsen, og
    satsvarselet forsvant fordi modusen ikke lenger var legacy. Brukeren hadde
    da mistet både satsoppdateringen og varselet som skulle fortalt ham om den,
    uten å ha gjort annet enn å se på innstillingene.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{
                CONF_TARIFFMODUS: "legacy_unconfirmed",
                CONF_ENERGILEDD_DAG: 0.40,
                CONF_ENERGILEDD_NATT: 0.30,
            }
        ),
    )
    await _last(hass, entry)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}")

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    await hass.config_entries.options.async_configure(resultat["flow_id"], user_input=utfylt)
    await hass.async_block_till_done()

    assert entry.data[CONF_TARIFFMODUS] == "catalog"
    assert CONF_ENERGILEDD_DAG not in entry.data
    assert CONF_ENERGILEDD_NATT not in entry.data
    assert entry.runtime_data.energiledd_dag_eks_mva == _bkk_dagsats_i_dag()
    # Varselet er borte fordi spørsmålet er besvart med «følg katalogen»
    # (kontrakt §6), ikke fordi satsen ble låst.
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}") is None


async def test_lagring_uten_endring_beholder_manual_satsen(hass: HomeAssistant) -> None:
    """Samme handling på en manual-entry skal ikke kaste satsen.

    Speilbildet av testen over: her *skal* skjemaet sende tallet tilbake, og
    entryet skal bli stående i manual med brukerens egen sats.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{CONF_TARIFFMODUS: "manual", CONF_ENERGILEDD_DAG: 0.42, CONF_ENERGILEDD_NATT: 0.31}
        ),
    )
    await _last(hass, entry)

    resultat = await hass.config_entries.options.async_init(entry.entry_id)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    await hass.config_entries.options.async_configure(resultat["flow_id"], user_input=utfylt)
    await hass.async_block_till_done()

    assert entry.data[CONF_TARIFFMODUS] == "manual"
    assert entry.data[CONF_ENERGILEDD_DAG] == 0.42
    assert entry.runtime_data.energiledd_dag_eks_mva == 0.42


async def test_reconfigure_uten_endring_laaser_ikke_den_utdaterte_satsen(hass: HomeAssistant) -> None:
    """Reconfigure tegner samme skjema og må svare likt."""
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=5,
        data=_basisdata(
            **{
                CONF_TARIFFMODUS: "legacy_unconfirmed",
                CONF_ENERGILEDD_DAG: 0.40,
                CONF_ENERGILEDD_NATT: 0.30,
            }
        ),
    )
    await _last(hass, entry)

    resultat = await entry.start_reconfigure_flow(hass)
    utfylt = _frontend_forhaandsutfylling(resultat["data_schema"])
    await hass.config_entries.flow.async_configure(resultat["flow_id"], user_input=utfylt)
    await hass.async_block_till_done()

    assert entry.data[CONF_TARIFFMODUS] == "catalog"
    assert CONF_ENERGILEDD_DAG not in entry.data


async def test_reload_beholder_unique_ider(hass: HomeAssistant) -> None:
    """Migrering og options skal ikke kunne skifte ut entitetene.

    Nye unique-id-er ville gitt hver bruker et nytt sett sensorer og en tom
    historikk. Entryet startes her på v4, migreres, lastes på nytt, og
    registeret sammenlignes før og etter.
    """
    _sett_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=4,
        data=_basisdata(**{CONF_ENERGILEDD_DAG: 0.40}),
    )
    await _last(hass, entry)

    registry = er.async_get(hass)
    entry_id = entry.entry_id
    foer = {oppforing.unique_id for oppforing in er.async_entries_for_config_entry(registry, entry_id)}
    assert foer

    await hass.config_entries.async_reload(entry_id)
    await hass.async_block_till_done()

    etter = {oppforing.unique_id for oppforing in er.async_entries_for_config_entry(registry, entry_id)}
    assert etter == foer
    assert entry.entry_id == entry_id


# ---------------------------------------------------------------------------
# Fix-flowen på tariffvarselet
# ---------------------------------------------------------------------------


async def _tariffvarsel_flow(hass: HomeAssistant, entry: MockConfigEntry):
    """Bygg fix-flowen mot HAs ekte RepairsFlow-baseklasse.

    Unit-testene stubber baseklassen, så de kan ikke si om `async_show_menu`
    finnes eller om den tar de argumentene vi gir den. Det avgjøres her.
    """
    from custom_components.stromkalkulator.repairs import async_create_fix_flow

    flow = await async_create_fix_flow(
        hass, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}", {"entry_id": entry.entry_id}
    )
    flow.hass = hass
    return flow


async def test_tariffvarselet_viser_to_valg(hass: HomeAssistant) -> None:
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=4, data=_basisdata(**{CONF_ENERGILEDD_DAG: 0.40}))
    await _last(hass, entry)

    resultat = await (await _tariffvarsel_flow(hass, entry)).async_step_init()

    assert resultat["type"] == "menu"
    assert resultat["menu_options"] == ["folg_katalog", "behold_manual"]


async def test_folg_katalog_skriver_modus_og_laster_paa_nytt(hass: HomeAssistant) -> None:
    """«Følg katalogen» fjerner satsen, og oppdateringen utløser en reload."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=4, data=_basisdata(**{CONF_ENERGILEDD_DAG: 0.40}))
    await _last(hass, entry)
    flow = await _tariffvarsel_flow(hass, entry)

    with patch.object(hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload) as reload:
        await flow.async_step_folg_katalog()
        await hass.async_block_till_done()
        reload.assert_awaited_once_with(entry.entry_id)

    assert entry.data[CONF_TARIFFMODUS] == "catalog"
    assert CONF_ENERGILEDD_DAG not in entry.data
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}") is None


async def test_behold_manual_gjor_satsen_gjeldende(hass: HomeAssistant) -> None:
    """«Behold mine satser» skal faktisk slå gjennom i beregningen etterpå."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=4, data=_basisdata(**{CONF_ENERGILEDD_DAG: 0.40}))
    await _last(hass, entry)
    flow = await _tariffvarsel_flow(hass, entry)

    await flow.async_step_behold_manual()
    await hass.async_block_till_done()

    assert entry.data[CONF_TARIFFMODUS] == "manual"
    assert entry.data[CONF_ENERGILEDD_DAG] == 0.40
    assert entry.runtime_data.energiledd_dag_eks_mva == 0.40
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{TARIFF_ISSUE_PREFIX}{entry.entry_id}") is None


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
async def test_norgespris_for_2027_forutsetter_ny_bekreftelse(hass, freezer, inngang):
    freezer.move_to("2027-01-19T12:00:00+00:00")
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata(har_norgespris=True))
    await _last(hass, entry)
    registry = ir.async_get(hass)
    issue_id = f"{NORGESPRIS_ISSUE_PREFIX}{entry.entry_id}"
    assert registry.async_get_issue(DOMAIN, issue_id) is not None
    assert har_norgespris_ved(entry.data, datetime(2026, 12, 31, 22, 59, tzinfo=UTC))
    assert not har_norgespris_ved(entry.data, datetime(2026, 12, 31, 23, tzinfo=UTC))

    if inngang == "options":
        manager = hass.config_entries.options
        flow = await manager.async_init(entry.entry_id)
    else:
        manager = hass.config_entries.flow
        flow = await entry.start_reconfigure_flow(hass)

    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    assert valg[CONF_NORGESPRIS_STARTVALG] == "av"
    assert CONF_NORGESPRIS_FRA not in {str(felt) for felt in flow["data_schema"].schema}
    valg[CONF_NORGESPRIS_STARTVALG] = "fra_nyttaar"
    svar = await manager.async_configure(flow["flow_id"], user_input=valg)
    assert svar["type"] == ("abort" if inngang == "reconfigure" else "create_entry")
    await hass.async_block_till_done()
    assert registry.async_get_issue(DOMAIN, issue_id) is None

    assert entry.data[CONF_NORGESPRIS_AVTALER] == {
        "2026": "2025-10-01T00:00:00+02:00",
        "2027": "2027-01-01T00:00:00+01:00",
    }

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    assert valg[CONF_NORGESPRIS_STARTVALG] == "behold"

    # Lagring av andre innstillinger skal ikke flytte den lagrede datoen.
    valg[CONF_KAPASITET_VARSEL_TERSKEL] = 1.0
    svar = await hass.config_entries.options.async_configure(flow["flow_id"], user_input=valg)
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.data[CONF_NORGESPRIS_AVTALER]["2027"] == "2027-01-01T00:00:00+01:00"

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg[CONF_NORGESPRIS_STARTVALG] = "velg_tid"
    svar = await hass.config_entries.options.async_configure(flow["flow_id"], user_input=valg)
    assert svar["step_id"] == "norgespris_start"
    assert _frontend_forhaandsutfylling(svar["data_schema"])[CONF_NORGESPRIS_FRA] == "2027-01-01T00:00:00"
    svar = await hass.config_entries.options.async_configure(
        flow["flow_id"], user_input={CONF_NORGESPRIS_FRA: "2027-01-20T23:59:00"}
    )
    assert svar["errors"] == {CONF_NORGESPRIS_FRA: "norgespris_fra_januar"}
    svar = await hass.config_entries.options.async_configure(
        flow["flow_id"], user_input={CONF_NORGESPRIS_FRA: "2027-01-21T10:30:00"}
    )
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()
    assert not har_norgespris_ved(entry.data, datetime(2027, 1, 21, 9, 29, tzinfo=UTC))
    assert har_norgespris_ved(entry.data, datetime(2027, 1, 21, 9, 30, tzinfo=UTC))

    flow = await hass.config_entries.options.async_init(entry.entry_id)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg[CONF_NORGESPRIS_STARTVALG] = "av"
    svar = await hass.config_entries.options.async_configure(flow["flow_id"], user_input=valg)
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.data[CONF_NORGESPRIS_AVTALER] == {
        "2026": "2025-10-01T00:00:00+02:00",
        "2027": None,
    }
    assert registry.async_get_issue(DOMAIN, issue_id) is None


async def test_nytt_anlegg_i_2027_lagrer_virkningstid_fra_oppsettet(hass, freezer):
    freezer.move_to("2027-01-06T10:00:00+00:00")
    _sett_states(hass)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["step_id"] == "user"
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg.update(
        {
            CONF_DSO: "bkk",
            CONF_NORGESPRIS_STARTVALG: "fra_nyttaar",
        }
    )
    svar = await hass.config_entries.flow.async_configure(flow["flow_id"], user_input=valg)
    assert svar["step_id"] == "sensors"
    svar = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        user_input={CONF_POWER_SENSOR: POWER_SENSOR, CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR},
    )
    assert svar["type"] == "create_entry"
    await hass.async_block_till_done()
    entry = svar["result"]
    assert entry.data[CONF_NORGESPRIS_AVTALER] == {"2027": "2027-01-01T00:00:00+01:00"}
    assert CONF_NORGESPRIS_FRA not in entry.data


@pytest.mark.parametrize(
    ("tidspunkt", "fra_nyttaar", "fra_naa"),
    [
        ("2027-01-14T22:59:00+00:00", True, False),
        ("2027-01-14T23:00:00+00:00", True, False),
        ("2027-01-20T22:59:59+00:00", True, False),
        ("2027-01-20T23:00:00+00:00", True, True),
        ("2028-01-15T00:00:00+00:00", True, True),
        ("2028-02-18T12:00:00+00:00", True, True),
        ("2028-03-01T12:00:00+00:00", False, True),
    ],
)
async def test_norgespris_startvalg_folger_norsk_kalender(hass, freezer, tidspunkt, fra_nyttaar, fra_naa):
    freezer.move_to(tidspunkt)
    resultat = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    valg = resultat["data_schema"].schema[CONF_NORGESPRIS_STARTVALG].config["options"]
    assert ("fra_nyttaar" in valg) is fra_nyttaar
    assert ("fra_naa" in valg) is fra_naa
    assert "velg_tid" in valg
    assert "behold" not in valg


async def test_nytt_anlegg_med_manuell_norgespris_ferdigstiller_forst_etter_datosteg(hass, freezer):
    freezer.move_to("2027-09-12T10:00:00+00:00")
    _sett_states(hass)
    manager = hass.config_entries.flow
    flow = await manager.async_init(DOMAIN, context={"source": "user"})
    flow_id = flow["flow_id"]

    svar = await manager.async_configure(
        flow_id,
        user_input={
            CONF_DSO: "bkk",
            CONF_BOLIGTYPE: "bolig",
            CONF_NORGESPRIS_STARTVALG: "velg_tid",
        },
    )
    assert svar["step_id"] == "norgespris_start"
    assert not hass.config_entries.async_entries(DOMAIN)

    svar = await manager.async_configure(flow_id, user_input={CONF_NORGESPRIS_FRA: "2027-09-12T14:00:00"})
    assert svar["step_id"] == "sensors"
    svar = await manager.async_configure(
        flow_id, user_input={CONF_POWER_SENSOR: POWER_SENSOR, CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR}
    )
    await hass.async_block_till_done()
    assert svar["type"] == "create_entry"
    entry = svar["result"]
    assert entry.data[CONF_NORGESPRIS_AVTALER] == {"2027": "2027-09-12T14:00:00+02:00"}
    assert CONF_NORGESPRIS_STARTVALG not in entry.data
    assert CONF_NORGESPRIS_FRA not in entry.data
    assert not har_norgespris_ved(entry.data, datetime(2027, 9, 12, 11, 59, tzinfo=UTC))
    assert har_norgespris_ved(entry.data, datetime(2027, 9, 12, 12, tzinfo=UTC))


async def _aapne_innstillinger(hass: HomeAssistant, entry, inngang: str) -> tuple:
    if inngang == "reconfigure":
        return hass.config_entries.flow, await entry.start_reconfigure_flow(hass)
    return hass.config_entries.options, await hass.config_entries.options.async_init(entry.entry_id)


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
async def test_datosteget_avviser_feil_periode_og_taaler_ny_innlasting(hass, freezer, inngang):
    """Et avvist tidspunkt blir stående, og ingenting lagres før det er gyldig."""
    freezer.move_to("2027-09-12T10:00:00+00:00")
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata(har_norgespris=True))
    await _last(hass, entry)
    data_foer = dict(entry.data)
    manager, flow = await _aapne_innstillinger(hass, entry, inngang)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    valg[CONF_NORGESPRIS_STARTVALG] = "velg_tid"
    svar = await manager.async_configure(flow["flow_id"], user_input=valg)
    assert svar["step_id"] == "norgespris_start"

    # Avtaleperioden for 2026 er over, og et klokkeslett midt i sommertidsspranget finnes ikke.
    for tidspunkt, vist in (
        ("2026-12-01T10:00:00", "2026-12-01T10:00:00"),
        ("2028-01-01T00:00:00", "2028-01-01T00:00:00"),
        ("2027-03-28T02:30:00", None),
    ):
        svar = await manager.async_configure(flow["flow_id"], user_input={CONF_NORGESPRIS_FRA: tidspunkt})
        assert svar["step_id"] == "norgespris_start"
        assert svar["errors"] == {CONF_NORGESPRIS_FRA: "norgespris_fra_ugyldig"}
        assert _frontend_forhaandsutfylling(svar["data_schema"]).get(CONF_NORGESPRIS_FRA) == vist
    assert dict(entry.data) == data_foer

    # Nettleseren henter steget på nytt uten data når dialogen åpnes igjen.
    svar = await manager.async_configure(flow["flow_id"])
    assert (svar["step_id"], svar["errors"]) == ("norgespris_start", {})

    svar = await manager.async_configure(
        flow["flow_id"], user_input={CONF_NORGESPRIS_FRA: "2027-09-01T08:00:00"}
    )
    assert svar["type"] == ("abort" if inngang == "reconfigure" else "create_entry")
    await hass.async_block_till_done()
    assert entry.data[CONF_NORGESPRIS_AVTALER] == {
        "2026": "2025-10-01T00:00:00+02:00",
        "2027": "2027-09-01T08:00:00+02:00",
    }


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
@pytest.mark.parametrize("felt", [CONF_POWER_SENSOR, CONF_SPOT_PRICE_SENSOR])
async def test_paakrevd_sensor_kan_ikke_toemmes(hass, inngang, felt):
    """Skjemaet avviser et tomt eller utelatt felt før integrasjonen får det."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=5, data=_basisdata())
    await _last(hass, entry)
    data_foer = dict(entry.data)
    manager, flow = await _aapne_innstillinger(hass, entry, inngang)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    for tomt in ("", None):
        with pytest.raises((InvalidData, vol.Invalid)):
            await manager.async_configure(flow["flow_id"], user_input={**valg, felt: tomt})
    assert dict(entry.data) == data_foer


@pytest.mark.parametrize("felt", [CONF_POWER_SENSOR, CONF_SPOT_PRICE_SENSOR])
async def test_oppsett_uten_paakrevd_sensor_avvises(hass, felt):
    _sett_states(hass)
    manager = hass.config_entries.flow
    flow = await manager.async_init(DOMAIN, context={"source": "user"})
    flow = await manager.async_configure(
        flow["flow_id"], user_input={CONF_DSO: "bkk", CONF_BOLIGTYPE: "bolig"}
    )
    valg = {CONF_POWER_SENSOR: POWER_SENSOR, CONF_SPOT_PRICE_SENSOR: SPOT_SENSOR}
    del valg[felt]
    for ugyldig in (valg, {**valg, felt: ""}, {**valg, felt: None}):
        with pytest.raises((InvalidData, vol.Invalid)):
            await manager.async_configure(flow["flow_id"], user_input=ugyldig)
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_innstillinger_med_ukjent_nettselskap_kan_rettes(hass):
    """Et nettselskap som ikke finnes i katalogen, skal kunne byttes i skjemaet."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata(**{CONF_DSO: "finnes_ikke"}))
    entry.add_to_hass(hass)
    manager, flow = await _aapne_innstillinger(hass, entry, "reconfigure")
    assert CONF_SIKRINGSTRINN not in flow["data_schema"].schema
    valg = {**_frontend_forhaandsutfylling(flow["data_schema"]), CONF_DSO: "bkk"}
    svar = await manager.async_configure(flow["flow_id"], user_input=valg)
    assert svar["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_DSO] == "bkk"
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize("inngang", ["options", "reconfigure"])
async def test_sikringsraden_velges_aldri_for_brukeren(hass, inngang):
    """Uten lagret rad står feltet tomt, så en lagring ikke gjetter fastleddet."""
    _sett_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, version=6, data=_basisdata(**{CONF_DSO: "alut"}))
    await _last(hass, entry)
    manager, flow = await _aapne_innstillinger(hass, entry, inngang)
    valg = _frontend_forhaandsutfylling(flow["data_schema"])
    assert CONF_SIKRINGSTRINN not in valg
    with pytest.raises((InvalidData, vol.Invalid)):
        await manager.async_configure(flow["flow_id"], user_input=valg)
    await manager.async_configure(flow["flow_id"], user_input={**valg, CONF_SIKRINGSTRINN: "over_3x125a"})
    await hass.async_block_till_done()
    assert entry.data[CONF_SIKRINGSTRINN] == "over_3x125a"
