# Kjente begrensninger

Strømkalkulator er laget for husholdninger med egen strømmåler. Næring, fjernvarme og borettslag med fellesmåling faller utenfor.

## Fakturadekning

BKK (NO5) er verifisert mot fakturaer. Nord-Norge, tiltakssonen, negative spotpriser og forbruk over Norgespris-taket har testdekning uten bekreftelse fra fakturaene i arkivet. Se [målegrunnlag og avvik per måned](fakturaer/referanse.md) og [bidra med en faktura](fakturaer/bidra-med-faktura.md).

## Forbruk ved lang nedetid

En kumulativ energiteller kan bevare totalforbruket gjennom et målehull. Fordelingen på timer og tariffer i hullet blir et anslag. Et hopp på mer enn 100 kWh som telleren ikke kan ha levert på den tiden, over 500 kW i snitt, forkastes. Uten energiteller kan lange målehull gi manglende forbruk. Elhub kan bruke estimerte verdier der dine lokale målinger viser noe annet. [Sammenlign med Elhub.](fakturaer/verifiser-din-faktura.md#sammenlign-med-elhub)

## Prisdekning og historiske kostnader

Ved prishull viser felter som `kwh_uten_pris` hvor mye forbruk som mangler pris. Nettleie og fast Norgespris under taket kan fortsatt beregnes når det finnes måledata. Ved fakturakontroll kan endelige Nord Pool-priser også gi andre beløp enn de foreløpige prisene Home Assistant hadde ved levering. [Se prisgrunnlaget for Norgespris.](research/priser/norgespris-eksakt-match.md)

Forrige måneds beløp bruker satsene som ble bokført for den måneden. Sene målinger kan korrigere tallene. Eldre arkiver uten bokførte kroner viser **Ukjent**.

## Omregning av januar

Januar kan regnes om mens måneden pågår og mens den vises som **Forrige måned**. **Norgespris-kompensasjon** og fakturarapporten viser datadekningen. Målehull og prishull kan gi ufullstendige beløp. Ved oppstart av avtalen midt i en time fordeles målt kWh jevnt over den observerte delen av timen.

En justering i inneværende måned vises i Energy Dashboard når den registreres. Omregning av januar etter månedsskiftet oppdaterer **Forrige måned**. Energy Dashboard beholder januarverdiene som allerede er registrert.

## Ulike fastleddmodeller

De fleste nettselskapene bruker snittet av de tre høyeste døgnmaksene i måneden. Se [metodene per nettselskap](beregninger.md#nettselskap-med-en-annen-metode).

- Hos **Alut** og **Netera** må du velge riktig hovedsikring. Fastleddet er **Ukjent** inntil du velger.
- Hos **Fjellnett** bygges grunnlaget opp over tolv måneder. Integrasjonen runder beløpet til hele kroner.
- Hos **Tinfos** er metoden uverifisert. Prisene fra 2027 er [hentet fra NVE](satsendringer.md#tinfos-fra-nyttår), fordi Tinfos ikke publiserer dem. Fastleddet anslås fra snittet av tre døgnmaks og inngår i totalsummene. Sensoren viser `metode_uverifisert`.

## Ny tariff midt i måneden

Fastleddet regnes med tariffen som gjelder i fakturamåneden. Bytter nettselskapet tariff den 1., gjelder den nye hele måneden. Bytter tariffen midt i måneden, deler integrasjonen månedens fastledd etter antall dager med hver tariff, med de samme effekttoppene. Det er en antakelse. Ingen faktura i arkivet viser hvordan et nettselskap fakturerer et slikt bytte, og fakturaen kan i stedet bruke én av tariffene for hele måneden. [Bidra med en faktura.](fakturaer/bidra-med-faktura.md)

## Egendefinert nettselskap

Oppgi energiledd per kWh uten mva og avgifter. Legg inn fastledd fra prislisten som `kW-grense:kr/mnd,kW-grense:kr/mnd` med stigende grenser og månedsbeløp inkl. mva. Siste trinn gjelder fra grensen under og oppover.

Uten trinntabell viser fastleddet og avhengige kostnadssensorer **Ukjent**. Prissensorer per kWh viser pris uten fastledd og har attributtet `fastledd_ukjent`.

## Tariffvarianter og innmating

- **Area Nett** har tre områder. Velg område 1 for Nordkapp og Måsøy, 2 for Karasjok og Porsanger, eller 3 for Gamvik og Lebesby. For fritidsboliger i område 3 bruker integrasjonen områdets boligpriser for energileddet. [Areas tariffblad for 2026.](https://www.area.no/getfile.php/132156-1766066155/Filer/20251218_Tariffer%202026.pdf)
- **Netera** bruker standardavtalen med flat sats. Den valgfrie sommer-/vinteravtalen ligger utenfor katalogen. [Neteras avtaler.](https://netera.no/nettleie/avtaler/privat/)
- **Nettselskapet** viser ukjent fastledd fra og med 75 kW. **Etna Nett** viser ukjent fastledd over 25 kW. [Nettselskapets prisliste.](https://nettselskapet.as/strompris) [Etna Netts prisliste.](https://etna.no/uploads/Etna-Nett-NETTLEIEPRISER-GJELDENE-FRA-1-OKTOBER-2026.pdf)

For plusskunder viser eksportinntekt spotverdien. Avregningen hos leverandøren kan også omfatte egne salgsvilkår og godtgjørelse fra nettselskapet. [Glitre Netts eksempel på innmatingstariff.](https://www.glitrenett.no/kunde/nettleie-og-priser/priser-produksjon-av-strom)

## Strømavtale og laststyring

Kostnadssensorene beregner kraftkostnad med spotpris, strømstøtte eller Norgespris. Påslag, abonnement og leverandørens avtalehistorikk ligger i strømavtalen. Se [Effektvakt](https://github.com/fredrik-lindseth/hacs-effektvakt) for laststyring mot kapasitetstrinn. Valg av kjøretidspunkt og prisoptimalisering hører til dine egne automasjoner.
