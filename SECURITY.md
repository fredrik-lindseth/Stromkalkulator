# Sikkerhet og verifisering

## Kort fortalt

- Strømkalkulator leser sensorene du velger, og regner lokalt. Når du legger til et anlegg, ser den også i sensorlisten og Energy-oppsettet for å foreslå sensorer. Den bruker ikke nettet, installerer ingen Python-pakker og styrer ingen enheter.
- Home Assistant har ingen sandkasse. Alle egendefinerte integrasjoner får full tilgang, så du må stole på den som har laget dem.
- Du kan [sjekke koden](#sjekk-selv) og [kontrollere ZIP-filen](#verifiser-en-utgivelse) selv.
- Har du funnet en sårbarhet, [meld den privat](https://github.com/fredrik-lindseth/Stromkalkulator/security/advisories/new).

## Hva du stoler på når du installerer

Home Assistant-prosjektet [tester eller støtter ikke](https://www.home-assistant.io/integrations/marketplace/) det som ligger i Marketplace. Du må stole på vedlikeholderen, som er én person, og på GitHub-kontoen bak repoet. Attestasjonen viser hvilken commit ZIP-filen er bygget fra, ikke at koden er trygg. Commits på `main` etter v1.21.0 er signert, eldre er i hovedsak usignert.

Målinger og beregninger lagres i Home Assistant. Strøm-panelet laster ingenting fra andre nettsteder, og krever administrator eller lesetilgang til alle entiteter. Diagnostikkfilen inneholder forbrukstall og nettselskap, så les den før du deler den.

### Sjekk selv

Klon repoet og velg versjonen du vil se på. Bytt ut versjonsnumrene i eksemplene.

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

Kommandoen krever at du er logget inn på GitHub. Ligger `stromkalkulator.zip.intoto.jsonl` ved utgivelsen, kan du laste den ned også og kontrollere uten innlogging. Filen er den samme attestasjonen.

```bash
gh attestation verify stromkalkulator.zip --bundle stromkalkulator.zip.intoto.jsonl --repo fredrik-lindseth/Stromkalkulator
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
