# Beregninger

Kostnaden er kraftprisen etter strømstøtte eller Norgespris, pluss energiledd, avgifter og fastledd. Her står satsene og reglene for hver del. Den tekniske spesifikasjonen er [avregningskontrakten](kontrakter/avregning.md).

## Mva-konvensjon

Forbruk prises med mva der det gjelder, og eksport uten. Se [mva-valget for spotprisen](input-sensorer.md#spotpris-og-mva) og [en tidligere feil med mva](incidents/004-spotpris-mva-feilbehandling.md).

## Nettleie

Nettleie = energiledd + kapasitetsledd.

Satsene for hvert nettselskap ligger i [`dso.py`](../custom_components/stromkalkulator/dso.py). Noen har [egne priser for hytter eller områder](begrensninger.md#tariffvarianter-og-innmating).

### Kapasitetsledd

Kapasitetsleddet, også kalt fastleddet, følger vanligvis snittet av månedens tre høyeste døgnmakser. Døgnmaksen er den timen i døgnet du bruker mest strøm, og de tre må komme fra hver sin dag. Snittet avgjør hvilket trinn du havner på.[^dognmaks]

#### Nettselskap med en annen metode

Nettselskapene kan i noen grad velge metoden selv.[^rme]

| Metode            | Grunnlag                                            | Nettselskap       |
| ----------------- | --------------------------------------------------- | ----------------- |
| `TRE_DØGNMAX_MND` | Snitt av tre høyeste døgnmakser i måneden (default) | De fleste         |
| `MND_MAX`         | Månedens enkeltstående høyeste time                 | Sør Aurdal Energi |
| `OV_TREFASE`      | Hovedsikringens størrelse, ikke målt effekt         | Alut, Netera      |
| `FEM_VEKTET_ÅR`   | Fem sesongvektede ukestopper, løpende tolv måneder  | Fjellnett         |
| `UKJENT`          | Ikke publisert, regnes som NVE-modellen             | Tinfos            |

Treffer månedens høyeste time nøyaktig på en trinngrense hos Sør Aurdal Energi, gjelder det laveste av de to trinnene.[^metodekilder] Hos Alut og Netera velger du hovedsikring i oppsettet. Tinfos merkes med `metode_uverifisert`.

Fjellnett har ingen trinn, men et grunnbeløp pluss en sats per kW. Vekten på en ukestopp følger måneden uken startet i, og integrasjonen bruker de ukene den har fra de siste tolv månedene.[^fjellnett]

### Energiledd

Dagsatsen gjelder vanligvis 06–22 på hverdager. Mange nettselskap har nattsats hele helgen og på [helligdager](domain-rules.md#hvilke-dager-er-helligdag), mens andre følger klokken alle dager. **Tariff**-sensoren viser [regelen hos ditt nettselskap](sensorer.md#energiledd). Noen har sesongpriser, og da viser **Energiledd** hvilken periode som gjelder.

## Offentlige avgifter

Avgifter, strømstøtte og Norgespris regnes med satsen for datoen du brukte strømmen, så strøm fra desember får ikke januarsatser. Mangler årets avgifter i integrasjonen, brukes de siste som er bekreftet, og `avgifter_sats_kjent` er `false`. [Se attributtene.](sensorer.md#diagnostikk-avgifter)

Satsene gjelder per kWh.[^avgifter]

### Offentlige avgifter 2027

| Sone         | Forbruksavgift | Enova    | Sum eks. mva | MVA |
| ------------ | -------------- | -------- | ------------ | --- |
| Standard     | 7,32 øre       | 1,00 øre | 8,32 øre     | 25% |
| Nord-Norge   | 7,32 øre       | 1,00 øre | 8,32 øre     | 0%  |
| Tiltakssonen | 0 øre          | 1,00 øre | 1,00 øre     | 0%  |

Avgiftene ble vedtatt 14. desember 2026. [Se satsene og kildene for 2027.](aarsskifte.md#nasjonale-avgifter-fra-1-januar-2027)

### Offentlige avgifter 2026

| Sone         | Forbruksavgift | Enova    | Sum eks. mva | MVA |
| ------------ | -------------- | -------- | ------------ | --- |
| Standard     | 7,13 øre       | 1,00 øre | 8,13 øre     | 25% |
| Nord-Norge   | 7,13 øre       | 1,00 øre | 8,13 øre     | 0%  |
| Tiltakssonen | 0 øre          | 1,00 øre | 1,00 øre     | 0%  |

2025 er ikke ført, fordi forbruksavgiften det året hadde egen vintersats januar–mars.

## Strømstøtte

Staten dekker 90 % av den delen av spotprisen (inkl. mva) som er over terskelen, time for time.[^stromstotte]

| År   | Terskel inkl. mva | Eks. mva |
| ---- | ----------------- | -------- |
| 2027 | 98,75 øre/kWh     | 79 øre   |
| 2026 | 96,25 øre/kWh     | 77 øre   |
| 2025 | 93,75 øre/kWh     | 75 øre   |

I Nord-Norge og tiltakssonen er det ikke mva, så der gjelder terskelen eks. mva.

Bolig og fritidsbolig som er fast bosted får støtte for opptil 5000 kWh i måneden. Andre fritidsboliger har ikke rett til støtte. **Strømstøtte gjenstående** viser hvor mye som er igjen av taket.

## Norgespris

Norgespris gir en fast kraftpris opp til månedens forbrukstak og erstatter strømstøtten. Oppgjøret kommer på nettleiefakturaen. Du bestiller hos [Elhub](https://elhub.no/norgespris/).

| År   | Eks. mva   | Sør-Norge, 25 % mva | Nord-Norge/Tiltakssonen, 0 % mva |
| ---- | ---------- | ------------------- | -------------------------------- |
| 2027 | 45 øre/kWh | 56,25 øre/kWh       | 45 øre/kWh                       |
| 2026 | 40 øre/kWh | 50 øre/kWh          | 40 øre/kWh                       |
| 2025 | 40 øre/kWh | 50 øre/kWh          | 40 øre/kWh                       |

Ordningen startet 1. oktober 2025. Forbrukstaket er 5000 kWh i måneden for bolig og fritidsbolig som er fast bosted, og 1000 kWh for øvrige fritidsboliger. Over taket betaler du spotpris.[^norgespris]

### Norgespris fra 2027

Åpne **Configure** i Strømkalkulator og velg når Norgespris skal gjelde i beregningen.

- **Gjelder fra 1. januar** registrerer avtale fra nyttår. Valget vises i januar og februar, mens januar kan regnes om.
- **Gjelder fra nå** registrerer start ved lagring. I 2027 vises valget fra 21. januar.
- **Velg starttidspunkt** åpner et eget felt for dato og klokkeslett. Bruk norsk tid.
- **Behold registrert starttidspunkt** er standard når avtalen allerede er registrert. Velg **Av** for å deaktivere Norgespris.

Bestiller du Norgespris 5.–20. januar 2027, gjelder avtalen fra 1. januar.[^frist]

Hadde du Norgespris i 2026, må du bestille på nytt for 2027. Fram til den nye avtalen gjelder, får du vanlig strømstøtte hvis du oppfyller vilkårene.

Registrerer du avtalen senere, bruker du **Velg starttidspunkt** og oppgir når den faktisk begynte å gjelde. Denne og forrige måned regnes da om fra lagret timeforbruk og timepris, med strømstøtte før avtalestart og Norgespris etter. Starter avtalen midt i en time, fordeles forbruket jevnt over den delen av timen måleren har dekket. Beløp uten timegrunnlag kan bli ukjente, for eksempel hvis du retter avtalen etter en oppgradering. [Se hva omregningen dekker.](begrensninger.md#omregning-av-januar)

Mangler vedtatt sats for datoen, er Norgespris-beløpene ukjente til satsen er på plass.

## Totalpris

**Akkumulert strømkostnad** fordeler fastleddet over tid. **Totalpris inkl. avgifter** gjør det i stedet om til en pris per kWh, og da blir summen feil når forbruket er et annet enn fordelingen bygger på. Er 250 kr i fastledd fordelt på 744 kWh, regner Energy Dashboard ut 522 kr i fastledd ved 1553 kWh. [Velg kostnadssensor i Energy Dashboard.](sensorer.md#energy-dashboard)

## Norgespris-besparelse

**Norgespris besparelse** sammenligner ordningen din med den andre. Positivt beløp betyr at din var billigst. Forbruk uten spotpris kan mangle i sammenligningen. **Norgespris-kompensasjon** har samme fortegn som på BKKs faktura, `(norgespris - spotpris) × kWh` for forbruk under taket.

## Eksportinntekt (plusskunder)

Eksportert energi ganges med spotprisen uten mva i hvert kvarter. Mangler priser, viser sensoren et delbeløp og hvor mange kWh som ikke er med. Nettokostnaden er forbrukskostnaden minus eksportinntekten og krever kjent fastledd. Se [reglene for prishull](kontrakter/avregning.md#c4-intervaller-uten-data-eller-uten-pris) og [avgrensning for innmating](begrensninger.md#tariffvarianter-og-innmating).

## Månedlig forbruk

Forbruket er endringen i målerstanden, eller et anslag fra effekten hvis du ikke har valgt [energimåler](input-sensorer.md#energimåler). Det føres på dag- eller nattariff etter når strømmen ble brukt.

## Månedlige kostnadssensorer

Beløp bokføres med satsene som gjelder når strømmen brukes. Av fastleddet vises den delen av måneden som er gått.

**Estimert månedskostnad** er anslått nettleie for hele måneden. Energileddet med avgifter, minus strømstøtte, ganges opp fra timene som er gått, og hele fastleddet legges til. Kl. 06 den 2. april er 30 av 720 timer gått, og beløpet ganges med 24. De første seks timene av måneden regnes som seks timer, så én time etter midnatt ikke blåses opp til en hel måned.

## Månedsskifte

Forbruk, effekttopper og kroner flyttes til **Forrige måned**, og den nye måneden starter på null. Sene målinger kan korrigere den avsluttede måneden med satsene som gjaldt da. [Se kjente begrensninger.](begrensninger.md#prisdekning-og-historiske-kostnader)

## Nøyaktighet

Hull i målingene, estimerte Elhub-verdier og foreløpige priser kan gi avvik fra fakturaen. [Kontroller din faktura](fakturaer/verifiser-din-faktura.md) eller se [verifiserte fakturaer](fakturaer/referanse.md).

[^dognmaks]: Integrasjonen registrerer den høyeste fullførte timen hver dag, samme
    metode som Elhub bruker.

[^rme]: [Nettleie for forbruk](https://www.nve.no/reguleringsmyndigheten/regulering/nettvirksomhet/nettleie/nettleie-for-forbruk/),
    Reguleringsmyndigheten for energi (RME).

[^metodekilder]: Prislistene til Sør Aurdal Energi, Alut og Netera er sitert i
    [Galskapen](galskapen.md#fastleddet-følger-flere-forskjellige-modeller).

[^fjellnett]: [Fjellnetts fellesbestemmelser for 2026.](https://www.fjellnett.no/nettleie/avtaler-og-vilkar/fellesbestemmelser/nettleieforklaring-og-fellesbestemmelser-2026)
    De sier ikke nøyaktig hvilken dag en ukestopp faller ut.

[^avgifter]: [Skatteetatens satser for elektrisk kraft](https://www.skatteetaten.no/satser/elektrisk-kraft/).
    Fra 2026 er forbruksavgiften den samme hele året og lik for Standard og
    Nord-Norge, så det er bare mva som skiller de to sonene. Satsene for 2027 er
    [vedtatt av Stortinget](https://data.stortinget.no/eksport/voteringer?sakid=200450).

[^stromstotte]: [Forskrift om strømstønad § 5](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791).
    [Terskelen for 2027](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2909)
    ble fastsatt 15. desember 2026.

[^norgespris]: [Forskrift om Norgespris § 10](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1790)
    og [Regjeringens strømtiltak](https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/id2900232/).
    [Referanseprisen for 2027](https://lovdata.no/dokument/LTI/forskrift/2026-12-15-2868)
    ble fastsatt 15. desember 2026.

[^frist]: [Elhub beskrev den opprinnelige fristen](https://elhub.no/artikler/status-norgespris-2027),
    og [Energidepartementet utvidet den til 20. januar](https://www.regjeringen.no/no/aktuelt/regjeringen-utvider-pameldingsfristen-for-norgespris/id3197219/).
