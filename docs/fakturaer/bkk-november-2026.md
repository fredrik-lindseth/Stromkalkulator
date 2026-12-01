# Verifiseringsrapport: BKK-faktura november 2026

Periode: 01.11.2026–01.12.2026, 30 dager og 720 timer. BKK, NO5, standard avgiftssone og Norgespris. Anonymisert fakturareferanse: 012345690. Kontrollert 1. desember 2026.

## Resultat

Fakturaen matcher til øret når beregningen bruker Elhubs fakturagrunnlag og Nord Pools endelige priser. Satsene i integrasjonen er uendret. Alle timene er målt, HAN-serien har ingen hull, og ingen time er overstyrt. Måneden er den første siden februar med kapasitetstrinn 5–10 kW, og Norgespris-fradraget er det største så langt.

| Linje | Faktura | Beregnet fra fakturagrunnlaget | Avvik |
| --- | ---: | ---: | ---: |
| Energiledd dag, 779,34 kWh | 280,28 kr | 280,27 kr | −0,01 kr |
| Energiledd natt/helg, 703,214 kWh | 92,30 kr | 92,30 kr | 0,00 kr |
| Kapasitet 5–10 kW | 415,00 kr | 415,00 kr | 0,00 kr |
| Forbruksavgift, 1 482,554 kWh | 132,13 kr | 132,13 kr | 0,00 kr |
| Enovaavgift | 18,53 kr | 18,53 kr | 0,00 kr |
| Nettleie | 938,24 kr | 938,23 kr | −0,01 kr |
| Norgespris | −3 371,15 kr | −3 371,14 kr | +0,01 kr |
| Total | −2 432,91 kr | −2 432,91 kr | 0,00 kr |
| Herav mva på nettleien | 187,65 kr | 187,65 kr | 0,00 kr |

Tabellen bruker integrasjonens satser uten mellomavrunding: 0,359625 kr/kWh dag, 0,13125 natt, 0,089125 forbruksavgift og 0,0125 Enova. Fakturaen trykker dagsatsen som 35,963 øre/kWh, og 779,34 kWh × 0,35963 gir 280,274 kr, altså 280,28. Ørediffen i dag-linjen og nettleien kommer av at BKK regner med den avrundede satsen; totalen treffer likevel.

Elhub-kWh × Final-priser gir Norgespris −3 371,144545 kr, altså +0,0055 kr mot fakturaen. Den trykte gjennomsnittssatsen −2,2739 kr/kWh gir −3 371,18 kr og kan ikke brukes som eksakt fasit.

## Forbruk og kapasitet

Elhub dekker alle 720 timer med kvalitet «Målt» og summerer til 1 482,554 kWh, identisk med fakturaen. Dag/natt-fordelingen med BKKs tariffvindu gir 779,340 og 703,214 kWh, også identisk.

| Topp | Faktura og Elhub | HAN |
| --- | ---: | ---: |
| 27.11 kl. 15 | 5,807 kW | 5,823 kW |
| 24.11 kl. 09 | 4,875 kW | 4,864 kW |
| 25.11 kl. 09 | 4,778 kW | 4,770 kW |
| Snitt | 5,153 kW | 5,152 kW |

Snittet gir kapasitetstrinn 5–10 kW og 415 kr. HAN-kolonnen bruker rå timesdelta; verifiseringsskriptets korreksjon for 13 sekunders forsinkelse gir 5,148 kW, fortsatt samme trinn.

Rå HAN-måned er 1 482,560 kWh, 6 Wh over fakturaen. Med 13-sekunderskorreksjonen blir totalen 1 482,557 kWh, dagforbruket 779,354 og nattforbruket 703,203. Avvikene er henholdsvis +3, +14 og −11 Wh.

## Lagrede og endelige spotpriser

HAN-kWh × HA-recorderens priser gir Norgespris −3 367,94 kr, 3,21 kr fra fakturaen. Med endelige priser blir HAN-summen −3 370,55 kr, så omtrent 2,61 kr skyldes prisgrunnlaget og 0,60 kr at HAN fordeler forbruket litt annerledes mellom timene enn Elhub. Med en snittpris rundt 2,8 kr/kWh inkl. mva veier små timeforskyvninger tyngre enn i sommermånedene.

Bare 147 av 720 timer har bit-lik recorder-pris. Seksten døgn har en nesten konstant faktor mellom recorder-pris og endelig pris, mellom 0,9946 og 1,0023, i tråd med tidligere funn om foreløpig valutakurs. [Prisanalysen](../research/priser/norgespris-eksakt-match.md) viser døgnene. Den eksakte fakturakontrollen bruker Elhub og Final; recorder-avviket forblir synlig og skal ikke godkjennes ved å øke toleransen.

## Regresjonsdekning

November inngår i de parametriserte fakturatestene, i `test_coordinator_replay.py` og i `test_replay_hendelser.py`, som mater hele måneden gjennom coordinatoren og sammenligner med uavhengig avregning fra Elhub og Final-priser. Oktober er samtidig lagt til i `test_coordinator_replay.py`, der den manglet.

```bash
python3 scripts/research/verify_invoice_hourly.py --hourly tests/fixtures/bkk_november_2026_hourly.json --faktura november_2026 --shift-seconds 13
just test-unit -k '"november_2026"'
```

Den første kommandoen melder med hensikt avvik: recorderens Norgespris-avvik overskrider grensen, selv om Elhub × Final-kontrollen er grønn. Replay-testene bruker de endelige prisene og skal være grønne.
