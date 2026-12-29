# Bidra

## Nettleiepriser

Nettleieprisene samles i [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie), som flere prosjekter bruker. Er en pris feil eller mangler, [meld fra der](https://github.com/kraftsystemet/fri-nettleie/issues) eller send en PR, med lenke til prislisten fra nettselskapet. Strømkalkulator sjekker fri-nettleie hver uke.

Er prisen riktig i fri-nettleie, men feil i Strømkalkulator, [meld fra her](https://github.com/fredrik-lindseth/Stromkalkulator/issues).

Finner du ikke nettselskapet ditt i listen, velg **Egendefinert** og [legg inn satsene selv](begrensninger.md#egendefinert-nettselskap) så lenge.

## Feil, faktura og kode

- [Meld feil](https://github.com/fredrik-lindseth/Stromkalkulator/issues) i beregninger, oppsett eller visning.
- [Del en faktura](fakturaer/bidra-med-faktura.md), så beregningen for nettselskapet ditt kan kontrolleres.
- [Prøv en kodeendring](testlab.md) i en lokal Home Assistant med testdata. Kjør `just test-fast` før du sender en PR. [Sett opp utviklingsmiljøet.](development.md)

## Hvilke bidrag passer her?

Strømkalkulator beregner nettleie, avgifter, strømstøtte og Norgespris. Påslag, abonnement og andre vilkår hos strømleverandøren er ikke med. Det samme gjelder innmatingstariff og plusskundeavtale for solceller.

Vedlikeholder du satsene i koden, se [vedlikehold av satser](satsvedlikehold.md).
