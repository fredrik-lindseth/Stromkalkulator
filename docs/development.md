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

## Prøv en lokal versjon

Bruk [Docker-laben](../tests_e2e/README.md) for egne testdata og oppgradering. For å prøve arbeidstreet på en eksisterende testinstans kan du speile komponentkatalogen og starte Home Assistant på nytt.

```bash
rsync -av --delete custom_components/stromkalkulator/ ha-vert:/config/custom_components/stromkalkulator/
ssh ha-vert "ha core restart"
```

En eldre versjon kan avvise oppsett som en nyere utviklingsversjon har migrert. Ved **Migreringsfeil** med `has version N higher than current M`, installer en versjon med minst config-versjon N.

## Feilsøking

Åpne **Settings > Devices & Services > Strømkalkulator** og velg **Last ned diagnostikk** i menyen. Rapporten viser aliaserte entiteter, siste avlesninger, aktive reparasjonsvarsler og nylige avregningsintervaller. Presis målerstand og tidsstempler beholdes, så gjennomgå rapporten før du deler den. Bruk [fakturakontrollen](fakturaer/utviklerkontroll.md) for en hel måned.

- [Oppdater tariffer](contributing.md)
- [Legg til en sensor](domain-rules.md#legge-til-ny-sensor)
- [Måledata og priser](research/README.md)
- [Offisielle kilder](domain-rules.md#offisielle-kilder) · [Stromstotte.no](https://www.stromstotte.no/) · [Elhub om Norgespris](https://elhub.no/norgespris/)
