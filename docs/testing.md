# Testing

[Prøv en endring i Home Assistant](testlab.md) med Docker, ferdige målinger og scenarioer for prisutfall og flere anlegg.

## Testmiljøer

| Kommando | Bruk | Python | Home Assistant |
| --- | --- | --- | --- |
| `just test-fast` | Vanlige endringer og pre-push | 3.13 | Stubbet |
| `just test` | Endringer i beregninger, tariffer, fakturafixturer eller replay-grunnlag | 3.13 | Stubbet |
| `just test-ha target=minimum` | Ekte HA, minimum fra `hacs.json` | 3.13 | 2025.1.0 |
| `just test-ha target=current` | Ekte HA, nyeste prøvde versjon | 3.14 | 2026.12.4 |

Kjør begge HA-målene ved endringer i setup, config-flow, entiteter, migrering eller repairs. HA-gruppene er låst separat i `uv.lock`: current via `pytest-homeassistant` 2026.12.4, som HA gir ut med samme versjonsnummer som HA, og minimum via forgjengeren `pytest-homeassistant-custom-component` 0.13.201. Pakkene kan ikke ligge i samme miljø. Testene i `tests_ha/` henter derfor hjelpere som `MockConfigEntry` fra `tests_ha/_testpakke.py`, som bruker pakken miljøet har. Docker-E2E kjører samme HA-versjon som current.

`just test-fast` kjører `just test-unit-fast` og `just check`. `just test` kjører hele `just test-unit` og de samme kvalitetssjekkene. Hurtigtesten utelater bare hele månedsavspillinger merket `full_replay`. Ved feilsøking kan du avgrense med for eksempel `just test-unit -k energiledd`.

## Sikkerhetssjekk av workflowene

`just zizmor` sjekker GitHub-workflowene og Dependabot-oppsettet med en låst versjon av [zizmor](https://docs.zizmor.sh/). Funn på middels og høyt nivå feller sjekken, og unntak begrunnes i `.github/zizmor.yml`. Kjør den når du endrer noe under `.github/`. CI kjører den sammen med kvalitetssjekkene. `uvx` må kunne hente zizmor første gang, men selve sjekken bruker ikke nettet.

Actions pinnes til full commit-SHA med versjonen som kommentar, og Dependabot foreslår nye versjoner ukentlig. Unntaket er de nattlige HACS- og Hassfest-kjøringene, som følger `main` og `master` for å fange nye krav. CodeQL analyserer Python, JavaScript og workflowene ved push til main, i pull requests og ukentlig. Funnene vises under Security på GitHub og stopper ikke en utgivelse.

## Ekte Home Assistant

`tests_ha/` dekker registrering og oppsett, config-flow, entiteter, migrering, reparasjoner og lagring med ekte HA. Stubmiljøet i `tests/` må holdes separat. Ved feil i minimumsmålet må kompatibiliteten rettes eller minimumsversjonen endres med begrunnelse i `hacs.json` og CHANGELOG.

Kjør `just test-ha target=current -k arkivbytte` og gjenta med `target=minimum` for å teste timearkivet med ekte filer. Separate prosesser avbrytes før og etter skriving av arkiv og hovedfil. Testene dekker også feil under lagring, gjenoppretting og ordnet stopp. Fysisk strømbrudd krever en egen kontroll på testutstyr.

Etter at HA-miljøet er installert, måler `.venv-ha-current/bin/python -m tests_ha._storebelastning` skrivevolum for to anlegg i midlertidige mapper. Velg eventuelt én periode med `-k august`, `-k januar` eller `-k februar`. Hele forsøket skriver flere GB. Sammenlign antall hovedlagringer og kontrollsummene for gjenleste data før du sammenligner byte og tidsbruk. Summen av filstørrelser viser hvor mye integrasjonen skriver, men sier ikke hvor mye lagringsmediet slites.

## Testbevis fra fakturaavstemmingen

`just test-evidence` kjører hele unit-suiten og skriver JSON, JUnit og logg til `dist/domain-evidence/`. Fakturainventaret krever at hver obligatoriske test er kjørt, bestått og har numeriske resultater. CI laster opp rapporten som `domain-evidence-<SHA>`.

CI kjører den samme suiten i deler, slik at tiden ikke vokser med antall fakturamåneder. `just test-shards` leser delene av testene selv: én for hver referansemåned som avspilles gjennom coordinatoren, og `ovrige` for resten. `just test-evidence-shard <del>` kjører én del med samme inventarkrav og skriver et delbevis til `dist/domain-evidence-parts/<del>/`. `just test-evidence-merge` setter delbevisene sammen til samme rapport som `just test-evidence` gir. Sammenslåingen feiler hvis en del mangler, er rød eller har hoppet over en obligatorisk test, hvis delene gjelder ulik kilde, eller hvis testene delene kjørte ikke til sammen er nøyaktig hele samlingen. Et delbevis godtas aldri som releasebevis. Lokalt er `just test` fortsatt den vanlige fulltesten; delene trengs bare når CI-flyten skal etterprøves, og sammenslåingen krever da et rent, committet arbeidstre. Bruk [utviklerkontrollen](fakturaer/utviklerkontroll.md) for Elhub og endelige priser fra det lokale arkivet.

CI måler linjedekning for integrasjonen i hver unit-del og på begge HA-versjonene. `just test-coverage-merge` setter alle dekningsfilene sammen til én `coverage.xml` for Codecov. Dermed teller også kode som bare kjøres i ekte Home Assistant. CI krever 96 % linjedekning for Python-koden samlet. En linje som treffes i flere miljøer, telles én gang. Grensen ligger rett under målt samlet dekning og gir rom for små versjonsforskjeller mellom HA-målene. Mangler en del, feiler kontrollen. Selve opplastingen til Codecov er valgfri.

Slik kjører du samme kontroll lokalt med den samlede enhetstesten i stedet for delkjøringer. Bruk en ny mappe hver gang, så eldre resultater holdes utenfor.

```bash
mkdir -p dist
deler="$(mktemp -d dist/dekning.XXXXXXXX)" &&
  COVERAGE_FILE="$deler/coverage.unit" just test-unit --require-domain-inventory --cov=custom_components/stromkalkulator --cov-report= &&
  COVERAGE_FILE="$deler/coverage.ha-minimum" just test-ha minimum --cov=custom_components/stromkalkulator --cov-report= &&
  COVERAGE_FILE="$deler/coverage.ha-current" just test-ha current --cov=custom_components/stromkalkulator --cov-report= &&
  just test-coverage-merge "$deler"
```

Før publisering må full unit-suite med evidens, `just check`, begge HA-målene og Docker-E2E bestå for kandidatens SHA. Se [utgivelsesrutinen](release-notes.md#releaseporten).

## Docker-testlab

`just test-e2e target=current` bygger integrasjonspakken fra en committet SHA, starter en separat HA-instans og prøver oppsett, målerbytte, omstart, inputfeil og komprimert avspilling av juni. Laben bruker dagens klokke. Historiske kroner, tariffer og kalendergrenser kontrolleres med deterministisk fakturareplay.

### Verifiser Norgespris med målte data

| Test | Hva den kontrollerer |
| --- | --- |
| `python3 tests_e2e/run.py run --worktree --fixture juni_2026` | Ekte HA i Docker leser alle 720 timene fra anonymisert HAN-historikk. HA skal bokføre måleseriens 1 033,626 kWh. Kildeserien ligger 2 Wh under BKK-fakturaen. Dagens klokke styrer tariff og månedsføring i HA. |
| `just test-ha target=current -k etterberegn_januar_fra_ekte_bkk_maalinger` | Ekte HA med styrt klokke bruker 82 timer Elhub-forbruk og Nord Pools endelige kvarterpriser fra juni. Den prøver tariffskiftet, begge sider av prisgrensene og kraftkostnad, strømstøtte og kompensasjon ved aktivering og deaktivering. Tariffvindu, 2027-satser og disklagring er satt opp for testen. Kjør også med `target=minimum`. |
| `just test-ha target=current -k norgespris_overlever_ekte_prosessomstart` | Separate HA-prosesser deler en midlertidig konfigurasjonsmappe og bruker ekte HA-lagring. Testen registrerer målinger, aktiverer Norgespris fra nyttår etter omstart, tar imot en ny måling og kontrollerer at energien og kronebeløpene overlever neste omstart. Klokken og 2027-satsene er satt opp for testen. |
| `just test` | Hele beregningsløpet avstemmer historisk forbruk, nettleie og Norgespris mot fakturabeløp. Sju BKK-måneder fra mai til november 2026 har både Elhub-timesverdier og Nord Pools endelige priser. |

Docker-laben starter med tom HA-konfigurasjon og laster bare utvalgte, anonymiserte måleverdier. Den skriver `report.json`, `trace.jsonl` og `version.json` under `tests_e2e/artifacts/<prosjekt>/`. Ved lokal kode merkes rapporten med hash av integrasjonsfilene og HEAD ved kjøring. [Docker-labens kjøreveiledning](../tests_e2e/README.md) og [utviklerkontrollen for fakturaer](fakturaer/utviklerkontroll.md).

## Live-tester i Home Assistant

Testpakken [`stromkalkulator_test.yaml`](../packages/stromkalkulator_test.yaml) krever at Home Assistant laster `packages`. Bruk `just deploy-testpakke <vert>` for å vise diff og kopiere, og `just sjekk-testpakke <vert>` for å kontrollere at installert fil og entiteter stemmer. Vertsnavnet skrives alene, uten `host=` foran, og uten argument brukes ssh-verten `ha-vert`. Start Home Assistant på nytt etter en endring. Satsene og helligdagene i pakken skrives fra `const.py` med `just oppdater-testpakke-aar`, som ikke kontakter Home Assistant. Kjør den når et nytt år er ført i `const.py` og ved nyttår, ellers feiler `tests/test_testpakke_aar.py`. Begge testpakkeoppskriftene kjører i unit-miljøet, der pyyaml er låst, så de virker uten at systemets Python har pyyaml.

I **Developer Tools > States** viser `sensor.test_alle_tester_ok` samlet status for kjernetestene. Sjekk også forrige måned-testene og les attributtene `forventet`, `faktisk` og `differanse` ved avvik.
