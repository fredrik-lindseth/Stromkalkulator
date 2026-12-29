# Sensorer

Sensorer merket _(valgfri)_ er deaktivert som standard. Du kan slå dem på i enhetens entitetsliste.

[Energy Dashboard](#energy-dashboard) · [Fakturakontroll](fakturaer/verifiser-din-faktura.md) · [Eksempler](dashboard-eksempler.md) · [English](sensors.en.md)

## Energy Dashboard

1. Aktiver **Akkumulert strømkostnad** på enheten **Månedlig forbruk**.
2. Gå til **Settings > Dashboards > Energy** og velg **Add grid connection**. Velg strømmålerens kWh-sensor under **Energy imported from grid**, helst den samme samlede målerstanden som du bruker som [energimåler i Strømkalkulator](input-sensorer.md#energimåler). I eldre versjoner av Home Assistant heter valgene **Add consumption** og **Consumed energy**.
3. Velg **Use an entity tracking the total costs** og **Akkumulert strømkostnad**.

Velger du **Use an entity with current price** og **Totalpris inkl. avgifter** i stedet, kan månedsbeløpet bli feil, fordi fastleddet da fordeles per kWh. [Se regneeksempel.](beregninger.md#totalpris)

### Forslag til målere

Fra Home Assistant 2026.12 foreslår Energy målere som ikke er satt opp. Legg bare til strømmåleren din. Forbrukssensorene fra Strømkalkulator viser den samme strømmen, så med en av dem i tillegg telles forbruket to ganger.

Forslagene forsvinner når du har valgt samme måler som energimåler i Strømkalkulator og i Energy. Bruk samlet målerstand begge steder. Med Tibber Pulse heter den **Forbruk siste måler**, og på Pow-U slutter den på `_tpi`. Bytter du måler i Energy, vises historikken til den nye sensoren, og den kan være kortere enn den du har nå.

Vil du ikke bytte, velger du **Dismiss** på forslagene fra Strømkalkulator, også for eksportsensorene. Valget lagres per bruker og kan angres under **Show dismissed meters**.

### Faste kostnader

Home Assistant 2027.1 får etter planen **Fixed costs** i Energy. **Akkumulert strømkostnad** inneholder allerede fastleddet i nettleien. Bruk enten den sensoren eller fastleddet som fast kostnad, aldri begge.

Månedsgebyret til strømleverandøren er ikke med. Det kan du legge inn med **Use a fixed amount** og **Every month**.

Ikke velg en sensor fra Strømkalkulator under **Use an entity with the current amount**. Energy leser beløpet når perioden starter, før månedens fastledd er kjent.

## Nettleie

Enheten heter «Nettleie ({nettselskap})».

### Energiledd

| Sensor     | Enhet   | Beskrivelse                                                |
| ---------- | ------- | ---------------------------------------------------------- |
| Energiledd | NOK/kWh | Det du betaler per kWh nå (bytter mellom dag- og nattsats) |
| Tariff     | -       | "dag" eller "natt" (styrer utility_meter)                  |

Tarifftidene varierer med nettselskap. «Natt» kan også gjelde hele helgen. [Se tariffreglene.](beregninger.md#energiledd) **Tariff** viser regelen som gjelder i dag:

| Attributt                          | Innhold                                                                                                                      |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `dag_start_time`, `dag_slutt_time` | Dagtiden i hele timer                                                                                                        |
| `helg_som_natt`                    | Om helg og helligdager er natt hele døgnet                                                                                   |
| `helligdager_ekstra`               | Nettselskapets egne fridager som `MM-DD`, for eksempel `12-24` og `12-31` hos BKK. Gjelder bare når `helg_som_natt` er sann. |
| `dag_periode`, `natt_periode`      | Det samme med ord                                                                                                            |

**Energiledd** har egne attributter når nettselskapet har sesongpriser eller tariffer som gjelder fra en bestemt dato:

| Attributt                                    | Innhold                                                                                                                                                      |
| -------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `sesongprising`, `aktiv_periode`, `perioder` | Sesongprisene og perioden som gjelder nå                                                                                                                     |
| `tariff_gjelder_fra`                         | Datoen dagens tariff tok over                                                                                                                                |
| `neste_tariff`                               | Neste tariff: `gyldig_fra`, `energiledd_dag` og `energiledd_natt` inkl. avgifter og mva, `dag_start_time`, `dag_slutt_time`, `fastledd_metode` og `fastledd` |

`fastledd` i `neste_tariff` er det den nye tariffen ville tatt i kr/mnd for månedens effekttopper så langt. Feltet er tomt når beløpet er ukjent.

Vil du splitte forbruket på dag og natt med `utility_meter`, ligger det en ferdig pakke i [`packages/stromkalkulator_utility.yaml`](../packages/stromkalkulator_utility.yaml). Kopier den til `/config/packages/`, bytt ut sensornavnene, og aktiver `packages` i `configuration.yaml`.

### Kapasitet

| Sensor                                  | Enhet  | Beskrivelse                                               |
| --------------------------------------- | ------ | --------------------------------------------------------- |
| Kapasitetstrinn                         | kr/mnd | Fast månedskostnad basert på snitt av topp-3 effektdager  |
| Snitt toppforbruk                       | kW     | Snitt av topp-3, bestemmer trinnet                        |
| Toppforbruk #1, #2, #3                  | kW     | De tre høyeste effektdagene denne måneden                 |
| Margin til neste trinn                  | kW     | Avstand fra effektgrunnlaget til neste trinngrense        |
| Kapasitetsvarsel (binary_sensor)        | on/off | På når margin er under terskelen, til varsling/automasjon |
| _(valgfri)_ Kapasitetstrinn (nummer)    | -      | Trinnet du er på (1, 2, 3, ...)                           |
| _(valgfri)_ Kapasitetstrinn (intervall) | -      | kW-intervallet for ditt trinn (f.eks. "2-5 kW")           |

Toppforbruk #1-3 har attributtene `dato` (YYYY-MM-DD) og `time` (0-23).

**Kapasitetsvarsel** slår inn når marginen er under 2,0 kW. Grensen endres under **Configure**. Varselet har attributtene `margin_kw`, `fastledd_metode` og `trinnforskjell_kr_mnd`, som er neste trinn minus dagens i kr/mnd, eller tom når neste trinn er ukjent. [Se en ferdig automasjon.](dashboard-eksempler.md#kapasitetsvarsel-og-opphør)

**Margin til neste trinn** gjelder månedens beregning. Den sier ingenting om hvor mye mer inneværende time tåler. `naavarende_trinn_pris` og `neste_trinn_pris` følger dagens tariff, også når tariffen er byttet i løpet av måneden.

**Kapasitetstrinn** viser nettselskapets metode i `fastledd_metode` og kW-verdien den slår opp med i `fastledd_grunnlag_kw`. To attributter vises bare når de gjelder:

| Attributt                   | Når                                                         |
| --------------------------- | ----------------------------------------------------------- |
| `mangler_sikringsstorrelse` | Alut og Netera uten valgt hovedsikring. Sensoren er Ukjent. |
| `metode_uverifisert`        | Tinfos, som ikke publiserer metoden sin.                    |

[Se de ulike metodene.](beregninger.md#nettselskap-med-en-annen-metode)

### Strømpris

| Sensor                                    | Enhet   | Beskrivelse                                                                                                                        |
| ----------------------------------------- | ------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| Total strømpris (før støtte)              | NOK/kWh | Spotpris + nettleie, før strømstøtte trekkes fra                                                                                   |
| Strømpris per kWh                         | NOK/kWh | Spotpris før støtte pluss energiledd. Har du Norgespris, brukes den under taket. Uten fastledd. [Korteksempel](dashboard-eksempler.md#pris-nå) |
| _(valgfri)_ Total strømpris (strømavtale) | NOK/kWh | Med strømselskapets pris i stedet for spotpris                                                                                     |

### Diagnostikk (avgifter)

| Sensor                           | Enhet   | Beskrivelse                               |
| -------------------------------- | ------- | ----------------------------------------- |
| _(valgfri)_ Energiledd dag       | NOK/kWh | Dagsats inkl. alle avgifter og mva        |
| _(valgfri)_ Energiledd natt/helg | NOK/kWh | Natt/helg-sats inkl. alle avgifter og mva |
| _(valgfri)_ Offentlige avgifter  | NOK/kWh | Forbruksavgift + Enova inkl. mva          |
| _(valgfri)_ Forbruksavgift       | NOK/kWh | Elavgift inkl. mva                        |
| _(valgfri)_ Enovaavgift          | NOK/kWh | Enova-avgift inkl. mva                    |

Mangler årets satser i integrasjonen, brukes siste bekreftede år, og attributtet `avgifter_sats_kjent` er `false`. Det står på avgiftssensorene over, på «Månedlig avgifter», «Månedlig nettleie total», «Totalpris inkl. avgifter», «Total strømpris etter støtte» og «Strømpris per kWh (etter støtte)».

## Strømstøtte

| Sensor                                       | Enhet   | Beskrivelse                                                                                                              |
| -------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------ |
| Strømstøtte                                  | NOK/kWh | Støtte per kWh over [terskelen for din avgiftssone](beregninger.md#strømstøtte)                                          |
| Spotpris etter støtte                        | NOK/kWh | Spotpris minus strømstøtte                                                                                               |
| Total strømpris etter støtte                 | NOK/kWh | Spotpris + nettleie - støtte                                                                                             |
| Totalpris inkl. avgifter                     | NOK/kWh | Samme tall som over. Fastleddet er fordelt per kWh, så bruk heller [Akkumulert strømkostnad](#energy-dashboard) i Energy |
| Strømstøtte aktiv nå (binary_sensor)         | on/off  | På når spotpris er over terskel                                                                                          |
| Strømstøtte gjenstående                      | kWh     | Hvor mye av månedens støtte-tak som er igjen (bolig=5000, fritidsbolig=0)                                                |
| _(valgfri)_ Strømpris per kWh (etter støtte) | NOK/kWh | Som "Strømpris per kWh", men med støtte trukket fra                                                                      |

Mangler årets terskel, brukes siste bekreftede, og attributtet `stromstotte_sats_kjent` er `false`. Det står på strømstøttesensorene over, unntatt «Strømstøtte aktiv nå» og «Strømstøtte gjenstående», og på «Månedlig strømstøtte» og «Månedlig nettleie total». «Forrige måned nettleie» har både dette flagget og `avgifter_sats_kjent`, for måneden den viser.

## Norgespris

| Sensor                           | Enhet   | Beskrivelse                                         |
| -------------------------------- | ------- | --------------------------------------------------- |
| Total strømpris (Norgespris)     | NOK/kWh | Kraftpris under ordningen pluss nettleie            |
| Strømpris (Norgespris-ordningen) | NOK/kWh | Norgespris under forbrukstaket, spotpris over taket |
| Prisforskjell (Norgespris)       | NOK/kWh | Positiv verdi betyr at din ordning er billigst nå   |
| Norgespris aktiv nå              | on/off  | På hvis du har valgt Norgespris                     |

Uten vedtatt sats er Norgespris-beløpene ukjente, og `norgespris_sats_kjent` er `false`. [Se satser og forbrukstak.](beregninger.md#norgespris)

## Månedlig forbruk

Nullstilles automatisk ved månedsskifte.

### Forbruk

| Sensor                     | Enhet | Beskrivelse                               |
| -------------------------- | ----- | ----------------------------------------- |
| Månedlig forbruk dagtariff | kWh   | Forbruk på dagtariff denne måneden        |
| Månedlig forbruk natt/helg | kWh   | Forbruk på natt/helg-tariff denne måneden |
| Månedlig forbruk totalt    | kWh   | Sum av dag og natt                        |

Attributter på "Månedlig forbruk totalt": `dag_kwh`, `natt_kwh`, `dag_pct`, `natt_pct`.

Forbrukssensorene her og under **Forrige måned** har attributtet `source` med energimåleren du har valgt. Uten energimåler mangler attributtet. [Slik bruker Energy det.](#forslag-til-målere)

### Kostnader

| Sensor                              | Enhet | Beskrivelse                                                                                  |
| ----------------------------------- | ----- | -------------------------------------------------------------------------------------------- |
| Månedlig nettleie total             | NOK   | Bokført nettleie med avgifter, fratrukket strømstøtte                                        |
| Dagens kostnad                      | NOK   | Akkumulert kostnad siden midnatt                                                             |
| Estimert månedskostnad              | NOK   | Prognose for hele måneden: bokført hittil delt på forløpt andel av måneden, pluss fastleddet |
| Norgespris besparelse               | NOK   | Akkumulert besparelse/tap vs alternativ avtale                                               |
| Norgespris-kompensasjon             | NOK   | Akkumulert (norgespris - spotpris) × kWh denne måneden                                       |
| _(valgfri)_ Månedlig nettleie       | NOK   | Bokført energiledd, avgifter og fastledd hittil                                              |
| _(valgfri)_ Månedlig avgifter       | NOK   | Bokført forbruksavgift + Enova inkl. mva                                                     |
| _(valgfri)_ Månedlig strømstøtte    | NOK   | Bokført støtte denne måneden                                                                 |
| _(valgfri)_ Akkumulert strømkostnad | NOK   | For Energy Dashboard med korrekte månedstotaler                                              |

**Norgespris besparelse** er positiv når ordningen din har vært billigst. `kwh_uten_pris` er forbruk uten spotpris, som kan mangle i sammenligningen, og `kwh_delvis_pris` er forbruk der bare noen av prisene er kjent. [Vis sammenligningen på dashbordet.](dashboard-eksempler.md#strøm-i-hverdagen)

| Sensor                  | Attributter                                                                                                                               |
| ----------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Akkumulert strømkostnad | `strompris_kr`, `energiledd_kr`, `kapasitetsledd_kr`, `total_kwh`                                                                         |
| Månedlig nettleie total | `nettleie_kr`, `stromstotte_kr`, `forbruk_dag_kwh`, `forbruk_natt_kwh`, `forbruk_total_kwh`, `vektet_snittpris_kr_per_kwh`                |
| Månedlig nettleie       | `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr`, `kapasitetsledd_kr`. Energileddene er uten offentlige avgifter.                 |
| Månedlig avgifter       | `forbruksavgift_kr`, `enovaavgift_kr`, `avgiftssone`. Endres forbruksavgiften midt i måneden, er totalen eksakt og fordelingen et anslag. |

[Slik beregnes månedsbeløpene.](beregninger.md#månedlige-kostnadssensorer)

## Forrige måned

Lagres ved månedsskifte. [Sammenlign tallene med fakturaen.](fakturaer/verifiser-din-faktura.md)

| Sensor                                | Enhet | Beskrivelse                               |
| ------------------------------------- | ----- | ----------------------------------------- |
| Forrige måned forbruk dagtariff       | kWh   | Dag-forbruk forrige måned                 |
| Forrige måned forbruk natt/helg       | kWh   | Natt/helg-forbruk forrige måned           |
| Forrige måned forbruk totalt          | kWh   | Totalt forbruk forrige måned              |
| Forrige måned nettleie                | NOK   | Sammenlign med fakturaen                  |
| Forrige måned toppforbruk             | kW    | Snitt av topp-3, bestemte kapasitetstrinn |
| Forrige måned Norgespris-kompensasjon | NOK   | Norgespris-kompensasjon for forrige måned |

Alle har `maaned`-attributt (f.eks. "januar 2026").

Nettleie-sensoren har også `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr`, `stromstotte_kr`, `kapasitetsledd_kr`, `snitt_topp_3_kw`, `norgespris_differanse_kr` og `bokforte_kroner`.

Toppforbruk-sensoren har `topp_1_dato`, `topp_1_kw`, `topp_1_time`, `topp_2_dato`, `topp_2_kw`, `topp_2_time`, `topp_3_dato`, `topp_3_kw`, `topp_3_time`.

Sene avlesninger kan korrigere måneden, og måneder fra eldre versjoner kan være **Ukjent**. [Se begrensningene.](begrensninger.md#prisdekning-og-historiske-kostnader)

## Eksport (solceller)

For plusskunder som har valgt eksport-effektmåler.

| Sensor                                   | Enhet | Beskrivelse                          |
| ---------------------------------------- | ----- | ------------------------------------ |
| _(valgfri)_ Månedlig eksport             | kWh   | Eksportert energi denne måneden      |
| _(valgfri)_ Månedlig eksportinntekt      | NOK   | Inntekt (spotpris × kWh)             |
| _(valgfri)_ Månedlig nettokostnad        | NOK   | Forbrukskostnad minus eksportinntekt |
| _(valgfri)_ Forrige måned eksport        | kWh   | Eksportert energi forrige måned      |
| _(valgfri)_ Forrige måned eksportinntekt | NOK   | Eksportinntekt forrige måned         |

Mangler det priser, kan inntekt og nettokostnad være delbeløp. `kwh_uten_pris` på inntektssensoren viser hvor mye som ikke er med. [Se eksportberegningen.](beregninger.md#eksportinntekt-plusskunder)

## Vakthold på måledataene

| Sensor                           | Enhet  | Beskrivelse                        |
| -------------------------------- | ------ | ---------------------------------- |
| Måledata-problem (binary_sensor) | on/off | På når en input-sensor har sviktet |

Se **Innstillinger > Reparasjoner** for årsak og berørte sensorer. [Slik tolker du varselet.](input-sensorer.md#når-en-input-dør)

| Attributt               | Innhold                                                          |
| ----------------------- | ---------------------------------------------------------------- |
| `problemer`             | Én rad per aktivt problem: type, input, entity_id, siden, timer  |
| `antall_problemer`      | Antall aktive problemer                                          |
| `berorte_inputer`       | Rollene som svikter, f.eks. `["energi"]`                         |
| `sist_energi_okning`    | Da energitelleren sist økte                                      |
| `spotpris_gyldig`       | Om spotprisen kan regnes med nå                                  |
| `leverandorpris_gyldig` | Om leverandør-sensoren leverer, `null` hvis den ikke er satt opp |
| `frossen_terskel_timer` | Terskelen som gjelder                                            |
