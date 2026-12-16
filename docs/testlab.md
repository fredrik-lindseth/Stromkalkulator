# Prøv en endring i Home Assistant

Du kan teste panelet med et ferdig anlegg og anonymiserte målinger fra repoet. Du trenger Python 3.12 eller nyere og Docker med Compose. Start Docker og kjør kommandoene fra roten av repoet i samme terminal.

## Start og åpne Strøm

```bash
python3 tests_e2e/run.py up --worktree --fixture juni_2026 &&
  LAB="$(cat tests_e2e/artifacts/active-lab.txt)"
```

Åpne den lokale adressen som skrives ut. Logg inn som `testlab` med passordet fra påloggingsfilen som kommandoen viser til. Velg **Strøm** i sidemenyen. BKK, Norgespris og målerne er allerede satt opp.

`--worktree` tar en kopi av lokale endringer ved oppstart. For å teste en bestemt commit, bytt ut `--worktree` med `--sha <commit>`. Start en ny lab hvis du endrer koden. Kjører du flere laber, sjekk at `$LAB` peker på mappen som ble skrevet ut for riktig instans.

## Legg inn forbruk

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name test_energy_increase
```

Månedsforbruket skal øke med 1,25 kWh. Panelet oppdateres hvert 30. sekund. Vil du fylle på med alle 720 timeverdiene fra juni, kjør

```bash
python3 tests_e2e/run.py replay --run-dir "$LAB"
```

Hver avspilling legger til 1 033,626 kWh. Docker bruker dagens klokke. Alle målingene kommer derfor inn i måneden du tester i. **Fakturakontroll** er tom fram til første månedsskifte.

## Prøv et prisutfall eller et anlegg til

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name outage_spot
```

Sjekk **Pris nå** og **Datakvalitet**. Hvis en tidligere pris er tilgjengelig, viser panelet alderen. En åpen time kan fortsatt få priser. For å prøve et målerutfall bruker du `outage_han`. Gjenopprett målingene etter hvert forsøk.

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name recover_inputs
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name test_onboarding_egendefinert
```

Velg det nye anlegget øverst i panelet. Det har ingen trinntabell, så fastleddet skal være ukjent.

## Stopp laben

```bash
python3 tests_e2e/run.py down --run-dir "$LAB"
```

Containeren og nettverket fjernes. Den midlertidige mappen inneholder påloggingsdata. Hold den utenfor Git, logger og feilrapporter.

## Test med styrt klokke

Med `just` og `uv` kan du gjenta disse testene uten å vente på et månedsskifte.

| Hva vil du sjekke? | Kjør fra roten av repoet |
| --- | --- |
| Panelet ved avtalebytte, midnatt og manglende priser | `just test-ha target=current -k panel` |
| Det samme på eldste støttede HA | `just test-ha target=minimum -k panel` |
| Forsinket måler og priser ved omstart | `just test-unit -k prisprover_omstart` |
| Oppgradering fra 1.20.0, forsinket sluttmåling og tellerfall | `just test-unit -k oppgradering_120` |
| Avtaleendring, bytte av måler eller boligtype | `just test-unit -k avtale_maaledekning` |
| Fakturakontroll med 720 timer, også ved sen start og tellerfall | `just test-ha target=current -k panel_faktura` |
| Historiske kroner mot fakturaer | `just test` |

For å prøve selve oppgraderingen i Docker, kjør `python3 tests_e2e/run.py upgrade --fra v1.20.0 --sha HEAD`. Laben bygger begge versjonene fra Git og bruker siste commit som mål. Den venter på at Home Assistant skal lagre statistikk før og etter byttet.

Se [alle Docker-scenarioene](../tests_e2e/README.md#hva-som-sjekkes), [testmiljøene](testing.md) og [fakturakontrollen](fakturaer/utviklerkontroll.md).
