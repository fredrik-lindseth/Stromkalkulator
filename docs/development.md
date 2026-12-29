# Utvikling

## Lokalt oppsett

Installer `uv`, `just` og `pre-commit`. Resten hentes fra de låste miljøene.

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

Bruk helst en full sikkerhetskopi fra Home Assistant. Kopierer du for hånd, må Home Assistant være stoppet, og du må ta med hele settet i `/config/.storage` for samme `entry_id`, kopiert på samme tidspunkt:

- `stromkalkulator_<entry_id>` er hovedfilen.
- `stromkalkulator_<entry_id>_avtale_a` og `stromkalkulator_<entry_id>_avtale_b` er de to arkivplassene. Nye anlegg kan mangle én eller begge.

Ta en kopi av dagens data før du gjenoppretter, og legg tilbake hele settet sammen med tilhørende konfigurasjon. Går du tilbake til en eldre versjon av integrasjonen, bruker du sikkerhetskopien fra før oppgraderingen. Målinger etter den er da tapt.

Når et anlegg fjernes fra Home Assistant, blir filene liggende. Skal historikken også slettes, noterer du anleggets `entry_id` før du fjerner det, stopper Home Assistant og sletter bare filene i det settet.

## Prøv en lokal versjon

[Testlaben](testlab.md) er den enkleste veien. Har du en egen testinstans, speiler du komponentkatalogen og starter Home Assistant på nytt:

```bash
rsync -av --delete custom_components/stromkalkulator/ ha-vert:/config/custom_components/stromkalkulator/
ssh ha-vert "ha core restart"
```

**Migreringsfeil** med `has version N higher than current M` betyr at en nyere versjon har migrert oppsettet. Installer en versjon med minst config-versjon N.

## Feilsøking

Åpne **Settings > Devices & Services > Strømkalkulator** og velg **Last ned diagnostikk** i menyen. Entitetsnavnene er byttet ut, men målerstand og tidsstempler er nøyaktige, så les gjennom rapporten før du deler den. En hel måned kontrollerer du med [fakturakontrollen](fakturaer/utviklerkontroll.md).

- [Oppdater tariffer](satsvedlikehold.md)
- [Legg til en sensor](domain-rules.md#legge-til-ny-sensor)
- [Måledata og priser](research/README.md)
- [Offisielle kilder](domain-rules.md#offisielle-kilder) · [Stromstotte.no](https://www.stromstotte.no/) · [Elhub om Norgespris](https://elhub.no/norgespris/)
