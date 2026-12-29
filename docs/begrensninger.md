# Kjente begrensninger

Strømkalkulator er laget for husholdninger med egen strømmåler. Næring, fjernvarme og borettslag med fellesmåling faller utenfor.

## Fakturadekning

BKK (NO5) er verifisert mot fakturaer. Nord-Norge, tiltakssonen, negative spotpriser og forbruk over Norgespris-taket har testdekning uten bekreftelse fra fakturaene i arkivet. Se [målegrunnlag og avvik per måned](fakturaer/referanse.md) og [bidra med en faktura](fakturaer/bidra-med-faktura.md).

## Forbruk ved lang nedetid

Med energimåler kommer forbruket gjennom et målehull med ved neste avlesning, men fordelingen på timer og tariffer er et anslag. Et hopp på mer enn 100 kWh forkastes hvis det tilsvarer over 500 kW i snitt. Uten energimåler kan forbruket i lange hull mangle. Elhub kan ha estimert timer der du har målt noe annet. [Sammenlign med Elhub.](fakturaer/verifiser-din-faktura.md#sammenlign-med-elhub)

## Prisdekning og historiske kostnader

Når spotprisen mangler, viser `kwh_uten_pris` hvor mye forbruk det gjelder. Nettleie og fast Norgespris under taket regnes likevel. Fakturaen kan også bruke endelige Nord Pool-priser som avviker fra de foreløpige Home Assistant fikk. [Se prisgrunnlaget for Norgespris.](research/priser/norgespris-eksakt-match.md)

**Forrige måned** bruker satsene som gjaldt da, og sene målinger kan korrigere tallene. Måneder fra eldre versjoner uten bokførte kroner viser **Ukjent**.

## Omregning av januar

Registrerer du Norgespris i etterkant, kan januar regnes om mens måneden pågår og mens den vises som **Forrige måned**. Hull i målinger eller priser kan gi ufullstendige beløp. **Norgespris-kompensasjon** og fakturarapporten viser hvor mye som er dekket.

Energy Dashboard får med en justering som gjøres i januar. Regnes januar om etter månedsskiftet, oppdateres bare **Forrige måned**, og Energy Dashboard beholder de gamle januarverdiene.

## Ulike fastleddmodeller

Noen få nettselskap regner fastleddet [på en annen måte enn de fleste](beregninger.md#nettselskap-med-en-annen-metode).

- Hos **Alut** og **Netera** må du velge riktig hovedsikring. Fastleddet er **Ukjent** inntil du velger.
- Hos **Fjellnett** bygges grunnlaget opp over tolv måneder. Integrasjonen runder beløpet til hele kroner.
- Hos **Tinfos** er metoden uverifisert. Tinfos publiserer heller ikke prisene, så de er [hentet fra NVE](satsendringer.md#tinfos-i-2026). Fastleddet anslås fra snittet av tre døgnmaks og inngår i totalsummene, og sensoren viser `metode_uverifisert`.

## Ny tariff midt i måneden

Bytter nettselskapet tariff midt i en måned, deler integrasjonen fastleddet etter antall dager med hver tariff, med de samme effekttoppene. Det er en antakelse. Fakturaen kan i stedet bruke én av tariffene for hele måneden, og ingen faktura i arkivet viser hva nettselskapene gjør. [Bidra med en faktura.](fakturaer/bidra-med-faktura.md)

## Egendefinert nettselskap

Oppgi energiledd per kWh uten mva og avgifter. Skriv fastleddet fra prislisten som `kW-grense:kr/mnd,kW-grense:kr/mnd`, med stigende grenser og månedsbeløp inkl. mva. Siste trinn gjelder fra grensen under og oppover.

Uten trinntabell er fastleddet og sensorene som bygger på det, **Ukjent**. Priser per kWh vises da uten fastledd og har attributtet `fastledd_ukjent`.

## Tariffvarianter og innmating

- **Area Nett** har tre områder i 2026. Velg område 1 for Nordkapp og Måsøy, 2 for Karasjok og Porsanger, eller 3 for Gamvik og Lebesby. Fritidsboliger har egen tabell for fastledd, men energileddet i område 3 regnes med boligprisene.[^area] Fra 1. januar 2027 har alle områdene og hyttene samme tariff.[^area2027]
- **Midtnett** har egne kapasitetstrinn for fritidsboliger. De gjelder også **Fritidsbolig (fast bosted)**.[^midtnett]
- **Netera** bruker standardavtalen med flat sats. Den valgfrie sommer-/vinteravtalen ligger utenfor katalogen.[^netera]
- **Nettselskapet** viser ukjent fastledd fra og med 75 kW, **Etna Nett** og **Haringnett** over 25 kW, og **Area Nett** over 100 kW fra 2027. Prislistene for privatkunder stopper der.[^toppgrense]

For plusskunder er eksportinntekten bare spotverdien, uten leverandørens salgsvilkår og nettselskapets innmatingstariff.[^innmating]

## Strømavtale og laststyring

Påslag, abonnement og andre vilkår hos strømleverandøren er ikke med i kostnadene. Strømkalkulator styrer heller ikke forbruket. Til det finnes [Effektvakt](https://github.com/fredrik-lindseth/hacs-effektvakt), som styrer laster mot kapasitetstrinnene.

[^area]: [Areas tariffblad for 2026.](https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf)
    Fastleddet for hytter er felles for område 1–3. Sesonggrensene og det egne
    energileddet for hytter i område 3 er ikke avklart i beregningsgrunnlaget.

[^area2027]: [Areas nyhet om nettleien fra 1. januar 2027.](https://www.area.no/om-oss/nyheter/ny-nettleie-fra-1-januar-2027)

[^midtnett]: [Midtnetts prisliste fra 1. oktober 2026](https://midtnett.no/wp-content/uploads/2026/09/Pris-fra-1.okt-2026.pdf),
    med tariffkoden HN22 for bolig og FB22 for fritidsbolig. Endrer du boligtype,
    beholder en måned som alt er lukket, tabellen den ble regnet med.

[^netera]: [Neteras avtaler for privatkunder.](https://netera.no/nettleie/avtaler/privat/)

[^toppgrense]: [Nettselskapets prisliste fra 1. juli 2026](https://nettselskapet.as/strompris)
    ender på trinnet 50–75 kW uten å si om 75 kW er med.
    [Etna Netts prisliste fra 1. oktober 2026.](https://etna.no/uploads/Etna-Nett-NETTLEIEPRISER-GJELDENE-FRA-1-OKTOBER-2026.pdf)
    [Haringnetts prisliste fra 1. august 2026.](https://www.haringnett.no/s/Nett_Tariffhefte_01_08_2026_Haringnett.pdf)
    [Areas prisliste for 2027.](https://www.area.no/getfile.php/133651-1797406645/Dokumenter/2027%20Prisliste%20inkl%20enovaavgift-V3.pdf)

[^innmating]: [Eksempel på innmatingstariff fra Glitre Nett.](https://www.glitrenett.no/kunde/nettleie-og-priser/priser-produksjon-av-strom)
