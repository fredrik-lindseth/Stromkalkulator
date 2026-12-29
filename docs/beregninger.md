# Beregninger

Slik beregnes tallene du ser i Home Assistant. Den tekniske spesifikasjonen står i [avregningskontrakten](kontrakter/avregning.md).

## Mva-konvensjon

Støtte og kraftkostnad bruker pris med mva der det gjelder. Eksport prises uten mva. Se [mva-valget for spotprisen](input-sensorer.md#spotpris-og-mva) og [bakgrunnen for prisnormaliseringen](incidents/004-spotpris-mva-feilbehandling.md).

## Nettleie

Nettleie = energiledd + kapasitetsledd.

Midtnett har egne kapasitetstrinn for fritidsboliger (FB22). Begge valgene
«Fritidsbolig» og «Fritidsbolig (fast bosted)» bruker FB22; fast bosted påvirker
støttevilkårene separat. «Bolig» bruker HN22. Prisene følger
[Midtnetts prisliste fra 1. oktober 2026](https://midtnett.no/wp-content/uploads/2026/09/Pris-fra-1.okt-2026.pdf).
Area Nett har også en egen hyttefastledd-tabell, felles for område 1–3,
fra [Areas tariffblad for 2026](https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf).
Begge fritidsboligvalg bruker denne fastledd-tabellen. Areas sesonggrenser
og separate hytteenergiledd for område 3 er foreløpig ikke avklart i
beregningsgrunnlaget; energileddet bruker fortsatt områdets boligpriser.
Andre nettselskap bruker standardtabellen når ingen egen kundetariff er
kildebekreftet. Endrer du boligtype, brukes den nye tabellen etter omlasting,
mens en allerede lukket måned beholder tabellen den ble avregnet med.

### Kapasitetsledd

Nettselskapets [privatprisliste fra 1. juli 2026](https://nettselskapet.as/strompris)
ender ved trinnet 50–75 kW, uten å avklare om øvre grense er inkludert.
Fakturagrunnlag fra og med 75 kW gir derfor ukjent fastledd og kostnad;
siste trinn brukes ikke som en prisforutsetning utenfor bekreftet omfang.

Bestemmes av snittet av maks timesforbruk på de tre dagene med høyest forbruk i måneden. Integrasjonen registrerer høyeste fullførte time per dag (samme metode som Elhub); snittet av de tre høyeste bestemmer trinnet.

Trinn-tabell og priser ligger per nettselskap i [`dso.py`](../custom_components/stromkalkulator/dso.py).

#### Nettselskap med en annen metode

RME gir nettselskapene rom til å velge hvordan de beregner fastleddet. Se [RME om nettleie for forbruk](https://www.nve.no/reguleringsmyndigheten/regulering/nettvirksomhet/nettleie/nettleie-for-forbruk/).

| Metode            | Grunnlag                                            | Nettselskap       |
| ----------------- | --------------------------------------------------- | ----------------- |
| `TRE_DØGNMAX_MND` | Snitt av tre høyeste døgnmakser i måneden (default) | De fleste         |
| `MND_MAX`         | Månedens enkeltstående høyeste time                 | Sør Aurdal Energi |
| `OV_TREFASE`      | Hovedsikringens størrelse, ikke målt effekt         | Alut, Netera      |
| `FEM_VEKTET_ÅR`   | Fem sesongvektede ukestopper, løpende tolv måneder  | Fjellnett         |
| `UKJENT`          | Ikke publisert, regnes som NVE-modellen             | Tinfos            |

Hos Sør Aurdal Energi hører et eksakt grensetreff til det lavere trinnet. Hos Alut og Netera velger du hovedsikring fra prislisten i oppsettet, inkludert systemspenning der den er oppgitt. Tinfos merkes med `metode_uverifisert`.

Fjellnett bruker et grunnbeløp pluss en sats for snittet av de fem høyeste sesongvektede ukestoppene. Vekten følger måneden uken startet i, og integrasjonen bruker tilgjengelige uker i de siste tolv månedene. Kilden avklarer ikke nøyaktig hvilken dag en ukestopp faller ut hos Fjellnett. [Fjellnetts fellesbestemmelser.](https://www.fjellnett.no/nettleie/avtaler-og-vilkar/fellesbestemmelser/nettleieforklaring-og-fellesbestemmelser-2026)

### Energiledd

Vanlig dagsats er 06–22 på hverdager. Mange nettselskap bruker nattsats også i helger og på helligdager. Glitre Nett, Tensio TN/TS, Nettselskapet og Stannum følger klokkeslett også disse dagene. Sesongpriser følger datoen, og **Energiledd** viser aktiv periode. Se [reglene for helligdager](domain-rules.md#hvilke-dager-er-helligdag) og [hvordan sesongsatser legges inn](satsvedlikehold.md#sesongpriser).

## Offentlige avgifter

Satsene slås opp på datoen forbruket gjelder, på samme måte som strømstøtteterskelen og Norgespris. Desemberforbruket regnes derfor med årets avgifter også når neste års alt er lagt inn. Mangler et år, regnes det med siste verifiserte år, og `avgifter_sats_kjent` er `false` på sensorene. [Se attributtene.](sensorer.md#diagnostikk-avgifter)

Hvert år med vedtatte satser har sin egen tabell. Satsene gjelder per kWh. Kilde: [Skatteetaten](https://www.skatteetaten.no/satser/elektrisk-kraft/).

### Offentlige avgifter 2027

| Sone         | Forbruksavgift | Enova    | Sum eks. mva | MVA |
| ------------ | -------------- | -------- | ------------ | --- |
| Standard     | 7,32 øre       | 1,00 øre | 8,32 øre     | 25% |
| Nord-Norge   | 7,32 øre       | 1,00 øre | 8,32 øre     | 0%  |
| Tiltakssonen | 0 øre          | 1,00 øre | 1,00 øre     | 0%  |

[Stortinget vedtok avgiftene 14. desember 2026](https://data.stortinget.no/eksport/voteringer?sakid=200450). [Se satsene og kildene for 2027.](aarsskifte.md#nasjonale-avgifter-fra-1-januar-2027)

### Offentlige avgifter 2026

| Sone         | Forbruksavgift | Enova    | Sum eks. mva | MVA |
| ------------ | -------------- | -------- | ------------ | --- |
| Standard     | 7,13 øre       | 1,00 øre | 8,13 øre     | 25% |
| Nord-Norge   | 7,13 øre       | 1,00 øre | 8,13 øre     | 0%  |
| Tiltakssonen | 0 øre          | 1,00 øre | 1,00 øre     | 0%  |

Fra 2026 er forbruksavgiften flat hele året, lik for Standard og Nord-Norge. Forskjellen er kun mva. Tiltakssonen har fritak for begge. 2025 er ikke ført, fordi forbruksavgiften det året hadde egen vintersats januar–mars.

## Strømstøtte

Når spotpris (inkl. mva) er over terskelen, dekkes 90 % av differansen.

| År   | Terskel inkl. mva | Eks. mva |
| ---- | ----------------- | -------- |
| 2027 | 98,75 øre/kWh     | 79 øre   |
| 2026 | 96,25 øre/kWh     | 77 øre   |
| 2025 | 93,75 øre/kWh     | 75 øre   |

Terskelen inkl. mva gjelder Standard. I Nord-Norge og tiltakssonen er det ikke mva, og terskelen er satsen eks. mva.

Beregnes time for time. kWh-tak per måned avhenger av boligtype: bolig har 5000 kWh/mnd (gjelder også fritidsbolig som er fast bosted), ren fritidsbolig har ingen rett. Over taket settes støtten til 0 resten av måneden. `stromstotte_gjenstaaende_kwh` viser hvor mye som er igjen.

Næring, fjernvarme og borettslag med fellesmåling støttes ikke.

Kilde: [Forskrift om strømstønad § 5](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791). [Terskelen for 2027](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2909) ble fastsatt 15. desember 2026.

## Norgespris

Norgespris gir en fast kraftpris opp til månedens forbrukstak. Oppgjøret går via nettleiefakturaen. Bestill ordningen hos [Elhub](https://elhub.no/norgespris/).

| År   | Eks. mva   | Sør-Norge, 25 % mva | Nord-Norge/Tiltakssonen, 0 % mva |
| ---- | ---------- | ------------------- | -------------------------------- |
| 2027 | 45 øre/kWh | 56,25 øre/kWh       | 45 øre/kWh                       |
| 2026 | 40 øre/kWh | 50 øre/kWh          | 40 øre/kWh                       |
| 2025 | 40 øre/kWh | 50 øre/kWh          | 40 øre/kWh                       |

Ordningen startet 1. oktober 2025. Basisprisen eks. mva er lik i alle soner, og forskjellen er mva. Norgespris erstatter strømstøtte. Forbrukstaket er 5000 kWh for bolig og fritidsbolig som er fast bosted, og 1000 kWh for øvrige fritidsboliger. Over taket bruker integrasjonen spotpris.

Kilde: [Forskrift om Norgespris § 10](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790) og [Regjeringens strømtiltak](https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/id2900232/). [Referanseprisen for 2027](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2868) ble fastsatt 15. desember 2026.

### Norgespris fra 2027

Åpne **Configure** i Strømkalkulator og velg når Norgespris skal gjelde i beregningen.

- **Gjelder fra 1. januar** registrerer avtale fra nyttår. Valget vises i januar og februar, mens januar kan regnes om.
- **Gjelder fra nå** registrerer start ved lagring. I 2027 vises valget fra 21. januar.
- **Velg starttidspunkt** åpner et eget felt for dato og klokkeslett. Bruk norsk tid.
- **Behold registrert starttidspunkt** er standard når avtalen allerede er registrert. Velg **Av** for å deaktivere Norgespris.

Bestiller du Norgespris 5.–20. januar 2027, gjelder avtalen fra 1. januar. [Energidepartementet utvidet fristen til 20. januar](https://www.regjeringen.no/no/aktuelt/regjeringen-utvider-pameldingsfristen-for-norgespris/id3197219/) etter at [Elhub beskrev den opprinnelige fristen](https://elhub.no/artikler/status-norgespris-2027).

Hadde du Norgespris i 2026, må du bestille på nytt for 2027. Fram til den nye avtalen gjelder, får du vanlig strømstøtte hvis du oppfyller vilkårene. Registrerer du avtalen i Strømkalkulator senere, bruk **Velg starttidspunkt** og oppgi når avtalen faktisk begynte å gjelde.

Hvis du endrer starttidspunktet for Norgespris, regner Strømkalkulator om denne og forrige måned fra lagret timeforbruk og timepris. Du får strømstøtte for kvalifisert forbruk før avtalen starter og Norgespris fra avtalestart. Ved avtalebytte midt i en time fordeles forbruket jevnt over den delen av timen som måleren har dekket. En forsinket måling kan derfor endre fordelingen.

Mangler det timegrunnlag ved en endring, kan berørte beløp bli ukjente. Det kan for eksempel skje når du retter en avtale etter en oppgradering.

Strømkalkulator bruker vedtatt sats for forbruksdatoen. Hvis satsen mangler, vises berørte Norgespris-beløp som ukjente. Januar regnes om fra lagrede målinger ved sen bekreftelse. [Se hva omregningen dekker.](begrensninger.md#omregning-av-januar)

## Totalpris

Kraftpris etter støtte eller Norgespris, energiledd, avgifter og fastledd inngår i kostnadssensorene. **Akkumulert strømkostnad** fordeler fastleddet over tid. **Totalpris inkl. avgifter** viser i stedet fastleddet som en pris per kWh. Med 250 kr i fastledd fordelt på 744 kWh vil Energy Dashboard ved 1553 kWh beregne 522 kr i fastledd. [Velg kostnadssensor i Energy Dashboard.](sensorer.md#energy-dashboard)

## Norgespris-besparelse

Månedssensoren sammenligner kostnaden under din ordning med den andre. Positivt beløp betyr at din ordning var billigere. Intervaller uten spotpris kan mangle i sammenligningen. **Norgespris-kompensasjon** bruker fortegnet på BKKs faktura, `(norgespris - spotpris) × kWh` for forbruk under taket.

## Eksportinntekt (plusskunder)

Eksportert energi ganges med spotprisen uten mva i hvert kvarter. Ved prishull viser sensoren kjent delbeløp og hvor mange kWh som mangler pris. Nettokostnad trekker kjent eksportinntekt fra beregnet forbrukskostnad og krever kjent fastledd. Se [reglene for prishull](kontrakter/avregning.md#c4-intervaller-uten-data-eller-uten-pris) og [avgrensning for innmating](begrensninger.md#tariffvarianter-og-innmating).

## Månedlig forbruk

Med energimåler brukes endringen i målerstanden. Uten energimåler beregnes et estimat fra effekt over tid. Forbruk fordeles på tariffperiodene det tilhører. [Velg energimåler.](input-sensorer.md#energimåler)

## Månedlige kostnadssensorer

Beløp bokføres med satsene som gjelder for hvert intervall. Fastleddet vises med forløpt andel av måneden. **Estimert månedskostnad** projiserer energiledd med avgifter og fratrukket strømstøtte til en hel måned: bokført beløp delt på forløpt andel av måneden, målt i timer og ikke i dager. Kl. 06 den 2. er 30 av 720 timer i april gått, og beløpet ganges med 24. De første seks timene av måneden regnes andelen som seks timer, slik at én times forbruk etter midnatt ikke ganges opp til en hel måned. Hele fastleddet legges til.

## Månedsskifte

Forbruk, effekttopper og kroner lagres på **Forrige måned**. Inneværende måned starter på nytt. Sene målinger kan korrigere avsluttet måned med satsene som gjaldt da. [Se kjente begrensninger.](begrensninger.md#prisdekning-og-historiske-kostnader)

## Nøyaktighet

Nettleiefakturaen kan brukes til å kontrollere energiledd, fastledd, avgifter og fakturerte poster for strømstøtte eller Norgespris. Målehull, estimerte Elhub-verdier og foreløpige priser kan gi avvik. [Kontroller din faktura](fakturaer/verifiser-din-faktura.md) eller se [verifiserte fakturaer](fakturaer/referanse.md).
