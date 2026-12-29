# Domene-regler

Regler for deg som endrer tariffkatalogen eller entitetene. Det viktigste:

- Hver sats trenger offisiell kilde og dato. Uten kilde står nettselskapet med `supported: False`.
- Fastledd-metoden er også en sats og gjettes aldri.
- Satser og pengebeløp har ulik `device_class`, og et enhetsbytte er brytende.

Formlene og avgiftssatsene står i [Beregninger](beregninger.md).

## Dag/natt-tariff

### Hvilke dager er helligdag?

Default-listen (`HELLIGDAGER_FASTE` i `const.py`) er offisielle norske helligdager etter helligdagsfredsloven § 2:

- 01-01 Nyttårsdag, 05-01 Arbeidernes dag, 05-17 Grunnlovsdag, 12-25 1. juledag, 12-26 2. juledag
- Bevegelige (skjærtorsdag, langfredag, 1./2. påskedag, Kristi himmelfartsdag, 1./2. pinsedag) beregnes fra påskeformelen.[^paaske]

Julaften og nyttårsaften er ikke helligdager etter loven, men kan ha lavtariff hele døgnet. Det føres per nettselskap med `helligdager_ekstra` i `dso.py`:

```python
"bkk": {
    ...
    "helligdager_ekstra": ["12-24", "12-31"],
    ...
},
```

BKK er verifisert mot ekte fakturaer. Andre får feltet først når [en faktura](fakturaer/bidra-med-faktura.md) bekrefter det.

Med `helg_som_natt: false` styrer bare klokkeslettet dag og natt, og helger og helligdager teller som vanlige hverdager.

## Avgiftssoner

Mva-fritak følger fylke, ikke prisområde.[^mva] Oppsettet foreslår sone ut fra prisområdet, med overstyringer som `avgiftssone: "nord_norge"` for Bindal Kraftnett i NO3. Tiltakssonen har fritak for mva og forbruksavgift. Se [satser per sone](beregninger.md#offentlige-avgifter) og [hendelse 003](incidents/003-no3-mva-feilklassifisering.md).

## Endre satser

Bruk offisiell kilde og dokumenter URL og virkningsdato ved satsen. Kjør [tariffkontrollen](satsvedlikehold.md#drift-vakten-mot-fri-nettleie) og `just test`. Se [satsendringer](satsendringer.md) for tidligere prislister.

### Kapasitetstrinn krever kilde per nettselskap

Aldri fyll ut kapasitetstrinn med en mal, en gjetning eller trinnene fra et annet nettselskap. Har du ikke en kilde, lar du `supported` stå på `False`. En kopiert mal ga fjorten nettselskap oppdiktede beløp i fire måneder i 2026, se [incident 006](incidents/006-kapasitetstrinn-uten-kilde.md).

Rekkefølge på kilder: nettselskapets egen prisliste, så fri-nettleie. Fri-nettleie oppgir kr/år eks. mva, integrasjonen lagrer kr/mnd inkl. mva, så konverteringen er `pris / 12 * mva-faktor` med halve kroner rundet opp. Skriv kilden i en kommentar over `"kapasitetstrinn"` med tariffdato.

Les tallet framfor å regne det ut når prislisten har kolonnen du trenger, enten det er pris uten mva eller pris per måned.[^avrunding]

Ser en prisside tom ut uten nettleser, hentes tabellen ofte med JavaScript. Se etter `Api`, `articleApiUrl` eller lignende i kildekoden. Der ligger gjerne hele prislisten som ren HTML.[^javascript]

### Fastledd-metoden krever kilde på lik linje med prisene

`fastledd_metode` avgjør hvilken kW-verdi trinnene slås opp med. Er den feil, blir beløpet feil selv om alle trinnprisene er riktige. Skriv kilde og tariffdato i kommentaren.

Verdiene er navnene fri-nettleie bruker i `fastledd.metode`, fordi drift-vakten sammenligner dem direkte. Standard er `TRE_DØGNMAX_MND`, og da utelates feltet. [Hva metodene betyr.](beregninger.md#nettselskap-med-en-annen-metode)

`OV_TREFASE` krever at brukeren velger hovedsikring selv, siden den ikke kan leses av effektsensoren. Gjengi radene ordrett fra prislisten i `fastledd_sikringstrinn`, uten å tolke dem til ampere, for satsen kan avhenge av systemspenning. Uten valg skal beløpet være Ukjent, ikke laveste trinn. `id` er lagret hos brukeren og kan ikke endres etter en release.

`FEM_VEKTET_ÅR` er en lineær sats. La `kapasitetstrinn` stå tom og legg satsen i `fastledd_lineaer`, selv om fri-nettleie viser den som en trinntabell.

### Katalogen gjelder, og entryet lagrer ingen sats

Kjente nettselskap følger katalogen. En eksplisitt overstyring gir manuell sats. Et tømt energileddfelt går tilbake til katalogen, og et tømt valgfritt sensorfelt fjerner bindingen. Se [input- og konfigurasjonskontrakten](kontrakter/input-og-konfig.md) for migrering og avviksterskel.

## Sensor-enheter og device_class

Satser og pengebeløp behandles ulikt. Blandes de, mister brukerne statistikk.

| Type       | Eksempel                  | Enhet     | device_class | state_class   |
| ---------- | ------------------------- | --------- | ------------ | ------------- |
| Sats       | Energiledd, totalpris     | `NOK/kWh` | ingen        | `MEASUREMENT` |
| Sats       | Kapasitetstrinn           | `kr/mnd`  | ingen        | `MEASUREMENT` |
| Pengebeløp | Månedskostnad, differanse | `NOK`     | `MONETARY`   | `TOTAL`       |

`MONETARY` krever ISO 4217-koden `NOK` for valutaformatering i Home Assistant.

### Enhetsbytte er brytende

Bytter en sensor med `state_class` enhet, får hver bruker et reparasjonsvarsel. Er tallverdien den samme, kan de oppdatere enhetsnavnet og beholde historikken. Skriv i release-noten hva de må gjøre.

## Sjekklister

### Legge til ny sensor

- [ ] Sensor-klasse i `sensor.py`
- [ ] Registrer i `async_setup_entry()`
- [ ] Hent data fra `coordinator.data["key"]`
- [ ] Test i `tests/`
- [ ] Dokumenter entiteten i [sensoroversikten](sensorer.md)

### Oppdatere satser (årlig ved nyttår)

- [Nasjonale satser](aarsskifte.md): forbruksavgift, Enova, mva, strømstøtteterskel og Norgespris
- [Tariffene til nettselskapene](satsvedlikehold.md#oppdatere-priser)
- [Fakturakontrollen](fakturaer/utviklerkontroll.md) når beregningen endres

## Offisielle kilder

| Tema           | Kilde                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------- |
| Strømstøtte    | [lovdata.no](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791)                      |
| Forbruksavgift | [skatteetaten.no](https://www.skatteetaten.no/satser/elektrisk-kraft/)                      |
| Norgespris     | [regjeringen.no](https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/) |
| Nettleiepriser | Nettselskapets egen nettside                                                                |
| Nettleiestatistikk | [NVE](https://www.nve.no/reguleringsmyndigheten/publikasjoner-og-data/statistikk/) |

[^paaske]: `_bevegelige_helligdager` i `const.py` regner ut påskedagen med
    Meeus/Anonymous-algoritmen. [Datoene for 2026 til 2028.](galskapen.md#hva-natt-betyr)

[^mva]: Merverdiavgiftsloven § 6-6 gir fritaket i Nordland, Troms og Finnmark.

[^avrunding]: Arva har 1019 kr/år og 85 kr/mnd i laveste trinn, og 1019/12 er 84,92.
    Fire nettselskap hadde avvik på under én krone fordi tallet var regnet ut i
    stedet for lest. Drift-vakten fanger ikke slikt, for den godtar 1,0 kr/mnd
    (`TOLERANSE_FASTLEDD` i `scripts/sjekk_mot_fri_nettleie.py`).

[^javascript]: Slik var det hos Arva. Prisene sto i to måneder som umulige å
    verifisere, til API-adressen ble funnet i HTML-en.
