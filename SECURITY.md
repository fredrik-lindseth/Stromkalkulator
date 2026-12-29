# Sikkerhet og verifisering

## Hva du stoler på når du installerer

Home Assistant kjører egendefinerte integrasjoner uten sandkasse. Koden her har samme tilgang som Home Assistant selv, både til hjemmet ditt og til dataene dine. [Dokumentasjonen for Marketplace](https://www.home-assistant.io/integrations/marketplace/) sier at Home Assistant-prosjektet ikke tester, reviderer eller støtter det som ligger der, og at du installerer på egen risiko. Siden nevner ikke om byggattestasjoner kontrolleres.

Strømkalkulator leser sensorene du velger, og regner lokalt. Integrasjonen gjør ingen nettverkskall, installerer ingen Python-pakker og kaller ingen tjenester i Home Assistant, så den styrer ikke andre enheter. Målinger og beregninger lagres i Home Assistants egen lagringsmappe. Strøm-panelet laster ingenting fra andre nettsteder og henter data med én lesende kommando, som krever administrator eller lesetilgang til alle entiteter. Diagnostikkfilen bygges fra en liste over tillatte felt. Den inneholder forbrukstall og nettselskap, så les den før du deler den.

Du må uansett stole på vedlikeholderen og GitHub-kontoen bak repoet. Det er én vedlikeholder, og en push til `main` med nytt versjonsnummer blir en utgivelse når de automatiske testene er grønne. Attestasjonen viser hvilken commit ZIP-filen er bygget fra, ikke at innholdet i commiten er trygt. Commits på `main` etter v1.21.0 er signert. Eldre historikk er i hovedsak usignert.

### Sjekk selv

Klon repoet og velg versjonen du vil se på.

```bash
git clone https://github.com/fredrik-lindseth/Stromkalkulator.git
cd Stromkalkulator
git checkout v1.21.0
```

Disse søkene skal ikke gi treff. De ser etter nettverk og eksterne programmer, tjenestekall og kjøring av tekst som kode, og nettverkskall eller lagring i panelet.

```bash
grep -rnwE "aiohttp|requests|httpx|urllib|urllib3|socket|subprocess|async_get_clientsession" --include="*.py" custom_components/stromkalkulator
grep -rnwE "hass\.services|async_fire|states\.async_set|eval|exec|__import__" --include="*.py" custom_components/stromkalkulator
grep -nE "https?://|fetch\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|sessionStorage" custom_components/stromkalkulator/panel.js
```

I [`manifest.json`](custom_components/stromkalkulator/manifest.json) skal `requirements` være tom. Søk finner ikke kode som er skjult med vilje, så se også hva som er endret mellom to utgivelser.

```bash
git diff v1.20.0 v1.21.0 -- custom_components/stromkalkulator
```

## Verifiser en utgivelse

Last ned `stromkalkulator.zip` fra [utgivelsen på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/releases/latest). Det er denne filen Marketplace installerer. Kontroller [byggattestasjonen](https://docs.github.com/en/actions/security-for-github-actions/using-artifact-attestations/using-artifact-attestations-to-establish-provenance-for-builds) med GitHub CLI, og se etter `Verification succeeded!`.

```bash
gh attestation verify stromkalkulator.zip --repo fredrik-lindseth/Stromkalkulator
```

Fra klonen kan du bygge ZIP-filen på nytt. Bruk taggen du lastet ned, og oppgi stien til den nedlastede filen. De to summene skal være like. Dette gjelder utgivelser etter v1.16.0. Scriptet krever Python 3.12 eller nyere. Mangler `shasum` på Linux, bruk `sha256sum`.

```bash
python3 scripts/release_publish.py build --sha v1.21.0 --output /tmp/stromkalkulator.zip
shasum -a 256 ~/Downloads/stromkalkulator.zip /tmp/stromkalkulator.zip
```

Nye utgivelser etter v1.21.0 [låses av GitHub](https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases) når de publiseres. Da kan verken taggen eller ZIP-filen byttes ut, men tittel og notater kan fortsatt endres. En låst utgivelse er merket «Immutable» under tittelen på utgivelsessiden. v1.21.0 og eldre er ikke låst.

## Rapportere sikkerhetsproblemer

Feil beløp, manglende sensorer og varsler som ikke stemmer, er vanlige feil. Meld dem som en [sak på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues).

En sårbarhet er noe som gir andre tilgang de ikke skal ha. Det kan være at panelet viser data til en bruker uten lesetilgang, at diagnostikken røper navn eller entitets-ID-er, at tekst fra en sensor kjøres som kode, eller at en utgivelse inneholder noe som ikke finnes i repoet. Meld den [privat på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/security/advisories/new), ikke i en offentlig sak.
