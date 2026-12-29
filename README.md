<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="images/logo-dark.png">
    <img src="images/logo-light.png" alt="Strømkalkulator" width="400">
  </picture>
</p>

[![Home Assistant Marketplace](https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5.svg)](https://www.home-assistant.io/integrations/marketplace/)
[![GitHub release](https://img.shields.io/github/release/fredrik-lindseth/Stromkalkulator.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/releases)
![Installs](https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=Installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.stromkalkulator.total)
[![CI](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml/badge.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml)
[![Package validation](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml/badge.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml)
[![Hassfest](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml/badge.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml)
[![codecov](https://codecov.io/gh/fredrik-lindseth/Stromkalkulator/graph/badge.svg)](https://codecov.io/gh/fredrik-lindseth/Stromkalkulator)
[![Byggattestasjon](https://img.shields.io/badge/byggattestasjon-GitHub-41BDF5.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/attestations)

[English](README.en.md)

**Hva koster én kWh akkurat nå, med nettleie og avgifter?**

Spotprisen får du fra for eksempel Nord Pool. Strømkalkulator bruker tariffen til nettselskapet ditt og viser hva én kWh koster akkurat nå med nettleie, avgifter og eventuell strømstøtte eller Norgespris. Fastleddet vises separat. Personlige strømavtaler, påslag og abonnement kommer i tillegg. [Dette inngår i beregningene.](docs/contributing.md#hvilke-bidrag-passer-her)

Etter oppsett finner du **Strøm** i sidemenyen i Home Assistant. Se hva nettleien ligger an til å bli, hvilke timer som bestemmer fastleddet, og om nettleiefakturaen stemmer.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/oversikt-dark.png">
  <img src="images/strom/oversikt-light.png" alt="Strøm i Home Assistant med pris nå, dagens kostnad, sammenligning av strømstøtte og Norgespris, anslått nettleie og forrige måneds faktura">
</picture>

*I dette eksemplet utgjør nettleie og avgifter nesten en tredel av prisen per kWh. Tallene bygger på anonymiserte målinger fra juli 2026.*

<!-- ha-marketplace:exclude-start -->
## Installer

[![Åpne Strømkalkulator i Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

Åpne Strømkalkulator i **Settings > Marketplace**, velg **Install** og bekreft. Før Home Assistant 2026.11 finner du den i HACS. Start Home Assistant på nytt hvis du blir bedt om det.

Ved manuell installasjon kopierer du `custom_components/stromkalkulator` til `/config/custom_components/` og starter Home Assistant på nytt.
<!-- ha-marketplace:exclude-end -->

## Sett opp

1. Gå til **Settings > Devices & Services > Add Integration > Strømkalkulator**. Velg nettselskap og boligtype. Har du strømstøtte, velger du **Av** under **Norgespris**. Har du Norgespris, velger du når avtalen startet. [Se valgene for Norgespris.](docs/beregninger.md#norgespris-fra-2027)
2. Velg en **effektmåler** (W) fra strømmåleren og en **spotpris-sensor** (NOK/kWh), for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Legg gjerne til en **energimåler** (kWh) for bedre fakturakontroll. [Slik velger du sensorer.](docs/input-sensorer.md)
3. Åpne **Strøm** i sidemenyen. Har du flere anlegg, velger du anlegg øverst på siden.

[Se alle innstillingene.](docs/innstillinger.md) [Se hva integrasjonen har tilgang til, og hvordan du sjekker det selv.](SECURITY.md)

Med **Tibber Pulse** velger du **Forbruk siste måler** (**Last meter consumption**) som energimåler. **Akkumulert forbruk** starter på nytt ved midnatt. Mangler målerstanden, kan du la feltet stå tomt og få et anslag fra effektmåleren. [Slik bytter du sensor hvis du får et varsel om målerhopp.](docs/input-sensorer.md#tibber-pulse)

Med den innebygde Nord Pool-integrasjonen skal **Spotpris-sensor leverer priser inkl. mva** stå av. [Sjekk mva. for andre priskilder.](docs/input-sensorer.md#spotpris-og-mva)

## Bruk

Trykk på **Vis prisledd** under **Pris nå med nettleie** for å se hvor mye du betaler for strøm, energiledd, forbruksavgift og Enova-avgift per kWh.

Velg **Vis poster** under **I dag** eller **Hittil i måneden** for å se strøm, energiledd med avgifter og fastledd. Eventuell strømstøtte er trukket fra strømprisen i denne oversikten. På fakturaen får du fradraget på nettleien.

Velg et spørsmål for å se den tilhørende fanen.

<details>
<summary>Nettleie · Hva koster neste kapasitetstrinn?</summary>

Se hvilke timer som bestemmer fastleddet, og hvor mye mer neste trinn vil koste. Avstanden til neste trinn gjelder beregningen for måneden. Den sier ikke hvor mye du kan slå på akkurat nå.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="Nettleie hos BKK fordelt på dag, natt og helg, avgifter og fastledd, med de tre timetoppene som bestemmer trinnet">
</picture>

</details>

<details>
<summary>Fakturakontroll · Stemmer nettleiefakturaen?</summary>

Etter første månedsskifte kan du [sjekke fakturaen post for post](docs/fakturaer/verifiser-din-faktura.md). Start med å sammenligne antall kWh. Beløpene er foreløpige til måleren har dekket hele måneden.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/faktura-dark.png">
  <img src="images/strom/faktura-light.png" alt="Forbruk og beregnet nettleie for juni 2026 med Norgespris som egen fakturapost">
</picture>

</details>

<details>
<summary>Strømstøtte eller Norgespris · Hva lønte seg?</summary>

På oversikten ser du beregnet strømstøtte eller hvor mye du har spart eller betalt ekstra med Norgespris. Under **Sammenlign** ser du hva det samme forbruket ville kostet med begge ordningene.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/norgespris-dark.png">
  <img src="images/strom/norgespris-light.png" alt="Samme forbruk med Norgespris og spotpris etter strømstøtte, med forbrukstak og fradrag på nettleiefakturaen">
</picture>

</details>

<details>
<summary>Datakvalitet · Dekker målingene og prisene hele måneden?</summary>

Se hvilke sensorer som gir forbruk og spotpris. En delvis målt time teller som en time med data. Etter hver avsluttet time ser du hvor mye forbruk som mangler hele eller deler av spotprisen. Gjelder det høyst 0,5 % av månedens forbruk og høyst 5 kWh, vises det bare under Datakvalitet og ved berørte beløp. Mangler spotprisen nå, får du fortsatt et varsel.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Måledekning og forbruk uten spotpris for juli og juni, med status for årets satser">
</picture>

</details>

<details>
<summary>Når er beløpene foreløpige eller ukjente?</summary>

- Starter du midt i måneden eller mangler det data, kan månedsanslaget være skjult.
- Ved manglende spotpris viser panelet et foreløpig delbeløp for Norgespris eller «Ukjent» hvis grunnlaget mangler helt.
- Bytter du til Norgespris midt i en måned, skjules kompensasjonen for den måneden. [Etterregistrerer du avtalen](docs/beregninger.md), regnes kostnadene om for denne og forrige måned når timegrunnlaget finnes.
- Mangler timearkivet etter gjenoppretting, vises berørte beløp som «Ukjent». Se **Innstillinger > Reparasjoner** og [veiledningen for gjenoppretting](docs/development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg).

</details>

Strømkalkulator er laget for husholdninger med egen strømmåler. Panelet viser også tall fra deaktiverte sensorer. Derfor kreves lesetilgang til alle entiteter i Home Assistant. Ved begrenset tilgang ser du en melding om tilgangskravet og ingen anleggsdata. Panelet bruker norsk bokmål, norske kroner og norsk tid.

## Vil du bruke ditt eget dashbord?

- [Vis pris, kostnader og sammenligningen på ett kort](docs/dashboard-eksempler.md#strøm-i-hverdagen).
- [Sett opp Energy Dashboard](docs/sensorer.md#energy-dashboard) med strømmålerens kWh-sensor og **Akkumulert strømkostnad**.
- [Se alle sensorer og veiledninger](docs/README.md), inkludert beregninger, begrensninger og utvikling.

## Fjern Strømkalkulator

Slett anlegget under **Settings > Devices & Services > Strømkalkulator**, og avinstaller deretter i Marketplace. [Se hva som blir liggende igjen.](docs/innstillinger.md#fjern-strømkalkulator)

## Kilder og lisens

Tariffene kryssjekkes mot [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) fra kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Se [offisielle kilder](docs/domain-rules.md#offisielle-kilder) og [fakturaer brukt til verifisering](docs/fakturaer/referanse.md). Integrasjonen har MIT-lisens.
