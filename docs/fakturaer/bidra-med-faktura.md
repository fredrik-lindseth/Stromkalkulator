# Bidra med en faktura

Fakturaer fra flere nettselskaper og avgiftssoner gjør det mulig å kontrollere flere tariffer. Du kan bidra uten Home Assistant.

1. Finn nettleiefakturaen og last ned [forbruket fra Elhub](https://minside.elhub.no/metering-points) for samme periode som CSV.
2. Fjern navn, adresse, kunde- og fakturanummer, betalingsinformasjon og målepunkt-ID fra begge filer. La periode, nettselskap, forbruk, satser og relevante beløp stå.
3. Opprett [en sak på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues). Vedlegg kan også sendes privat etter avtale. Har du sammenlignet med integrasjonen, legg ved anonymiserte tall og oppgi måler, HAN-leser og spotpriskilde.

Både strømstøtte og Norgespris er relevante. Se [fakturaene som er verifisert](referanse.md) og [malen for en verifiseringssak](../../.forgejo/issue_template/faktura-verifisering.md).
