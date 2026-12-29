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

test("Feilteksten følger brukerens språk", () => {
  assert.match(panel.errorText("unauthorized", "nb"), /krever lesetilgang/);
  assert.match(panel.errorText("unauthorized", "en"), /requires read access/);
  assert.match(panel.errorText("unknown_error", "nn"), /Fikk ikke hentet/);
  assert.match(panel.errorText("unknown_error", "de"), /Could not get/);
});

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
  assert.match(panel.rentSummary(d), /455 kr/);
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

test("Eldre arkiv med alle timer viser nettleie og tar forbehold om justeringen", () => {
  const d = {
    previous_month_name: "juni 2026",
    previous_month_consumption_total_kwh: 1000,
    previous_month_har_norgespris: true,
    forrige_nettleie: 600.25,
    forrige_ledd: { bokforte_kroner: true, stromstotte_kr: 0 },
    forrige_kompensasjon_status: "delvis",
    forrige_kompensasjon: -150,
    forrige_dekning: {
      sluttmaaling: null, bokforte_intervaller: 720, timer_i_maaneden: 720,
      kwh_uten_pris: 0.1, kwh_delvis_pris: 20, avvist_kwh: 0, avregning_ufullstendig: false,
    },
  };
  assert.match(panel.invoiceSummary(d), /600 kr.*før justering for Norgespris/);
  assert.match(panel.invoice(d), /foreløpig delbeløp.*Kontroller justeringen for Norgespris/s);
  assert.match(panel.previousQuality(d), /20,000 kWh har delvis prisdekning/);
  assert.match(panel.invoiceSummary({ ...d, previous_month_har_norgespris: false }), /Kontroller strømstøtten/);
  assert.match(panel.invoiceSummary({ ...d, forrige_kompensasjon_status: "avtalebytte" }), /mangler spotpris/);
  d.forrige_dekning.bokforte_intervaller = 719;
  assert.match(panel.invoiceSummary(d), /719 av 720 timer/);
  d.forrige_dekning.sluttmaaling = false;
  assert.match(panel.invoiceSummary(d), /venter på en målerstand/);
});

test("Bare oversikten runder av besparelsen, uten å miste små forskjeller", () => {
  const d = {
    monthly_consumption_total_kwh: 597,
    har_norgespris: true,
    norgespris_sats_kjent: true,
    stromstotte_sats_kjent: true,
    kraftkostnad: 299,
    besparelse: 266.66,
    sammenligning: { status: "beregnet", billigst: "norgespris", norgespris: 299, spot: 565.66 },
    topper: [],
  };
  assert.match(panel.overview(d), /spart <b>267 kr<\/b>/);
  assert.match(panel.norgespris(d), /spart <b>266,66 kr<\/b>/);
  assert.match(panel.overview({ ...d, besparelse: -3.49, sammenligning: { billigst: "spot" } }), /betalt <b>3 kr<\/b> mer/);
  assert.match(panel.overview({ ...d, besparelse: 0.01 }), /spart <b>under 1 kr<\/b>/);
  assert.match(panel.overview({ ...d, besparelse: 0, sammenligning: { billigst: "likt" } }), /kostet like mye/);
});

test("Fastleddet forklares også når beløpet er ukjent eller følger hovedsikringen", () => {
  const d = { topper: [{ dato: "2026-07-13", kw: 5 }], fastledd: 250, trinnforskjell_kr_mnd: 165 };
  const peaks = panel.capacity({ ...d, fastledd_metode: "TRE_DØGNMAX_MND" }, true);
  assert.match(peaks, /Hva er fastleddet\?/);
  assert.match(peaks, /månedsbeløpet i nettleien.*forbrukstimene.*250 kr.*165 kr/);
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
    sammenligning: { status: "beregnet", billigst: "spot", spot: 80, norgespris: 92 },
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
    sammenligning: { status: "aapen_time", billigst: "likt" },
    topper: [],
  };
  for (const view of [panel.overview, panel.norgespris]) {
    assert.match(view(d), /Foreløpig beregning.*like mye/);
    assert.match(view({ ...d, besparelse: 0.47, sammenligning: { status: "aapen_time", billigst: "norgespris" } }), /Foreløpig beregning.*spart/);
    assert.doesNotMatch(view({ ...d, kwh_delvis_pris: 0, besparelse: 0.49, sammenligning: { status: "beregnet", billigst: "norgespris" } }), /Foreløpig beregning/);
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

test("Oversikten avrunder beløp, mens kWh-pris og detaljfaner beholder ørene", () => {
  const d = {
    pris: 0.73,
    spot_etter_stotte: 0.5,
    energiledd: 0.23,
    daily_cost_kr: 23.76,
    kostnad: 656.62,
    monthly_consumption_total_kwh: 597.26,
    forrige_nettleie: 625.59,
    previous_month_name: "juni 2026",
    forrige_ledd: { bokforte_kroner: true, stromstotte_kr: 0 },
    forrige_dekning: {
      sluttmaaling: true, bokforte_intervaller: 720, timer_i_maaneden: 720,
      kwh_uten_pris: 0, kwh_delvis_pris: 0, avvist_kwh: 0, avregning_ufullstendig: false,
    },
    fastledd: 250,
    nettleie: 357.99,
    estimat: 591.01,
    komplett: true,
    avsluttede_timer: 450,
    bokforte_timer: 450,
    topper: [],
  };
  const view = panel.overview(d);
  assert.match(view, /0,73 <small>kr\/kWh.*0,50 kr.*0,23 kr/s);
  assert.match(view, /24 <small>kr.*657 <small>kr.*358 kr.*591 kr.*250 kr.*626 kr/s);
  assert.match(panel.grid(d), /357,99.*591,01/s);
  assert.match(panel.invoice(d), /625,59/);
  assert.equal(panel.wholeKroner(null), "Ukjent");
  assert.equal(panel.wholeKroner(0), "0 kr");
  assert.equal(panel.wholeKroner(-1.6), "−2 kr");
});

test("Små historiske prishull vises i Datakvalitet uten å skjule aktive feil", () => {
  const d = {
    problemer: [], fastledd: 250, spot_price_valid: true,
    norgespris_sats_kjent: true, avgifter_sats_kjent: true, stromstotte_sats_kjent: true,
    bokforte_timer: 370, avsluttede_timer: 370, monthly_consumption_total_kwh: 721.554,
    lukket_uten_pris: 0.833, lukket_delvis_pris: 2.182, kwh_uten_pris: 0.833,
    sammenligning: { status: "utelatt_forbruk", billigst: "norgespris", kwh: 720.721 },
    komplett: false, har_norgespris: true, besparelse: 430.08, kraftkostnad: 360.78,
  };
  assert.equal(panel.issues(d).length, 0);
  assert.match(panel.quality(d), /Alle 370.*forbruksdata.*spotpriser for 0,42 %.*0,833 kWh.*2,182 kWh/s);
  assert.doesNotMatch(panel.quality(d), /Sjekk historikken|<ha-alert/);
  assert.match(panel.comparison(d).answer, /Foreløpig.*0,833 kWh uten spotpris/);
  assert.equal(panel.incomplete(d), true);
  assert.match(panel.issues({ ...d, spot_price_valid: false })[0], /mangler nå/);
  assert.match(panel.issues({ ...d, avregning_ufullstendig: true })[0], /ufullstendig/);
  const edge = { ...d, monthly_consumption_total_kwh: 1000, lukket_uten_pris: 2, lukket_delvis_pris: 3 };
  assert.equal(panel.issues(edge).length, 0);
  assert.match(panel.issues({ ...edge, monthly_consumption_total_kwh: 999 })[0], /mangler spotpris/);
  assert.match(panel.issues({ ...edge, monthly_consumption_total_kwh: 3000, lukket_delvis_pris: 3.01 })[0], /delvis/);
  assert.match(panel.issues({ ...edge, monthly_consumption_total_kwh: null })[0], /mangler spotpris/);
});

test("Ett anlegg trenger ingen velger, og nettselskapet vises på Nettleie", () => {
  const home = { id: "123456", title: "Strømkalkulator (BKK)", dso: "BKK" };
  assert.equal(panel.siteControl([home], home), "");
  assert.match(panel.breakdown(home), /Nettleie fra BKK/);
  const cabin = { ...home, title: "Hytte & naust" };
  assert.equal(panel.siteControl([cabin], cabin), '<span class="site-name">Hytte &#38; naust</span>');
});

test("Like anlegg kan skilles fra hverandre også når ett er utilgjengelig", () => {
  const home = { id: "123456", title: "Strømkalkulator (BKK)", dso: "BKK" };
  const cabin = { ...home, id: "234567" };
  const both = [home, cabin];
  assert.match(panel.siteControl(both, cabin), /BKK \(…123456\).*selected.*BKK \(…234567\)/);
  const selected = { id: cabin.id, name: panel.siteLabel(cabin, both) };
  assert.match(panel.siteControl([home], undefined, selected), /BKK \(…234567\) \(utilgjengelig\).*BKK/);
});

test("Endret mva. følger berørt periode uten å bekrefte null", () => {
  const endret = "2026-06-10T13:45:00+02:00";
  const d = {
    spotpris_mva_endret: endret, har_norgespris: true, topper: [],
    kompensasjon: 0, kompensasjon_status: "delvis",
    daily_cost_kr: 12, kostnad: 150, dagens_komplett: true, komplett: false,
    previous_month_name: "mai", forrige_ledd: { bokforte_kroner: true },
    forrige_dekning: {
      sluttmaaling: true, bokforte_intervaller: 744, timer_i_maaneden: 744,
      kwh_uten_pris: 0, kwh_delvis_pris: 0, avvist_kwh: 0, avregning_ufullstendig: false,
    },
  };
  assert.match(panel.overview(d), /Strøm og nettleie siden midnatt.*foreløpig sum/s);
  assert.match(panel.norgespris(d), /Mva.-valget.*13:45/);
  assert.doesNotMatch(panel.norgespris(d), /ingen justering|kostet like mye|spart <b>/);
  assert.doesNotMatch(panel.invoice(d), /Mva.-valget/);
  const next = { ...d, previous_month_spotpris_mva_endret: endret, spotpris_mva_endret: null };
  assert.match(panel.invoice(next), /Mva.-valget.*13:45/);
  assert.doesNotMatch(panel.norgespris(next), /Mva.-valget/);
  assert.match(panel.invoiceWarning({ ...next, forrige_dekning: { ...d.forrige_dekning, avvist_kwh: 10 } }), /ufullstendig/);
});

test("Kostnadsposter følger perioden og trekker strømstøtten fra bare én gang", () => {
  const dag = {
    total_kr: 17.5, kraft_kr: 9.5, energiledd_kr: 3, fastledd_kr: 5, nettleie_foer_stotte_kr: 8,
    stromstotte_kr: 2, kwh: 10, kwh_estimert: 1, forbehold: { kraft: [], nettleie: [] },
  };
  const maaned = {
    ...dag, total_kr: null, kraft_kr: null, kwh_uten_pris: 10, kwh_estimert: null,
    forbehold: { kraft: ["mangler_pris"], nettleie: [] },
  };
  const d = { kostnadsposter: { dag, maaned }, dagens_komplett: true };
  const today = panel.costParts(d, "dag");
  assert.match(today, /Strøm etter støtte.*9,50.*3,00.*5,00.*17,50.*8,00.*2,00.*trukket fra/s);
  assert.match(today, /1,000 kWh er beregnet fra effekt/);
  assert.doesNotMatch(today, /mangler spotpris/);
  assert.match(panel.costParts(d, "maaned"), /Foreløpig sum.*Ukjent.*mangler spotpris for 10,000 kWh/s);
  assert.match(panel.estimated(null), /Ukjent/);
  assert.doesNotMatch(panel.estimated(0), /Ukjent/);
});
