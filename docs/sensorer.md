# Sensorer

Sensorer merket _(valgfri)_ er deaktivert som standard. Du kan slå dem på i enhetens entitetsliste.

[Energy Dashboard](#energy-dashboard) · [Fakturakontroll](fakturaer/verifiser-din-faktura.md) · [Eksempler](dashboard-eksempler.md) · [English](sensors.en.md)

## Energy Dashboard

1. Aktiver **Akkumulert strømkostnad** på enheten **Månedlig forbruk**.
2. Gå til **Settings > Dashboards > Energy** og velg **Add grid connection**. Velg strømmålerens kWh-sensor under **Energy imported from grid**, helst den samme samlede målerstanden som du bruker som [energimåler i Strømkalkulator](input-sensorer.md#energimåler). I eldre versjoner av Home Assistant heter valgene **Add consumption** og **Consumed energy**.
3. Velg **Use an entity tracking the total costs** og **Akkumulert strømkostnad**.

Med **Use an entity with current price** kan du bruke **Totalpris inkl. avgifter**. Da fordeles kapasitetsleddet per kWh, og månedsbeløpet kan bli feil. [Se regneeksempel.](beregninger.md#totalpris)

### Forslag til målere

Fra Home Assistant 2026.12 foreslår Energy målere som ikke er satt opp. Legg bare til strømmåleren din. Forbrukssensorene fra Strømkalkulator viser den samme strømmen, så legger du til en av dem også, telles forbruket to ganger.

Har du valgt energimåler i Strømkalkulator og bruker den samme måleren i Energy, foreslås ikke forbrukssensorene. Får du forslagene likevel, velger du samlet målerstand begge steder. Med Tibber Pulse heter den **Forbruk siste måler**, og på Pow-U slutter den på `_tpi`. Ikke velg en teller som starter på nytt hver time eller hvert døgn i Strømkalkulator.

Bytter du måler i Energy, vises historikken til den nye sensoren. Den kan være kortere enn historikken du har nå.

Vil du ikke bytte, eller mangler du en slik sensor, velger du **Dismiss** på forslagene fra Strømkalkulator. Gjør det samme med forslag om eksportsensorene. Valget lagres per bruker og kan angres under **Show dismissed meters**.

### Faste kostnader

Home Assistant 2027.1 får etter planen **Fixed costs** i Energy. **Akkumulert strømkostnad** inneholder allerede fastleddet i nettleien. Bruk enten den sensoren eller fastleddet som fast kostnad, aldri begge.

Månedsgebyret til strømleverandøren er ikke med i Strømkalkulator. Det kan du legge inn med **Use a fixed amount** og **Every month**.

Ikke velg en sensor fra Strømkalkulator under **Use an entity with the current amount**. Energy leser beløpet når perioden starter, og da er månedens fastledd ennå ikke kjent. **Kapasitetstrinn** har dessuten en enhet Energy ikke godtar.

## Nettleie

Hoveddevicen, navngis "Nettleie ({nettselskap})".

### Energiledd

| Sensor     | Enhet   | Beskrivelse                                                |
| ---------- | ------- | ---------------------------------------------------------- |
| Energiledd | NOK/kWh | Det du betaler per kWh nå (bytter mellom dag- og nattsats) |
| Tariff     | -       | "dag" eller "natt" (styrer utility_meter)                  |

Tarifftidene varierer med nettselskap. «Natt» kan også gjelde hele helgen. [Se tariffreglene.](beregninger.md#energiledd)

Tariff-sensoren viser regelen i nettselskapets tariff for dagens dato. `dag_start_time` og `dag_slutt_time` er dagtiden som hele timer, `helg_som_natt` sier om helg og helligdager er natt hele døgnet, og `helligdager_ekstra` er nettselskapets egne fridager i tillegg til de offentlige helligdagene, som `MM-DD`, for eksempel `12-24` og `12-31` hos BKK. De gjelder bare når `helg_som_natt` er sann. `dag_periode` og `natt_periode` sier det samme med ord. Bytter nettselskapet tariff fra en dato, følger attributtene med fra den datoen.

En ferdig `utility_meter`-pakke som splitter forbruket på dag/natt-tariff ligger i [`packages/stromkalkulator_utility.yaml`](../packages/stromkalkulator_utility.yaml). Kopier den til `/config/packages/`, bytt ut sensornavnene, og aktiver `packages` i `configuration.yaml`.

Hos nettselskap med sesongpriser bærer Energiledd-sensoren attributtene `sesongprising`, `aktiv_periode` og `perioder`. Se [beregninger.md](beregninger.md#energiledd).

Når nettselskapet har en tariff som gjelder fra en dato, viser Energiledd-sensoren `tariff_gjelder_fra` med datoen tariffen som gjelder nå tok over, og `neste_tariff` med `gyldig_fra`, `energiledd_dag` og `energiledd_natt` for den neste. Satsene i `neste_tariff` er inkl. avgifter og mva slik de regnes fra den datoen. `dag_start_time` og `dag_slutt_time` er dagtiden i den nye tariffen, `fastledd_metode` er fastleddmetoden, og `fastledd` er hva den nye tariffen ville tatt i kr/mnd for månedens effekttopper så langt, eller tomt når beløpet er ukjent. Energileddet og dag/natt-tiden for hver time følger tariffen på timens dato, og fastleddet følger tariffen for fakturamåneden.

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

**Kapasitetsvarsel** slår inn ved valgt margin til neste trinn. Standard er 2,0 kW, justerbart under **Configure**.

[Kapasitetsvarselet](dashboard-eksempler.md#kapasitetsvarsel-og-opphør) viser `margin_kw`, `fastledd_metode` og `trinnforskjell_kr_mnd`. Forskjellen er neste trinn minus dagens trinn i kr/mnd. Den er tom når det ikke finnes et kjent neste trinn.

**Margin til neste trinn** måles fra det grunnlaget nettselskapet bruker, vanligvis snittet av månedens tre høyeste døgnmakser. Marginen sier ingenting om hvor mye mer inneværende time tåler. Attributtene `naavarende_trinn_pris` og `neste_trinn_pris` følger begge dagens tariff, også når månedens fastledd bygger på flere tariffer.

Kapasitetstrinn bærer `fastledd_metode` (nettselskapets modell) og `fastledd_grunnlag_kw` (kW-verdien den modellen faktisk slår opp med). Med NVE-modellen er `fastledd_grunnlag_kw` det samme som `gjennomsnitt_kw`. To attributter dukker opp bare når de gjelder:

| Attributt                   | Når                                                         |
| --------------------------- | ----------------------------------------------------------- |
| `mangler_sikringsstorrelse` | Alut og Netera uten valgt hovedsikring. Sensoren er Ukjent. |
| `metode_uverifisert`        | Tinfos, som ikke publiserer metoden sin.                    |

For Alut og Netera velger du hovedsikring i oppsettet. Fjellnett har et løpende fastledd. [Se de ulike metodene.](beregninger.md#nettselskap-med-en-annen-metode)

### Strømpris

| Sensor                                    | Enhet   | Beskrivelse                                      |
| ----------------------------------------- | ------- | ------------------------------------------------ |
| Total strømpris (før støtte)              | NOK/kWh | Spotpris + nettleie, før strømstøtte trekkes fra |
| Strømpris per kWh                         | NOK/kWh | Spotpris før støtte, eller Norgespris når den er aktiv og forbruket er under taket. Energiledd er inkludert. [Korteksempel](dashboard-eksempler.md#pris-nå) |
| _(valgfri)_ Total strømpris (strømavtale) | NOK/kWh | Med strømselskapets pris i stedet for spotpris   |

### Diagnostikk (avgifter)

| Sensor                           | Enhet   | Beskrivelse                               |
| -------------------------------- | ------- | ----------------------------------------- |
| _(valgfri)_ Energiledd dag       | NOK/kWh | Dagsats inkl. alle avgifter og mva        |
| _(valgfri)_ Energiledd natt/helg | NOK/kWh | Natt/helg-sats inkl. alle avgifter og mva |
| _(valgfri)_ Offentlige avgifter  | NOK/kWh | Forbruksavgift + Enova inkl. mva          |
| _(valgfri)_ Forbruksavgift       | NOK/kWh | Elavgift inkl. mva                        |
| _(valgfri)_ Enovaavgift          | NOK/kWh | Enova-avgift inkl. mva                    |

Forbruksavgift, Enova-avgift og mva slås opp på datoen forbruket gjelder, så desemberforbruket regnes med årets satser også etter at neste års er lagt inn. Står ikke årets satser i integrasjonen ennå, regnes det videre med siste verifiserte år, og attributtet `avgifter_sats_kjent` er `false`. Det står på avgiftssensorene over, på «Månedlig avgifter», «Månedlig nettleie total», «Totalpris inkl. avgifter», «Total strømpris etter støtte» og «Strømpris per kWh (etter støtte)».

## Strømstøtte

| Sensor                                       | Enhet   | Beskrivelse                                                                                                                                                             |
| -------------------------------------------- | ------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Strømstøtte                                  | NOK/kWh | Støtte per kWh over [terskelen for din avgiftssone](beregninger.md#strømstøtte)                                                                                                   |
| Spotpris etter støtte                        | NOK/kWh | Spotpris minus strømstøtte                                                                                                                                              |
| Total strømpris etter støtte                 | NOK/kWh | Beregnet totalpris: spotpris + nettleie - støtte                                                                                                                           |
| Totalpris inkl. avgifter                     | NOK/kWh | Prissensor for Energy Dashboard. Kapasitetsledd fordelt per kWh (unøyaktig ved avvikende forbruk). For korrekt total: bruk [Akkumulert strømkostnad](#energy-dashboard) |
| Strømstøtte aktiv nå (binary_sensor)         | on/off  | På når spotpris er over terskel                                                                                                                                         |
| Strømstøtte gjenstående kWh                  | kWh     | Hvor mye av månedens støtte-tak som er igjen (bolig=5000, fritidsbolig=0)                                                                                               |
| _(valgfri)_ Strømpris per kWh (etter støtte) | NOK/kWh | Som "Strømpris per kWh", men med støtte trukket fra                                                                                                                     |

Terskelen slås opp på datoen forbruket gjelder. For et år der terskelen ikke er lagt inn ennå, regnes støtten med siste verifiserte terskel, og attributtet `stromstotte_sats_kjent` er `false`. Det står på strømstøttesensorene over, unntatt «Strømstøtte aktiv nå» og «Strømstøtte gjenstående kWh», og på «Månedlig strømstøtte» og «Månedlig nettleie total». «Forrige måned nettleie» har begge flaggene for måneden den viser. Norgespris har ingen slik reserve: uten vedtatt sats er Norgespris-beløpene ukjente, med `norgespris_sats_kjent` satt til `false`.

## Norgespris

| Sensor                           | Enhet   | Beskrivelse                                                       |
| -------------------------------- | ------- | ----------------------------------------------------------------- |
| Total strømpris (norgespris)     | NOK/kWh | Kraftpris under ordningen pluss nettleie        |
| Strømpris (Norgespris-ordningen) | NOK/kWh | Norgespris under forbrukstaket, spotpris over taket            |
| Prisforskjell (Norgespris)       | NOK/kWh | Positiv verdi betyr at din ordning er billigst nå |
| Norgespris aktiv nå              | on/off  | På hvis du har valgt Norgespris                                   |

[Se Norgespris og forbrukstak.](beregninger.md#norgespris)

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

| Sensor                              | Enhet | Beskrivelse                                             |
| ----------------------------------- | ----- | ------------------------------------------------------- |
| Månedlig nettleie total             | NOK   | Bokført nettleie med avgifter, fratrukket strømstøtte                |
| Dagens kostnad                      | NOK   | Akkumulert kostnad siden midnatt                        |
| Estimert månedskostnad              | NOK   | Prognose for hele måneden: bokført hittil delt på forløpt andel av måneden, pluss fastleddet |
| Norgespris besparelse               | NOK   | Akkumulert besparelse/tap vs alternativ avtale          |
| Norgespris-kompensasjon             | NOK   | Akkumulert (norgespris - spotpris) × kWh denne måneden  |
| _(valgfri)_ Månedlig nettleie       | NOK   | Bokført energiledd, avgifter og fastledd hittil          |
| _(valgfri)_ Månedlig avgifter       | NOK   | Bokført forbruksavgift + Enova inkl. mva                |
| _(valgfri)_ Månedlig strømstøtte    | NOK   | Bokført støtte denne måneden                            |
| _(valgfri)_ Akkumulert strømkostnad | NOK   | For Energy Dashboard med korrekte månedstotaler         |

**Norgespris besparelse** er positiv når ordningen din har vært billigst. `kwh_uten_pris` er forbruk i intervaller uten spotpris som kan mangle i sammenligningen. `kwh_delvis_pris` er forbruk i intervaller der bare noen av prisene er kjent. [Vis sammenligningen på dashbordet.](dashboard-eksempler.md#strøm-i-hverdagen)

Attributter på "Akkumulert strømkostnad": `strompris_kr`, `energiledd_kr`, `kapasitetsledd_kr`, `total_kwh`.

Attributter på "Månedlig nettleie total": `nettleie_kr`, `stromstotte_kr`, `forbruk_dag_kwh`, `forbruk_natt_kwh`, `forbruk_total_kwh`, `vektet_snittpris_kr_per_kwh`.

Attributter på «Månedlig nettleie» er `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr` og `kapasitetsledd_kr`. Energileddene vises uten offentlige avgifter.

Attributter på "Månedlig avgifter": `forbruksavgift_kr`, `enovaavgift_kr`, `avgiftssone`. Bokføringen fører de to avgiftene under ett, så splitten er totalen fordelt etter forholdet mellom satsene. Endres forbruksavgiften midt i måneden (nyttår og 1. april), er splitten et anslag mens totalen er eksakt.

Månedssensorene viser beløp bokført med satsen for hvert intervall. [Se beregningene.](beregninger.md#månedlige-kostnadssensorer)

## Forrige måned

Lagres ved månedsskifte. Brukes til faktura-verifisering.

Bruk [Lag fakturaverifiserings-rapport](fakturaer/verifiser-din-faktura.md) for å sammenligne tallene med fakturaen.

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

Forrige måned viser bokførte beløp med månedens satser. Eldre arkiv uten bokførte beløp vises som **Ukjent**. Sene avlesninger kan korrigere måneden. [Se begrensningene.](begrensninger.md#prisdekning-og-historiske-kostnader)

Toppforbruk-sensoren har `maaned`, `topp_1_dato`, `topp_1_kw`, `topp_1_time`, `topp_2_dato`, `topp_2_kw`, `topp_2_time`, `topp_3_dato`, `topp_3_kw`, `topp_3_time`.

## Eksport (solceller)

For plusskunder. Krever konfigurert eksport-effektsensor. Alle deaktivert som standard.

| Sensor                                    | Enhet | Beskrivelse                          |
| ----------------------------------------- | ----- | ------------------------------------ |
| _(valgfri)_ Månedlig eksport kWh          | kWh   | Eksportert energi denne måneden      |
| _(valgfri)_ Månedlig eksport inntekt      | NOK   | Inntekt (spotpris × kWh)             |
| _(valgfri)_ Månedlig nettokostnad         | NOK   | Forbrukskostnad minus eksportinntekt |
| _(valgfri)_ Forrige måned eksport kWh     | kWh   | Eksportert energi forrige måned      |
| _(valgfri)_ Forrige måned eksport inntekt | NOK   | Eksportinntekt forrige måned         |

Inntekt og nettokostnad kan vise et delbeløp ved prishull. På inntektssensoren viser `kwh_uten_pris` manglende kWh. [Se eksportberegningen.](beregninger.md#eksportinntekt-plusskunder)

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

## Eksempler

[Se kort og automasjoner for Home Assistant.](dashboard-eksempler.md)

## Faktura-verifisering

[Bruk rapporten for forrige måned.](fakturaer/verifiser-din-faktura.md)
