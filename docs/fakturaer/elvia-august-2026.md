# Verifiseringsrapport: Elvia-faktura august 2026

Periode: 01.08.2026–01.09.2026, 31 dager og 744 timer. Elvia, NO1, standard avgiftssone, spotpris med strømstøtte. Kontrollert 5. desember 2026.

## Resultat

Nettleien matcher fakturaen. Forbruk, dag/natt-fordeling og de tre effekttoppene treffer til siste wattime når katalogens tariffregel kjøres over Elhubs timeserie, og kapasitetstrinnet blir det samme. De to energileddlinjene avviker med ett øre hver, i hver sin retning.

Strømstøtten er ikke etterregnet. Kontrollen har ikke NO1-priser for august, så fakturaens beløp er brukt som det står.

| Linje | Faktura | Beregnet | Avvik |
| --- | ---: | ---: | ---: |
| Energiledd dag, 354,306 kWh | 164,39 kr | 164,40 kr | +0,01 kr |
| Energiledd natt/helg, 314,279 kWh | 98,69 kr | 98,68 kr | −0,01 kr |
| Kapasitet 2–5 kW | 250,00 kr | 250,00 kr | 0,00 kr |
| **Nettleie før strømstøtte** | **513,08 kr** | **513,08 kr** | **0,00 kr** |
| Strømstøtte | −405,43 kr | ikke beregnet | |
| **Nettleie å betale** | **107,65 kr** | **107,65 kr** | **0,00 kr** |

Alle beløp er inkl. mva. Siste linje bruker fakturaens strømstøtte.

Elvia fakturerer energileddet som én sats med forbruksavgift, Enova-avgift og mva bakt inn. Katalogen lagrer rent energiledd, 28,99 øre/kWh dag og 16,99 øre/kWh natt, og legger avgiftene på i koden. Det gir 46,40 og 31,40 øre/kWh. Fakturaens dagsats er 46,398 øre/kWh med tre desimaler, mens prislisten oppgir to. Det forklarer øret på daglinjen.

## Forbruk og tariffdeling

Elhub-serien «KWH 60 Forbruk» har 744 timer, alle merket «Målt». Elvia regner helg og helligdag som natt. August har ingen helligdager, så delingen følger klokkeslett og ukedag.

| | Faktura | Elhub-serien | Avvik |
| --- | ---: | ---: | ---: |
| Forbruk | 668,585 kWh | 668,585 kWh | 0 Wh |
| Dag | 354,306 kWh | 354,306 kWh | 0 Wh |
| Natt/helg | 314,279 kWh | 314,279 kWh | 0 Wh |

## Kapasitetstrinn

De tre høyeste døgnmaksene i Elhub-serien har samme verdier som fakturaens tre topper. Dag og time er hentet fra Elhub-serien.

| Dag og time i Elhub-serien | Faktura | Elhub-serien |
| --- | ---: | ---: |
| 18.08 kl. 16 | 3,662 kW | 3,662 kW |
| 15.08 kl. 12 | 3,479 kW | 3,479 kW |
| 08.08 kl. 16 | 3,442 kW | 3,442 kW |
| Snitt | 3,528 kW | 3,528 kW |

Snittet gir trinn 2–5 kW til 250 kr/mnd, likt fakturaen. Fjerde høyeste døgn er 3,282 kW (03.08).

## Avgrensning

Rapporten dekker nettleien for én måned hos én kunde. Den sier ikke noe om strømstøtte eller Norgespris hos Elvia, og heller ikke om vintermåneder eller helligdager. Kontrollen bruker fakturaens tall og Elhub-serien direkte, ikke en avspilling gjennom Home Assistant slik [BKK-månedene](referanse.md) har.

Fixturen `tests/fixtures/elvia_august_2026.json` inneholder bare starttid og kWh per time. Kontrollen ligger i `tests/test_faktura_elvia.py`.
