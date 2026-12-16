// Kjør med Playwright og Chromium eller WebKit mot en isolert lokal HA med to testanlegg
// og automatisk innlogging: node tests_e2e/panel.cjs <port> [webkit]
const assert = require("node:assert/strict");
const { chromium, webkit } = require("playwright");
const { readFileSync } = require("node:fs");
const lab = process.argv[4] ? JSON.parse(readFileSync(process.argv[4], "utf8")) : null;

async function checkPanel(browser, port, width, colorScheme) {
  const page = await browser.newPage({ viewport: { width, height: 844 }, colorScheme });
  page.setDefaultTimeout(10000);
  if (lab) {
    // Kun testlabens lokale HA. Bruk samme kortlivede nettleserkontekst som testen.
    await page.addInitScript(
      ({ origin, token }) => {
        if (location.origin !== origin) return;
        localStorage.setItem(
          "hassTokens",
          JSON.stringify({
            hassUrl: origin,
            clientId: origin + "/",
            access_token: token,
            token_type: "Bearer",
            expires_in: 1800,
            expires: Date.now() + 1800000,
          }),
        );
      },
      { origin: `http://127.0.0.1:${port}`, token: lab.token },
    );
  }
  // La HAs innlogging fullføres før panelet åpnes.
  await page.goto(`http://127.0.0.1:${port}/`, { waitUntil: "networkidle" });
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  const url = `http://127.0.0.1:${port}/stromkalkulator`;
  await page.goto(url, { waitUntil: "networkidle" });
  const panel = page.getByRole("main", { name: "Strøm", exact: true });
  const nav = panel.getByRole("navigation");
  const site = panel.getByRole("combobox", { name: "Velg anlegg" });
  const question = /Har du spart med Norgespris|Ville Norgespris lønt seg|Hvor mye får du i strømstøtte/;
  const tab = (name) => nav.getByRole("link", { name });
  await panel.getByRole("heading", { name: "Strøm", exact: true }).waitFor();
  await nav.waitFor();
  // Test bare den lokale visningen, uten å endre målerne eller HA.
  const answers = await panel.evaluate((main) => {
    const host = main.getRootNode().host;
    const original = host.sites;
    const sample = {
      ...original[0],
      monthly_consumption_total_kwh: 100,
      kwh_uten_pris: 2,
      kwh_delvis_pris: 3,
      besparelse: 24.66,
      kraftkostnad: 50,
      stromstotte_tak: 0,
      byttet_i_maaneden: false,
      norgespris_sats_kjent: true,
      stromstotte_sats_kjent: true,
      avregning_ufullstendig: false,
      avregning_avvist_kwh: 0,
    };
    try {
      return [
        { har_norgespris: true, sammenligning: { status: "utelatt_forbruk", billigst: "norgespris", kwh: 98 } },
        { har_norgespris: false, sammenligning: { status: "utelatt_forbruk", billigst: "spot", kwh: 98 } },
        { besparelse: 0, sammenligning: { status: "utelatt_forbruk", billigst: "likt", kwh: 98 } },
        { kwh_uten_pris: 100, sammenligning: { status: "uten_pris" } },
      ].map((change) => {
        host.sites = [{ ...sample, ...change }];
        host.render();
        return main.querySelector('.details a[href="#norgespris"]').closest("ha-card").querySelector(".answer").textContent;
      });
    } finally {
      host.sites = original;
      host.render();
    }
  });
  assert.match(answers[0], /25 kr billigere.*98,000 kWh.*2,000 kWh uten spotpris er utelatt/);
  assert.match(answers[1], /25 kr dyrere/);
  assert.match(answers[2], /like mye/);
  assert.match(answers[3], /mangler spotpris for hele/);
  const gap = await panel.evaluate((main) => {
    const host = main.getRootNode().host;
    const original = host.sites;
    try {
      const d = {
        ...original[0], problemer: [], spot_price_valid: true, fastledd: 250,
        avregning_ufullstendig: false, avregning_avvist_kwh: 0, opprettet_i_maaneden: false,
        avgifter_sats_kjent: true, norgespris_sats_kjent: true, stromstotte_sats_kjent: true,
        monthly_consumption_total_kwh: 721.554, bokforte_timer: 371, avsluttede_timer: 371,
        lukket_uten_pris: 0.833, lukket_delvis_pris: 2.182,
      };
      return [true, false].map((spot_price_valid) => {
        host.sites = [{ ...d, title: `Strømkalkulator (${d.dso})`, spot_price_valid }];
        host.render();
        return [
          main.querySelector('nav a[href="#datakvalitet"]').getAttribute("aria-label"),
          Boolean(main.querySelector(".warning-link")),
          main.querySelector("header select") === null,
          main.querySelector("header h1").textContent,
        ];
      });
    } finally {
      host.sites = original;
      host.render();
    }
  });
  assert.deepEqual(gap, [["Datakvalitet", false, true, "Strøm"], ["Datakvalitet (1)", true, true, "Strøm"]]);
  const parts = panel.locator("#price-parts");
  const price = panel.getByRole("button", { name: /Pris nå/ });
  await price.click();
  await parts.getByText("Forbruksavgift", { exact: true }).waitFor();
  for (const label of ["Enova-avgift", "Variabel nettleie", "Sum uten fastledd"])
    assert.ok(await parts.getByText(label, { exact: true }).isVisible());
  assert.equal(await price.getAttribute("aria-expanded"), "true");
  const firstPrice = await parts.innerText();
  const [second] = await site.selectOption({ index: 1 });
  assert.notEqual(await parts.innerText(), firstPrice);
  await price.press("Enter");
  assert.equal(await price.getAttribute("aria-expanded"), "false");
  assert.equal(await parts.isVisible(), false);
  for (const id of ["dag", "maaned"]) {
    const card = panel.locator("#" + id);
    await card.click();
    const details = panel.locator("#" + id + "-parts");
    await details.getByText("Energiledd med avgifter", { exact: true }).waitFor();
    assert.equal(await card.getAttribute("aria-expanded"), "true");
    assert.equal(await parts.isVisible(), false);
    await card.press("Enter");
    assert.equal(await details.isVisible(), false);
  }
  let loads = 0;
  page.on("load", () => loads++);

  async function check(hash, heading) {
    await panel.getByRole("heading", { name: heading, exact: true }).waitFor({ timeout: 1500 });
    assert.equal(page.url(), url + hash);
    assert.equal(await nav.locator("[aria-current=page]").getAttribute("href"), hash);
    assert.equal(await site.inputValue(), second);
  }

  await tab("Nettleie").click();
  await check("#nettleie", "Forbruk");
  await tab("Sammenlign").press("Enter");
  await check("#norgespris", "Kraftpris nå");
  await page.goBack();
  await check("#nettleie", "Forbruk");
  await page.goForward();
  await check("#norgespris", "Kraftpris nå");
  await tab("Fakturakontroll").click();
  await check("#faktura", /Fakturakontroll|Ingen avsluttet måned/);
  const duringReload = await panel.evaluate((main) => {
    const host = main.getRootNode().host;
    const original = host.sites;
    try {
      host.sites = original.filter((s) => s.id !== host.selected);
      host.render();
      return [main.querySelector(".content").textContent, main.querySelector("#site")?.value];
    } finally {
      host.sites = original;
      host.render();
    }
  });
  assert.match(duringReload[0], /er utilgjengelig/);
  assert.doesNotMatch(duringReload[0], /[0-9] (kr|kWh)/);
  assert.equal(duringReload[1], second);
  await check("#faktura", /Fakturakontroll|Ingen avsluttet måned/);
  await tab("Datakvalitet").click();
  await check("#datakvalitet", "Måledata og satser");
  for (const label of ["Timer med data", "Strømkalkulator satt opp", "Siste forbruksmåling", "Forbrukskilde", "Spotpriskilde", "Satser for året"])
    assert.ok(await panel.getByText(label, { exact: true }).first().isVisible());
  assert.doesNotMatch(await panel.innerText(), /Startet du midt|NaN|undefined/);
  await tab("Oversikt").click();
  await check("#oversikt", question);
  await panel.getByRole("link", { name: "Sammenlign prisene" }).click();
  await check("#norgespris", "Kraftpris nå");
  assert.equal(loads, 0);
  await page.waitForLoadState("networkidle");
  await page.reload();
  await panel.getByRole("heading", { name: "Kraftpris nå" }).waitFor();
  // En forsinket respons må ikke fylle et frakoblet panel med forrige brukers data.
  const loggedOut = await panel.evaluate(async (main) => {
    const host = main.getRootNode().host;
    const old = host.sites;
    let resolve;
    const delayed = new Promise((r) => { resolve = r; });
    host.hass = { connection: {}, user: { id: "annen" }, callWS: () => delayed };
    const cleared = !host.sites && !host.selected && !host.siteLabel;
    host.remove();
    resolve(old);
    await delayed;
    return [cleared, host.sites, host.selected ?? null, main.textContent];
  });
  assert.deepEqual(loggedOut.slice(0, 3), [true, null, null]);
  assert.doesNotMatch(loggedOut[3], /BKK|[0-9] (kr|kWh)/);
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`OK ${width}px ${colorScheme}`);
}

async function run() {
  const port = Number(process.argv[2]);
  assert(Number.isInteger(port) && port > 0 && port < 65536, "Oppgi lokal HA-port");
  const engine = process.argv[3] === "webkit" ? webkit : chromium;
  const browser = await engine.launch();
  try {
    await checkPanel(browser, port, 1512, "dark");
    await checkPanel(browser, port, 390, "light");
  } finally {
    await browser.close();
  }
}
run().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
