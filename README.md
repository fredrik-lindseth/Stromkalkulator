<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="images/logo-dark.png">
    <img src="images/logo-light.png" alt="Strømkalkulator" width="400">
  </picture>
</p>

<p align="center">
  <a href="https://www.home-assistant.io/integrations/marketplace/"><img src="https://img.shields.io/badge/Home%20Assistant-Marketplace-41BDF5.svg" alt="Home Assistant Marketplace"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/releases"><img src="https://img.shields.io/github/release/fredrik-lindseth/Stromkalkulator.svg" alt="GitHub release"></a>
  <img src="https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=Installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.stromkalkulator.total" alt="Installs">
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml/badge.svg" alt="Package validation"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml/badge.svg" alt="Hassfest"></a>
  <a href="https://codecov.io/gh/fredrik-lindseth/Stromkalkulator"><img src="https://codecov.io/gh/fredrik-lindseth/Stromkalkulator/graph/badge.svg" alt="codecov"></a>
  <a href="SECURITY.md"><img src="https://slsa.dev/images/gh-badge-level1.svg" alt="SLSA 1"></a>
</p>

[English](README.en.md)

**Hva koster én kWh akkurat nå, med nettleie og avgifter?**

Spotprisen får du fra for eksempel Nord Pool. Strømkalkulator bruker tariffen til nettselskapet ditt og viser hva én kWh koster akkurat nå med nettleie, avgifter og eventuell strømstøtte eller Norgespris. Fastleddet vises separat. Påslag og abonnement hos strømleverandøren kommer i tillegg.

Etter oppsett finner du **Strøm** i sidemenyen i Home Assistant. Se hva nettleien ligger an til å bli, hvilke timer som bestemmer fastleddet, og om nettleiefakturaen stemmer.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/oversikt-dark.png">
  <img src="images/strom/oversikt-light.png" alt="Strøm i Home Assistant med pris nå, dagens kostnad, sammenligning av strømstøtte og Norgespris, anslått nettleie og forrige måneds faktura" width="100%">
</picture>

*I dette eksemplet utgjør nettleie og avgifter nesten en tredel av prisen per kWh. Tallene bygger på anonymiserte målinger fra juli 2026.*

## Kom i gang

[![Åpne Strømkalkulator i Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

1. Åpne Strømkalkulator i **Settings > Marketplace**. Velg **Install** og bekreft. Start Home Assistant på nytt hvis du blir bedt om det. Ved manuell installasjon kopierer du `custom_components/stromkalkulator` til `/config/custom_components/` før omstart.
2. Gå til **Settings > Devices & Services > Add Integration > Strømkalkulator**. Velg nettselskap og boligtype. Har du strømstøtte, velger du **Av** under **Norgespris**. Har du Norgespris, velger du når avtalen startet. [Se valgene for Norgespris.](docs/beregninger.md#norgespris-fra-2027)
3. Velg en **effektmåler** (W) fra strømmåleren og en **spotpris-sensor** (NOK/kWh), for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Legg gjerne til en **energimåler** (kWh) for bedre fakturakontroll. [Slik velger du sensorer.](docs/input-sensorer.md)
4. Åpne **Strøm** i sidemenyen. Har du flere anlegg, velger du anlegg øverst på siden.

## Bruk

Trykk på **Vis prisledd** under **Pris nå med nettleie** for å se hvor mye du betaler for strøm, energiledd, forbruksavgift og Enova-avgift per kWh.

Velg et spørsmål for å se den tilhørende fanen.

<details>
<summary><strong>Nettleie · Hva koster neste kapasitetstrinn?</strong></summary>

Se hvilke timer som bestemmer fastleddet, og hvor mye mer neste trinn vil koste. Avstanden til neste trinn gjelder beregningen for måneden. Den sier ikke hvor mye du kan slå på akkurat nå.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="Nettleie hos BKK fordelt på dag, natt og helg, avgifter og fastledd, med de tre timetoppene som bestemmer trinnet" width="100%">
</picture>

</details>

<details>
<summary><strong>Fakturakontroll · Stemmer nettleiefakturaen?</strong></summary>

Etter første månedsskifte kan du [sjekke fakturaen post for post](docs/fakturaer/verifiser-din-faktura.md). Start med å sammenligne antall kWh. Beløpene er foreløpige til måleren har dekket hele måneden.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/faktura-dark.png">
  <img src="images/strom/faktura-light.png" alt="Forbruk og beregnet nettleie for juni 2026 med Norgespris som egen fakturapost" width="100%">
</picture>

</details>

<details>
<summary><strong>Strømstøtte eller Norgespris · Hva lønte seg?</strong></summary>

På oversikten ser du beregnet strømstøtte eller hvor mye du har spart eller betalt ekstra med Norgespris. Under **Sammenlign** ser du hva det samme forbruket ville kostet med begge ordningene.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/norgespris-dark.png">
  <img src="images/strom/norgespris-light.png" alt="Samme forbruk med Norgespris og spotpris etter strømstøtte, med forbrukstak og fradrag på nettleiefakturaen" width="100%">
</picture>

</details>

<details>
<summary><strong>Datakvalitet · Dekker målingene og prisene hele måneden?</strong></summary>

Se hvilke sensorer som gir forbruk og spotpris, og hvor mye forbruk som mangler pris. En time kan ha målinger for bare deler av timen. Panelet varsler om prishull når timen er avsluttet, og viser alderen på siste kjente spotpris hvis det bruker den.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Måledekning og forbruk uten spotpris for juli og juni, med status for årets satser" width="100%">
</picture>

</details>

<details>
<summary>Når er beløpene foreløpige eller ukjente?</summary>

- Starter du midt i måneden eller mangler det data, kan månedsanslaget være skjult.
- Ved manglende spotpris viser panelet et foreløpig delbeløp for Norgespris eller «Ukjent» hvis grunnlaget mangler helt.
- Bytter du til Norgespris midt i en måned, skjules kompensasjonen for den måneden. [Etterregistrerer du avtalen](docs/beregninger.md), regnes kostnadene om for denne og forrige måned når timegrunnlaget finnes.

</details>

Strømkalkulator er laget for husholdninger med egen strømmåler. Panelet krever lesetilgang til alle entiteter i Home Assistant.

## Vil du bruke ditt eget dashbord?

- [Vis pris, kostnader og sammenligningen på ett kort](docs/dashboard-eksempler.md#strøm-i-hverdagen).
- [Sett opp Energy Dashboard](docs/sensorer.md#energy-dashboard) med strømmålerens kWh-sensor og **Akkumulert strømkostnad**.
- [Se alle sensorer og veiledninger](docs/README.md), inkludert beregninger, begrensninger og utvikling.

## Kilder og lisens

Tariffene kryssjekkes mot [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) fra kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Se [offisielle kilder](docs/domain-rules.md#offisielle-kilder) og [fakturaer brukt til verifisering](docs/fakturaer/referanse.md). Integrasjonen har MIT-lisens.
