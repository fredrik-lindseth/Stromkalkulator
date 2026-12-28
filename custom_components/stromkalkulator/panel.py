"""Ett lokalt, skrivebeskyttet panel for alle lastede anlegg."""

from __future__ import annotations

import asyncio
import inspect
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.loader import async_get_integration

from . import sensorgrunnlag as grunnlag
from .const import DOMAIN, get_norgespris_max_kwh, get_stromstotte_max_kwh
from .fakturarapport import sum_nettleie
from .kostnadsposter import komplett_kostnad, kostnadsposter
from .norgespris_avtale import OSLO
from .panelgrunnlag import fakturakompensasjon, full_dekning, lukkede_prishull, sammenligning

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
_KEY = f"{DOMAIN}_panel"
_URL = f"/{DOMAIN}/panel.js"


@dataclass
class _Panel:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    entries: set[str] = field(default_factory=set)
    registered: bool = False
    owned: Any = None


async def async_setup_panel(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Del statisk rute og kommando på tvers av omstarter av enkeltanlegg."""
    panel: _Panel = hass.data.setdefault(_KEY, _Panel())
    async with panel.lock:
        if not panel.registered:
            path = Path(__file__).with_name("panel.js")
            await hass.http.async_register_static_paths([StaticPathConfig(_URL, str(path), False)])
            websocket_api.async_register_command(hass, _oversikt)
            panel.registered = True
        if panel.owned is None:
            if DOMAIN in hass.data.get(frontend.DATA_PANELS, {}):
                raise ValueError("Paneladressen er allerede i bruk")
            # panel.js legger inn luft for hakk og hjemindikator selv.
            kan_melde = "handle_safe_area" in inspect.signature(panel_custom.async_register_panel).parameters
            valg: dict[str, Any] = {"handle_safe_area": True} if kan_melde else {}
            # Uten versjon i adressen kan nettleseren kjøre gammel panel.js etter oppgradering.
            versjon = (await async_get_integration(hass, DOMAIN)).version
            await panel_custom.async_register_panel(
                hass,
                frontend_url_path=DOMAIN,
                webcomponent_name="ha-panel-stromkalkulator",
                sidebar_title="Strøm",
                sidebar_icon="mdi:lightning-bolt-outline",
                module_url=f"{_URL}?v={versjon}",
                **valg,
            )
            panel.owned = hass.data[frontend.DATA_PANELS][DOMAIN]
            if not kan_melde:
                # Frontenden i 2026.8 leser flagget, men parameteren kom først i 2026.9.
                panel.owned.config["_panel_custom"]["handle_safe_area"] = True
        panel.entries.add(entry.entry_id)

    @callback
    def unload() -> None:
        panel.entries.discard(entry.entry_id)
        if not panel.entries:
            if hass.data.get(frontend.DATA_PANELS, {}).get(DOMAIN) is panel.owned:
                frontend.async_remove_panel(hass, DOMAIN)
            panel.owned = None

    entry.async_on_unload(unload)


@websocket_api.websocket_command({"type": f"{DOMAIN}/panel"})
@callback
def _oversikt(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Panelet sammenstiller også verdier fra valgfrie, deaktiverte entiteter."""
    user = connection.user
    if not (user.is_admin or user.permissions.access_all_entities(POLICY_READ)):
        connection.send_error(msg["id"], "unauthorized", "Panelet krever lesetilgang til alle entiteter")
        return
    anlegg = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        try:
            anlegg.append(_anlegg(entry))
        except Exception:
            # Hold valget stabilt og de andre anleggene tilgjengelige.
            _LOGGER.exception("Kunne ikke bygge panelet for anlegg %s", entry.entry_id)
            anlegg.append({"id": entry.entry_id, "title": entry.title})
    connection.send_result(msg["id"], anlegg)


def _sensornavn(hass: HomeAssistant, entity_id: str | None) -> str | None:
    """Les gjeldende visningsnavn uten å sende en entitets-ID som reserve."""
    state = hass.states.get(entity_id) if entity_id else None
    navn = state.attributes.get("friendly_name") if state is not None else None
    if not isinstance(navn, str) or not navn.strip() or navn.strip() == entity_id:
        return None
    return navn.strip()


def _anlegg(entry: ConfigEntry) -> dict[str, Any]:
    """Hent bare visningsfelt og bruk samme beregningsgrunnlag som sensorene."""
    coordinator = entry.runtime_data
    result: dict[str, Any] = {"id": entry.entry_id, "title": entry.title}
    if not coordinator.last_update_success or not coordinator.data:
        return result
    data = coordinator.data
    fields = (
        "dso",
        "is_day_rate",
        "har_norgespris",
        "norgespris_over_tak",
        "energiledd",
        "forbruksavgift_inkl_mva",
        "enova_inkl_mva",
        "daily_cost_kr",
        "monthly_consumption_total_kwh",
        "monthly_consumption_dag_kwh",
        "monthly_consumption_natt_kwh",
        "monthly_stromstotte_kr",
        "fastledd_metode",
        "fastledd_grunnlag_kw",
        "fastledd_mangler_sikringsvalg",
        "kapasitet_varsel",
        "trinnforskjell_kr_mnd",
        "margin_neste_trinn_kw",
        "spot_price_valid",
        "spotpris_alder_minutter",
        "spotpris_mva_endret",
        "dagens_spotpris_mva_endret",
        "previous_month_spotpris_mva_endret",
        "kwh_uten_pris",
        "kwh_delvis_pris",
        "avregning_ufullstendig",
        "avregning_avvist_kwh",
        "bokforte_timer",
        "avregning_sist_observert",
        "avgifter_sats_kjent",
        "stromstotte_sats_kjent",
        "norgespris_sats_kjent",
        "previous_month_name",
        "previous_month_consumption_total_kwh",
        "previous_month_har_norgespris",
    )
    result.update({key: data.get(key) for key in fields})
    # Besparelsen bytter fortegn ved avtalestart. Etter et bytte midt i
    # måneden kan ikke månedens sum tilskrives den ene ordningen.
    month = datetime.fromisoformat(f"{data['current_month']}-01").replace(tzinfo=OSLO)
    report = data["avregning_grunnlag"]
    updated = report["oppdatert"]
    # Gamle HA-oppsett kan ha Unix-epoken som ukjent opprettelsestid.
    created = entry.created_at.astimezone(OSLO)
    known = 0 < created.timestamp() <= updated.timestamp()
    # Absolutt tid gir riktig antall timer også i mars og oktober.
    elapsed = int((updated.timestamp() - month.timestamp()) // 3600)
    foerste = report.get("foerste_maaling")
    result.update(
        foerste_maaling=foerste.astimezone(OSLO).isoformat() if foerste else None,
        opprettet=created.isoformat() if known else None,
        opprettet_i_maaneden=known and created > month,
        avsluttede_timer=elapsed
        if updated.astimezone(OSLO).strftime("%Y-%m") == data["current_month"]
        else None,
        forbrukskilde_navn=_sensornavn(
            coordinator.hass, coordinator.energy_sensor or coordinator.power_sensor
        ),
        spotpriskilde_navn=_sensornavn(coordinator.hass, coordinator.spot_price_sensor),
        fra_energimaaler=report["siste_energistand_kwh"] is not None
        if data["avregning_sist_observert"]
        else None,
        byttet_i_maaneden=data["har_norgespris"]
        and coordinator.forbruk_foer_norgespris(data["current_month"], data["monthly_consumption_total_kwh"]),
        kraftkostnad=grunnlag.kraftkostnad(data),
        pris=grunnlag.pris_naa(data),
        spotpris=data["spot_price"] if data["spot_price_valid"] else None,
        stromstotte=grunnlag.spotavhengig(data, "stromstotte"),
        # Avgiftene er allerede inkludert i satsen. Del opp samme målepunkt
        # med samme presisjon som prisfeltene, også ved tariffskifte.
        energiledd_uten_avgifter=round(
            data["energiledd"] - data["forbruksavgift_inkl_mva"] - data["enova_inkl_mva"], 4
        ),
        spot_etter_stotte=grunnlag.spotavhengig(data, "spotpris_etter_stotte"),
        stromstotte_tak=get_stromstotte_max_kwh(data["boligtype"]),
        tak=get_norgespris_max_kwh(data["boligtype"]),
        norgespris=grunnlag.norgespris_naa(data),
        besparelse=grunnlag.besparelse(data),
        kostnad=grunnlag.akkumulert_kostnad(data),
        estimat=grunnlag.estimert_maanedskostnad(data, updated),
        nettleie=grunnlag.nettleie_etter_stotte(data),
        ledd=grunnlag.nettleieposter(data),
        fastledd=grunnlag.fastledd(data),
        topper=[{"dato": day, "time": peak.hour, "kw": peak.kw} for day, peak in data["top_3_days"].items()],
        problemer=sorted({p["input"] for p in data["input_problemer"]}),
    )
    uten, delvis = lukkede_prishull(data)
    kvalitet = {
        "paagaaende": True,
        "timer_i_maaneden": result["avsluttede_timer"],
        "forbruk_i_aapen_time": data["monthly_consumption_total_kwh"] > 0,
        "bokforte_intervaller": result["bokforte_timer"],
        "avvist_kwh": data["avregning_avvist_kwh"],
        "avregning_ufullstendig": data["avregning_ufullstendig"],
        "kwh_uten_pris": uten,
        "kwh_delvis_pris": delvis,
    }
    # En åpen time kan fremdeles få pris, men beløpene er ikke ferdige.
    spotavhengig = not grunnlag.fastpris_aktiv(data) or result["byttet_i_maaneden"]
    mangler_kraftpris = data["kwh_uten_pris"] > 1e-9 and spotavhengig
    if mangler_kraftpris:
        result["estimat"] = None
        if data["monthly_consumption_total_kwh"] - data["kwh_uten_pris"] < 0.0005:
            result["kraftkostnad"] = result["kostnad"] = None
            if not report.get("dagsposter"):
                result["daily_cost_kr"] = None
    dekning = (
        not mangler_kraftpris
        and data["monthly_stromstotte_kr"] is not None
        and not result["opprettet_i_maaneden"]
        and full_dekning(kvalitet if spotavhengig else {**kvalitet, "kwh_uten_pris": 0, "kwh_delvis_pris": 0})
    )
    result.update(
        lukket_uten_pris=uten,
        lukket_delvis_pris=delvis,
    )
    result["sammenligning"] = sammenligning(result)
    # En åpen time uten noen pris kan ikke inngå som et nullbeløp.
    result["kompensasjon"], result["kompensasjon_status"] = fakturakompensasjon(
        grunnlag.kompensasjon(data) if data["har_norgespris"] else None,
        data["monthly_consumption_total_kwh"],
        {**kvalitet, "kwh_uten_pris": data["kwh_uten_pris"], "kwh_delvis_pris": data["kwh_delvis_pris"]},
        byttet=result["byttet_i_maaneden"],
        sen_start=result["opprettet_i_maaneden"],
        mva_endret=bool(result["spotpris_mva_endret"]),
    )
    if result["fastledd"] is None:
        for field_name in ("nettleie", "kostnad", "estimat", "daily_cost_kr"):
            result[field_name] = None
        if result["ledd"] is not None:
            result["ledd"]["kapasitetsledd_kr"] = None
    dag = kostnadsposter(data, result, dag=True)
    maaned = kostnadsposter(data, result, dag=False)
    result.update(
        kostnadsposter={"dag": dag, "maaned": maaned},
        daily_cost_kr=dag["total_kr"],
        dagens_komplett=komplett_kostnad(dag),
        komplett=dekning and komplett_kostnad(maaned),
    )
    history = coordinator.arkivert_datakvalitet()
    if data["previous_month_name"]:
        previous_start = (month - timedelta(days=1)).replace(day=1)
        archived = history.get(previous_start.strftime("%Y-%m"))
        quality = data.get("previous_month_datakvalitet") or {}
        # En eldre lagringsfil kan ha timer i boken, men mangle kvalitet på
        # fakturasnapshotet. Koble bare ved samme måned og samme forbruk.
        if (
            archived
            and archived["navn"] == data["previous_month_name"]
            and archived["kwh"] == data["previous_month_consumption_total_kwh"]
        ):
            if not quality:
                quality = archived
            history.pop(previous_start.strftime("%Y-%m"))
        sen_start = known and previous_start < created < month
        belop, status = fakturakompensasjon(
            grunnlag.kompensasjon(data, forrige=True) if data.get("previous_month_har_norgespris") else None,
            data["previous_month_consumption_total_kwh"],
            quality,
            byttet=bool(data.get("previous_month_har_norgespris"))
            and coordinator.forbruk_foer_norgespris(
                previous_start.strftime("%Y-%m"), data["previous_month_consumption_total_kwh"] or 0.0
            ),
            sen_start=sen_start,
            mva_endret=bool(result["previous_month_spotpris_mva_endret"]),
        )
        result.update(
            opprettet_forrige_maaned=sen_start,
            forrige_nettleie=grunnlag.forrige_nettleie(data),
            forrige_nettleie_for_stotte=sum_nettleie(data),
            forrige_ledd=grunnlag.forrige_poster(data),
            forrige_kompensasjon=belop,
            forrige_kompensasjon_status=status,
            forrige_dekning={
                k: quality.get(k)
                for k in (
                    "timer_i_maaneden",
                    "sluttmaaling",
                    "bokforte_intervaller",
                    "kwh_uten_pris",
                    "kwh_delvis_pris",
                    "kwh_estimert",
                    "avvist_kwh",
                    "avregning_ufullstendig",
                )
            },
        )
    result["historikk"] = [history[m] for m in sorted(history, reverse=True)]
    return result
