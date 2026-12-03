# Kontroller nettleiefakturaen

1. Åpne **Strømkalkulator > Forrige måned** under **Settings > Devices & Services**.
2. Trykk **Lag fakturaverifiserings-rapport** og åpne rapporten i Home Assistants varsler.
3. Sammenlign forbruk, energiledd, kapasitetsledd, avgifter og eventuell strømstøtte eller Norgespris med nettleiefakturaen for samme periode.

Klikk på sensorene i **Forrige måned** for detaljer, som døgnmaks og forbruk per tariffperiode.

## Hvis tallene avviker

- **Forbruk**. Kontroller at energimåleren er konfigurert. Se etter målehull eller reparasjonsvarsler. Sammenlign med Elhub ved behov.
- **Nettleie og avgifter**. Kontroller nettselskap, tariffvariant og avgiftssone mot fakturaen. Se på både satsen og forbruket den er brukt på.
- **Strømstøtte eller Norgespris**. Kontroller at oppsettet gjenspeiler ordningen din, og at spotprissensoren har riktig mva-valg. Endelige spotpriser kan avvike fra prisene Home Assistant hadde ved levering.

## Sammenlign med Elhub

Åpne målepunktet ditt hos [Elhub](https://minside.elhub.no/metering-points) og last ned CSV for fakturaperioden. Sammenlign forbruket fra Elhub med fakturaen og Home Assistant. Hvis Elhub har estimert et intervall, kan nettselskapets fakturagrunnlag avvike fra det du har målt lokalt.

## Del resultatet

[Bidra med en anonymisert faktura](bidra-med-faktura.md) eller [meld et avvik](https://github.com/fredrik-lindseth/Stromkalkulator/issues) med fakturatall, beregnede tall, nettselskap og måleroppsett. Se [tidligere verifiseringer](referanse.md), [kjente begrensninger](../begrensninger.md) og [kontroll fra rådata](utviklerkontroll.md).
