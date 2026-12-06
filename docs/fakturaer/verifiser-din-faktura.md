# Kontroller nettleiefakturaen

Du trenger nettleiefakturaen for en måned der Strømkalkulator var i drift hele måneden.

1. Åpne **Innstillinger > Enheter og tjenester > Strømkalkulator** i Home Assistant og velg enheten **Forrige måned**. På engelsk heter menyen **Settings > Devices & Services**.
2. Trykk **Lag fakturaverifiserings-rapport**. Rapporten havner i varslene i Home Assistant og gjelder den siste måneden som er lukket.
3. Åpne varselet og hold rapporten mot fakturaen seksjon for seksjon, som beskrevet under.

Vil du dele resultatet, markerer du alt i feltet i varselet, kopierer og limer det inn i en sak. Se [Bidra med en faktura](bidra-med-faktura.md).

## Rapporten seksjon for seksjon

Seksjonene kommer i samme rekkefølge som i rapporten. Alle kronebeløp er inkl. mva.

### Oppsett

Kontroller at nettselskap, periode og avtale stemmer med fakturaen. **Avtale i måneden** sier om du hadde Norgespris, spotpris med strømstøtte, eller byttet i løpet av måneden. **Fastledd-metode** sier hvordan nettselskapet regner fastleddet. Nettselskap, avgiftssone, boligtype og spotprisvalget leses fra oppsettet slik det er når du trykker. Har du endret noe av dette etter månedsskiftet, viser rapporten det nye valget og ikke det som gjaldt i måneden.

### Forbruk

Dag, natt/helg og totalt i kWh. Hold dem mot forbruket på fakturaens energileddlinjer.

### Effekttopper

Toppene fastleddet bygger på, med dato, time og kW. Overskriften følger metoden: tre høyeste døgnmakser, månedens høyeste time eller fem vektede ukestopper. **Effektgrunnlag** er tallet trinnet er slått opp med, og **Trinn** skal være det samme som på fakturaen. Hos nettselskap som tar betalt etter sikringsstørrelse står sikringsraden her i stedet for topper.

### Satser brukt

Satsene i øre/kWh, uten og med mva, slik de gjaldt ved månedens slutt. Hold dem mot satsene på fakturaen. «Ikke bekreftet for året» betyr at årets sats ikke var lagt inn, og at siste kjente sats er brukt. Står det at en sats byttet i måneden, kan fakturaen ha to linjer for samme ledd.

### Beregnet og faktura

Dette er tabellen du fyller ut. Skriv fakturaens beløp i **Faktura (kr)** og fakturaens sats i **Fakturaens sats**.

| Linje i rapporten | Fakturalinjen |
| --- | --- |
| Energiledd dag | Energiledd dag |
| Energiledd natt/helg | Energiledd natt/helg |
| Forbruksavgift og Enova-avgift | Forbruksavgift og Enova-avgift lagt sammen |
| Fastledd (kapasitetsledd) | Fastledd, kapasitetsledd eller kapasitet |
| Sum nettleie | Nettleien før strømstøtte eller Norgespris |
| Strømstøtte eller Norgespris-kompensasjon | Strømstøtte eller Norgespris |

Står forbruksavgiften og Enova-avgiften på egne linjer, legger du dem sammen. Er de bakt inn i energileddet, kan du bare sammenligne summen: de tre første linjene i rapporten til sammen mot fakturaens energiledd dag og natt til sammen.

Kronene er bokført time for time med satsen integrasjonen hadde da. De er ikke regnet ut fra satsene i forrige seksjon, så kWh ganger sats trenger ikke gi akkurat samme beløp.

Byttet nettselskapet tariff midt i måneden, viser rapporten en egen tabell under linjene med hver tariffperiode, grunnlaget, trinnet, satsen og hvor stor del av måneden den gjaldt. Integrasjonen deler fastleddet etter antall dager. Det er en antakelse, og fakturaen kan ha delt det annerledes eller brukt én tariff for hele måneden. **Trinn** under effekttoppene er da trinnet ved månedens slutt.

Står det tekst i stedet for et beløp, eller i parentes bak navnet på linjen, betyr det:

- «mangler grunnlag»: det fantes ingen målinger, eller ingen effekttopper, å regne linjen av.
- «ukjent»: et trinn, sikringsvalg eller vedtatt sats manglet, eller måneden ble lukket av en eldre versjon uten bokførte kroner.
- «delbeløp»: spotprisen eller Norgespris-satsen manglet for noen timer. Strømstøtten eller Norgespris-kompensasjonen mangler da kronene for de kWh som står i parentesen.
- «usikkert»: spotprisen manglet i deler av noen timer, så beløpet kan avvike litt.

### Datakvalitet

Hvor mange timer som er bokført av timene i måneden, kWh uten pris eller med delvis pris, avviste kWh og om avregningen er ufullstendig. Mangler timer, kan forbruket og beløpene være for lave. Rapporten for januar viser også grunnlaget for Norgespris-omregningen i januar.

### Konklusjon

Kryss av om alle linjene stemmer, eller skriv hvilke som avviker. Øreavvik fra avrunding er normalt.

### Kreditering

Skriv hvordan du vil krediteres hvis du deler rapporten: fornavn, alias, brukernavn eller anonymt.

## Når rapporten mangler tall

«Det finnes ingen lukket måned å rapportere ennå» betyr at integrasjonen ikke har vært i drift over et månedsskifte, eller at Home Assistant var nede hele forrige måned. Rapporten fylles ut etter neste månedsskifte.

Første rapport etter en oppgradering kan gjelde en måned som ble lukket av en eldre versjon. Den versjonen lagret ikke hele grunnlaget, så noen seksjoner sier «Ikke arkivert for denne måneden», og tabellene kan vise nuller eller «ukjent». Første fullstendige rapport kommer etter neste månedsskifte.

## Hvis tallene avviker

- **Forbruk**. Kontroller at energimåleren er konfigurert. Se etter målehull i **Datakvalitet** og etter reparasjonsvarsler. Sammenlign med Elhub.
- **Nettleie og avgifter**. Kontroller nettselskap, tariffvariant og avgiftssone mot fakturaen. Se på både satsen og forbruket den er brukt på.
- **Strømstøtte eller Norgespris**. Kontroller at oppsettet gjenspeiler ordningen din, og at spotprissensoren har riktig mva-valg. Endelige spotpriser kan avvike fra prisene Home Assistant hadde ved levering.

## Sammenlign med Elhub

Elhub har timeverdiene nettselskapet fakturerer etter. [Bidra med en faktura](bidra-med-faktura.md#timeverdier-fra-elhub) viser hvordan du laster dem ned. Hvis Elhub har estimert en time, kan fakturagrunnlaget avvike fra det du har målt lokalt.

## Del resultatet

[Bidra med fakturaen](bidra-med-faktura.md) eller [meld et avvik](https://github.com/fredrik-lindseth/Stromkalkulator/issues). Se [tidligere verifiseringer](referanse.md), [kjente begrensninger](../begrensninger.md) og [kontroll fra rådata](utviklerkontroll.md).
