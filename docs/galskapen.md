# Galskapen

Nettselskapene beregner fastleddet etter ulike regler. RME åpner blant annet for månedens høyeste time, snitt av flere døgnmaks og hovedsikring.[^rme] Forskjellene gjelder også energiledd, avgifter og når satsene endres.

## Én husholdning, 68 priser

Eksemplet bruker 5,0 kW i snitt av tre døgnmaks, 600 kWh dag og 400 kWh natt. Katalogsatsene ble kontrollert 27. oktober 2026 med novemberjusteringer for Føie og Romsdalsnett. Juli avgjør sesongsatsen i eksemplet.[^husholdning]

| Nettselskap      | Energiledd | Fastledd | Sum        |
| ---------------- | ---------- | -------- | ---------- |
| Stram            | 182,40 kr  | 330 kr   | 512,40 kr  |
| Noranett         | 89,30 kr   | 530 kr   | 619,30 kr  |
| BKK              | 369,90 kr  | 415 kr   | 784,90 kr  |
| Modalen Kraftlag | 589,10 kr  | 208 kr   | 797,10 kr  |
| Elvia            | 404,00 kr  | 420 kr   | 824,00 kr  |
| Vang Energiverk  | 264,12 kr  | 819 kr   | 1083,12 kr |
| Elmea            | 411,10 kr  | 747 kr   | 1158,10 kr |
| Kystnett         | 251,30 kr  | 916 kr   | 1167,30 kr |

Dyreste er 2,28 ganger billigste, og 65 av de 71 oppføringene med kW-trinn gir sin egen unike sum. Energileddet utgjør 74 % hos Modalen og 14 % hos Noranett.[^andel]

## Fastleddet følger flere forskjellige modeller

Snitt av de tre høyeste døgnmaksene i måneden er den vanligste innretningen, og
69 av de 74 oppføringene bruker den.[^antall] Fire har andre kjente
beregningsregler, og for Tinfos er metoden ukjent. To av de fire måler ikke
effekt i det hele tatt.[^metoder]

Alut og Netera setter fastleddet etter hovedsikringen. Alut har to satser, over og
under 3 x 125 A, og skriver det rett ut i prislisten.[^alut] Netera har fem rader,
fordi satsen også avhenger av systemspenningen. En 63 A hovedsikring koster 333
kr/mnd på 230 V og 667 på 400 V.[^netera] Sikringen ser lik ut i begge tilfeller,
og ingen effektsensor kan skille dem, så brukeren må velge raden selv.

Fjellnett har ingen trinn. De regner grunnbeløp pluss en sats per kW, der kW er
snittet av de fem høyeste ukestoppene over løpende tolv måneder. Hver måned
vektes:[^fjellnett]

| Måned     | Faktor | En 5,0 kW ukestopp teller som |
| --------- | ------ | ----------------------------- |
| januar    | 1,00   | 5,00 kW                       |
| februar   | 1,00   | 5,00 kW                       |
| mars      | 0,85   | 4,25 kW                       |
| april     | 0,50   | 2,50 kW                       |
| mai       | 0,30   | 1,50 kW                       |
| juni      | 0,25   | 1,25 kW                       |
| juli      | 0,25   | 1,25 kW                       |
| august    | 0,25   | 1,25 kW                       |
| september | 0,30   | 1,50 kW                       |
| oktober   | 0,45   | 2,25 kW                       |
| november  | 0,70   | 3,50 kW                       |
| desember  | 0,95   | 4,75 kW                       |

Hos Sør Aurdal Energi avgjør månedens høyeste time hele fastleddet.[^soraurdal]

## Samme nettselskap, to avtaler

Hos Netera må kunden også velge hvilken avtale energileddet skal følge.
Prislisten for 2026 tilbyr en valgfri sesongavtale: 36,3 øre/kWh om vinteren
og 33,4 øre/kWh om sommeren, inkludert avgifter og mva. Vinteren varer fra
1. november til 30. april, sommeren fra 1. mai til 31. oktober. Kunden må
kontakte nettselskapet for å få denne avtalen.[^neteraavtale]

Integrasjonen bruker Neteras standardavtale med flat sats. [Se tariffvarianten.](begrensninger.md#tariffvarianter-og-innmating)

## Hva «natt» betyr

Hos BKK varer hverdagsnatta i tariffen fra kl. 22 til 06 i 2026. Fra 1. januar 2027 varer den fra kl. 20 til 08. Det som koster dagsats kl. 21 på en vanlig hverdag i 2026, får dermed nattsats etter nyttår. Helgen har fortsatt nattsats hele døgnet.[^bkknatt]

Åtte oppføringer i katalogen bruker samme klokkeslett på hverdager og i helgen. Det gir 1 792 flere dagpristimer i året enn hos selskap med helgerabatt.[^dagtimer] Der helligdager teller som natt, beregnes de bevegelige datoene fra påskedagen.[^helligdager]

BKK gir nattsats hele julaften og nyttårsaften.[^bkkjul] Det er en egen tariffregel som kan bekreftes på desemberfakturaen.

## Forsøket på å standardisere

[fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) samler tariffene i maskinlesbart format. I gjennomgangen 29. juli 2026 brukte åtte selskap `[virkedag]`, seks `[ukedag]` og åtte `[alle]`. For 29 dag/natt-tariffer var dager utelatt.[^dager]

Hos Nettselskapet er `grunnpris` laveste nattsats om sommeren, mens de andre satsene ligger i unntak.[^grunnpris] Klokkegrensen ble også uttrykt på to måter, `6-21` for dag og `22-5` for natt.[^timer]

## Hva prislistene faktisk oppgir

Et energiledd oppgis i øre/kWh. Spørsmålet er hva som er med i tallet. Her er sju
selskap som alle publiserer «energiledd» og mener fem forskjellige ting med
det:[^konvensjon]

| Nettselskap     | Publiserer                              | Deres tall | Ren nettleie |
| --------------- | --------------------------------------- | ---------- | ------------ |
| Elvia           | Inkl. alt                               | 46,40 øre  | 28,99 øre    |
| Lede            | Inkl. alt                               | 24,42 øre  | 11,41 øre    |
| Mellom          | Inkl. mva, eks. forbruksavgift og Enova | 37,21 øre  | 29,77 øre    |
| Straumnett      | Inkl. mva, eks. forbruksavgift og Enova | 26,20 øre  | 20,96 øre    |
| Vang Energiverk | Eks. mva, inkl. forbruksavgift og Enova | 21,13 øre  | 13,00 øre    |
| Alut            | Inkl. Enova, eks. resten                | 13,10 øre  | 12,10 øre    |
| Føre            | Ren nettleie, avgifter separat          | 19,29 øre  | 19,29 øre    |

En ren sats på 29,00 øre blir 30,00 øre i tiltakssonen, 37,13 i Nord-Norge og 46,41 i Sør-Norge. Bindal Kraftnett ligger i NO3, men har mva-fritak fordi kommunen ligger i Nordland.[^soner]

I juli 2026 viste Elvias nettside 46,60 øre mens tariffbladet oppga 46,40.[^elvia]

## Prisene følger ikke kalenderåret

Den 29. juli 2026 hadde de 73 aktive husholdningstariffene i fri-nettleie 19 ulike virkningsdatoer, fra januar 2024 til juli 2026.[^datoer] Se [senere satsendringer](satsendringer.md).

Et nettselskap kan også ha flere satssett. Area Nett har tre områder med laveste trinn på 358, 390 og 525 kr/mnd.[^identitet]

## Regnestykket

Rommet av mulige tariffer lar seg telle. I kartleggingen 29. juli 2026 var det
fem observerte fastledd-metoder,
24 trinnsekvenser, to terskelregler ved eksakt grensetreff, fem energiledd-former,
to helgeregler, to varianter av ekstra helligdager og tre avgiftssoner. Ganget
sammen ga det 14 400 kombinasjoner, og 41 av dem var besatt.[^kombinasjoner]

Fakturaer viser hvilke regler og satser som slo inn i praksis. [Bidra med en faktura.](fakturaer/bidra-med-faktura.md)

[^rme]: [Nettleie for forbruk](https://www.nve.no/reguleringsmyndigheten/regulering/nettvirksomhet/nettleie/nettleie-for-forbruk/),
    Reguleringsmyndigheten for energi (RME), lest 29. juli 2026. Ordrett:
    «Fastleddet skal differensieres, eller settes, på grunnlag av kundens
    etterspørsel etter effekt [...] Nettselskapene har en viss frihet til å
    bestemme hvordan de vil differensiere.» Det finnes altså ingen NVE-anbefalt
    modell å avvike fra. Snittet av tre døgnmakser kalles likevel
    NVE-modellen i kode og dokumentasjon, fordi det er navnet bransjen bruker,
    men navnet er upresist.

[^antall]: `DSO_LIST` i `dso.py` har 76 oppføringer. Én er `Egendefinert` for
    dem som vil legge inn tall manuelt, og én er den utfasede
    Area Nett-samleoppføringen, som står med `supported: False` og bare finnes
    for å gi eksisterende brukere et repair-varsel. Igjen står 74 valgbare
    oppføringer, og det er dem tallene i dette dokumentet teller. De dekker 72
    nettselskap, siden Area Nett har tre prisområder med hver sin tariff.
    Fri-nettleie har 74 tarifffiler, hvorav 73 har en aktiv husholdningstariff
    (den fjerde Area-filen dekker bare fritidsbolig), lest 29. juli 2026.
    Tallene om `DSO_LIST` holdes i takt av `tests/test_dokumenttall.py`; resten
    av tallene i dette dokumentet er lest ut av fri-nettleie samme dag, eller
    fra nettselskapets egen side der det står i teksten.

[^husholdning]: Regnet med satsene i `dso.py`: `600 × dagsats + 400 × nattsats`
    inkl. forbruksavgift, Enova og mva for selskapets avgiftssone, pluss
    fastleddet for 5,0 kW. Juli er valgt fordi det skiller sesongselskapene fra de
    andre. Tre oppføringer er utelatt fordi de ikke har en kW-trinntabell i det
    hele tatt (Alut, Netera, Fjellnett), så N = 71. Billigst er Stram med
    512,40 kr og dyrest Kystnett med 1167,30 kr, begge i Nord-Norge uten mva. 65 av
    de 71 summene er unike; tre par deler sum. Tallene bruker katalogsatsene
    kontrollert 27. oktober 2026, med Føie og Romsdalsnett oppdatert 4. november
    til tariffene fra 1. november, og juli som sesongvalg. Ingen av de to står i
    tabellen, og tellingene og ytterpunktene over er de samme etter oppdateringen.

[^andel]: Energileddets andel av nettleien i samme regnestykke: Modalen Kraftlag
    73,9 %, Havnett 59,7 %, Elvia 49,0 %, BKK 47,1 %, Stram 35,6 %, Vang
    Energiverk 24,4 %, Barents Nett 16,6 %, Vestall 14,5 %, Noranett 14,4 %. 73,9
    delt på 14,4 er 5,1.

[^metoder]: Fri-nettleies navn brukes i `fastledd_metode`:
    `TRE_DØGNMAX_MND` (69 av de 74, og `Egendefinert` bruker den også),
    `OV_TREFASE` (Alut, Netera), `FEM_VEKTET_ÅR` (Fjellnett), `MND_MAX`
    (Sør Aurdal Energi) og `UKJENT` (Tinfos, som ikke publiserer metoden sin,
    og der fri-nettleie har en åpen forespørsel til selskapet). De kjente
    metodene er implementert. For Tinfos brukes tre døgnmaks som en
    uverifisert antakelse, merket med `metode_uverifisert`; det beregnede
    fastleddet inngår også i totalsummene. Detaljene står i
    [beregninger.md](beregninger.md#nettselskap-med-en-annen-metode).

[^alut]: «For husholdning og hytter med etterspurt effekt/- overbelastningsvern
    inntil 3 x 125 A betales 3 500 kr årlig, mens over denne størrelsen betales
    4 500 kr årlig» ([alut.no](https://alut.no/nettleie/)). Alut er i NO4 uten
    mva, så `dso.py` lagrer 292 og 375 kr/mnd. Fri-nettleie koder de samme to satsene
    som terskler 0 og 125, uten å oppgi at enheten er ampere.

[^neteraavtale]: [Neteras prisliste for privatkunder](https://netera.no/nettleie/avtaler/privat/),
    gyldig fra 1. januar 2026, kontrollert 27. oktober 2026. Sesongavtalen er
    oppgitt som et valgfritt alternativ til standardavtalen. Alle prisene på
    privatkundesiden inkluderer mva., forbruksavgift og Enovaavgift.

[^netera]: Prisliste gyldig fra 1. januar 2026
    ([netera.no](https://www.netera.no/nettleie/avtaler/privat/), «Alle priser er
    inkl. mva»): 0-10 A 230 V 2 000 kr/år, 11-63 A 230 V 4 000, 63-125 A 230 V
    8 000, 0-40 A 400 V 4 000, 40-80 A 400 V 8 000. Integrasjonen lagrer 167, 333, 667, 333
    og 667 kr/mnd. Fri-nettleie oppgir de tre første som 1 600, 3 200 og 6 400
    kr/år eks. mva, altså de samme tallene med mva-en tatt ut, og bare
    230 V-radene.

[^fjellnett]: Grunnbeløp 2 000 kr/år og 589 kr per kW per år, begge eks. mva
    ([fjellnett.no](https://www.fjellnett.no/nettleie/nettleiepriser/), priser fra
    1. juli 2026). Siden formulerer metoden som «Gjennomsnittet av de fem høyeste
    effektene, løpende siste 12 mnd, forut for fakturatermin, som blir brukt som
    grunnlag for avregning». Ved kontrollen 9. oktober 2026 hadde fri-nettleie
    samme juli-tariff. Datasettet beskriver den lineære metoden som en
    trinntabell; integrasjonen bruker grunnbeløpet og satsen direkte.

[^soraurdal]: «Fastledd fastsettes på bakgrunn av den timen i måneden du har
    høyest gjennomsnittlig forbruk (månedsmaksimal)», sae.no, kundeinformasjon
    gyldig fra 1. januar 2026. Samme PDF skriver trinnene som «fra [kW] - til og
    med [kW]», og det er hele grunnlaget for at eksakt grensetreff hos dem hører
    til det lavere trinnet. Terskelregelen står i prosa, ikke i et felt. Hos BKK
    går den motsatte vei, og eksakt 5,0 kW koster 415 kr/mnd i stedet for 250.

[^dagtimer]: 2026 har 253 dager som er hverdag og ikke helligdag. Med helgerabatt
    gir det 4 048 timer til dagpris, uten gir det 5 840. De åtte katalogvalgene
    uten helgerabatt er Asker Nett, Glitre Nett, Midtnett, Nettselskapet,
    Norgesnett, Stannum, Tensio TN og Tensio TS (`helg_som_natt: false`),
    kontrollert mot katalogen 9. oktober 2026.

[^helligdager]: `_bevegelige_helligdager` i `const.py` regner skjærtorsdag,
    langfredag, 1. og 2. påskedag, Kristi himmelfartsdag og 1. og 2. pinsedag som
    forskyvninger fra påskedagen, som beregnes med Meeus/Anonymous-algoritmen.
    Påskedag er 5. april 2026, 28. mars 2027 og 16. april 2028. Hvilken ukedag de
    faste helligdagene faller på, avgjør om de er verdt noe: i 2026 faller fire av
    de tolv helligdagene i helgen, og 17. mai er en søndag. I 2027 er 17. mai en
    mandag.

[^bkknatt]: BKKs kunngjøringer om [nettleien fra 1. januar 2026](https://www.bkk.no/nyheter/bkk-reduserer-nettleien-fra-1-januar-2026) og [nattvinduet fra 1. januar 2027](https://www.bkk.no/nyheter/bkk-gjor-natten-lengre-halv-pris-pa-nettleien-fra-20-08).

[^bkkjul]: `helligdager_ekstra: ["12-24", "12-31"]`, verifisert mot BKK-fakturaer
    fra oktober 2025 til april 2026. Begge datoene er torsdager i 2026, altså 32
    timer lavtariff som ingen av de andre valgbare oppføringene har eksplisitt
    kildebekreftelse for i katalogen. Julaften og
    nyttårsaften er ikke helligdager etter helligdagsfredsloven § 2.

[^dager]: Av de 50 selskapene med tidsstyrt energiledd i fri-nettleie oppgir 8
    `dager: [virkedag]` (blant dem BKK, Elvia, Lnett), 6 oppgir `dager: [ukedag]`
    (blant dem Fagne, Jæren Everk), 8 oppgir `dager: [alle]` (blant dem Tensio TN,
    Stannum, Vevig), og 28 oppgir ingen `dager`. Tensio TS hadde `[alle]` i
    tariffen som gjaldt fra januar til juli 2025, og feltet forsvant ved neste
    oppdatering.

[^grunnpris]: Nettselskapet har `grunnpris` 1,6 øre pluss tre unntak: «Høylast
    sommer» 11,6, «Høylast vinter» 12,7 og «Lavlast vinter» 2,7. De Nett har samme
    mønster med `grunnpris` 23,6 og tre unntak. Heuristikken i
    `scripts/sjekk_mot_fri_nettleie.py` sorterer unntak uten `timer` først, slik at
    en sesongpris kan sette grunnlinjen før tidsstyrte unntak legges oppå den.

[^timer]: `timer: 6-21` hos 52 selskap, `timer: 22-5` hos fem. Begge betyr dag
    06-22 og natt 22-06. Dagvinduet følger nettselskapets tariff på datoen
    (`dag_start_time` og `dag_slutt_time` i `dso.py`), med 06-22 fra
    `DAY_RATE_START_HOUR` og `DAY_RATE_END_HOUR` i `const.py` som standard når
    tariffen ikke setter det. Elvenett-kommentaren om
    natt 22-05 ble fjernet 28. juli 2026: fri-nettleie oppgir høylast 6-21 for
    dem, altså dag fra 06 som hos de andre, så det var ingenting å implementere.

[^konvensjon]: Alle radene er samme størrelse regnet ulikt: ren nettleie pluss
    forbruksavgift 7,13 øre pluss Enova 1,00 øre, ganget med 1,25 der det er mva,
    gir tallet selskapet trykker. De seks oppføringene med en kommentar om
    dobbelttrekk er Arva, Alut, Føre, Romsdalsnett, S-Nett og Straumnett.
    Nettselskapet gjør det motsatte og trykker begge kolonner, 130,00 eks. mva og
    162,50 inkl. mva for laveste trinn. Katalogen rundet tidligere dette til
    163, altså 50 øre for høyt. Alle åtte trinn er nå kontrollert mot prislisten
    fra 1. juli 2026 og bevarer publiserte ørebeløp, i likhet med de
    kildeverifiserte oktoberprisene for Etna, Glitre og Norgesnett. Det betyr ikke at alle eldre avrundinger er
    gjennomgått. Fri-nettleie oppgir fastledd i kr/år uten avgifter, så
    sammenligningen må også ta hensyn til omregning og kildens presisjon.

[^soner]: Mva-fritaket følger av merverdiavgiftsloven § 6-6 og gjelder Nordland,
    Troms og Finnmark. Tiltakssonen har i tillegg fritak for forbruksavgift.
    Enova-avgiften på 1,00 øre gjelder overalt, også der alt annet er fritatt. Av
    de 74 oppføringene ligger 56 i standardsonen, 11 i Nord-Norge og 7 i
    tiltakssonen. Sonen flytter mer enn nettleien: strømstøtte-terskelen er 96,25
    øre inkl. mva i sør og 77 øre der det ikke er mva, og Norgespris er 50 øre mot
    40. NO3-bommen står i
    [incident 003](incidents/003-no3-mva-feilklassifisering.md).

[^elvia]: elvia.no oppgav 46,60 øre inkl. alt for dagsatsen fra 1. juli 2026,
    mens fri-nettleie hadde 46,40. Fasiten er Elvias eget
    `tariffblad_1_0_standard-tariff_privat_20260701.pdf`, som sier 46,40, altså
    28,99 øre ren nettleie. Prissiden ble rettet i slutten av juli etter at
    avviket ble meldt fri-nettleie. Nattsatsen 16,99 øre (31,40 inkl. alt) stemte
    hele veien.

[^datoer]: Ikrafttredelsesdatoer for de 73 aktive husholdningstariffene: 1. januar
    2024 (Arva, Kystnett, Tinfos), februar, april, august, september, oktober og
    november 2024, januar, mars, april, juli, august, september, oktober og
    november 2025, 1. januar 2026 (30 selskap), mai, juni og 1. juli 2026 (Elvia,
    Glitre, Linja, Nettselskapet, Tensio TN, Tensio TS). Arvas fil er sist
    oppdatert 22. oktober 2024, og det er riktig: Arva skriver selv på prissiden
    at nettleien står uendret fra 1. januar 2026, og satsene stemmer tall for
    tall (verifisert 13. september 2026). Sesongprisingen står i Arvas andre tabell, den for kunder over 100 000 kWh i
    året.

[^identitet]: `DSO_MIGRATIONS` i `dso.py` mapper `skiakernett` til `vevig`
    (fusjon 1. januar 2025). Rakkestad Energi har identiske satser og trinn som
    Elvia, men står som egen oppføring fordi brukere har valgt den. Norgesnett
    hadde lavere priser enn Glitre Nett fram til oktober 2026. Begges
    offisielle prislister fra 1. oktober viser nå samme husholdningstariff. Noranett, Noranett Andøy og
    Noranett Hadsel har 310, 310 og 270 kr/mnd i laveste trinn. Area Nett har tre
    husholdningsområder med 525, 390 og 358 kr/mnd i laveste trinn (uten mva,
    siden det er tiltakssonen), pluss en fjerde fri-nettleie-fil for fritidsbolig.
    Integrasjonen lagret 250 fram til 28. juli 2026, et tall som ikke fantes i noe område. Glitre Nett og Føie har tre
    GLN-numre hver, Arva har to. Midtnett har to gjeldende tariffer, der
    fritidsbolig betaler omtrent 20 % mer i fastledd enn husholdning på samme
    energiledd. Katalogen støtter nå denne forskjellen gjennom egne trinn per
    boligtype; de publiserte FB22- og HN22-beløpene brukes direkte.

[^kombinasjoner]: Historisk kartlegging 29. juli 2026: Trinnsekvensene var
    24 unike rekker av kW-grenser over de 72
    oppføringene som har trinn, der den vanligste (0-2-5-10-15-20-25-50-75-100)
    dekker 27 selskap og 14 av rekkene har ett selskap hver. Antall trinn spenner
    fra fem hos Havnett til 20 hos Noranett. Sygnir har 1 kW-oppløsning opp til
    10, Noranett går 2-4-6-8-10, og Tensio og Linea har trinn helt til 500 kW. De
    fem energiledd-formene er flat, dag/natt, og tre sesongvarianter med ulike
    månedsgrenser: Nettselskapet bytter 1. mai og 1. november, De Nett og Sør
    Aurdal 1. april og 1. oktober, og Area Nett 1. januar og 1. april.
    Terskelregelen har to verdier i `dso.py`, satt eller ikke satt, selv om
    fri-nettleies skjema også tillater `null`. Aksene ganges som uavhengige fordi
    de er det i datamodellen: enhver `DSOEntry` kan sette enhver kombinasjon.
