# Utvikling

## Lokalt oppsett

Installer `uv`, `just` og `pre-commit`. Python og biblioteker hentes fra de låste miljøene.

```bash
git clone https://github.com/fredrik-lindseth/Stromkalkulator.git
cd Stromkalkulator
just test-fast
pre-commit install
pre-commit install --hook-type pre-push
```

Se [testguiden](testing.md#testmiljøer) for fulltesten, ekte Home Assistant og Docker-laben.

## Arkitektur

`coordinator.py` leser kildesensorene hvert minutt via `inputadapter.py`. `avregning.py` fordeler forbruk på UTC-intervaller, og `kostnad.py` beregner energikostnad, avgifter og støtte. `fastledd.py` bruker modellen og tariffen fra `dso.py`. Entitetene leser de bokførte beløpene fra coordinatoren.

Lagringen er isolert per `entry.entry_id`. `CONF_DSO` bruker fortsatt nøkkelen `"tso"` av hensyn til eldre oppsett. Se [avregningskontrakten](kontrakter/avregning.md) og [inputkontrakten](kontrakter/input-og-konfig.md) for tidsgrenser, målerbytte, priser og migrering.

### Sikkerhetskopi og gjenoppretting av ett anlegg

Bruk en full sikkerhetskopi fra Home Assistant. Ved manuell kopiering må Home Assistant være stoppet. Ta vare på hele settet i `.storage` for samme `entry_id` fra samme tidspunkt.

- `stromkalkulator_<entry_id>` er hovedfilen.
- `stromkalkulator_<entry_id>_avtale_a` og `stromkalkulator_<entry_id>_avtale_b` er de to arkivplassene. Ta med begge hvis de finnes. Nye anlegg kan mangle én eller begge.

Ta en kopi av nåværende data før gjenoppretting. Gjenopprett hele settet sammen med tilhørende konfigurasjon. Hovedfilen velger riktig arkiv. Ved tilbakeføring til en eldre integrasjon brukes sikkerhetskopien fra før oppgraderingen. Målinger etter sikkerhetskopien følger ikke med ved tilbakeføring.

Når et anlegg fjernes fra Home Assistant, blir lagringsfilene liggende. Hvis historikken også skal slettes, kontroller anleggets `entry_id` før fjerning, stopp Home Assistant og fjern bare filene i dette settet. Flere anlegg kan ha samme nettselskap.

## Prøv en lokal versjon

Bruk [Docker-laben](../tests_e2e/README.md) for egne testdata og oppgradering. For å prøve arbeidstreet på en eksisterende testinstans kan du speile komponentkatalogen og starte Home Assistant på nytt.

```bash
rsync -av --delete custom_components/stromkalkulator/ ha-vert:/config/custom_components/stromkalkulator/
ssh ha-vert "ha core restart"
```

En eldre versjon kan avvise oppsett som en nyere utviklingsversjon har migrert. Ved **Migreringsfeil** med `has version N higher than current M`, installer en versjon med minst config-versjon N.

## Feilsøking

Åpne **Settings > Devices & Services > Strømkalkulator** og velg **Last ned diagnostikk** i menyen. Rapporten viser aliaserte entiteter, siste avlesninger, aktive reparasjonsvarsler og nylige avregningsintervaller. Presis målerstand og tidsstempler beholdes, så gjennomgå rapporten før du deler den. Bruk [fakturakontrollen](fakturaer/utviklerkontroll.md) for en hel måned.

- [Oppdater tariffer](satsvedlikehold.md)
- [Legg til en sensor](domain-rules.md#legge-til-ny-sensor)
- [Måledata og priser](research/README.md)
- [Offisielle kilder](domain-rules.md#offisielle-kilder) · [Stromstotte.no](https://www.stromstotte.no/) · [Elhub om Norgespris](https://elhub.no/norgespris/)
