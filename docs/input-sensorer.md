# Velg sensorer

Strømkalkulator leser sensorene hvert minutt. [Se de andre innstillingene.](innstillinger.md)

| Felt i oppsettet | Hva du velger | Godtatte enheter |
| --- | --- | --- |
| Effektmåler (W) | Husets effekt akkurat nå fra AMS/HAN-leseren (OBIS 1.7.0) | `W`, `kW`, `MW` |
| Spotpris-sensor (NOK/kWh) | Gjeldende spotpris, for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/) | `NOK/kWh`, `kr/kWh`, `øre/kWh`, `NOK/MWh`, `øre/MWh` |
| Energimåler-sensor (kWh, valgfri) | Samlet målerstand fra AMS/HAN-leseren (OBIS 1.8.0) | `Wh`, `kWh`, `MWh` |
| Strømleverandør-sensor (valgfri) | Prisen leverandøren rapporterer, for eksempel **Electricity price** fra [Tibber](https://www.home-assistant.io/integrations/tibber/). Brukes til visning. | Samme som spotpris |
| Eksport-effektmåler (W, valgfri) | Effekt levert til nettet (OBIS 2.7.0), for eksempel fra solceller | Samme som effekt |

På Pow-U kan effekt og energi hete `sensor.pow_u_ams_p` og `sensor.pow_u_ams_tpi`. Med Tibber Pulse, ESPHome eller Hjemme Pulse varierer navnene. Se enhet og målerstand under **Innstillinger > Enheter og tjenester**.

## Energimåler

Bruk en kumulativ teller med `state_class` satt til `total_increasing` eller `total`. Den gir målt forbruk fra endringen i målerstanden. Med bare effektmåler estimerer integrasjonen energien. Forbruk gjennom et målehull kan komme med neste avlesning, men fordelingen innenfor hullet blir et anslag. [Slik kontrollerer du fakturaen.](fakturaer/verifiser-din-faktura.md)

Når du velger en annen energisensor, blir første avlesning det nye utgangspunktet. Tidligere månedstall beholdes. Ved vanlig omstart brukes siste avlesning fra samme måler videre. Forbruk fra en nedetid fordeles over timene du var uten måling, også etter flere døgn. [Reglene for målerbytte og avlesninger.](kontrakter/input-og-konfig.md#5-energibaseline)

### Varsel om endret målerstand

Søk opp sensoren fra varselet i **Historikk**. Se på verdiene før og etter tidspunktet i varselet.

- **Målerstanden gikk ned** («The energy meter reading dropped»). Telleren har fortsatt fra en lavere verdi. Det er vanlig ved målerbytte eller nullstilling. Gjentar det seg hver time eller ved midnatt, bør du sjekke at du har valgt samlet målerstand. [Se sensorvalget for Tibber Pulse.](#tibber-pulse)
- **Uvanlig stor økning i målerstanden** («Unusually large increase in the energy meter reading»). Økningen var over 100 kWh og tilsvarte mer enn 500 kW i snitt. Sammenlign avlesningen med selve måleren og sjekk at sensoren viser riktig enhet.

I begge tilfeller kan noe forbruk mangle i månedstallet. Sammenlign antall kWh med fakturaen. Å bekrefte varselet lukker det uten å endre forbruket.

### Tibber Pulse

Velg **Forbruk siste måler** (**Last meter consumption**) i kWh. Den viser hvor mye strøm du har hentet fra nettet siden måleren begynte å telle. Du kan sjekke verdien mot målerstanden på strømmåleren.

**Akkumulert forbruk** (**Accumulated consumption**) viser [forbruket siden midnatt](https://developer.tibber.com/api/reference.md#livemeasurement) og kan gå litt ned ved timeskiftet. **Akkumulert forbruk i inneværende time** (**Accumulated consumption current hour**) starter på nytt hver time. Begge kan gi feil månedsforbruk. Strømkalkulator stopper deg hvis du velger en av disse tellerne fra den innebygde Tibber-integrasjonen.

Har du allerede valgt en av dem, får du et varsel under **Innstillinger > Reparasjoner**. I eldre versjoner kan du få «Et sprang i energimåleren ble forkastet» («A jump in the energy meter was discarded»). Et negativt tall betyr at telleren gikk ned.

1. Gå til **Innstillinger > Enheter og tjenester > Strømkalkulator** og velg **Konfigurer** for riktig anlegg.
2. Velg **Forbruk siste måler** under **Energimåler-sensor (kWh, valgfri)**. Mangler sensoren, kan du tømme feltet for å få et anslag fra effektmåleren. Behold effektmåleren i watt.
3. Lagre. Første avlesning fra den nye måleren blir utgangspunktet for videre målinger. Tidligere forbruk blir stående.

Fra Home Assistant 2027.1 vil et Tibber-oppsett fra før 2026.1 slutte å virke hvis du ikke har logget inn på nytt siden da. Da må Tibber [slettes og legges til igjen](https://github.com/home-assistant/core/pull/199015). Åpne deretter **Konfigurer** i Strømkalkulator og sjekk at feltene fortsatt viser riktige Tibber-sensorer.

## Spotpris og mva

La **Spotpris-sensor leverer priser inkl. mva** stå av med den [innebygde Nord Pool-integrasjonen](https://www.home-assistant.io/integrations/nordpool/). Slå på valget hvis kilden allerede inkluderer mva.

I områder med mva. stopper oppsettet hvis du har valgt en kjent prissensor fra den innebygde Nord Pool-integrasjonen og krysset av for mva. Da kan strømpris, strømstøtte og Norgespris-justering bli feil. Har du allerede denne kombinasjonen, får du et varsel under **Innstillinger > Reparasjoner**. Slå av valget i innstillingene for Strømkalkulator. Det retter nye avlesninger og lar historikken stå.

Ved ulike mva.-valg i samme måned viser **Datakvalitet** når den første prisen med endret behandling ble registrert. Sjekk at begge kildene er riktig konfigurert hvis du har byttet sensor. Sammenligningen og fakturakontrollen tar forbehold om berørte beløp. Ved oppgradering starter sporingen med første nye pris. Eldre mva.-valg kan ikke leses ut av de lagrede beløpene.

Bruker du en malsensor eller en egendefinert Nord Pool-integrasjon, må du selv sjekke om prisen inkluderer mva.

En prissensor uten enhet tolkes som NOK/kWh. Bekreft enheten i reparasjonsvarselet eller rett enheten på sensoren. For en pris i EUR må du først regne om til NOK, for eksempel med en malsensor.

## Når en input dør

**Måledata-problem** og **Innstillinger > Reparasjoner** viser hvilken kilde som svikter. Integrasjonen varsler ved sensorutfall over 30 minutter, ugyldig enhet, utløpt spotpris og energiteller som har stått stille for lenge. Standardgrensen for telleren er tre timer og kan endres under **Configure**, for eksempel på en hytte. Varslene forsvinner når kilden er tilbake. Bruk binary-sensoren i en automasjon hvis du vil ha pushvarsel.

Ved et kort utfall kan prisvisningen bruke siste kjente pris i inntil to timer. Når Strømkalkulator beregner kostnadene for en time, bruker den bare prisene den har lest i den timen. Mangler noen kvarter, brukes snittet av de tilgjengelige kvarterprisene. Mangler alle, vises forbruket uten spotpris under **Datakvalitet**.

Strømkalkulator lagrer den første gyldige prisen i hvert kvarter og eventuelle rettelser i samme kvarter. Hvis energimåleren er forsinket, bevares prisene ved omstart i opptil 24 timer bak den pågående timen. En delvis bokført time ved siste tellerstand beholdes også. Ved lengre utfall kan en omstart gi hull i prisgrunnlaget. Er Home Assistant avslått en hel time, får integrasjonen ingen priser for den timen.

Når spotprisen mangler, fortsetter beregningen av forbruk, nettleie og avgifter der målegrunnlaget finnes. Spotbaserte beløp kan bli ufullstendige. [Se hva som kan gi avvik.](begrensninger.md)
