// HA sender location-changed ved pushState. Nettleseren kan sende både
// popstate og hashchange for samme navigasjon.
const routeEvents = ["location-changed", "popstate", "hashchange"];
const pages = {
  oversikt: "Oversikt",
  nettleie: "Nettleie",
  faktura: "Fakturakontroll",
  norgespris: "Sammenlign",
  datakvalitet: "Datakvalitet",
};
const shortNames = { faktura: "Faktura", datakvalitet: "Data" };
const tabIcons = {
  oversikt: "view-dashboard-outline",
  nettleie: "transmission-tower",
  norgespris: "scale-balance",
  faktura: "file-check-outline",
  datakvalitet: "heart-pulse",
};
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const fmt = (n, p = 2) =>
  Number.isFinite(n)
    ? n.toLocaleString("nb-NO", { minimumFractionDigits: p, maximumFractionDigits: p })
    : "–";
const kr = (n) => (Number.isFinite(n) ? fmt(n) + " kr" : "Ukjent");
// Kallet gir bare en feilkode. Teksten velges her, der språket er kjent.
function errorText(code, language) {
  const norwegian = /^(nb|nn|no)/.test(language ?? "nb");
  if (code === "unauthorized")
    return norwegian
      ? "Panelet krever lesetilgang til alle entiteter."
      : "The panel requires read access to all entities.";
  return norwegian
    ? "Fikk ikke hentet data fra Strømkalkulator."
    : "Could not get data from Strømkalkulator.";
}
const icon = (name) => `<ha-icon icon="mdi:${name}"></ha-icon>`;
const row = (title, value) => `<div class="line"><span>${title}</span><b>${value}</b></div>`;
const note = (message, alert = false) =>
  alert
    ? `<ha-alert alert-type="warning">${message}</ha-alert>`
    : `<div class="note">${icon("information-outline")}<span>${message}</span></div>`;
const heading = (name, title, period = "") =>
  `<div class="line"><h2>${icon(name)}${title}</h2><span class="sub">${period}</span></div>`;
const amount = (n, unit = "kr") => `<div class="mainval">${fmt(n)} <small>${unit}</small></div>`;
function wholeKroner(value, small = false) {
  if (!Number.isFinite(value)) return "Ukjent";
  const number = value > 0 && value < 1 ? "under 1" : fmt(Math.abs(value) < 0.5 ? 0 : value, 0);
  return number + (small ? " <small>kr</small>" : " kr");
}
const metric = (id, title, ico, x, desc, open) =>
  `<ha-card class="box metric price"><button id="${id}" aria-controls="${id}-parts" aria-expanded="${open}">
    <span class="line"><span>${title}</span>${icon(ico)}</span><strong>${wholeKroner(x, true)}</strong>
    <span class="sub">${desc}</span>
    <span class="toggle">${open ? "Skjul poster" : "Vis poster"}${icon(open ? "chevron-up" : "chevron-down")}</span>
  </button></ha-card>`;

function costParts(d, id) {
  const day = id === "dag";
  const data = d.kostnadsposter?.[id];
  if (!data) return note("Kostnadspostene er ikke tilgjengelige ennå.");
  const vat = day ? d.dagens_spotpris_mva_endret : d.spotpris_mva_endret;
  const reasons = data.forbehold;
  const active = new Set([...reasons.kraft, ...reasons.nettleie]);
  const notices = [];
  if (active.has("maalehull")) notices.push("Målinger mangler. Kontroller forbruket mot måleren.");
  if (active.has("mangler_pris")) notices.push(`Vi mangler spotpris for ${energyLabel(data.kwh_uten_pris)}. Sjekk prissensoren.`);
  if (active.has("delvis_pris")) notices.push(`Vi har bare noen av prisene for ${energyLabel(data.kwh_delvis_pris)}.`);
  if (active.has("aapen_time")) notices.push("Timeprisen kan endre seg fram til siste kvarter.");
  if (active.has("mangler_sats") || active.has("mangler_fastledd")) notices.push("Vi mangler satser. Se Datakvalitet.");
  if (active.has("ukjent")) notices.push("Vi mangler grunnlag for deler av beregningen.");
  if (vat && active.has("mva_endret")) notices.push(vatNotice(vat));
  const support = data.stromstotte_kr;
  const headingText = day ? "I dag" : "Hittil i måneden";
  return `${heading("receipt-text-outline", headingText, energyLabel(data.kwh))}
    <div class="parts">
    <div class="list">
      ${row(support ? "Strøm etter støtte" : "Strøm", kr(data.kraft_kr))}
      ${row("Energiledd med avgifter", kr(data.energiledd_kr))}
      ${row(day ? "Dagens andel av fastleddet" : "Fastledd", kr(data.fastledd_kr))}
      ${row((day ? d.dagens_komplett : d.komplett) ? "Sum" : "Foreløpig sum", kr(data.total_kr))}
    </div>
    <div>
      <p>Nettleie før eventuell støtte er <b>${kr(data.nettleie_foer_stotte_kr)}</b>.</p>
      ${support ? `<p>Strømstøtten på ${kr(support)} er trukket fra strømprisen her. På fakturaen trekkes den fra nettleien.</p>` : ""}
      ${d.har_norgespris ? "<p>Strømprisen tar allerede hensyn til Norgespris. Justeringen på nettleiefakturaen skal ikke trekkes fra en gang til.</p>" : ""}
      ${data.kwh_estimert > 0 ? `<p>${energyLabel(data.kwh_estimert)} er beregnet fra effektmålinger.</p>` : ""}
      ${notices.length ? note(notices.join(" ")) : ""}
    </div></div>`;
}

function breakdown(d, previous = false) {
  const parts = previous ? d.forrige_ledd : d.ledd;
  const grossOnly = previous && grossAvailable(d);
  const total = grossOnly ? d.forrige_nettleie_for_stotte : previous ? d.forrige_nettleie : d.nettleie;
  const support = previous ? parts?.stromstotte_kr : d.monthly_stromstotte_kr;
  const rows = [
    ["Energiledd dag", parts?.energiledd_dag_kr],
    ["Natt og helg", parts?.energiledd_natt_kr],
    ["Avgifter", parts?.avgifter_kr],
    ["Fastledd", parts?.kapasitetsledd_kr],
  ];
  const full = rows.every(([, x]) => Number.isFinite(x) && x >= 0);
  const gross = full ? rows.reduce((s, [, x]) => s + x, 0) : 0;
  const bar = gross
    ? rows.map(([, x], i) => `<i class="p${i}" style="width:${(100 * x) / gross}%"></i>`).join("")
    : "";
  const title = !previous && d.dso ? `Nettleie fra ${esc(d.dso)}` : "Nettleie";
  return `<ha-card class="box">${heading("receipt-text-outline", grossOnly ? "Nettleie før strømstøtte" : title, previous ? esc(d.previous_month_name) : "Hittil i måneden")}
 ${amount(total)}${bar ? `<div class="bar" aria-hidden="true">${bar}</div>` : ""}
 ${support ? "<p>Beløpet er etter strømstøtte. Fargene viser fordelingen før fradraget.</p>" : ""}<div class="list">${rows.map(([s, x], i) => row(`<i class="dot p${i}"></i>${s}`, kr(x))).join("")}
 ${support ? row("Fradrag for strømstøtte", kr(-support)) : ""}</div>
 ${!previous && d.spotpris_mva_endret && (!d.har_norgespris || support) ? note(vatNotice(d.spotpris_mva_endret)) : ""}
 <div class="foot">${previous ? `Forbruk<b>${fmt(d.previous_month_consumption_total_kwh, 1)} kWh</b>` : `Anslått nettleie for hele måneden<b>${kr(incomplete(d) || !d.monthly_consumption_total_kwh ? null : d.estimat)}</b>`}</div></ha-card>`;
}
function capacity(d, summary = false) {
  const method = d.fastledd_metode;
  const trinn = ["TRE_DØGNMAX_MND", "MND_MAX", "UKJENT"].includes(method);
  const avg = method !== "MND_MAX";
  const peaks = d.topper.slice(0, avg ? 3 : 1);
  const max = Math.max(1, ...peaks.map((p) => p.kw));
  const bars = peaks
    .map((p) => {
      const date = new Date(p.dato + "T12:00:00Z").toLocaleDateString("nb-NO", {
        day: "numeric",
        month: "short",
        timeZone: "Europe/Oslo",
      });
      const hour = Number.isInteger(p.time) ? ` kl. ${String(p.time).padStart(2, "0")}` : "";
      return `<div class="line peak"><span>${date}${hour}</span><span class="track"><i style="width:${(p.kw / max) * 100}%"></i></span><b>${fmt(p.kw)} kW</b></div>`;
    })
    .join("");
  let detail = "";
  if (d.fastledd == null)
    detail = note(
      d.fastledd_mangler_sikringsvalg
        ? "Velg hovedsikring i innstillingene for å beregne fastleddet."
        : "Fastleddet er ukjent. Sjekk tariffen i innstillingene.",
      true,
    );
  else if (method === "OV_TREFASE") detail = note("Fastleddet følger størrelsen på hovedsikringen.");
  else if (method === "FEM_VEKTET_ÅR")
    detail = note("Fastleddet bygger på vektede ukestopper gjennom tolv måneder.");
  else if (method === "UKJENT")
    detail = note("Nettselskapets metode er ubekreftet. Beløpet er et anslag.", true);
  else if (trinn && !peaks.length) detail = note("Avstanden til neste trinn vises etter første målte time.");
  else if (d.trinnforskjell_kr_mnd > 0 && d.margin_neste_trinn_kw != null)
    detail = note(
      `Neste trinn koster <b>${kr(d.trinnforskjell_kr_mnd)} mer per måned</b> med dagens tariff. ${avg ? "Snittet av døgnmaksene" : "Månedstoppen"} er ${fmt(d.margin_neste_trinn_kw)} kW fra grensen.`,
      d.kapasitet_varsel,
    );
  else detail = note("Ingen kjent prisøkning til et høyere trinn.");
  if (summary) {
    const title = "Hva er fastleddet?";
    const intro = "Fastleddet er månedsbeløpet i nettleien. Det kommer i tillegg til prisen per kWh.";
    if (d.fastledd == null)
      return impact(title, "gauge", intro + detail, "datakvalitet", "Sjekk datagrunnlaget");
    const measured = peaks.length && trinn && method !== "UKJENT";
    const amountText = measured
      ? `${avg ? "De høyeste forbrukstimene dine gir" : "Den høyeste forbrukstimen din gir"} foreløpig et fastledd på <b>${wholeKroner(d.fastledd)}</b>.`
      : `Foreløpig er det <b>${wholeKroner(d.fastledd)}</b> denne måneden.`;
    const message = measured && d.trinnforskjell_kr_mnd > 0
      ? `Neste trinn koster <b>${wholeKroner(d.trinnforskjell_kr_mnd)} mer per måned</b> med dagens tariff.`
      : detail;
    return impact(
      title,
      "gauge",
      `${intro} ${amountText} ${message}`,
      "nettleie",
      trinn ? "Se grunnlaget for trinnet" : "Se fastleddet",
    );
  }
  return `<ha-card class="box">${heading("gauge", trinn ? "Kapasitetstrinn" : "Fastledd", d.fastledd == null ? "Ukjent" : kr(d.fastledd) + "/mnd")}
 ${method === "OV_TREFASE" ? "" : amount(trinn && !peaks.length ? null : d.fastledd_grunnlag_kw, trinn && avg ? "kW i snitt" : "kW")}
 ${trinn ? `<div class="caption">${!peaks.length ? "Venter på første måling" : avg ? "Høyeste time på opptil tre ulike dager" : "Månedens høyeste time"}</div><div class="list">${bars}</div>` : ""}${detail}
 ${trinn && peaks.length && d.trinnforskjell_kr_mnd > 0 ? "<p>Avstanden gjelder månedens beregning. Den sier ikke hvor mye du kan slå på akkurat nå.</p>" : ""}</ha-card>`;
}
function question(d) {
  return d.har_norgespris ? "Har du spart med Norgespris?" : "Ville Norgespris lønt seg?";
}

function localTime(iso) {
  if (!iso) return "Ukjent";
  return new Date(iso).toLocaleString("nb-NO", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Oslo",
  });
}
function missingHours(d) {
  return d.avsluttede_timer == null || d.bokforte_timer == null || d.bokforte_timer !== d.avsluttede_timer;
}
function incomplete(d) {
  return !d.komplett;
}
function supportSummary(d, summary = false) {
  if (d.spotpris_mva_endret) return `Strømstøtten er usikker. ${vatNotice(d.spotpris_mva_endret)}`;
  const value = d.monthly_stromstotte_kr;
  if (!d.monthly_consumption_total_kwh) return "Vi venter på månedens første forbruksmåling.";
  if (!Number.isFinite(value) || !d.stromstotte_sats_kjent || d.kwh_uten_pris >= d.monthly_consumption_total_kwh)
    return "Vi mangler grunnlag for å beregne strømstøtten.";
  const provisional = incomplete(d) || d.kwh_delvis_pris > 0 || d.kwh_uten_pris > 0;
  if (provisional && !value) return "Strømstøtten er foreløpig ukjent.";
  const amount = summary ? wholeKroner(value) : kr(value);
  if (provisional) return `Foreløpig strømstøtte for forbruk med prisgrunnlag er <b>${amount}</b>.`;
  if (!value) return "Det målte forbruket har ikke gitt strømstøtte hittil i måneden.";
  return `Strømstøtten gir <b>${amount} i fradrag</b> på nettleiefakturaen hittil i måneden.`;
}

function vatNotice(when) {
  return `Mva.-valget for spotpris ble endret ${localTime(when)}. Tidligere priser er uendret. Sjekk prisgrunnlaget før du sammenligner beløpene.`;
}

function comparison(d, summary = false) {
  const result = d.sammenligning;
  const reasons = {
    venter: "Vi kan sammenligne så snart vi har målt forbruk denne måneden.",
    uten_pris: "Vi mangler spotpris for hele det registrerte forbruket.",
    avtalebytte: "Norgespris startet i løpet av måneden. Vi kan ikke sammenligne ordningene for hele det registrerte forbruket.",
    ufullstendig: "Forbruket er ufullstendig. Se Datakvalitet før du sammenligner.",
    ukjent: "Vi mangler satser eller kostnader for å sammenligne ordningene.",
  };
  if (d.spotpris_mva_endret) return { answer: vatNotice(d.spotpris_mva_endret) };
  if (!result?.billigst) return { answer: reasons[result?.status] ?? reasons.ukjent };

  const spot = d.stromstotte_tak === 0 ? "spotpris" : "spotpris med strømstøtte";
  const value = Math.abs(d.besparelse);
  const saving = `<b>${summary ? wholeKroner(value) : kr(value)}</b>`;
  const equal = result.billigst === "likt";
  const cheaper = result.billigst === "norgespris";
  if (result.status === "utelatt_forbruk") {
    const verdict = equal
      ? "Ordningene kostet like mye"
      : `Norgespris var ${saving} ${cheaper ? "billigere" : "dyrere"} enn ${spot}`;
    return {
      answer: `Foreløpig beregning. ${verdict} for de ${energyLabel(result.kwh)} med prisgrunnlag. ${energyLabel(d.kwh_uten_pris)} uten spotpris er utelatt.`,
    };
  }
  const period = result.registrert_periode ? "for det registrerte forbruket" : "hittil i måneden";
  let answer;
  if (equal) answer = `Norgespris og ${spot} har kostet like mye ${period}.`;
  else if (d.har_norgespris)
    answer = cheaper
      ? `Du har spart ${saving} med Norgespris ${period}.`
      : `Du har betalt ${saving} mer med Norgespris enn med ${spot} ${period}.`;
  else
    answer = cheaper
      ? `Du ville ha spart ${saving} med Norgespris ${period}.`
      : `Du har spart ${saving} på å beholde ${spot} ${period}.`;

  return {
    answer: result.status === "delvis_pris"
      ? `Anslag med delvis prisdekning. ${answer}`
      : result.status === "aapen_time"
        ? `Foreløpig beregning. Prisen for denne timen kan endre seg. ${answer}`
        : answer,
    norgespris: result.norgespris,
    spot: result.spot,
  };
}
// Detaljene viser de samme satsene som sensorene, i øre med to desimaler.
const ore = (rate) => (Number.isFinite(rate) ? fmt(rate * 100) + " øre" : "Ukjent");

function powerPrice(d) {
  if (!d.har_norgespris)
    return { name: d.stromstotte > 0 ? "Spot etter støtte" : "Spotpris", rate: d.spot_etter_stotte };
  return { name: d.norgespris_over_tak ? "Spotpris over taket" : "Norgespris", rate: d.norgespris };
}

function cachedPrice(d) {
  const age = d.spotpris_alder_minutter;
  return age == null ? "" : `Siste kjente spotpris, ${age === 0 ? "under 1" : age} min gammel`;
}

function priceNow(d, open) {
  const power = powerPrice(d);
  const total = d.pris == null ? "Ukjent" : `${fmt(d.pris)} <small>kr/kWh</small>`;
  const parts =
    power.rate == null
      ? "Strømprisen mangler. Se Datakvalitet."
      : `${power.name} ${kr(power.rate)} · nettleie inkl. avgifter ${kr(d.energiledd)}`;
  return `<ha-card class="box metric price">
    <button id="price" aria-controls="price-parts" aria-expanded="${open}">
      <span class="line"><span>Pris nå med nettleie</span>${icon("flash-outline")}</span>
      <strong>${total}</strong>
      <span class="sub">${parts}</span>
      ${cachedPrice(d) ? `<span class="sub">${cachedPrice(d)}</span>` : ""}
      <span class="toggle">${open ? "Skjul prisledd" : "Vis prisledd"}${icon(open ? "chevron-up" : "chevron-down")}</span>
    </button>
  </ha-card>`;
}

function powerRows(d, power) {
  const spot = row("Spotpris", ore(d.spotpris));
  if (!d.har_norgespris && d.stromstotte_tak === 0) return spot;
  if (!d.har_norgespris)
    return spot + row("Strømstøtte", ore(d.stromstotte ? -d.stromstotte : d.stromstotte));
  if (d.norgespris_over_tak) return row("Spotpris over forbrukstaket", ore(power.rate));
  if (d.spotpris == null || power.rate == null) return row("Norgespris", ore(power.rate));
  const adjustment = power.rate - d.spotpris;
  return spot + row("Justering til Norgespris", (adjustment > 0 ? "+" : "") + ore(adjustment));
}

function priceParts(d) {
  const power = powerPrice(d);
  const tariff = d.is_day_rate ? "dag" : "natt og helg";
  const gridRows =
    row(`Energiledd ${tariff}`, ore(d.energiledd_uten_avgifter)) +
    row("Forbruksavgift", ore(d.forbruksavgift_inkl_mva)) +
    row("Enova-avgift", ore(d.enova_inkl_mva));
  const fixed =
    d.fastledd == null
      ? "Fastleddet er ukjent."
      : `Foreløpig fastledd er ${kr(d.fastledd)} for hele måneden.`;
  return `${heading("flash-outline", "Pris per kWh nå", tariff === "dag" ? "Dagtariff" : "Natt- og helgetariff")}
    ${cachedPrice(d) ? `<p>${cachedPrice(d)}</p>` : ""}
    <div class="parts">
      <div class="list">${row("Strøm", ore(power.rate))}${powerRows(d, power)}</div>
      <div class="list">${row("Variabel nettleie", ore(d.energiledd))}${gridRows}</div>
    </div>
    <div class="foot">${row("Sum uten fastledd", ore(d.pris))}</div>
    <p>${fixed} Mva. er inkludert der den gjelder. Påslag og abonnement hos strømleverandøren kommer i tillegg.</p>`;
}
function impact(title, symbol, answer, page, link) {
  return `<ha-card class="box">${heading(symbol, title)}
    <div class="answer">${answer}</div>
    <a class="more" href="#${page}">${link}${icon("chevron-right")}</a></ha-card>`;
}

function rentSummary(d) {
  if (d.fastledd == null) return "Vi mangler fastleddet og kan ikke beregne hele nettleien ennå.";
  if (d.nettleie == null) return "Vi mangler beløp for denne måneden.";
  const current = `Nettleien er <b>${wholeKroner(d.nettleie)}</b> hittil i måneden.`;
  if (d.kwh_uten_pris > 0 && !d.lukket_uten_pris && !d.komplett)
    return "Vi venter på spotpris for denne timen. Beløpene er foreløpige.";
  if (d.opprettet_i_maaneden || missingHours(d))
    return `Vi har beregnet <b>${wholeKroner(d.nettleie)}</b> så langt. Vi mangler grunnlag for å anslå hele måneden.`;
  if (d.spotpris_mva_endret && !d.har_norgespris)
    return "Nettleien etter strømstøtte er usikker fordi mva.-valget for spotpris ble endret.";
  if (incomplete(d))
    return `Vi har beregnet <b>${wholeKroner(d.nettleie)}</b> så langt. Hull i datagrunnlaget gjør månedsanslaget usikkert.`;
  if (!d.monthly_consumption_total_kwh || d.estimat == null) return current;
  return `${current} Anslaget på <b>${wholeKroner(d.estimat)}</b> for hele måneden forutsetter omtrent samme forbruk videre.`;
}

function overview(d, open = "") {
  const daily = (d.dagens_komplett ?? d.komplett) ? "Strøm og nettleie" : "Foreløpig sum";
  const support = !d.har_norgespris && d.stromstotte_tak > 0;
  const details = d.fastledd == null ? "datakvalitet" : "nettleie";
  const partial = incomplete(d) ? "Foreløpig sum" : "Strøm og nettleie";
  return `<div class="metrics">
 ${priceNow(d, open === "price")}
 <ha-card class="box rates expanded" id="price-parts" ${open === "price" ? "" : "hidden"}>${open === "price" ? priceParts(d) : ""}</ha-card>
 ${metric("dag", "I dag", "calendar-today-outline", d.daily_cost_kr, d.daily_cost_kr == null ? "Dagskostnaden er ukjent." : `${daily} siden midnatt`, open === "dag")}
 ${metric("maaned", "Hittil i måneden", "wallet-outline", d.kostnad, `${fmt(d.monthly_consumption_total_kwh, 1)} kWh · ${partial.toLowerCase()}`, open === "maaned")}
 ${["dag", "maaned"].map((id) => `<ha-card class="box rates expanded costs" id="${id}-parts" ${open === id ? "" : "hidden"}>${open === id ? costParts(d, id) : ""}</ha-card>`).join("")}
 </div><div class="details">
 ${impact("Hva blir nettleien?", "receipt-text-outline", rentSummary(d), details, details === "nettleie" ? "Se hvordan nettleien beregnes" : "Sjekk datagrunnlaget")}
 ${capacity(d, true)}
 ${invoiceSummary(d)}
 ${impact(support ? "Hvor mye får du i strømstøtte?" : question(d), "scale-balance",
    support ? supportSummary(d, true) : comparison(d, true).answer, "norgespris", "Sammenlign prisene")}</div>`;
}
function consumption(d) {
  if (!d.monthly_consumption_total_kwh) return "Ingen målt strømbruk denne måneden ennå.";
  const day = d.monthly_consumption_dag_kwh;
  const night = d.monthly_consumption_natt_kwh;
  if (day === night) return "Forbruket er likt fordelt mellom de to tariffene.";
  return `Du har brukt mest strøm ${day > night ? "på dagtariff" : "på natt- og helgetariff"} denne måneden.`;
}
function grid(d) {
  return `<div class="details">${breakdown(d)}${capacity(d)}
 <ha-card class="box">${heading("transmission-tower", "Forbruk", "Hittil i måneden")}${amount(d.monthly_consumption_total_kwh, "kWh")}
 <p>${consumption(d)}</p><div class="list">${row("Dagtariff", fmt(d.monthly_consumption_dag_kwh) + " kWh")}${row("Natt og helg", fmt(d.monthly_consumption_natt_kwh) + " kWh")}</div></ha-card>
 <ha-card class="box rates">${priceParts(d)}</ha-card></div>`;
}
function cap(d, limit, support) {
  const left = limit - d.monthly_consumption_total_kwh;
  if (d.avregning_ufullstendig || d.avregning_avvist_kwh > 0)
    return "Vi mangler målinger. Kontroller forbruket mot måleren før du vurderer hvor mye som gjenstår.";
  if (support && left <= 0)
    return "Du har nådd taket. Du får ikke strømstøtte for mer forbruk denne måneden.";
  if (left <= 0)
    return "Du har nådd taket. Med Norgespris betaler du spotpris for resten av månedens forbruk.";
  return `Med målt forbruk er det <b>${fmt(left, 1)} kWh</b> igjen til taket denne måneden. Forbruk over taket følger spotprisen.`;
}
function compensation(value, status, changed) {
  if (status === "avtalebytte")
    return "Du byttet til Norgespris i løpet av måneden. Vi kan ikke bekrefte beløpet for avtaleperioden. Sjekk justeringen på fakturaen.";
  if (value == null || status === "ukjent")
    return "Vi mangler grunnlag for å beregne justeringen for Norgespris.";
  if (changed) return "Mva.-valget ble endret. Kontroller justeringen mot fakturaen.";
  if (status === "delvis")
    return `Foreløpig delbeløp for registrert forbruk med prisgrunnlag er <b>${kr(value)}</b>. Justeringen for hele perioden er ukjent.`;
  if (value === 0) return "Norgespris gir ingen justering av nettleiefakturaen for perioden.";
  return `Norgespris gir <b>${kr(Math.abs(value))} i ${value < 0 ? "fradrag" : "tillegg"}</b> på nettleiefakturaen.`;
}
function norgespris(d) {
  const support = !d.har_norgespris && d.stromstotte_tak > 0;
  const limit = support ? d.stromstotte_tak : d.tak;
  const scheme = support ? "strømstøtte" : "Norgespris";
  const result = comparison(d);
  const costs =
    result.spot == null
      ? ""
      : `
    <div class="list">
      ${row("Norgespris", kr(result.norgespris))}
      ${row(d.stromstotte_tak === 0 ? "Spotpris" : "Spotpris etter strømstøtte", kr(result.spot))}
    </div>
    <p>Begge beløpene gjelder de samme ${fmt(d.monthly_consumption_total_kwh, 1)} kWh målt hittil i måneden, uten nettleie.</p>`;
  const partial =
    d.lukket_delvis_pris > 0
      ? `<p>For ${energyLabel(d.lukket_delvis_pris)} har vi brukt snittet av de tilgjengelige prisene i hver time.</p>`
      : "";
  return `<div class="details"><ha-card class="box">${heading("scale-balance", question(d))}
 <div class="answer">${result.answer}</div>${costs}${partial}</ha-card>
 <ha-card class="box">${heading("flash-outline", "Kraftpris nå", "Uten nettleie")}
 ${cachedPrice(d) ? `<p>${cachedPrice(d)}</p>` : ""}
 <div class="list">${row("Med Norgespris", fmt(d.norgespris) + " kr/kWh")}${row(d.stromstotte_tak === 0 ? "Spotpris" : "Spotpris etter eventuell støtte", fmt(d.spot_etter_stotte) + " kr/kWh")}</div></ha-card>
 <ha-card class="box">${heading("meter-electric-outline", `Forbrukstak for ${scheme}`, "Denne måneden")}${amount(d.monthly_consumption_total_kwh, "av " + fmt(limit, 0) + " kWh")}
 <progress aria-label="Forbruk mot taket for ${scheme}" value="${d.monthly_consumption_total_kwh}" max="${limit}"></progress><p>${cap(d, limit, support)}</p></ha-card>
 ${support ? `<ha-card class="box">${heading("receipt-text-outline", "Strømstøtte på fakturaen", "Hittil i måneden")}<div class="answer">${supportSummary(d)}</div><p>Beregnet strømstøtte trekkes fra i nettleien på oversikten.</p></ha-card>` : ""}
 ${d.har_norgespris ? `<ha-card class="box">${heading("receipt-text-outline", "Norgespris på fakturaen", "Hittil i måneden")}<div class="answer">${compensation(d.kompensasjon, d.kompensasjon_status, d.spotpris_mva_endret)}</div><p>Posten regnes mot spotpris før strømstøtte. ${d.stromstotte_tak === 0 ? "For denne boligtypen sammenligner vi med spotpris uten støtte." : "Når vi sammenligner ordningene, trekker vi også fra støtten du ville fått med spotpris."}</p></ha-card>` : ""}</div>`;
}

const css = /* css */ `
  :host {
    --s1: var(--ha-space-1, 4px);
    --s2: var(--ha-space-2, 8px);
    --s3: var(--ha-space-3, 12px);
    --s4: var(--ha-space-4, 16px);
    --s6: var(--ha-space-6, 24px);
    --muted: var(--secondary-text-color);
    --edge: var(--divider-color);
    --medium: var(--ha-font-weight-medium, 500);
    --normal: var(--ha-font-weight-normal, 400);
    --size: var(--ha-font-size-m, 14px);
    --small: var(--ha-font-size-s, 12px);
    --compact: var(--ha-line-height-condensed, 1.2);
    --toolbar: var(--ha-panel-toolbar-background, var(--sidebar-background-color, var(--card-background-color)));
    /* Eldre HA mangler variablene, så env() er reserve. Sidemenyen tar luften
       på sin side, og da er content-variablene null. */
    --safe-top: var(--safe-area-inset-top, env(safe-area-inset-top, 0px));
    --safe-bottom: var(--safe-area-inset-bottom, env(safe-area-inset-bottom, 0px));
    --safe-left: var(--safe-area-content-inset-left, var(--safe-area-inset-left, env(safe-area-inset-left, 0px)));
    --safe-right: var(--safe-area-content-inset-right, var(--safe-area-inset-right, env(safe-area-inset-right, 0px)));
    display: block;
    height: 100%;
    overflow: auto;
    container-type: inline-size;
    color: var(--primary-text-color);
    background: var(--ha-panel-background, var(--primary-background-color));
    font: var(--normal) var(--size) / var(--ha-line-height-normal, 1.6) var(--primary-font-family, Roboto, sans-serif);
    font-variant-numeric: tabular-nums;
  }
  * { box-sizing: border-box }
  button, select {
    color: inherit;
    font: inherit;
    border: none;
    background: none;
    cursor: pointer;
  }
  a { color: inherit; text-decoration: none }
  :focus-visible {
    outline: 2px solid var(--ha-color-focus, var(--primary-color));
    outline-offset: -2px;
  }
  header, nav, .line, .foot, h2, .note, #menu {
    display: flex;
    align-items: center;
    gap: var(--s2);
  }
  header {
    z-index: 2;
    position: sticky;
    top: 0;
    flex-wrap: wrap;
    gap: 0 var(--s2);
    min-height: var(--header-height, 56px);
    padding: var(--safe-top) calc(var(--safe-right) + var(--s4)) 0 calc(var(--safe-left) + var(--s1));
    color: var(--sidebar-text-color, var(--primary-text-color));
    background: var(--toolbar);
    border-bottom: 1px solid var(--edge);
  }
  h1, h2 { line-height: var(--compact); margin: 0 }
  h1 { font-size: var(--ha-font-size-xl, 20px); font-weight: var(--normal) }
  h2 { font-size: var(--ha-font-size-l, 16px); font-weight: var(--ha-font-weight-bold, 700) }
  #menu {
    justify-content: center;
    width: var(--ha-space-12, 48px);
    height: var(--ha-space-12, 48px);
    color: var(--sidebar-icon-color, var(--muted));
    border-radius: var(--ha-border-radius-circle, 50%);
  }
  #menu:hover, nav a:hover, select:hover, button#retry:hover {
    background: color-mix(in srgb, currentColor 8%, transparent);
  }
  #site {
    margin-inline-start: auto;
    padding: var(--s2) var(--s3);
    font-weight: var(--medium);
    border: 1px solid var(--edge);
    border-radius: var(--ha-border-radius-pill, 9999px);
    max-width: min(30%, 13em);
  }
  option { color: var(--primary-text-color); background: var(--card-background-color) }
  .site-name {
    color: var(--muted);
    max-width: min(50%, 16em);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  nav {
    position: relative;
    flex: 1;
    overflow-x: auto;
    scrollbar-width: thin;
    gap: 0;
    justify-content: safe center;
  }
  nav a {
    flex: none;
    white-space: nowrap;
    font-weight: var(--medium);
    color: var(--muted);
  }
  nav a[aria-current] { color: var(--primary-text-color) }
  ha-tab { display: block }
  ha-tab:not(:defined) {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: var(--s2);
    min-height: var(--header-height, 56px);
    padding: 0 var(--s4);
    border-bottom: 2px solid transparent;
  }
  [aria-current] ha-tab:not(:defined) { border-color: var(--primary-color) }
  [aria-current] ha-icon, h2 ha-icon, .metric ha-icon {
    color: var(--primary-color);
  }
  button#retry {
    cursor: pointer;
    padding: var(--s3);
    color: var(--primary-color);
  }
  .content {
    --gutter: var(--ha-content-gutter, var(--s4));
    box-sizing: content-box;
    max-width: var(--ha-content-width-wide, 1280px);
    margin: auto;
    padding: var(--s6) calc(var(--safe-right) + var(--gutter)) calc(var(--s6) + var(--safe-bottom)) calc(var(--safe-left) + var(--gutter));
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--s4);
  }
  .metrics, .details {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--s4);
  }
  .details { grid-template-columns: repeat(2, minmax(0, 1fr)) }
  .box {
    display: flex;
    flex-direction: column;
    min-width: 0;
    padding: var(--s4);
    gap: var(--s3);
    color: var(--primary-text-color);
    overflow-wrap: anywhere;
  }
  ha-card:not(:defined) {
    background: var(--ha-card-background, var(--card-background-color));
    border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--edge));
    border-radius: var(--ha-card-border-radius, var(--ha-border-radius-lg, 12px));
    box-shadow: var(--ha-card-box-shadow, none);
  }
  .more {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-top: var(--s2);
    min-height: var(--ha-space-11, 44px);
    margin-top: auto;
    border-top: 1px solid var(--edge);
    font-weight: var(--medium);
  }
  .more:hover { text-decoration: underline }
  .more ha-icon { color: var(--primary-color) }
  .metric { display: flex; flex-direction: column; gap: var(--s1) }
  .price { padding: 0 }
  .price button {
    display: grid;
    gap: var(--s1);
    text-align: start;
    padding: var(--s4);
    border-radius: inherit;
    flex: 1;
  }
  .price button:hover { background: color-mix(in srgb, var(--primary-color) 6%, transparent) }
  .toggle { display: flex; align-items: center; gap: var(--s1); font-weight: var(--medium) }
  .toggle ha-icon { --mdc-icon-size: var(--ha-font-size-xl, 20px) }
  .archive { grid-column: 1 / -1 }
  .months { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,320px),1fr)); gap: var(--s6) }
  .months .list { align-content: start }
  .months .line:first-child { font-weight: var(--medium) }
  .costs .parts .line { padding-inline-start: 0; color: inherit }
  .costs .parts .line:last-child { border-top: 1px solid var(--edge); padding-top: var(--s2) }
  .rates[hidden] { display: none }
  .expanded { grid-column: 1 / -1; grid-row: 2 }
  .parts { display: grid; align-items: start; gap: var(--s4) }
  .parts .line:not(:first-child) { color: var(--muted); padding-inline-start: var(--s3) }
  .parts .line:not(:first-child) b { font-weight: var(--normal) }
  .parts .line:first-child, .rates .foot { font-weight: var(--medium); color: var(--primary-text-color) }
  .rates .foot .line { width: 100% }
  @container (min-width: 761px) {
    .expanded .parts { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--s6) }
  }
  .metric .line, b { font-weight: var(--medium) }
  .line, .foot { justify-content: space-between }
  .line b, h2 + .sub { text-align: end }
  .sub, .caption, footer, small, .foot, p {
    color: var(--muted);
    font-size: var(--size);
    font-weight: var(--normal);
  }
  p { margin: 0 }
  strong, .mainval {
    line-height: var(--compact);
    font-size: var(--ha-font-size-4xl, 32px);
    font-weight: var(--normal);
  }
  .mainval { font-size: var(--ha-font-size-3xl, 28px) }
  small { white-space: nowrap }
  .foot {
    border-top: 1px solid var(--edge);
    padding-top: var(--s3);
    margin-top: auto;
  }
  .foot b, .line b { white-space: nowrap }
  .line .source { white-space: normal; min-width: 0 }
  .line:has(.source) > span { flex-shrink: 0 }
  .foot b, p b { color: var(--primary-text-color) }
  .list { display: grid; gap: var(--s2) }
  .bar, .track {
    display: flex;
    overflow: hidden;
    background: var(--edge);
    border-radius: var(--ha-border-radius-sm, 4px);
    height: var(--s2);
    gap: 2px;
  }
  .p0 { background: var(--energy-grid-consumption-color, var(--primary-color)) }
  .p1 { background: var(--energy-grid-return-color, var(--accent-color)) }
  .p2 { background: var(--energy-solar-color, var(--warning-color)) }
  .p3 { background: var(--energy-battery-out-color, var(--success-color)) }
  .dot {
    display: inline-block;
    width: var(--s2);
    height: var(--s2);
    border-radius: var(--ha-border-radius-circle, 50%);
    margin-inline-end: var(--s2);
  }
  .peak {
    display: grid;
    grid-template-columns: max-content 1fr 6em;
    min-height: var(--s6);
  }
  .track i { background: var(--primary-color); border-radius: inherit }
  progress { accent-color: var(--primary-color); width: 100% }
  .note, ha-alert:not(:defined) {
    background: var(--ha-color-fill-neutral-quiet-resting, var(--secondary-background-color));
    border-radius: var(--ha-border-radius-md, 8px);
    padding: var(--s3);
  }
  .note ha-icon { color: var(--info-color, var(--primary-color)) }
  ha-icon { flex-shrink: 0 }
  ha-alert { display: block }
  ha-alert:not(:defined) { border-inline-start: var(--s1) solid var(--warning-color) }
  .warning-link { display: block }
  .warning-link span { display: flex; align-items: center; gap: var(--s2) }
  .warning-link ha-icon { margin-inline-start: auto }
  .answer { font-size: var(--ha-font-size-l, 16px) }
  .answer .note { margin-top: var(--s3) }
  .answer b { font-weight: var(--ha-font-weight-bold, 700); white-space: nowrap }
  footer { text-align: center; font-size: var(--small) }
  @container (max-width: 1150px) {
    nav { order: 2; flex-basis: 100%; --header-height: 48px }
    header { padding-top: calc(var(--s1) + var(--safe-top)) }
  }
  @container (max-width: 760px) {
    .costs { grid-row: 3 }
    .content { padding-top: var(--s4) }
    .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)) }
    .metric ha-icon { display: none }
    .metric .toggle ha-icon { display: block }
    .metrics ha-card:first-child { grid-column: 1 / -1; grid-row: 1 }
    .metrics ha-card:first-child ha-icon { display: block }
    .metrics ha-card:not(:first-child) strong { font-size: var(--ha-font-size-2xl, 24px) }
    .details { grid-template-columns: minmax(0, 1fr) }
    .metric .sub, .foot, .line .sub { font-size: var(--small) }
    .metrics, .details, .content { gap: var(--s3) }
    nav {
      font-size: var(--small);
      --header-height: var(--ha-space-14, 56px);
      margin-inline: 0 calc(-1 * var(--s3));
    }
    nav a { flex: 1 0 auto; text-align: center }
    ha-tab:not(:defined) { padding: 0 var(--s1); flex-direction: column; gap: var(--s1) }
    [aria-current] ha-tab[narrow] { box-shadow: inset 0 -2px 0 var(--primary-color) }
    .peak { font-size: var(--small) }
    #site { padding: var(--s2); max-width: 55% }
    h1 { font-size: var(--ha-font-size-l, 16px) }
  }
  @container (max-width: 360px) {
    .costs { grid-row: 4 }
    .metrics { grid-template-columns: minmax(0, 1fr) }
    .metric ha-icon { display: block }
    .line:has(h2) { flex-wrap: wrap }
  }

`;

function invoiceSummary(d) {
  // Ved avtalebytte kan prishull også påvirke strømstøtten som er trukket fra nettleien.
  const beforeAdjustment = d.previous_month_har_norgespris &&
    d.forrige_kompensasjon_status === "delvis" && d.forrige_ledd?.stromstotte_kr === 0;
  const warning = invoiceWarning(d, { beforeAdjustment });
  const message = !d.previous_month_name
    ? "Etter første månedsskifte kan du sammenligne målt forbruk og nettleie med fakturaen."
    : d.forrige_nettleie == null || warning
      ? `For ${esc(d.previous_month_name)} har vi registrert <b>${fmt(d.previous_month_consumption_total_kwh, 1)} kWh</b>. ${warning || "Vi mangler beløpet for nettleien."}`
      : `For ${esc(d.previous_month_name)} har vi registrert <b>${fmt(d.previous_month_consumption_total_kwh, 1)} kWh</b> og <b>${wholeKroner(d.forrige_nettleie)}</b> i nettleie${d.previous_month_har_norgespris ? " før justering for Norgespris" : " etter eventuell strømstøtte"}.`;
  return impact(
    "Stemmer nettleiefakturaen?",
    "file-check-outline",
    message,
    "faktura",
    d.previous_month_name ? "Kontroller fakturaen" : "Om fakturakontroll",
  );
}
function grossAvailable(d) {
  return d.forrige_ledd?.bokforte_kroner && d.forrige_ledd.stromstotte_kr === null &&
    Number.isFinite(d.forrige_nettleie_for_stotte);
}
function invoiceWarning(d, { beforeAdjustment = false } = {}) {
  const q = d.forrige_dekning;
  // Eldre arkiver mangler feltet. Bare eksplisitt false betyr at målingen ikke er bekreftet ennå.
  if (q?.sluttmaaling === false && q.avregning_ufullstendig)
    return "Måledataene er ufullstendige. Vi kan ikke bekrefte forbruket fram til månedsskiftet.";
  if (q?.sluttmaaling === false)
    return "Beløpene er foreløpige. Vi venter på en målerstand som dekker hele måneden.";
  if (!d.forrige_ledd?.bokforte_kroner) return "Mangler bokførte beløp eller bekreftet fastledd.";
  if (grossAvailable(d))
    return "Vi kjenner nettleien før strømstøtte. Avtalegrunnlaget mangler, så vi kan ikke bekrefte beløpet etter støtte eller justering.";
  if (d.opprettet_forrige_maaned)
    return `Anlegget ble satt opp ${localTime(d.opprettet)}. Sjekk hvilken periode fakturaen dekker.`;
  if (
    q?.bokforte_intervaller == null ||
    q.timer_i_maaneden == null ||
    q.bokforte_intervaller > q.timer_i_maaneden
  )
    return "Vi mangler historikk om hvor mange timer som har data.";
  if (q.bokforte_intervaller < q.timer_i_maaneden)
    return `Vi har data for ${hoursLabel(q.bokforte_intervaller, q.timer_i_maaneden)}. Sjekk forbruket mot fakturaen.`;
  if ([q.kwh_uten_pris, q.kwh_delvis_pris, q.avvist_kwh, q.avregning_ufullstendig].some((x) => x == null))
    return "Måle- eller prisdekningen for denne måneden er ukjent.";
  if (q.avregning_ufullstendig || q.avvist_kwh > 0)
    return "Forbruket kan være ufullstendig. Kontroller antall kWh mot fakturaen.";
  if (d.previous_month_spotpris_mva_endret && !beforeAdjustment)
    return vatNotice(d.previous_month_spotpris_mva_endret);
  if (!beforeAdjustment && (q.kwh_uten_pris > 0 || q.kwh_delvis_pris > 0))
    return `${priceGaps(q)}. Kontroller ${d.previous_month_har_norgespris ? "justeringen for Norgespris" : "strømstøtten"} mot fakturaen.`;
  return "";
}
function invoice(d) {
  if (!d.previous_month_name)
    return `<ha-card class="box">${heading("receipt-text-outline", "Ingen avsluttet måned ennå")}<p>Etter månedsskiftet kan du kontrollere nettleien for forrige måned her.</p></ha-card>`;
  const warning = invoiceWarning(d);
  const vat = d.previous_month_spotpris_mva_endret;
  const check = (warning ? note(warning, true) : "") + (vat && warning !== vatNotice(vat) ? note(vatNotice(vat)) : "");
  const netLabel = d.previous_month_har_norgespris && !grossAvailable(d) ? "Nettleie før justering" : "Nettleie etter strømstøtte";
  return `<div class="details">${breakdown(d, true)}
 <ha-card class="box">${heading("file-check-outline", "Fakturakontroll", esc(d.previous_month_name))}
 <p>Start med å sjekke at fakturaen viser ${fmt(d.previous_month_consumption_total_kwh, 1)} kWh for samme måler og måned. Sammenlign deretter postene.</p>
 <div class="list">${row(netLabel, kr(d.forrige_nettleie))}${d.previous_month_har_norgespris ? row(d.previous_month_spotpris_mva_endret ? "Norgespris, usikkert beløp" : d.forrige_kompensasjon_status === "delvis" ? "Norgespris, foreløpig delbeløp" : "Norgespris-kompensasjon", kr(d.forrige_kompensasjon)) : ""}</div>
 ${d.previous_month_har_norgespris ? `<div>${compensation(d.forrige_kompensasjon, d.forrige_kompensasjon_status, d.previous_month_spotpris_mva_endret)}</div>` : ""}${check}</ha-card></div>`;
}
function priceGaps(d) {
  const gaps = [];
  if (d.kwh_uten_pris > 0) gaps.push(`${energyLabel(d.kwh_uten_pris)} mangler spotpris`);
  if (d.kwh_delvis_pris > 0) gaps.push(`${energyLabel(d.kwh_delvis_pris)} har delvis prisdekning`);
  return gaps.join(" og ");
}
// Bare varselet dempes. Prishullene inngår fortsatt i vurderingen av hvert beløp.
function smallPriceGap(d) {
  const total = d.monthly_consumption_total_kwh;
  const gap = d.lukket_uten_pris + d.lukket_delvis_pris;
  return Number.isFinite(total) && gap > 0 && gap <= 5 && gap <= total * 0.005;
}
function issues(d) {
  const list = [];
  const inputs = {
    effekt: "effektmåleren",
    energi: "energimåleren",
    spotpris: "spotprisen",
    eksport: "eksportmåleren",
    leverandorpris: "leverandørprisen",
  };
  for (const role of d.problemer) {
    const label = Object.hasOwn(inputs, role) ? inputs[role] : "en måling";
    list.push(`Sjekk ${label}. Du finner mer informasjon under Innstillinger → Reparasjoner.`);
  }
  if (!d.spot_price_valid && !d.problemer.includes("spotpris"))
    list.push("Spotprisen mangler nå. Sjekk at prissensoren viser en verdi i riktig enhet.");
  if (d.fastledd == null)
    list.push("Fastleddet mangler. Kontroller valgt tariff og eventuell hovedsikring i Strømkalkulator.");
  if (d.avregning_ufullstendig || d.avregning_avvist_kwh > 0)
    list.push("Forbruket kan være ufullstendig. Sammenlign med måleren.");
  if ((d.lukket_uten_pris > 0 || d.lukket_delvis_pris > 0) && !smallPriceGap(d)) {
    const gaps = priceGaps({ kwh_uten_pris: d.lukket_uten_pris, kwh_delvis_pris: d.lukket_delvis_pris });
    list.push(`${gaps}. Sjekk historikken til prissensoren.`);
  }
  if (d.opprettet_i_maaneden || missingHours(d)) list.push(coverageMessage(d));
  if (!d.norgespris_sats_kjent) list.push("Norgespris-satsen mangler for året.");
  if (!d.avgifter_sats_kjent || !d.stromstotte_sats_kjent)
    list.push("Beregningen bruker satser fra et tidligere år.");
  return list;
}
function hoursLabel(recorded, elapsed) {
  if (recorded == null || elapsed == null || recorded > elapsed) return "Ukjent";
  if (!elapsed) return "Ingen avsluttede timer ennå";
  return `${recorded} av ${elapsed} timer`;
}
function coverageMessage(d) {
  if (d.opprettet_i_maaneden)
    return `Anlegget ble satt opp ${localTime(d.opprettet)}. Vi viser bare registrert forbruk og venter med månedsanslaget til neste måned.`;
  if (missingHours(d)) {
    const missing = d.avsluttede_timer - d.bokforte_timer;
    if (d.avsluttede_timer == null || d.bokforte_timer == null || missing < 0)
      return "Vi kan ikke bekrefte hvor mange timer som har forbruksdata denne måneden.";
    return `${missing === 1 ? "Én avsluttet time mangler" : missing + " avsluttede timer mangler"} forbruksdata denne måneden. Sjekk forbruket mot måleren.`;
  }
  if (!d.avsluttede_timer) return "Vi venter på at den første timen i måneden skal avsluttes.";
  if (smallPriceGap(d)) {
    const percent = 100 * (d.lukket_uten_pris + d.lukket_delvis_pris) / d.monthly_consumption_total_kwh;
    const share = percent < 0.01 ? "under 0,01" : fmt(percent);
    const hours = d.avsluttede_timer === 1 ? "Den første timen" : `Alle ${d.avsluttede_timer} avsluttede timer`;
    const effect = d.har_norgespris
      ? "Det kan påvirke Norgespris-justeringen på fakturaen."
      : "Det kan påvirke beregnet strømpris og eventuell strømstøtte.";
    return `${hours} denne måneden har forbruksdata. Det mangler én eller flere spotpriser for ${share} % av forbruket. ${effect}`;
  }
  if (d.avsluttede_timer === 1) return "Vi har registrert forbruk for hele eller deler av den første timen i måneden.";
  return `Alle ${d.avsluttede_timer} avsluttede timer denne måneden har forbruksdata. En time kan være delvis målt.`;
}
function previousQuality(d) {
  if (!d.previous_month_name)
    return `<ha-card class="box">${heading("calendar-check-outline", "Forrige måned")}<p>Ingen avsluttet måned ennå. Etter månedsskiftet kan du se hvor mange timer som har data.</p></ha-card>`;
  const q = d.forrige_dekning;
  const warning = invoiceWarning(d);
  return `<ha-card class="box">${heading("calendar-check-outline", "Forrige måned", esc(d.previous_month_name))}
    <div class="answer">${warning ? note(warning, true) : "Alle timer har data, og hele det registrerte forbruket har spotpris."}</div>
    <div class="list">${row("Timer med data", hoursLabel(q?.bokforte_intervaller, q?.timer_i_maaneden))}
    ${row("Registrert forbruk", fmt(d.previous_month_consumption_total_kwh, 1) + " kWh")}
    ${estimated(q?.kwh_estimert)}
    ${qualityRows(q?.kwh_uten_pris, q?.kwh_delvis_pris, q?.avvist_kwh)}</div>
    <a class="more" href="#faktura">Kontroller fakturaen${icon("chevron-right")}</a></ha-card>`;
}
const energyLabel = (n) =>
  n == null ? "Ukjent" : n > 0 && n < 0.001 ? "&lt; 0,001 kWh" : fmt(n, n === 0 ? 0 : 3) + " kWh";
function estimated(kwh) {
  return row("Beregnet fra effekt", kwh == null ? "Ukjent" : energyLabel(kwh));
}
function qualityRows(missing, partial, rejected) {
  return (
    row("Uten spotpris", energyLabel(missing)) +
    row("Delvis prisdekning", energyLabel(partial)) +
    row("Avvist forbruk", energyLabel(rejected))
  );
}
function archivedMonths(d) {
  if (!d.historikk?.length) return "";
  return `<ha-card class="box archive">${heading("history", "Eldre måledata")}
  <p>Arkivet viser bare registrerte timer og forbruk. Måneder uten lagrede data er utelatt.</p>
  <div class="months">${d.historikk
    .map((m) => {
      const hours = hoursLabel(m.bokforte_intervaller, m.timer_i_maaneden);
      const partial = m.avregning_ufullstendig || m.bokforte_intervaller !== m.timer_i_maaneden;
      return `<div class="list">
      ${row(esc(m.navn), hours)}
      ${row("Registrert forbruk", fmt(m.kwh, 1) + " kWh")}
      ${estimated(m.kwh_estimert)}
      ${qualityRows(m.kwh_uten_pris, m.kwh_delvis_pris, m.avvist_kwh)}
      ${partial ? "<p>Arkivet dekker bare deler av måneden.</p>" : ""}
    </div>`;
    })
    .join("")}</div></ha-card>`;
}
function sourceRow(label, name) {
  return `<div class="line"><span>${label}</span><b class="source">${esc(name)}</b></div>`;
}
function quality(d) {
  const warnings = issues(d);
  const source =
    d.fra_energimaaler == null ? "Ukjent" : d.fra_energimaaler ? "Energimåler" : "Beregnet fra effekt";
  const rate = (known) => (known ? "Bekreftet" : "Tidligere sats");
  const age = cachedPrice(d);
  const spot = d.spot_price_valid && Number.isFinite(d.spotpris) ? `${fmt(d.spotpris, 4)} kr/kWh` : null;
  return `<div class="details"><ha-card class="box">${heading("heart-pulse", "Måledata og satser")}
    ${warnings.map((w) => note(w, true)).join("")}
    ${d.spotpris_mva_endret ? note(vatNotice(d.spotpris_mva_endret)) : ""}
    ${!d.opprettet_i_maaneden && !missingHours(d) ? note(coverageMessage(d)) : ""}
    <div class="list">${row("Strømkalkulator satt opp", localTime(d.opprettet))}
    ${row("Siste forbruksmåling", localTime(d.avregning_sist_observert))}
    ${sourceRow("Forbrukskilde", d.forbrukskilde_navn || source)}
    ${d.forbrukskilde_navn && d.fra_energimaaler === false ? row("Forbruk", source) : ""}
    ${sourceRow("Spotpriskilde", d.spotpriskilde_navn || "Ukjent")}
    ${row(age || "Spotpris nå", spot ?? "Mangler")}</div>
    ${spot ? "<p>Spotprisen inkluderer mva. der den gjelder.</p>" : ""}
    </ha-card>
    <ha-card class="box">${heading("chart-timeline-variant", "Denne måneden")}
    <div class="list">${row("Timer med data", hoursLabel(d.bokforte_timer, d.avsluttede_timer))}
    ${row("Registrert forbruk", fmt(d.monthly_consumption_total_kwh, 1) + " kWh")}
    ${d.foerste_maaling ? row("Første måling", localTime(d.foerste_maaling)) : ""}
    ${estimated(d.kostnadsposter?.maaned?.kwh_estimert)}
    ${qualityRows(d.lukket_uten_pris, d.lukket_delvis_pris, d.avregning_avvist_kwh)}</div>
    <p>Vi teller timer med registrert forbruk, også delvis målte timer. Den pågående timen telles først når den er avsluttet.</p>
    </ha-card>
    ${previousQuality(d)}
    <ha-card class="box">${heading("file-document-check-outline", "Satser for året")}
    <div class="list">${row("Offentlige avgifter", rate(d.avgifter_sats_kjent))}
    ${row("Grense for strømstøtte", rate(d.stromstotte_sats_kjent))}
    ${row("Norgespris", d.norgespris_sats_kjent ? "Bekreftet" : "Mangler")}</div></ha-card>
    ${archivedMonths(d)}</div>`;
}
function siteName(site) {
  return site.dso && site.title === `Strømkalkulator (${site.dso})` ? site.dso : site.title;
}
function siteLabel(site, sites) {
  const name = siteName(site);
  return sites.some((s) => s !== site && siteName(s) === name)
    ? `${name} (…${site.id.slice(-6)})`
    : name;
}
function siteControl(sites, selected, lastLabel) {
  if (!sites.length) return "";
  if (selected && sites.length === 1) {
    const name = siteName(selected);
    return name === selected.dso ? "" : `<span class="site-name">${esc(name)}</span>`;
  }
  const missing = selected
    ? ""
    : `<option selected disabled value="${esc(lastLabel.id)}">${esc(lastLabel.name)} (utilgjengelig)</option>`;
  const options = sites
    .map((s) => `<option value="${esc(s.id)}" ${s === selected ? "selected" : ""}>${esc(siteLabel(s, sites))}</option>`)
    .join("");
  return `<select id="site" aria-label="Velg anlegg">${missing}${options}</select>`;
}
function retryButton() {
  const tag = customElements.get("ha-button") ? "ha-button" : "button";
  return `<${tag} id="retry">Prøv igjen</${tag}>`;
}
const views = { oversikt: overview, nettleie: grid, norgespris, faktura: invoice, datakvalitet: quality };
class StromPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.resize = new ResizeObserver(([entry]) => {
      const compact = entry.contentRect.width <= 760;
      if (compact === this.compact) return;
      this.compact = compact;
      this.render();
    });
    this.shadowRoot.innerHTML = `<style>${css}</style><main aria-label="Strøm"></main>`;
    this.main = this.shadowRoot.querySelector("main");
    this.main.addEventListener("click", (event) => {
      // La nettleseren håndtere lokale ankere. HAs globale ruting bruker
      // pushState, som kan krasje eldre WebKit ved tilbake, frem og omlasting.
      if (event.target.closest('a[href^="#"]')) {
        event.stopPropagation();
        return;
      }
      const button = event.target.closest("button, ha-button");
      if (button?.id === "menu")
        this.dispatchEvent(new CustomEvent("hass-toggle-menu", { bubbles: true, composed: true }));
      if (button?.id === "retry") this.refresh();
      if (button?.closest(".metric") && button.id) {
        this.expanded = this.expanded === button.id ? "" : button.id;
        this.render();
      }
    });
    this.main.addEventListener("change", (event) => {
      if (event.target.id === "site") {
        this.selected = event.target.value;
        this.render();
      }
    });
  }
  onRoute = () => {
    if (location.hash === this.lastHash) return;
    this.render();
    this.scrollTop = 0;
  };
  onVisible = () => {
    if (!document.hidden) this.refresh();
  };
  connectedCallback() {
    for (const name of routeEvents) window.addEventListener(name, this.onRoute);
    document.addEventListener("visibilitychange", this.onVisible);
    this.resize.observe(this);
    this.onRoute();
    this.refresh();
  }
  disconnectedCallback() {
    for (const name of routeEvents) window.removeEventListener(name, this.onRoute);
    this.resize.disconnect();
    document.removeEventListener("visibilitychange", this.onVisible);
    clearTimeout(this.timer);
    this.request = null;
    this.sites = this.selected = this.siteLabel = this.error = null;
    this.h = null;
    this.expanded = "";
    this.render();
  }
  set hass(hass) {
    const changed = this.h?.connection !== hass.connection || this.h?.user?.id !== hass.user?.id;
    if (this.h?.user?.id !== hass.user?.id) {
      this.selected = null;
      this.siteLabel = null;
    }
    this.h = hass;
    this.style.colorScheme = hass.themes?.darkMode ? "dark" : "light";
    if (changed) {
      this.sites = null;
      this.error = null;
      this.request = null;
      this.render();
      this.refresh();
    }
  }
  async refresh() {
    if (!this.h || !this.isConnected || this.request || document.hidden) return;
    clearTimeout(this.timer);
    const req = (this.request = {});
    try {
      const sites = await this.h.callWS({ type: "stromkalkulator/panel" });
      if (this.request !== req) return;
      this.sites = sites;
      this.error = null;
    } catch (err) {
      if (this.request !== req) return;
      this.sites = null;
      this.error = errorText(err?.code, this.h.language);
    }
    if (this.request !== req) return;
    this.request = null;
    this.timer = setTimeout(() => this.refresh(), 30000);
    this.render();
  }
  render() {
    const sites = this.sites ?? [];
    this.selected ??= sites[0]?.id;
    const d = sites.find((s) => s.id === this.selected);
    const unavailable = this.sites && this.selected && !d;
    if (d) this.siteLabel = siteLabel(d, sites);
    this.lastHash = location.hash;
    const route = this.lastHash.slice(1);
    const page = Object.hasOwn(pages, route) ? route : "oversikt";
    const control = siteControl(sites, d, { id: this.selected, name: this.siteLabel });
    const toolbar = `<header><button id="menu" aria-label="Vis sidemeny">${icon("menu")}</button><h1>Strøm</h1>${control}`;
    let navigation = "";
    let body;
    if (!d?.dso) {
      const message =
        this.error ??
        (!this.sites
          ? "Henter data …"
          : d
            ? "Siste oppdatering mislyktes."
            : unavailable
              ? `${esc(this.siteLabel)} er utilgjengelig. Prøv igjen${sites.length ? " eller velg et annet anlegg" : ""}.`
              : "Ingen anlegg er lastet.");
      body = `<ha-card class="box" role="status">${message}${this.sites || this.error ? retryButton() : ""}</ha-card>`;
    } else {
      const warnings = issues(d);
      const links = Object.entries(pages)
        .map(([key, title]) => {
          const label = key === "datakvalitet" && warnings.length ? `${title} (${warnings.length})` : title;
          const name = this.compact ? (shortNames[key] ?? title) : label;
          return `<a href="#${key}" aria-label="${label}" ${key === page ? 'aria-current="page"' : ""}>
              <ha-tab aria-hidden="true" inert name="${name}" ${this.compact ? "narrow" : ""} ${key === page ? "active" : ""}>
                <ha-icon slot="icon" icon="mdi:${tabIcons[key]}"></ha-icon>${name}
              </ha-tab>
            </a>`;
        })
        .join("");
      navigation = `<nav aria-label="Strøm">${links}</nav>`;
      body = `${warnings.length && page !== "datakvalitet" ? `<a class="warning-link" href="#datakvalitet">${note(`<span>${warnings[0]}${icon("chevron-right")}</span>`, true)}</a>` : ""}
    ${views[page](d, this.expanded)}
    <footer>Beregnet fra målt forbruk. Påslag og abonnement hos strømleverandøren kommer i tillegg.</footer>`;
    }
    const html = `${toolbar}${navigation}</header><div class="content">${body}</div>`;
    if (this.last === html) return;
    const active = this.shadowRoot.activeElement;
    const previousScroll = this.main.querySelector("nav")?.scrollLeft ?? 0;
    this.main.innerHTML = html;
    this.last = html;
    if (active?.id) this.shadowRoot.getElementById(active.id)?.focus({ preventScroll: true });
    if (active?.tagName === "A") {
      const link = [...this.main.querySelectorAll("a")].find(
        (a) => a.hash === active.hash && a.className === active.className,
      );
      link?.focus({ preventScroll: true });
    }
    const nav = this.main.querySelector("nav");
    if (!nav) return;
    const current = nav.querySelector("[aria-current]");
    if (page === this.lastPage) nav.scrollLeft = previousScroll;
    else nav.scrollLeft = current.offsetLeft - (nav.clientWidth - current.offsetWidth) / 2;
    this.lastPage = page;
  }
}
if (!customElements.get("ha-panel-stromkalkulator"))
  customElements.define("ha-panel-stromkalkulator", StromPanel);
