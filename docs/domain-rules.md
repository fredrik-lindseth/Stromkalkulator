# Domene-regler

[Beregninger](beregninger.md) beskriver støtte, avgiftssatser og tariffmodeller. Her står reglene for å vedlikeholde katalogen og entitetene.

## Dag/natt-tariff

### Hvilke dager er helligdag?

Default-listen (`HELLIGDAGER_FASTE` i `const.py`) er offisielle norske helligdager etter helligdagsfredsloven § 2:

- 01-01 Nyttårsdag, 05-01 Arbeidernes dag, 05-17 Grunnlovsdag, 12-25 1. juledag, 12-26 2. juledag
- Bevegelige (skjærtorsdag, langfredag, 1./2. påskedag, Kristi himmelfartsdag, 1./2. pinsedag) beregnes fra påskeformelen.

Julaften (24.12) og nyttårsaften (31.12) er ikke offisielle helligdager etter loven, men flere nettselskaper behandler dem som lavtariff hele døgnet. Dette håndteres per DSO via `helligdager_ekstra` i `dso.py`:

```python
"bkk": {
    ...
    "helligdager_ekstra": ["12-24", "12-31"],
    ...
},
```

BKK er verifisert mot ekte fakturaer. Andre DSO-er starter uten `helligdager_ekstra` (alle desember-hverdager teller som dag) inntil faktura-data bekrefter at lavtariff er riktig. Se [bidra med faktura](fakturaer/bidra-med-faktura.md) hvis du har en faktura fra et annet prisområde og kan dokumentere hva som gjelder.

Glitre Nett, Tensio TN/TS, Nettselskapet og Stannum bruker `helg_som_natt: false`, der kun klokkeslett styrer dag/natt. Helger og helligdager teller som vanlige hverdager.

## Avgiftssoner

Mva-fritak følger geografi (mval. § 6-6). Prisområdet brukes som standard i oppsettet, med egne overstyringer som `avgiftssone: "nord_norge"` for Bindal Kraftnett i NO3. Tiltakssonen har fritak for mva og forbruksavgift. Se [satser per sone](beregninger.md#offentlige-avgifter-2026) og [hendelse 003](incidents/003-no3-mva-feilklassifisering.md).

## Endre satser

Bruk offisiell kilde og dokumenter URL og virkningsdato ved satsen. Kjør [tariffkontrollen](contributing.md#drift-vakten-mot-fri-nettleie) og `just test`. Se [satsendringer](satsendringer.md) for tidligere prislister.

### Kapasitetstrinn krever kilde per nettselskap

Aldri fyll ut kapasitetstrinn med en mal, en gjetning eller trinnene fra et annet nettselskap. Har du ikke en kilde, la `supported` stå på `False`. Fjorten nettselskap fikk en kopiert mal i april 2026 og leverte oppdiktede beløp til brukerne i fire måneder før noen fanget det, se [incident 006](incidents/006-kapasitetstrinn-uten-kilde.md).

Rekkefølge på kilder: nettselskapets egen prisliste, så fri-nettleie. Fri-nettleie oppgir kr/år eks. mva, integrasjonen lagrer kr/mnd inkl. mva, så konverteringen er `pris / 12 * mva-faktor` med halve kroner rundet opp. Skriv kilden i en kommentar over `"kapasitetstrinn"` med tariffdato.

`scripts/sjekk_mot_fri_nettleie.py` sammenligner både energiledd og fastledd, og avvik i begge feller exit-koden. Kjør den før du committer satsendringer.

Har prislisten en egen kolonne uten mva, les den framfor å regne bakover fra prisen inkl. mva. Fire nettselskap hadde avvik på under én krone fordi tallet var regnet ut i stedet for lest, og det er akkurat den klassen drift-vakten slipper gjennom på toleranse. Samme regel gjelder når selskapet trykker både måned og år: integrasjonen lagrer kr/mnd, så les månedskolonnen. Arva har 1019 kr/år og 85 kr/mnd i laveste trinn, og 1019/12 er 84,92.

En prisside som ser tom ut uten nettleser, er ikke det samme som en side uten priser. Arva sto i to måneder som «lar seg ikke verifisere» fordi tabellen rendres med JavaScript. HTML-en har URL-en til API-et som henter innholdet, og der ligger hele prislisten som ren HTML. Se etter `Api`, `articleApiUrl` eller lignende i kildekoden til siden før du gir opp.

### Fastledd-metoden krever kilde på lik linje med prisene

`fastledd_metode` avgjør hvilken kW-verdi trinnene slås opp med. Er den feil, blir beløpet feil uansett hvor riktige trinnprisene er, og feilen er usynlig i en trinn-tabell som ser pen ut. Behandle metoden som en sats: kilde og tariffdato i kommentaren, aldri gjettet.

Verdiene er fri-nettleies egne navn (`fastledd.metode` i tariff-YAML-en), fordi drift-vakten sammenligner strengene direkte. Default er `TRE_DØGNMAX_MND`, så et nettselskap som følger NVE-modellen skal ikke ha feltet i det hele tatt. Metodene og hva de betyr: [beregninger.md](beregninger.md#nettselskap-med-en-annen-metode).

To regler er lette å bryte. Den første er at sikringsstørrelse er brukerdata. `OV_TREFASE` kan ikke utledes fra effektsensoren. Gjengi radene ordrett fra prislisten i `fastledd_sikringstrinn` og la brukeren velge. Ikke oversett dem til et selvstendig tolket amperetall, for satsen kan avhenge av systemspenning. Mangler valget, skal beløpet være Ukjent, ikke laveste trinn. `id` er lagret i brukerens config og kan ikke endres etter en release.

Den andre er at nettselskap uten trinn har tom `kapasitetstrinn`. `FEM_VEKTET_ÅR` er en lineær sats, ikke trinn. Å samle fri-nettleies punktvise tabell i en trinn-liste ville løyet om hva tersklene betyr. La listen stå tom og legg satsen i `fastledd_lineaer`.

### Katalogen gjelder, og entryet lagrer ingen sats

Kjente nettselskap følger katalogen. En eksplisitt overstyring gir manuell sats. Et tømt energileddfelt går tilbake til katalogen, og et tømt valgfritt sensorfelt fjerner bindingen. Se [input- og konfigurasjonskontrakten](kontrakter/input-og-konfig.md) for migrering og avviksterskel.

## Sensor-enheter og device_class

Skill mellom satser og pengebeløp. De behandles ulikt, og å blande dem koster brukerne statistikk.

| Type       | Eksempel                  | Enhet     | device_class | state_class   |
| ---------- | ------------------------- | --------- | ------------ | ------------- |
| Sats       | Energiledd, totalpris     | `NOK/kWh` | ingen        | `MEASUREMENT` |
| Sats       | Kapasitetstrinn           | `kr/mnd`  | ingen        | `MEASUREMENT` |
| Pengebeløp | Månedskostnad, differanse | `NOK`     | `MONETARY`   | `TOTAL`       |

`MONETARY` krever ISO 4217-koden `NOK` for valutaformatering i Home Assistant.

### Enhetsbytte er brytende

Endring av enhet med `state_class` utløser et reparasjonsvarsel for statistikken. Ved uendret tallverdi kan brukeren oppdatere enhetsnavnet og beholde historikken. Beskriv den nødvendige handlingen i release-noten ved enhetsbytte.

## Sjekklister

### Legge til ny sensor

- [ ] Sensor-klasse i `sensor.py`
- [ ] Registrer i `async_setup_entry()`
- [ ] Hent data fra `coordinator.data["key"]`
- [ ] Test i `tests/`
- [ ] Dokumenter entiteten i [sensoroversikten](sensorer.md)

### Oppdatere satser (årlig ved nyttår)

Se [bidragsveiledningen](contributing.md#oppdatere-priser-pr) for tariffdata og [fakturakontrollen](fakturaer/utviklerkontroll.md) for beregningsendringer.

Nasjonale satser legges inn som en ny linje per år i `const.py`: `_NASJONALE_AVGIFTER_PER_AAR` (forbruksavgift, Enova og mva), `_STROMSTOTTE_TERSKEL_EKS_MVA_PER_AAR` og `_NORGESPRIS_EKS_MVA_PER_AAR`. Oppslaget skjer på forbruksdatoen, så en release med neste års satser kan legges ut før nyttår. Legg inn et år først når satsene er vedtatt. Rutinen, kilden for hver sats og kalendervakten som sier fra om et glemt år, står i [årsskiftet for nasjonale satser](aarsskifte.md).

## Offisielle kilder

| Tema           | Kilde                                                                                       |
| -------------- | ------------------------------------------------------------------------------------------- |
| Strømstøtte    | [lovdata.no](https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791)                      |
| Forbruksavgift | [skatteetaten.no](https://www.skatteetaten.no/satser/elektrisk-kraft/)                      |
| Norgespris     | [regjeringen.no](https://www.regjeringen.no/no/tema/energi/strom/regjeringens-stromtiltak/) |
| Nettleiepriser | Nettselskapets egen nettside                                                                |
| Nettleiestatistikk | [NVE](https://www.nve.no/reguleringsmyndigheten/publikasjoner-og-data/statistikk/) |
