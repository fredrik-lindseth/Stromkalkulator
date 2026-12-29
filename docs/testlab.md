# Prøv en endring i Home Assistant

Test panelet med et ferdig anlegg og anonymiserte målinger. Du trenger Python 3.12 eller nyere og Docker med Compose. Kjør kommandoene fra roten av repoet i samme terminal.

## Start og åpne Strøm

```bash
python3 tests_e2e/run.py up --worktree --fixture juni_2026 &&
  LAB="$(cat tests_e2e/artifacts/active-lab.txt)"
```

Åpne den lokale adressen som skrives ut. Logg inn som `testlab` med passordet fra påloggingsfilen som kommandoen viser til. Velg **Strøm** i sidemenyen. BKK, Norgespris og målerne er allerede satt opp.

`--worktree` kopierer lokale endringer ved oppstart, så start en ny lab når du har endret koden. Med `--sha <commit>` tester du en bestemt commit i stedet. Kjører du flere laber, må `$LAB` peke på riktig mappe.

## Legg inn forbruk

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name test_energy_increase
```

Månedsforbruket skal øke med 1,25 kWh. Panelet oppdateres hvert 30. sekund. Slik fyller du på med alle 720 timeverdiene fra juni:

```bash
python3 tests_e2e/run.py replay --run-dir "$LAB"
```

Hver avspilling legger til 1 033,626 kWh. Docker bruker dagens klokke, så målingene havner i måneden du tester i. **Fakturakontroll** er tom fram til første månedsskifte.

## Prøv et prisutfall eller et anlegg til

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name outage_spot
```

Sjekk **Pris nå** og **Datakvalitet**. Finnes det en tidligere pris, viser panelet hvor gammel den er. `outage_han` gir et målerutfall. Gjenopprett målingene etter hvert forsøk, og legg gjerne til et anlegg:

```bash
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name recover_inputs
python3 tests_e2e/run.py scenario --run-dir "$LAB" --name test_onboarding_egendefinert
```

Det nye anlegget velger du øverst i panelet. Det har ingen trinntabell, så fastleddet skal være ukjent.

## Stopp laben

```bash
python3 tests_e2e/run.py down --run-dir "$LAB"
```

Containeren og nettverket fjernes. Den midlertidige mappen blir liggende og inneholder påloggingsdata, så hold den utenfor Git, logger og feilrapporter.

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

Selve oppgraderingen prøver du i Docker med `python3 tests_e2e/run.py upgrade --fra v1.20.0 --sha HEAD`.

Se [alle Docker-scenarioene](../tests_e2e/README.md#hva-som-sjekkes), [testmiljøene](testing.md) og [fakturakontrollen](fakturaer/utviklerkontroll.md).
