"""Ett lokalt, skrivebeskyttet panel for alle lastede anlegg."""

from __future__ import annotations

import asyncio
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

from . import sensor
from .const import DOMAIN, get_norgespris_max_kwh, get_stromstotte_max_kwh
from .norgespris_avtale import OSLO, norgespris_start_ved
from .panelgrunnlag import byttet_etter_oppsett, fakturakompensasjon, full_dekning, lukkede_prishull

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
            await panel_custom.async_register_panel(
                hass,
                frontend_url_path=DOMAIN,
                webcomponent_name="ha-panel-stromkalkulator",
                sidebar_title="Strøm",
                sidebar_icon="mdi:lightning-bolt-outline",
                module_url=_URL,
            )
            panel.owned = hass.data[frontend.DATA_PANELS][DOMAIN]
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
    """Hent bare visningsfelt. Sensorenes egenskaper ivaretar samme vilkår for ukjente beløp."""
    coordinator = entry.runtime_data
    result: dict[str, Any] = {"id": entry.entry_id, "title": entry.title}
    if not coordinator.last_update_success or not coordinator.data:
        return result
    data = coordinator.data
    # Les de samme egenskapene som entitetsplattformen, uten å registrere
    # entiteter, slå på valgfri historikk eller opprette flere lyttere.
    args = (coordinator, entry)
    grid = sensor.MaanedligNettleieSensor(*args)
    previous = sensor.ForrigeMaanedNettleieSensor(*args)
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
    start = norgespris_start_ved(entry.data, month)
    cost = sensor.AkkumulertKostnadSensor(*args)
    result.update(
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
        and byttet_etter_oppsett(start, month, created if known and month < created else None),
        kraftkostnad=(cost.extra_state_attributes or {}).get("strompris_kr"),
        pris=sensor.StromprisPerKwhEtterStotteSensor(*args).native_value,
        spotpris=data["spot_price"] if data["spot_price_valid"] else None,
        stromstotte=sensor.StromstotteSensor(*args).native_value,
        # Avgiftene er allerede inkludert i satsen. Del opp samme målepunkt
        # med samme presisjon som prisfeltene, også ved tariffskifte.
        energiledd_uten_avgifter=round(
            data["energiledd"] - data["forbruksavgift_inkl_mva"] - data["enova_inkl_mva"], 4
        ),
        spot_etter_stotte=sensor.SpotprisEtterStotteSensor(*args).native_value,
        stromstotte_tak=get_stromstotte_max_kwh(data["boligtype"]),
        tak=get_norgespris_max_kwh(data["boligtype"]),
        norgespris=sensor.StromprisNorgesprisSensor(*args).native_value,
        besparelse=sensor.MaanedligNorgesprisDifferanseSensor(*args).native_value,
        kostnad=cost.native_value,
        estimat=sensor.estimert_maanedskostnad(data),
        nettleie=sensor.MaanedligTotalSensor(*args).native_value,
        ledd=grid.extra_state_attributes,
        fastledd=sensor.KapasitetstrinnSensor(*args).native_value,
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
    mangler_kraftpris = data["kwh_uten_pris"] > 1e-9 and (
        not data["har_norgespris"] or result["byttet_i_maaneden"] or data["norgespris_over_tak"]
    )
    if mangler_kraftpris:
        result["estimat"] = None
        if data["monthly_consumption_total_kwh"] - data["kwh_uten_pris"] < 0.0005:
            result["kraftkostnad"] = result["kostnad"] = result["daily_cost_kr"] = None
    result.update(
        lukket_uten_pris=uten,
        lukket_delvis_pris=delvis,
        komplett=not mangler_kraftpris
        and data["monthly_stromstotte_kr"] is not None
        and not result["opprettet_i_maaneden"]
        and full_dekning(kvalitet),
    )
    # En åpen time uten noen pris kan ikke inngå som et nullbeløp.
    result["kompensasjon"], result["kompensasjon_status"] = fakturakompensasjon(
        sensor.MaanedligNorgesprisKompensasjonSensor(*args).native_value if data["har_norgespris"] else None,
        data["monthly_consumption_total_kwh"],
        {**kvalitet, "kwh_uten_pris": data["kwh_uten_pris"], "kwh_delvis_pris": data["kwh_delvis_pris"]},
        byttet=result["byttet_i_maaneden"],
        sen_start=result["opprettet_i_maaneden"],
    )
    if result["fastledd"] is None:
        for field_name in ("nettleie", "kostnad", "estimat", "daily_cost_kr"):
            result[field_name] = None
        if result["ledd"] is not None:
            result["ledd"]["kapasitetsledd_kr"] = None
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
        previous_agreement = norgespris_start_ved(entry.data, previous_start)
        sen_start = known and previous_start < created < month
        belop, status = fakturakompensasjon(
            sensor.ForrigeMaanedNorgesprisKompensasjonSensor(*args).native_value
            if data.get("previous_month_har_norgespris")
            else None,
            data["previous_month_consumption_total_kwh"],
            quality,
            byttet=bool(
                previous_agreement
                and previous_agreement < month
                and byttet_etter_oppsett(previous_agreement, previous_start, created if sen_start else None)
            ),
            sen_start=sen_start,
        )
        result.update(
            opprettet_forrige_maaned=sen_start,
            forrige_nettleie=previous.native_value,
            forrige_ledd=previous.extra_state_attributes,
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
                    "avvist_kwh",
                    "avregning_ufullstendig",
                )
            },
        )
    result["historikk"] = [history[m] for m in sorted(history, reverse=True)]
    return result
