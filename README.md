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
[![CodeQL](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/codeql.yml/badge.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/fredrik-lindseth/Stromkalkulator/badge)](https://scorecard.dev/viewer/?uri=github.com/fredrik-lindseth/Stromkalkulator)
[![codecov](https://codecov.io/gh/fredrik-lindseth/Stromkalkulator/graph/badge.svg)](https://codecov.io/gh/fredrik-lindseth/Stromkalkulator)
[![Byggattestasjon](https://img.shields.io/badge/byggattestasjon-GitHub-41BDF5.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/attestations)

[English](README.en.md)

**Hva koster én kWh akkurat nå, med nettleie og avgifter?**

Strømkalkulator legger nettleien fra nettselskapet ditt, avgifter og eventuell strømstøtte eller Norgespris til spotprisen, som du henter fra for eksempel Nord Pool. Fastleddet vises for seg. Påslag og abonnement hos strømleverandøren er ikke med. [Dette inngår i beregningene.](docs/contributing.md#hvilke-bidrag-passer-her)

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

1. Gå til **Settings > Devices & Services > Add Integration > Strømkalkulator**. Velg nettselskapet som står på nettleiefakturaen, og boligtype. Har du Norgespris, velger du når avtalen startet. Ellers lar du **Norgespris** stå på **Av**. [Se valgene for Norgespris.](docs/beregninger.md#norgespris-fra-2027)
2. Velg en **effektmåler** (W) fra strømmåleren og en **spotpris-sensor** (NOK/kWh), for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Legg gjerne til en **energimåler** (kWh) for bedre fakturakontroll. Bruker du Nord Pool, Tibber Pulse eller Energy i Home Assistant, kan noen av feltene være fylt ut med forslag. Sjekk at de stemmer. [Slik velger du sensorer.](docs/input-sensorer.md)
3. Åpne **Strøm** i sidemenyen. Flere anlegg bytter du mellom øverst på siden.

[Se alle innstillingene.](docs/innstillinger.md) [Se hva integrasjonen har tilgang til, og hvordan du sjekker det selv.](SECURITY.md)

Med **Tibber Pulse** velger du **Forbruk siste måler** (**Last meter consumption**) som energimåler, ikke **Akkumulert forbruk**, som starter på nytt ved midnatt. [Mer om Tibber Pulse og varsel om målerhopp.](docs/input-sensorer.md#tibber-pulse)

Med den innebygde Nord Pool-integrasjonen skal **Spotpris-sensor leverer priser inkl. mva** stå av. [Sjekk mva. for andre priskilder.](docs/input-sensorer.md#spotpris-og-mva)

## Bruk

**Vis prisledd** under **Pris nå med nettleie** deler prisen per kWh i strøm, energiledd, forbruksavgift og Enova-avgift. **Vis poster** under **I dag** og **Hittil i måneden** gjør det samme med kronene. Der er strømstøtten trukket fra strømprisen, mens fakturaen trekker den fra nettleien.

Hver fane i panelet svarer på et spørsmål:

<details>
<summary>Nettleie · Hva koster neste kapasitetstrinn?</summary>

Se hvilke timer som bestemmer fastleddet, og hvor mye mer neste trinn vil koste. Avstanden til neste trinn gjelder månedens beregning, ikke hvor mye du kan slå på akkurat nå.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="Nettleie hos BKK fordelt på dag, natt og helg, avgifter og fastledd, med de tre timetoppene som bestemmer trinnet">
</picture>

</details>

<details>
<summary>Fakturakontroll · Stemmer nettleiefakturaen?</summary>

Etter første månedsskifte kan du [sjekke fakturaen post for post](docs/fakturaer/verifiser-din-faktura.md). Start med antall kWh. Beløpene er foreløpige til måleren har dekket hele måneden.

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

Se hvilke sensorer som gir forbruk og spotpris, hvor mange timer som har data, og hvor mye forbruk som mangler pris. [Slik håndteres hull i dataene.](docs/input-sensorer.md#når-en-input-dør)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Måledekning og forbruk uten spotpris for juli og juni, med status for årets satser">
</picture>

</details>

<details>
<summary>Når er beløpene foreløpige eller ukjente?</summary>

- Månedsanslaget kan være skjult når du starter midt i måneden eller mangler data.
- Uten spotpris viser panelet et foreløpig delbeløp for Norgespris, eller «Ukjent» hvis grunnlaget mangler helt.
- Bytter du til Norgespris midt i en måned, skjules kompensasjonen for den måneden. [Etterregistrerer du avtalen](docs/beregninger.md#norgespris-fra-2027), regnes denne og forrige måned om når timegrunnlaget finnes.
- Mangler timearkivet etter gjenoppretting, blir berørte beløp «Ukjent». Se **Innstillinger > Reparasjoner** og [veiledningen for gjenoppretting](docs/development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg).

</details>

Strømkalkulator er laget for husholdninger med egen strømmåler. Panelet er på norsk og krever lesetilgang til alle entiteter i Home Assistant, fordi det også viser tall fra deaktiverte sensorer.

## Vil du bruke ditt eget dashbord?

- [Vis pris, kostnader og sammenligningen på ett kort](docs/dashboard-eksempler.md#strøm-i-hverdagen).
- [Sett opp Energy Dashboard](docs/sensorer.md#energy-dashboard) med strømmålerens kWh-sensor og **Akkumulert strømkostnad**.
- [Se alle sensorer og veiledninger](docs/README.md), inkludert beregninger, begrensninger og utvikling.

## Fjern Strømkalkulator

Slett anlegget under **Settings > Devices & Services > Strømkalkulator**, og avinstaller deretter i Marketplace. [Se hva som blir liggende igjen.](docs/innstillinger.md#fjern-strømkalkulator)

## Kilder og lisens

Tariffene kryssjekkes mot [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) fra kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Se [offisielle kilder](docs/domain-rules.md#offisielle-kilder) og [fakturaer brukt til verifisering](docs/fakturaer/referanse.md). Integrasjonen har MIT-lisens.
