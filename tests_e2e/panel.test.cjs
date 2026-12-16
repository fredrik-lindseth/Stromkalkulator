const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { test } = require("node:test");
const vm = require("node:vm");
const path = require("node:path");
const panel = { HTMLElement: class {}, customElements: { get: () => true } };
vm.runInNewContext(
  readFileSync(path.join(__dirname, "../custom_components/stromkalkulator/panel.js"), "utf8"),
  panel,
);

test("Bare bekreftet null gir ingen justering", () => {
  assert.match(panel.compensation(0, "komplett"), /ingen justering/);
  assert.match(panel.compensation(-20, "komplett"), /20,00 kr i fradrag/);
  assert.match(panel.compensation(20, "komplett"), /20,00 kr i tillegg/);
  assert.match(panel.compensation(0, "delvis"), /Foreløpig delbeløp/);
  assert.match(panel.compensation(null, "ukjent"), /mangler grunnlag/);
  assert.match(panel.compensation(null, "avtalebytte"), /byttet/);
});

test("Fakturakontroll skiller ukjent kompensasjon fra en delsum", () => {
  const d = {
    previous_month_name: "mai",
    previous_month_har_norgespris: true,
    forrige_kompensasjon_status: "ukjent",
  };
  const unknown = panel.invoice(d);
  assert.match(unknown, /Norgespris-kompensasjon.*Ukjent/);
  assert.doesNotMatch(unknown, /ingen justering/);
  assert.match(
    panel.invoice({ ...d, forrige_kompensasjon: -5, forrige_kompensasjon_status: "delvis" }),
    /foreløpig delbeløp.*[−-]5,00 kr/,
  );
});

test("Åpen time gir ingen advarsel om prishull", () => {
  const d = {
    problemer: [],
    fastledd: 100,
    spot_price_valid: true,
    norgespris_sats_kjent: true,
    avgifter_sats_kjent: true,
    stromstotte_sats_kjent: true,
    bokforte_timer: 1,
    avsluttede_timer: 1,
    kwh_delvis_pris: 0.45,
    lukket_delvis_pris: 0,
    lukket_uten_pris: 0,
    komplett: true,
    nettleie: 20,
    estimat: 455,
    monthly_consumption_total_kwh: 2,
  };
  assert.equal(panel.issues(d).length, 0);
  assert.match(panel.rentSummary(d), /455,00/);
  assert.match(panel.issues({ ...d, lukket_delvis_pris: 0.45 })[0], /0,450 kWh/);
  assert.match(panel.priceNow({ ...d, spotpris_alder_minutter: 47 }), /47 min gammel/);
});

test("Prisalder følger spotprisen på alle prisvisninger", () => {
  const d = {
    spotpris_alder_minutter: 47,
    spotpris: 1.5,
    spot_etter_stotte: 1.02,
    har_norgespris: true,
    norgespris: 0.5,
    energiledd: 0.23,
    pris: 0.73,
    monthly_consumption_total_kwh: 5,
    tak: 5000,
    topper: [],
  };
  for (const view of [panel.priceNow, panel.grid, panel.norgespris]) assert.match(view(d), /47 min gammel/);
});

test("Alle timer kan ha data mens sluttmålingen mangler", () => {
  const d = {
    forrige_ledd: { bokforte_kroner: true },
    forrige_dekning: { bokforte_intervaller: 720, timer_i_maaneden: 720, sluttmaaling: false },
  };
  assert.match(panel.invoiceWarning(d), /venter på en målerstand/);
  d.forrige_dekning.avregning_ufullstendig = true;
  assert.match(panel.invoiceWarning(d), /ikke bekrefte forbruket/);
});

test("Bare oversikten runder av besparelsen, uten å miste små forskjeller", () => {
  const d = {
    monthly_consumption_total_kwh: 597,
    har_norgespris: true,
    norgespris_sats_kjent: true,
    stromstotte_sats_kjent: true,
    kraftkostnad: 299,
    besparelse: 266.66,
    topper: [],
  };
  assert.match(panel.overview(d), /spart <b>267 kr<\/b>/);
  assert.match(panel.norgespris(d), /spart <b>266,66 kr<\/b>/);
  assert.match(panel.overview({ ...d, besparelse: -3.49 }), /betalt <b>3 kr<\/b> mer/);
  assert.match(panel.overview({ ...d, besparelse: 0.01 }), /spart <b>under 1 kr<\/b>/);
  assert.match(panel.overview({ ...d, besparelse: 0 }), /kostet like mye/);
});

test("Fastleddet forklares også når beløpet er ukjent eller følger hovedsikringen", () => {
  const d = { topper: [{ dato: "2026-07-13", kw: 5 }], fastledd: 250, trinnforskjell_kr_mnd: 165 };
  const peaks = panel.capacity({ ...d, fastledd_metode: "TRE_DØGNMAX_MND" }, true);
  assert.match(peaks, /Hva er fastleddet\?/);
  assert.match(peaks, /månedsbeløpet i nettleien.*forbrukstimene.*250,00 kr.*165,00 kr/);
  const fuse = panel.capacity({ ...d, fastledd_metode: "OV_TREFASE" }, true);
  assert.match(fuse, /månedsbeløpet i nettleien.*hovedsikringen/);
  assert.doesNotMatch(fuse, /forbrukstime|Neste trinn/);
  assert.match(panel.capacity({ topper: [] }, true), /månedsbeløpet i nettleien.*ukjent/);
});

test("Datakvalitet viser kildenavn som tekst ved siden av prisstatus", () => {
  const d = {
    problemer: [],
    forbrukskilde_navn: "AMS <Hjemme>",
    spotpriskilde_navn: "Nord Pool & NO5",
    spot_price_valid: true,
    spotpris: 1.3854,
    spotpris_alder_minutter: 47,
    fra_energimaaler: true,
  };
  const html = panel.quality(d);
  assert.match(html, /AMS &#60;Hjemme&#62;/);
  assert.match(html, /Nord Pool &#38; NO5/);
  assert.match(html, /Siste kjente spotpris, 47 min gammel.*1,3854 kr\/kWh/);
  assert.doesNotMatch(html, /Spotpris nå/);
  assert.match(html, /inkluderer mva. der den gjelder/);
  assert.match(panel.quality({ ...d, fra_energimaaler: false }), /Beregnet fra effekt/);
});

test("Forbruksdata i hver time betyr ikke at alle timene er fullt målt", () => {
  const d = {
    problemer: [],
    avsluttede_timer: 450,
    bokforte_timer: 450,
    spot_price_valid: true,
    spotpris: 0,
  };
  const html = panel.quality(d);
  assert.match(html, /Alle 450 avsluttede timer denne måneden har forbruksdata.*delvis målt/);
  assert.match(html, /Spotpris nå.*0,0000 kr\/kWh/);
  assert.match(panel.quality({ ...d, spot_price_valid: false }), /Spotpris nå.*Mangler/);
  assert.match(panel.coverageMessage({ ...d, bokforte_timer: 449 }), /Én avsluttet time mangler forbruksdata/);
});

test("Nettleie og faktura kommer først, og oversikten viser valgt ordning", () => {
  const d = {
    har_norgespris: false,
    stromstotte_tak: 5000,
    monthly_stromstotte_kr: 24.66,
    monthly_consumption_total_kwh: 100,
    komplett: true,
    stromstotte_sats_kjent: true,
    norgespris_sats_kjent: true,
    tak: 5000,
    kraftkostnad: 80,
    besparelse: 12,
    topper: [],
    energiledd: 0.23,
    spot_etter_stotte: 0.5,
    pris: 0.73,
  };
  const html = panel.overview(d);
  assert.match(html, /Pris nå med nettleie.*0,73.*nettleie inkl. avgifter 0,23 kr/s);
  assert.match(html, /Hva blir nettleien.*Hva er fastleddet.*#faktura.*Hvor mye får du i strømstøtte.*25 kr i fradrag/s);
  assert.doesNotMatch(html, /Ville Norgespris lønt seg/);
  assert.match(panel.norgespris(d), /Ville Norgespris lønt seg.*Forbrukstak for strømstøtte.*24,66 kr i fradrag/s);
  const cabin = { ...d, stromstotte_tak: 0, tak: 1000 };
  assert.doesNotMatch(panel.overview(cabin) + panel.norgespris(cabin), /strømstøtte/i);
  assert.match(panel.overview({ ...d, har_norgespris: true }), /Har du spart med Norgespris/);
});

test("Ukjent eller foreløpig strømstøtte skilles fra bekreftet null", () => {
  const d = {
    monthly_stromstotte_kr: 0,
    monthly_consumption_total_kwh: 100,
    stromstotte_sats_kjent: true,
    komplett: true,
  };
  assert.match(panel.supportSummary(d), /ikke gitt strømstøtte/);
  assert.match(panel.supportSummary({ ...d, kwh_uten_pris: 100 }), /mangler grunnlag/);
  assert.match(panel.supportSummary({ ...d, kwh_delvis_pris: 2 }), /foreløpig ukjent/);
  assert.match(panel.supportSummary({ ...d, monthly_stromstotte_kr: null }), /mangler grunnlag/);
  assert.match(panel.supportSummary({ ...d, komplett: false, monthly_stromstotte_kr: 0.4 }, true), /Foreløpig.*under 1 kr/);
});

test("Foreløpig pris kan endre både null og besparelse før timen er over", () => {
  const d = {
    monthly_consumption_total_kwh: 1,
    kraftkostnad: 0.5,
    har_norgespris: true,
    norgespris_sats_kjent: true,
    stromstotte_sats_kjent: true,
    kwh_delvis_pris: 1,
    lukket_delvis_pris: 0,
    besparelse: 0,
    topper: [],
  };
  for (const view of [panel.overview, panel.norgespris]) {
    assert.match(view(d), /Foreløpig beregning.*like mye/);
    assert.match(view({ ...d, besparelse: 0.47 }), /Foreløpig beregning.*spart/);
    assert.doesNotMatch(view({ ...d, kwh_delvis_pris: 0, besparelse: 0.49 }), /Foreløpig beregning/);
  }
});

test("Kjente nettleieposter vises selv om netto etter strømstøtte er ukjent", () => {
  const d = {
    previous_month_name: "juni 2026",
    forrige_nettleie: null,
    forrige_nettleie_for_stotte: 250.94,
    forrige_ledd: {
      bokforte_kroner: true, energiledd_dag_kr: 0, energiledd_natt_kr: 0.53,
      avgifter_kr: 0.41, kapasitetsledd_kr: 250, stromstotte_kr: null,
    },
  };
  assert.match(panel.invoice(d), /Nettleie før strømstøtte.*250,94.*0,53.*0,41/s);
  assert.match(panel.invoice(d), /Nettleie etter strømstøtte.*Ukjent.*Avtalegrunnlaget mangler/s);
});
