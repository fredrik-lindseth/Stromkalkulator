# Velg sensorer

Du trenger en effektmåler og en spotpris-sensor. Legg helst til energimåleren også, så regnes nettleien av målt forbruk og ikke av et anslag. [Se de andre innstillingene.](innstillinger.md)

| Felt i oppsettet | Hva du velger | Godtatte enheter |
| --- | --- | --- |
| Effektmåler (W) | Husets effekt akkurat nå fra AMS/HAN-leseren (OBIS 1.7.0) | `W`, `kW`, `MW` |
| Spotpris-sensor (NOK/kWh) | Gjeldende spotpris, for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/) | `NOK/kWh`, `kr/kWh`, `øre/kWh`, `NOK/MWh`, `øre/MWh` |
| Energimåler-sensor (kWh, valgfri) | Samlet målerstand fra AMS/HAN-leseren (OBIS 1.8.0) | `Wh`, `kWh`, `MWh` |
| Strømleverandør-sensor (valgfri) | Prisen leverandøren rapporterer, for eksempel **Electricity price** fra [Tibber](https://www.home-assistant.io/integrations/tibber/). Brukes bare til visning. | Samme som spotpris |
| Eksport-effektmåler (W, valgfri) | Effekt levert til nettet (OBIS 2.7.0), for eksempel fra solceller | Samme som effekt |

## Felt som er fylt ut på forhånd

Når du legger til et anlegg, fyller oppsettet ut sensorene det kjenner igjen i Home Assistant. Det er bare forslag, så sjekk at de gjelder anlegget du setter opp. Du kan bytte eller fjerne dem før du går videre.

| Felt | Hentes fra |
| --- | --- |
| Effektmåler | Effektsensoren for strømnettet i Energy, ellers **Power** fra Tibber Pulse[^energy] |
| Spotpris-sensor | **Current price** i NOK fra den innebygde Nord Pool-integrasjonen[^nordpool] |
| Energimåler-sensor | Måleren for strøm fra nettet i Energy, ellers **Last meter consumption** fra Tibber Pulse |

Et felt står tomt når oppsettet ikke kan vite hva som er riktig:

- Det finnes flere mulige sensorer, for eksempel to målere i Energy eller to hjem i Tibber. Har du flere prisområder i Nord Pool, brukes det du har valgt som pris i Energy.
- Prisen gjelder et annet prisområde enn det nettselskapet er ført opp med. Noen nettselskap dekker flere områder, og da må du velge prisen selv.
- Telleren i Energy nullstilles jevnlig, for eksempel en månedsteller.
- Du har et anlegg fra før. Da foreslås bare spotprisen, siden målerne kan høre til det andre anlegget.

Prisen fra Tibber foreslås ikke som spotpris, fordi den har med mva og opprinnelsesgaranti.[^tibber] En annen pris du har valgt i Energy foreslås heller ikke, for Home Assistant vet ikke hva den inneholder.

## Navn på sensorene

På Pow-U kan effekt og energi hete `sensor.pow_u_ams_p` og `sensor.pow_u_ams_tpi`. Med Tibber Pulse, ESPHome eller Hjemme Pulse varierer navnene.

## Energimåler

Energimåleren må være en teller som bare går oppover, med `state_class` satt til `total_increasing` eller `total`.

Bytter du energisensor, blir første avlesning det nye utgangspunktet, og tidligere månedstall blir stående. Etter en nedetid fordeles forbruket over timene du var uten måling, også når det gjelder flere døgn. Summen er målt, men fordelingen på timer er et anslag. [Reglene for målerbytte og avlesninger.](kontrakter/input-og-konfig.md#5-energibaseline)

### Varsel om endret målerstand

Søk opp sensoren fra varselet i **Historikk**, og se på verdiene før og etter tidspunktet i varselet.

- **Målerstanden gikk ned** («The energy meter reading dropped»). Det er vanlig ved målerbytte eller nullstilling. Gjentar det seg hver time eller ved midnatt, har du trolig ikke valgt samlet målerstand. [Se sensorvalget for Tibber Pulse.](#tibber-pulse)
- **Uvanlig stor økning i målerstanden** («Unusually large increase in the energy meter reading»). Økningen var over 100 kWh og tilsvarte mer enn 500 kW i snitt. Sammenlign med selve måleren og sjekk at sensoren viser riktig enhet.

Noe forbruk kan mangle i månedstallet, så sammenlign antall kWh med fakturaen. Å bekrefte varselet lukker det uten å endre forbruket.

### Tibber Pulse

Velg **Forbruk siste måler** (**Last meter consumption**) i kWh. Verdien skal følge målerstanden på strømmåleren.

**Akkumulert forbruk** (**Accumulated consumption**) viser bare [forbruket siden midnatt](https://developer.tibber.com/api/reference.md#livemeasurement) og kan gå litt ned ved timeskiftet. **Akkumulert forbruk i inneværende time** (**Accumulated consumption current hour**) starter på nytt hver time. Begge kan gi feil månedsforbruk, så oppsettet stopper deg hvis du velger en av dem fra den innebygde Tibber-integrasjonen.

Har du valgt en av dem tidligere, får du et varsel under **Innstillinger > Reparasjoner**. I eldre versjoner heter det «Et sprang i energimåleren ble forkastet» («A jump in the energy meter was discarded»), der et negativt tall betyr at telleren gikk ned. Slik bytter du:

1. Gå til **Innstillinger > Enheter og tjenester > Strømkalkulator** og velg **Konfigurer** for riktig anlegg.
2. Velg **Forbruk siste måler** under **Energimåler-sensor (kWh, valgfri)**. Mangler sensoren, kan du tømme feltet og få et anslag fra effektmåleren. Behold effektmåleren i watt.
3. Lagre. Tidligere forbruk blir stående.

Fra Home Assistant 2027.1 slutter et Tibber-oppsett fra før 2026.1 å virke hvis du ikke har logget inn på nytt siden da. Da må Tibber [slettes og legges til igjen](https://github.com/home-assistant/core/pull/199015). Sjekk etterpå at Strømkalkulator fortsatt peker på riktige Tibber-sensorer.

## Spotpris og mva

La **Spotpris-sensor leverer priser inkl. mva** stå av med den [innebygde Nord Pool-integrasjonen](https://www.home-assistant.io/integrations/nordpool/). Slå valget på hvis kilden allerede har med mva. Med en malsensor eller en egendefinert Nord Pool-integrasjon må du sjekke det selv.

Feil valg gir feil strømpris, strømstøtte og Norgespris-justering. I områder med mva stopper derfor oppsettet hvis du krysser av for mva med en kjent prissensor fra den innebygde integrasjonen. Er det allerede satt opp slik, får du et varsel under **Innstillinger > Reparasjoner**. Slå av valget, så blir nye avlesninger riktige. Historikken endres ikke.

Har måneden priser med ulike mva-valg, viser **Datakvalitet** når den første prisen med endret behandling kom. Sammenligningen og fakturakontrollen tar forbehold om beløpene det gjelder. Priser fra før integrasjonen begynte å spore dette, kan ikke skilles fra hverandre.

En prissensor uten enhet tolkes som NOK/kWh. Bekreft enheten i reparasjonsvarselet, eller rett den på sensoren. Priser i EUR må regnes om til NOK først, for eksempel med en malsensor.

## Når en input dør

**Måledata-problem** slås på, og **Innstillinger > Reparasjoner** viser hvilken kilde som svikter. Du får varsel ved sensorutfall over 30 minutter, ugyldig enhet, utløpt spotpris og energiteller som har stått stille for lenge. Grensen for telleren er tre timer og kan endres under **Configure**, for eksempel på en hytte. Varslene forsvinner når kilden er tilbake. Vil du ha pushvarsel, bruker du **Måledata-problem** i en automasjon.

Uten spotpris regnes forbruk, nettleie og avgifter videre så lenge det finnes måledata, mens spotbaserte beløp kan bli ufullstendige. [Se hva som kan gi avvik.](begrensninger.md)

- **Prisvisningen** kan bruke siste kjente pris i inntil to timer.
- **Kostnaden for en time** bruker bare priser lest i den timen.[^kvarter] Mangler noen kvarter, brukes snittet av resten. Mangler alle, vises forbruket uten spotpris under **Datakvalitet**. Gjelder det høyst 0,5 % av månedens forbruk og høyst 5 kWh, vises det bare der og ved beløpene det gjelder.
- **Ved omstart** beholdes prisene i opptil 24 timer bak den pågående timen hvis energimåleren er forsinket. Er Home Assistant avslått en hel time, finnes det ingen priser for den timen.

[^energy]: Effekt for strømnettet kan ikke velges i Energy i de eldste versjonene integrasjonen støtter.
    Har du oppgitt egne sensorer for import og eksport, brukes importsensoren.
[^nordpool]: Integrasjonen deler prisen fra Nord Pool på 1000 og legger ikke til mva, se
    [kildekoden](https://github.com/home-assistant/core/blob/2026.12.4/homeassistant/components/nordpool/sensor.py).
    Derfor står mva-valget av når denne prisen foreslås.
[^tibber]: Tibber oppgir [`total`](https://developer.tibber.com/api/reference.md#price) som spotpris pluss
    opprinnelsesgaranti og mva. Home Assistant viser denne prisen som **Electricity price**.
[^kvarter]: Den første gyldige prisen i hvert kvarter lagres, sammen med rettelser som
    kommer i samme kvarter.
