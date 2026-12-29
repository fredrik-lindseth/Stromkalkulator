# Testing

Kjør `just test-fast` ved vanlige endringer. Rører du beregninger eller satser, kjører du `just test`, og rører du noe Home Assistant kaller, begge HA-målene i tillegg. Vil du se endringen i panelet, bruker du [testlaben](testlab.md).

## Testmiljøer

| Kommando | Bruk | Python | Home Assistant |
| --- | --- | --- | --- |
| `just test-fast` | Vanlige endringer | 3.13 | Stubbet |
| `just test` | Endringer i beregninger, tariffer, fakturafixturer eller replay-grunnlag | 3.13 | Stubbet |
| `just test-ha target=minimum` | Ekte HA, minimum fra `hacs.json` | 3.13 | 2025.1.0 |
| `just test-ha target=current` | Ekte HA, nyeste prøvde versjon | 3.14 | 2026.12.4 |

HA-målene gjelder endringer i setup, config-flow, entiteter, migrering og repairs. Kjør da også `just check-ha-typer`, som sjekker typene strengt mot samme HA-versjon som current. Docker-E2E kjører samme HA-versjon som current.

`just test-fast` er `just test-unit-fast` og `just check`. `just test` er hele `just test-unit` og de samme kvalitetssjekkene. Hurtigtesten utelater bare hele månedsavspillinger merket `full_replay`. Ved feilsøking kan du avgrense, for eksempel med `just test-unit -k energiledd`. Pre-push kjører hurtigtesten med `just test-push`, i en ren utsjekk av det du pusher, så filer du ikke har committet, blir ikke med.

Current er låst via `pytest-homeassistant` 2026.12.4 og minimum via forgjengeren `pytest-homeassistant-custom-component` 0.13.201. De kan ikke ligge i samme miljø, så testene i `tests_ha/` henter hjelpere som `MockConfigEntry` fra `tests_ha/_testpakke.py`.

## Sikkerhetssjekk av workflowene

Kjør `just zizmor` når du endrer noe under `.github/`. Den sjekker workflowene og Dependabot-oppsettet med en låst versjon av [zizmor](https://docs.zizmor.sh/), som `uvx` henter første gang. Funn på middels og høyt nivå feller sjekken, og unntak begrunnes i `.github/zizmor.yml`. CI kjører den også.

Actions pinnes til full commit-SHA med versjonen som kommentar, og Dependabot foreslår nye versjoner ukentlig. HACS- og Hassfest-kjøringene henter reglene i et containerbilde uten fast versjon, så de nattlige kjøringene fanger nye krav selv om actionen er pinnet. CodeQL analyserer Python, JavaScript og workflowene ved push til main, i pull requests og ukentlig. Funnene vises under Security på GitHub og stopper ikke en utgivelse.

Kjente sårbarheter i `uv.lock` står i `osv-scanner.toml`, som OSV-Scanner og [OpenSSF Scorecard](https://scorecard.dev/viewer/?uri=github.com/fredrik-lindseth/Stromkalkulator) leser. Unntakene gjelder bare pakker en Home Assistant-versjon i testene krever i akkurat den versjonen, og de utløper. `tests/test_sarbarhetsunntak.py` feiler hvis en av dem havner i `manifest.json` eller ZIP-en. Kan en sårbar pakke oppdateres, gjør du det framfor å legge til et unntak.

## Fuzzing

[Hypothesis](https://hypothesis.readthedocs.io/) prøver egenskapstestene med noen hundre tilfeldige verdier. [Atheris](https://github.com/google/atheris) kjører de samme testene, men velger verdiene etter hvilken kode de når, og kan lete så lenge du vil. `just fuzz avregning_property 60` kjører ett mål i ett minutt, i en container hvis du ikke er på Linux x86-64. Målene står i `fuzz/run.py`.

`fuzz.yml` kjører ett minutt per mål på pull requests som rører koden, og femten minutter hver lørdag. Den er ikke en del av releaseporten. Finner den en feil, skriver du en vanlig test med verdiene som feilet, sammen med rettingen.

## Ekte Home Assistant

Testene i `tests_ha/` bruker ekte HA og kan ikke ligge sammen med stubbene i `tests/`. Feiler minimumsmålet, retter du kompatibiliteten eller hever minimumsversjonen med begrunnelse i `hacs.json` og CHANGELOG.

`just test-ha target=current -k arkivbytte` tester timearkivet med ekte filer og avbryter prosessen før og etter skriving. Gjenta med `target=minimum`. Fysisk strømbrudd må prøves på testutstyr.

`.venv-ha-current/bin/python -m tests_ha._storebelastning` måler hvor mye integrasjonen skriver for to anlegg. Hele forsøket skriver flere GB, så velg gjerne én periode med `-k august`, `-k januar` eller `-k februar`. Sjekk først at antall hovedlagringer og kontrollsummene er like, ellers kan ikke byte og tidsbruk sammenlignes.

## Testbevis fra fakturaavstemmingen

`just test-evidence` kjører hele unit-suiten og skriver JSON, JUnit og logg til `dist/domain-evidence/`. Hver obligatoriske fakturatest må være kjørt og bestått og ha numeriske resultater. Med Elhub og endelige priser fra det lokale arkivet bruker du [utviklerkontrollen](fakturaer/utviklerkontroll.md).

CI kjører suiten i deler, så tiden ikke vokser med antall fakturamåneder, og laster opp rapporten som `domain-evidence-<SHA>`. Lokalt trenger du delene bare når du skal etterprøve CI:

| Kommando | Hva den gjør |
| --- | --- |
| `just test-shards` | Lister delene: én per referansemåned og `ovrige` for resten |
| `just test-evidence-shard <del>` | Kjører én del og skriver et delbevis til `dist/domain-evidence-parts/<del>/` |
| `just test-evidence-merge` | Setter delbevisene sammen til samme rapport som `just test-evidence` gir. Krever et rent, committet arbeidstre. |
| `just test-coverage-merge` | Setter dekningsfilene fra unit-delene og begge HA-målene sammen til én `coverage.xml`, og feiler hvis en modul har for lite dekning |

Sammenslåingen feiler hvis en del mangler, er rød eller har hoppet over en obligatorisk test, hvis delene gjelder ulik kilde, eller hvis de ikke til sammen er nøyaktig hele suiten. Et delbevis godtas aldri som releasebevis.

CI krever 96 % linjedekning for Python-koden samlet over alle miljøene, og over 95 % i hver modul. `config_flow.py` har egen grense i `scripts/dekningskrav.py`. Slik kjører du samme kontroll lokalt. Bruk en ny mappe hver gang, så eldre resultater holdes utenfor.

```bash
mkdir -p dist
deler="$(mktemp -d dist/dekning.XXXXXXXX)" &&
  COVERAGE_FILE="$deler/coverage.unit" just test-unit --require-domain-inventory --cov=custom_components/stromkalkulator --cov-report= &&
  COVERAGE_FILE="$deler/coverage.ha-minimum" just test-ha minimum --cov=custom_components/stromkalkulator --cov-report= &&
  COVERAGE_FILE="$deler/coverage.ha-current" just test-ha current --cov=custom_components/stromkalkulator --cov-report= &&
  just test-coverage-merge "$deler"
```

Hva som må bestå før publisering, står i [utgivelsesrutinen](release-notes.md#releaseporten).

## Docker-testlab

`just test-e2e target=current` bygger integrasjonspakken fra en committet SHA, starter en separat HA-instans og prøver oppsett, målerbytte, omstart, inputfeil og avspilling av juni. Laben bruker dagens klokke, så historiske kroner, tariffer og kalendergrenser kontrolleres i `just test`.

### Verifiser Norgespris med målte data

| Test | Hva den kontrollerer |
| --- | --- |
| `python3 tests_e2e/run.py run --worktree --fixture juni_2026` | Ekte HA i Docker leser alle 720 timene fra anonymisert HAN-historikk og skal bokføre 1 033,626 kWh, 2 Wh under BKK-fakturaen. |
| `just test-ha target=current -k etterberegn_januar_fra_ekte_bkk_maalinger` | 82 timer Elhub-forbruk og Nord Pools endelige kvarterpriser fra juni, med styrt klokke og 2027-satser satt opp for testen. Prøver tariffskiftet, begge sider av prisgrensene, og kostnad, støtte og kompensasjon når avtalen slås av og på. Kjør også med `target=minimum`. |
| `just test-ha target=current -k norgespris_overlever_ekte_prosessomstart` | Aktiverer Norgespris fra nyttår etter en omstart, tar imot en ny måling og kontrollerer at energi og kroner overlever neste omstart. Bruker ekte HA-lagring, styrt klokke og 2027-satser satt opp for testen. |
| `just test` | Hele beregningsløpet avstemmer historisk forbruk, nettleie og Norgespris mot fakturabeløp. Sju BKK-måneder fra mai til november 2026 har både Elhub-timesverdier og Nord Pools endelige priser. |

Docker-laben skriver `report.json`, `trace.jsonl` og `version.json` under `tests_e2e/artifacts/<prosjekt>/`. [Alt om Docker-laben.](../tests_e2e/README.md)

## Live-tester i Home Assistant

Testpakken [`stromkalkulator_test.yaml`](../packages/stromkalkulator_test.yaml) krever at Home Assistant laster `packages`. `just deploy-testpakke <vert>` viser diff og kopierer den, og `just sjekk-testpakke <vert>` kontrollerer at fil og entiteter stemmer. Skriv vertsnavnet uten `host=` foran. Uten argument brukes ssh-verten `ha-vert`. Start Home Assistant på nytt etter en endring.

`just oppdater-testpakke-aar` skriver satsene og helligdagene i pakken fra `const.py`. Kjør den når et nytt år er ført der og ved nyttår, ellers feiler `tests/test_testpakke_aar.py`.

I **Developer Tools > States** viser `sensor.test_alle_tester_ok` samlet status for kjernetestene. Sjekk også forrige måned-testene og les attributtene `forventet`, `faktisk` og `differanse` ved avvik.
