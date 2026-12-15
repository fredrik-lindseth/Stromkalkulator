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
