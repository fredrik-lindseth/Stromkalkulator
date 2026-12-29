# Nettselskap ut fra posisjonen i Home Assistant

Kan oppsettet foreslå nettselskap ut fra posisjonen brukeren har lagt inn i Home Assistant, uten å sende den noe sted? Ja. NVEs kart over områdekonsesjoner er åpent, blir rundt 70 kB komprimert og kan slås opp lokalt. Kartet er presist nok til et forslag, men ikke til å velge for brukeren.

## Anbefaling

Oppsettet har ikke dette i dag. De som installerer Strømkalkulator, vet som regel hvilket nettselskap de har, så gevinsten er liten.

Blir det aktuelt senere, bør det være et forslag i teksten på første steg, for eksempel «Ut fra posisjonen i Home Assistant ser det ut til at du hører til Elvia. Kontroller mot nettleiefakturaen.» La feltet stå tomt, så brukeren fortsatt velger selv. Et forhåndsutfylt nettselskap som er feil, gir feil pris uten at noe varsler om det.

Gi ikke noe forslag når

- posisjonen ligger utenfor alle områdene. Det dekker også standardposisjonene i Home Assistant, som ligger utenfor Norge[^standard]
- det er under 1 km til grensen mot et annet selskap. Da nevnes begge. Det gjelder 3 % av adressene i landet, men 40 % hos KE Nett og 31 % hos Asker Nett
- området er Area Nett, som har tre prisområder kartet ikke skiller mellom. Da må brukeren velge område selv.

Send aldri posisjonen til NVEs karttjeneste eller et adresseoppslag. Kartet følger med integrasjonen, og oppslaget skjer i Home Assistant.

## Datasettet

NVE publiserer laget «Omraadekonsesjoner» i datasettet Nettområder.[^nve] Det viser hvor hvert nettselskap har konsesjon og tilknytningsplikt.

| Egenskap | Verdi |
| --- | --- |
| Lisens | NLOD, krever at NVE krediteres[^lisens] |
| Målestokk | 1:50 000, laget for oversikt[^lisens] |
| Oppdatering | «Etter behov». Nettselskapenes flater er sist endret mellom 2015 og april 2026[^alder] |
| Innhold | 158 flater, 83 av dem er områdene til 70 vanlige nettselskap |
| Overlapp mellom nettselskapene | Ingen |
| Full størrelse | 13,6 MB GeoJSON |

Eiertypen i datasettet kan ikke brukes alene som filter. To av flatene til Glitre Nett er merket «INDUSTRI», og den ene er Drammen, Lier, Nesodden og en del av Asker. Uten dem mangler 57 629 adresser treff.

## Størrelse etter forenkling

Grensene kan forenkles kraftig før det merkes. Tabellen viser hvor mange av landets 2,6 millioner adresser som får et annet svar enn med det fulle kartet.[^adresser]

| Toleranse | JSON | Komprimert | Adresser med endret svar |
| ---: | ---: | ---: | ---: |
| 50 m | 281 kB | 100 kB | 49 |
| 100 m | 192 kB | 71 kB | 150 |
| 250 m | 118 kB | 43 kB | 742 |
| 500 m | 84 kB | 31 kB | 1 298 |
| 1000 m | 58 kB | 22 kB | 3 404 |

Bruk 100 m. Et oppslag i ren Python tok 0,5 ms, så det trengs ingen nye avhengigheter.[^oppslag]

## Hvor ofte det treffer feil

Kartet gir nøyaktig ett nettselskap for 99,9 % av adressene. De siste 2 205 ligger på Svalbard, i industriområder med egen konsesjon eller like utenfor en flate.

### Er kartet riktig?

Det er ikke funnet noen åpen fasit per adresse. Kartet er i stedet sammenlignet med 15 063 nettstasjoner, transformatorer og distribusjonslinjer i OpenStreetMap der eieren er oppgitt.[^osm]

| Avstand til grensen | Anlegg | Annen eier enn kartet |
| --- | ---: | ---: |
| Under 500 m | 71 | 17 % |
| 500 m til 2 km | 504 | 8 % |
| Over 2 km | 14 488 | 1,5 % |
| Alle | 15 063 | 1,8 % |

Dette er uenighet, ikke målt feil i kartet. OpenStreetMap kan ha gamle eiernavn, et selskap kan eie anlegg i naboens område, og noen eiere kan være skrevet av fra NVEs kart. Den største gruppen er 47 anlegg som OpenStreetMap gir Tensio TS og NVE gir Nettselskapet. Hvem som har rett, er ikke avklart. Tallet for under 500 m bygger på få anlegg.

### Er posisjonen riktig?

En unøyaktig posisjon betyr mer enn forenklingen. I tabellen er 400 000 tilfeldige adresser flyttet i tilfeldig retning og slått opp på nytt.

| Posisjonen er feil med | Feil nettselskap | Ikke noe treff |
| ---: | ---: | ---: |
| 100 m | 0,04 % | 0,04 % |
| 500 m | 0,3 % | 0,2 % |
| 1 km | 0,8 % | 0,3 % |
| 2 km | 2,0 % | 0,3 % |
| 5 km | 6,7 % | 0,4 % |
| 10 km | 15,3 % | 0,6 % |

Home Assistant bruker GPS i nettleseren når den er tilgjengelig, og ellers et anslag ut fra IP-adressen.[^onboarding] Hvor mange som har en grov posisjon, er ukjent. For dem kan forslaget bomme uten at grensen på 1 km fanger det, og derfor må teksten si hvor forslaget kommer fra.

## Fra kart til nettselskap i listen

68 av de 70 selskapene har én oppføring i `DSO_LIST`, når Meløy Nett og TNett kobles til `meloy_energi` og `telemark_nett`. Koble på organisasjonsnummer, ikke navn.

| Tilfelle | Håndtering |
| --- | --- |
| Area Nett | Tre oppføringer, brukeren velger |
| Herøya Nett | Industripark med 25 adresser og ingen oppføring, ikke noe forslag |
| Norgesnett | Ligger under Glitre Nett i kartet, og prisene er de samme |
| Rakkestad Energi | Ligger under Elvia i kartet, og prisene er de samme |
| Tinfos | Bare en industrikonsesjon i kartet, ikke noe forslag |

## Vedlikehold

Kartfilen må lages på nytt når nettselskap slår seg sammen eller bytter område. Et skript bør hente laget, forenkle det og stoppe når et organisasjonsnummer mangler kobling. Én kjøring i året sammen med [årsskifterutinen](../aarsskifte.md) holder, siden forslaget uansett må bekreftes.

## Alternativer som ikke holder

- **Fylke:** fri-nettleie har en liste over konsesjonærer per fylke, men Vestland har 16.[^fylke]
- **NVEs karttjeneste ved oppsett:** krever at posisjonen sendes ut av huset.

[^standard]: `0, 0` før posisjonen er satt, og Amsterdam når markøren ikke flyttes under oppsettet: `AMSTERDAM` i [`onboarding-location.ts`](https://github.com/home-assistant/frontend/blob/dev/src/onboarding/onboarding-location.ts). Lest 29. desember 2026.

[^nve]: [Nettområder i Geonorge](https://kartkatalog.geonorge.no/metadata/890fe9ea-5111-459b-aebd-450480c7713a), hentet som GeoJSON fra lag 3 i [NVEs karttjeneste](https://kart.nve.no/enterprise/rest/services/Nettomraader/FeatureServer/3) 29. desember 2026.

[^lisens]: Metadataene i Geonorge: «Åpne data», [Norsk lisens for offentlige data](http://data.norge.no/nlod/no/1.0), målestokk 50000, formål «Vise ulike områdeinndelinger i kraftsystemet på oversiktsnivå».

[^alder]: Feltet `oppdatert_dato` per flate. Det sier når flaten sist ble endret, ikke når den sist ble kontrollert.

[^adresser]: 2 606 365 adresser fra [Matrikkelen – Adresse](https://nedlasting.geonorge.no/geonorge/Basisdata/MatrikkelenAdresse/CSV/), uttrekk 26. desember 2026. Hele landsfilen ble lastet ned, og ingen adresse ble slått opp hos noen tjeneste. Adressene omfatter hytter og næringsbygg, så andelene gjelder adresser og ikke husstander. Forenklet med `coverage_simplify` i Shapely 2.2.0, som holder felles grenser like på begge sider, og avrundet til 10 m i størrelsestallene.

[^oppslag]: Punkt i polygon med omsluttende rektangel, 5000 adresser på en Apple Silicon-Mac. Ett svar avvek fra det fulle kartet. Bredde- og lengdegrad ble regnet om til UTM 33 med en kort formel som avvek under 1 m fra NVEs egne koordinater. En Raspberry Pi er tregere og er ikke prøvd.

[^osm]: `power` lik `substation`, `transformer`, `minor_line` eller `pole` med transformator, og `operator` satt, hentet for hele Norge via Overpass 29. desember 2026. © OpenStreetMap-bidragsyterne, ODbL. Av 16 044 anlegg ble 955 holdt utenfor fordi eieren ikke er et nettselskap i kartet, for eksempel Statnett, eller har et gammelt navn. 26 lå utenfor flatene.

[^onboarding]: `_detectLocation` og `_whoAmI` i samme fil.

[^fylke]: [`konsesjonar_fylke.json`](https://github.com/kraftsystemet/fri-nettleie/blob/main/referanse-data/nve/konsesjonar_fylke.json), lest 29. desember 2026.
