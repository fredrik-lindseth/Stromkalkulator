# Innstillinger

Nettselskap, boligtype og sensorer velger du når du legger til anlegget. Alt kan endres senere under **Settings > Devices & Services > Strømkalkulator > Configure**. Nye innstillinger gjelder så snart du lagrer.

## Anlegg og avtale

| Felt | Hva du velger |
| --- | --- |
| Nettselskap | Selskapet på nettleiefakturaen. Mangler det i listen, velger du **Egendefinert** og legger inn prisene selv. |
| Hovedsikring | Vises når nettselskapet tar betalt etter sikringsstørrelse. Velg raden som står på fakturaen eller i sikringsskapet. |
| Boligtype | **Bolig**, **Fritidsbolig** eller **Fritidsbolig (fast bosted)**. Styrer retten til strømstøtte og [forbrukstaket for Norgespris](beregninger.md#norgespris). |
| Avgiftssone | Bestemmer mva og forbruksavgift. Settes ut fra nettselskapet. Endre den bare hvis boligen ligger i en annen sone. Med **Egendefinert** velger du sonen selv. |
| Norgespris | Når avtalen gjelder fra, eller **Av**. [Se valgene.](beregninger.md#norgespris-fra-2027) |

## Sensorer

Effektmåler og spotpris er påkrevd. Energimåler, strømleverandør og eksport er valgfrie. [Slik velger du sensorer](input-sensorer.md) og [setter mva.-valget for spotprisen](input-sensorer.md#spotpris-og-mva).

## Egne priser

| Felt | Hva du fyller inn |
| --- | --- |
| Energiledd dag og Energiledd natt/helg | Pris i NOK/kWh uten mva og avgifter. La feltene stå tomme for å følge prislisten til nettselskapet. Fyller du inn et tall, må du oppdatere det selv når prisen endres. Med **Egendefinert** må begge fylles ut. |
| Kapasitetstrinn fra prislisten din (valgfritt) | Vises bare med **Egendefinert**. [Slik skriver du trinnene.](begrensninger.md#egendefinert-nettselskap) |

## Varsler

| Felt | Standard | Hva det styrer |
| --- | --- | --- |
| Kapasitetsvarsel-terskel (kW) | 2 kW | **Kapasitetsvarsel** slås på når avstanden til neste trinn er mindre enn dette. |
| Terskel for frossen energimåler (timer) | 3 timer | Du får varsel når energimåleren ikke har økt på så lenge. Velg fra 1 til 48 timer. Sett den høyere på en hytte som står tom. |

## Hvor ofte tallene oppdateres

Strømkalkulator leser sensorene dine hvert minutt og henter ikke noe fra nettet selv. Nye priser kommer derfor når prissensoren oppdateres. Nettleie og avgifter følger med integrasjonen, så hold den oppdatert, særlig rundt nyttår.

## Fjern Strømkalkulator

1. Bruker Energy en sensor fra Strømkalkulator, bytter du den ut først. Fjern også egne kort og automasjoner som bruker sensorene.
2. Gå til **Settings > Devices & Services > Strømkalkulator**. Åpne menyen med tre prikker for anlegget og velg **Delete**. Har du flere anlegg, gjentar du dette for hvert av dem.
3. Åpne Strømkalkulator i **Settings > Marketplace** og velg **Uninstall**. Har du installert manuelt, sletter du mappen `/config/custom_components/stromkalkulator`.
4. Start Home Assistant på nytt.

Målehistorikken blir liggende i filer som begynner med `stromkalkulator_` i `/config/.storage`. Vil du slette dem også, tar du en sikkerhetskopi og stopper Home Assistant først. Skal du beholde et annet anlegg, må du bare slette [filene for det du har fjernet](development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg).

Fjerner du et anlegg og legger det til igjen, starter månedstallene på nytt.
