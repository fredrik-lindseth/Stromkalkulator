# Kontroller nettleiefakturaen

Du trenger nettleiefakturaen for en måned der Strømkalkulator var i drift hele måneden.

1. Åpne **Innstillinger > Enheter og tjenester > Strømkalkulator** i Home Assistant og velg enheten **Forrige måned**. På engelsk heter menyen **Settings > Devices & Services**.
2. Trykk **Lag fakturaverifiserings-rapport**. Rapporten havner i varslene i Home Assistant og gjelder den siste måneden som er lukket.
3. Åpne varselet og hold rapporten mot fakturaen. Begynn med kWh i **Forbruk**, og gå så til kronene i **Beregnet og faktura**. Øreavvik fra avrunding er normalt.

Stemmer ikke tallene, se [Hvis tallene avviker](#hvis-tallene-avviker). Vil du dele resultatet, se [Bidra med en faktura](bidra-med-faktura.md).

## Rapporten seksjon for seksjon

Alle kronebeløp er inkl. mva.

### Oppsett

Kontroller at nettselskap, periode og **Avtale i måneden** stemmer med fakturaen. Nettselskap, avgiftssone, boligtype og spotprisvalg leses fra oppsettet når du trykker. Har du endret noe av dette etter månedsskiftet, viser rapporten det nye valget.

### Forbruk

Hold dag, natt/helg og totalt i kWh mot forbruket på fakturaens energileddlinjer.

### Effekttopper

Toppene fastleddet bygger på, med dato, time og kW.[^topper] **Effektgrunnlag** er tallet trinnet er slått opp med, og **Trinn** skal være det samme som på fakturaen. Tar nettselskapet betalt etter sikringsstørrelse, står sikringen din her.

### Satser brukt

Hold satsene i øre/kWh mot fakturaen. De er slik de gjaldt ved månedens slutt, og byttet en sats i måneden, kan fakturaen ha to linjer for samme ledd. «Ikke bekreftet for året» betyr at årets sats ikke var lagt inn, og at siste kjente sats er brukt.

### Beregnet og faktura

Fyll inn fakturaens beløp i **Faktura (kr)** og fakturaens sats i **Fakturaens sats**.

| Linje i rapporten | Fakturalinjen |
| --- | --- |
| Energiledd dag | Energiledd dag |
| Energiledd natt/helg | Energiledd natt/helg |
| Forbruksavgift og Enova-avgift | Forbruksavgift og Enova-avgift lagt sammen |
| Fastledd (kapasitetsledd) | Fastledd, kapasitetsledd eller kapasitet |
| Sum nettleie | Nettleien før strømstøtte eller Norgespris |
| Strømstøtte eller Norgespris-kompensasjon | Strømstøtte eller Norgespris |

Er avgiftene bakt inn i energileddet på fakturaen, bruker du beløpene med avgifter for dag og natt, som står rett under tabellen i rapporten. Rapporter for måneder fra før denne delingen fantes, sier fra at du må sammenligne summen av de tre første linjene.

Kronene er bokført time for time, så kWh ganger sats trenger ikke gi akkurat samme beløp.

Byttet nettselskapet tariff midt i måneden, får du en egen tabell med hver tariffperiode. **Trinn** under effekttoppene er da trinnet ved månedens slutt. Fastleddet er delt etter antall dager, men [fakturaen kan gjøre det annerledes](../begrensninger.md#ny-tariff-midt-i-måneden).

Står det tekst i stedet for et beløp, eller i parentes bak navnet på linjen, betyr det:

- «mangler grunnlag»: det fantes ingen målinger eller effekttopper å regne av.
- «ukjent»: et trinn, sikringsvalg eller vedtatt sats manglet, eller måneden ble lukket av en eldre versjon uten bokførte kroner.
- «delbeløp»: spotprisen eller Norgespris-satsen manglet for noen timer. Strømstøtten eller Norgespris-kompensasjonen mangler da kronene for de kWh som står i parentesen.
- «usikkert»: spotprisen manglet i deler av noen timer, så beløpet kan avvike litt.

### Datakvalitet

Her ser du hvor mange av månedens timer som er bokført, og hvor mange kWh som mangler pris eller er avvist. Mangler det timer, kan forbruket og beløpene være for lave. Rapporten for januar viser også grunnlaget for Norgespris-omregningen.

### Konklusjon

Kryss av om alle linjene stemmer, eller skriv hvilke som avviker.

### Kreditering

Deler du rapporten, skriver du hvordan du vil krediteres: fornavn, alias, brukernavn eller anonymt.

## Når rapporten mangler tall

«Det finnes ingen lukket måned å rapportere ennå» betyr at integrasjonen ikke har vært i drift over et månedsskifte, eller at Home Assistant var nede hele forrige måned. Rapporten fylles ut etter neste månedsskifte.

Etter en oppgradering kan den første rapporten gjelde en måned som ble lukket av en eldre versjon. Da kan noen seksjoner si «Ikke arkivert for denne måneden», og tabellene kan vise nuller eller «ukjent». Neste månedsskifte gir en fullstendig rapport.

## Hvis tallene avviker

- **Forbruk**. Kontroller at energimåleren er konfigurert. Se etter målehull i **Datakvalitet** og etter reparasjonsvarsler. Sammenlign med Elhub.
- **Nettleie og avgifter**. Kontroller nettselskap, tariffvariant og avgiftssone mot fakturaen. Se på både satsen og forbruket den er brukt på.
- **Strømstøtte eller Norgespris**. Kontroller at oppsettet gjenspeiler ordningen din, og at spotprissensoren har riktig mva-valg. Endelige spotpriser kan avvike fra prisene Home Assistant hadde ved levering.

## Sammenlign med Elhub

Elhub har timeverdiene nettselskapet fakturerer etter. [Slik laster du dem ned.](bidra-med-faktura.md#timeverdier-fra-elhub) Har Elhub estimert en time, kan fakturaen avvike fra det du har målt selv.

## Del resultatet

[Bidra med fakturaen](bidra-med-faktura.md) eller [meld et avvik](https://github.com/fredrik-lindseth/Stromkalkulator/issues). Se [tidligere verifiseringer](referanse.md), [kjente begrensninger](../begrensninger.md) og [kontroll fra rådata](utviklerkontroll.md).

[^topper]: Overskriften følger metoden til nettselskapet: tre høyeste døgnmakser,
    månedens høyeste time eller fem vektede ukestopper. Metoden står også som
    **Fastledd-metode** under Oppsett.
    [Hvilke nettselskap som bruker hva.](../beregninger.md#nettselskap-med-en-annen-metode)
