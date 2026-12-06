# Bidra med en faktura

Hver faktura fra et nytt nettselskap eller en ny avgiftssone gjør det mulig å kontrollere en tariff til. Fakturaer med strømstøtte og fakturaer med Norgespris er like nyttige. Et bidrag har tre deler, og de to første krever ikke Home Assistant:

1. nettleiefakturaen for én måned
2. timeverdiene fra Elhub for samme måned
3. rapporten fra Strømkalkulator for samme måned, hvis du bruker integrasjonen

Fakturaen og timeverdiene er nok til å kontrollere nettselskapets tariff. Rapporten viser i tillegg om integrasjonen er satt opp og regner likt med fakturaen.

En sak på GitHub kan leses av alle, så sladd før du laster opp.

## Nettleiefakturaen

Sladd i et bilde, ikke i PDF-en. En firkant tegnet i en PDF-leser skjuler bare teksten, som fortsatt ligger i filen og kan kopieres ut.

1. Ta et skjermbilde av hver fakturaside.
2. Tegn over feltene under i et bildeprogram, og lagre som PNG eller JPG.

Dekk til navn, adresse og anleggsadresse, kunde- og fakturanummer, KID og kontonummer, målepunkt-ID, målernummer, og QR-kode og strekkode, siden de inneholder betalingsinformasjon. La periode, nettselskap, forbruk, satser og beløp stå.

Har du tatt bilde av en papirfaktura med mobilen, tar du heller et skjermbilde av bildet og sladder det, siden et mobilbilde kan ha stedsinformasjon lagret i filen.

## Timeverdier fra Elhub

1. Logg inn på [Elhub Min side](https://minside.elhub.no/) med BankID.
2. Åpne målepunktet fakturaen gjelder.
3. Velg fakturamåneden og last ned CSV.
4. Gi filen nytt navn, for eksempel `elhub-2026-11.csv`. Nedlastingen heter `interval-volume-<målepunkt-ID>.csv`, så det opprinnelige navnet inneholder målepunkt-ID-en.

Filen inneholder bare tidspunkt, kWh og om timen er målt eller estimert. Den trenger ingen sladding utover nytt filnavn.

## Rapporten fra Home Assistant

Trykk **Lag fakturaverifiserings-rapport** på enheten **Forrige måned**, som beskrevet i [Kontroller nettleiefakturaen](verifiser-din-faktura.md). Knappen lager rapporten for forrige måned, så den passer bare til fakturaen for den måneden.

Rapporten har ikke navn, adresse, målepunkt-ID eller sensornavn. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Vil du ikke dele det, sletter du tabellen under **Effekttopper** før du sender.

## Send inn

1. Opprett [en ny faktura-verifisering på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues/new?template=faktura-verifisering.md). Du trenger en GitHub-konto.
2. Skriv nettselskap og måned i tittelen.
3. Har du rapporten, limer du den inn der malen sier det og fyller inn fakturaens beløp og satser i tabellen **Beregnet og faktura**.
4. Dra den sladdede fakturaen og CSV-filen inn i tekstfeltet for å legge dem ved, og opprett saken.

Se [fakturaene som er verifisert](referanse.md).
