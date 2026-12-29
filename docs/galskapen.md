# Galskapen

Alle nettselskapene følger de samme reglene for nettleie, og likevel regner de ulikt. RME lar dem velge om fastleddet skal følge månedens høyeste time, snittet av flere døgnmaks eller hovedsikringen.[^rme] De er også uenige om når natten begynner, hva et energiledd inneholder og når på året prisene endres.

Tallene er fra gjennomgangen 29. juli 2026 der ikke annet står.

## Samme forbruk, ulik nettleie

Eksemplet bruker 5,0 kW i snitt av tre døgnmaks, 600 kWh dag og 400 kWh natt, med satser kontrollert 27. oktober 2026.[^husholdning]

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

Med samme forbruk blir nettleien hos Kystnett 2,28 ganger så høy som hos Stram. Energileddet utgjør 74 % hos Modalen og 14 % hos Noranett.[^andel]

## Fastleddet følger flere forskjellige modeller

De fleste bruker snittet av de tre høyeste døgnmaksene i måneden.[^metoder] Hos Sør Aurdal Energi avgjør månedens høyeste time hele fastleddet.[^soraurdal]

Alut og Netera setter fastleddet etter hovedsikringen. Alut har to satser, over og under 3 x 125 A.[^alut] Netera har fem rader, fordi satsen også avhenger av systemspenningen. En 63 A hovedsikring koster 333 kr/mnd på 230 V og 667 på 400 V.[^netera] Ingen effektsensor kan skille de to, så brukeren må velge raden selv.

Fjellnett har ingen trinn. De tar et grunnbeløp pluss en sats per kW, der kW er snittet av de fem høyeste ukestoppene over løpende tolv måneder. Hver måned vektes:[^fjellnett]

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

## Samme nettselskap, to avtaler

Hos Netera kan kunden også velge avtale for energileddet. Ved siden av standardavtalen har prislisten for 2026 en sesongavtale på 36,3 øre/kWh fra 1. november til 30. april og 33,4 øre/kWh resten av året, inkludert avgifter og mva. Kunden må selv be om den.[^neteraavtale] Integrasjonen [bruker standardavtalen](begrensninger.md#tariffvarianter-og-innmating).

## Hva «natt» betyr

Hos BKK varer natten på hverdager fra kl. 22 til 06 i 2026, og fra kl. 20 til 08 fra 1. januar 2027. Helgen har nattsats hele døgnet.[^bkknatt] Det har også julaften og nyttårsaften, som ikke er helligdager etter loven.[^bkkjul]

Åtte av valgene i katalogen følger samme klokkeslett på hverdager og i helgen i 2026. Det gir 1 792 flere dagpristimer i året enn med helgerabatt.[^dagtimer] Flere går over til dette fra nyttår.

## Forsøket på å standardisere

[fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) samler tariffene i maskinlesbart format, men også der sies det samme på flere måter. Åtte selskap brukte `[virkedag]`, seks `[ukedag]` og åtte `[alle]`. For 29 dag/natt-tariffer var dager utelatt.[^dager] Klokkegrensen sto som `6-21` for dag eller `22-5` for natt,[^timer] og hos Nettselskapet er `grunnpris` laveste nattsats om sommeren, mens de andre satsene ligger i unntak.[^grunnpris]

## Hva prislistene faktisk oppgir

Et energiledd oppgis i øre/kWh, men ikke alle tar med det samme. Disse sju selskapene mener fem forskjellige ting med ordet:[^konvensjon]

| Nettselskap     | Publiserer                              | Deres tall | Ren nettleie |
| --------------- | --------------------------------------- | ---------- | ------------ |
| Elvia           | Inkl. alt                               | 46,40 øre  | 28,99 øre    |
| Lede            | Inkl. alt                               | 24,42 øre  | 11,41 øre    |
| Mellom          | Inkl. mva, eks. forbruksavgift og Enova | 37,21 øre  | 29,77 øre    |
| Straumnett      | Inkl. mva, eks. forbruksavgift og Enova | 26,20 øre  | 20,96 øre    |
| Vang Energiverk | Eks. mva, inkl. forbruksavgift og Enova | 21,13 øre  | 13,00 øre    |
| Alut            | Inkl. Enova, eks. resten                | 13,10 øre  | 12,10 øre    |
| Føre            | Ren nettleie, avgifter separat          | 19,29 øre  | 19,29 øre    |

Avgiftene varierer dessuten med sonen. En ren sats på 29,00 øre blir 30,00 øre i tiltakssonen, 37,13 i Nord-Norge og 46,41 i Sør-Norge. Bindal Kraftnett ligger i NO3, men har mva-fritak fordi kommunen ligger i Nordland.[^soner]

Prislistene kan også ha feil. I juli 2026 viste Elvias nettside 46,60 øre mens tariffbladet oppga 46,40.[^elvia]

## Prisene følger ikke kalenderåret

De 73 aktive husholdningstariffene i fri-nettleie hadde 19 ulike virkningsdatoer, fra januar 2024 til juli 2026.[^datoer] Area Nett hadde i tillegg tre områder med hver sin pris, der laveste trinn kostet 358, 390 og 525 kr/mnd.[^identitet] [Se senere satsendringer.](satsendringer.md)

## Regnestykket

Kartleggingen fant fem fastledd-metoder, 24 trinnsekvenser, to terskelregler ved eksakt grensetreff, fem energiledd-former, to helgeregler, to varianter av ekstra helligdager og tre avgiftssoner. Ganget sammen gir det 14 400 mulige tariffer, og 41 av dem var i bruk.[^kombinasjoner]

Hvilke regler som slår inn i praksis, ser man først på en faktura. [Bidra med en faktura.](fakturaer/bidra-med-faktura.md)

[^rme]: [Nettleie for forbruk](https://www.nve.no/reguleringsmyndigheten/regulering/nettvirksomhet/nettleie/nettleie-for-forbruk/),
    Reguleringsmyndigheten for energi (RME), lest 29. juli 2026. Ordrett:
    «Fastleddet skal differensieres, eller settes, på grunnlag av kundens
    etterspørsel etter effekt [...] Nettselskapene har en viss frihet til å
    bestemme hvordan de vil differensiere.» Snittet av tre døgnmakser kalles
    NVE-modellen i kode og dokumentasjon fordi bransjen gjør det, men det finnes
    altså ingen NVE-anbefalt modell.

[^husholdning]: Regnet med satsene i `dso.py`: `600 × dagsats + 400 × nattsats`
    inkl. forbruksavgift, Enova og mva for selskapets avgiftssone, pluss
    fastleddet for 5,0 kW. Juli avgjør sesongsatsen. Alut, Netera og Fjellnett er
    utelatt fordi de mangler kW-trinn. Stram og Kystnett ligger begge i Nord-Norge
    uten mva.

[^andel]: Energileddets andel av nettleien i samme regnestykke: Modalen Kraftlag
    73,9 %, Havnett 59,7 %, Elvia 49,0 %, BKK 47,1 %, Stram 35,6 %, Vang
    Energiverk 24,4 %, Barents Nett 16,6 %, Vestall 14,5 %, Noranett 14,4 %.

[^metoder]: `fastledd_metode` bruker navnene fra fri-nettleie: `TRE_DØGNMAX_MND`,
    `OV_TREFASE` (Alut, Netera), `FEM_VEKTET_ÅR` (Fjellnett), `MND_MAX`
    (Sør Aurdal Energi) og `UKJENT` (Tinfos, som ikke publiserer metoden sin). For
    Tinfos regnes det med tre døgnmaks som en uverifisert antakelse.
    [Detaljer per metode.](beregninger.md#nettselskap-med-en-annen-metode)

[^alut]: «For husholdning og hytter med etterspurt effekt/- overbelastningsvern
    inntil 3 x 125 A betales 3 500 kr årlig, mens over denne størrelsen betales
    4 500 kr årlig» ([alut.no](https://alut.no/nettleie/)). Alut er i NO4 uten
    mva, så det blir 292 og 375 kr/mnd.

[^neteraavtale]: [Neteras prisliste for privatkunder](https://netera.no/nettleie/avtaler/privat/),
    gyldig fra 1. januar 2026, kontrollert 27. oktober 2026.

[^netera]: Prisliste gyldig fra 1. januar 2026
    ([netera.no](https://www.netera.no/nettleie/avtaler/privat/), «Alle priser er
    inkl. mva»): 0-10 A 230 V 2 000 kr/år, 11-63 A 230 V 4 000, 63-125 A 230 V
    8 000, 0-40 A 400 V 4 000, 40-80 A 400 V 8 000. Det blir 167, 333, 667, 333
    og 667 kr/mnd. Fri-nettleie har bare 230 V-radene, oppgitt uten mva.

[^fjellnett]: Grunnbeløp 2 000 kr/år og 589 kr per kW per år, begge eks. mva
    ([fjellnett.no](https://www.fjellnett.no/nettleie/nettleiepriser/), priser fra
    1. juli 2026). Siden formulerer metoden som «Gjennomsnittet av de fem høyeste
    effektene, løpende siste 12 mnd, forut for fakturatermin, som blir brukt som
    grunnlag for avregning».

[^soraurdal]: «Fastledd fastsettes på bakgrunn av den timen i måneden du har
    høyest gjennomsnittlig forbruk (månedsmaksimal)», sae.no, kundeinformasjon
    gyldig fra 1. januar 2026. Samme PDF skriver trinnene som «fra [kW] - til og
    med [kW]», så eksakt grensetreff hører til det lavere trinnet. Hos BKK er det
    motsatt, og eksakt 5,0 kW koster 415 kr/mnd i stedet for 250.

[^dagtimer]: 2026 har 253 dager som er hverdag og ikke helligdag. Med helgerabatt
    gir det 4 048 timer til dagpris, uten gir det 5 840. De åtte uten helgerabatt i
    2026 er Asker Nett, Glitre Nett, Midtnett, Nettselskapet, Norgesnett, Stannum,
    Tensio TN og Tensio TS, kontrollert mot katalogen 9. oktober 2026.

[^bkknatt]: BKKs kunngjøringer om [nettleien fra 1. januar 2026](https://www.bkk.no/nyheter/bkk-reduserer-nettleien-fra-1-januar-2026) og [nattvinduet fra 1. januar 2027](https://www.bkk.no/nyheter/bkk-gjor-natten-lengre-halv-pris-pa-nettleien-fra-20-08).

[^bkkjul]: Verifisert mot BKK-fakturaer fra oktober 2025 til april 2026. Begge
    datoene er torsdager i 2026, altså 32 timer lavtariff. Dagene er ikke
    helligdager etter helligdagsfredsloven § 2, og ingen andre nettselskap i
    katalogen har kildebekreftelse for dem.

[^dager]: Blant de 50 selskapene med tidsstyrt energiledd brukte BKK, Elvia og Lnett
    `[virkedag]`, Fagne og Jæren Everk `[ukedag]`, og Tensio TN, Stannum og Vevig
    `[alle]`.

[^grunnpris]: Nettselskapet har `grunnpris` 1,6 øre pluss tre unntak: «Høylast
    sommer» 11,6, «Høylast vinter» 12,7 og «Lavlast vinter» 2,7. De Nett har samme
    mønster med `grunnpris` 23,6 og tre unntak.

[^timer]: `timer: 6-21` hos 52 selskap, `timer: 22-5` hos fem. Begge betyr dag
    06-22 og natt 22-06.

[^konvensjon]: Ren nettleie pluss forbruksavgift 7,13 øre pluss Enova 1,00 øre,
    ganget med 1,25 der det er mva, gir tallet selskapet trykker når alt er med.

[^soner]: Mva-fritaket følger av merverdiavgiftsloven § 6-6 og gjelder Nordland,
    Troms og Finnmark. Tiltakssonen har i tillegg fritak for forbruksavgift.
    Enova-avgiften på 1,00 øre gjelder overalt. Sonen avgjør også
    [terskelen for strømstøtte og satsen for Norgespris](beregninger.md#strømstøtte).
    Integrasjonen regnet først uten mva i hele NO3, se
    [incident 003](incidents/003-no3-mva-feilklassifisering.md).

[^elvia]: Fasiten er Elvias eget
    `tariffblad_1_0_standard-tariff_privat_20260701.pdf`, som sier 46,40, altså
    28,99 øre ren nettleie. Prissiden ble rettet i slutten av juli.

[^datoer]: De tidligste er fra 1. januar 2024 (Arva, Kystnett, Tinfos), de fleste
    fra 1. januar 2026 (30 selskap) og de siste fra 1. juli 2026 (Elvia, Glitre,
    Linja, Nettselskapet, Tensio TN, Tensio TS).

[^identitet]: Uten mva, siden området ligger i tiltakssonen. Fra 1. januar 2027 har
    [alle områdene samme tariff](https://www.area.no/om-oss/nyheter/ny-nettleie-fra-1-januar-2027).
    Andre går motsatt vei: Rakkestad Energi har identiske satser og trinn som Elvia,
    og Glitre Nett og Norgesnett fikk samme husholdningstariff fra 1. oktober 2026.

[^kombinasjoner]: Trinnsekvensene var 24 unike rekker av kW-grenser. Den vanligste
    (0-2-5-10-15-20-25-50-75-100) dekket 27 selskap, og 14 av rekkene hadde ett
    selskap hver. Antall trinn spente fra fem hos Havnett til 20 hos Noranett. De
    fem energiledd-formene var flat, dag/natt og tre sesongvarianter:
    Nettselskapet byttet 1. mai og 1. november, De Nett og Sør Aurdal 1. april og
    1. oktober, og Area Nett 1. januar og 1. april.
