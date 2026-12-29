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
[![Build attestation](https://img.shields.io/badge/build%20attestation-GitHub-41BDF5.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/attestations)

[Norsk](README.md)

**What does one kWh cost right now, including grid charges and taxes?**

Strømkalkulator takes the spot price from a source such as Nord Pool and adds your grid company’s charges, taxes and any electricity subsidy or Norgespris adjustment. The fixed monthly charge is shown separately. Markups and subscription fees from your electricity supplier are not included. [What the calculations cover (Norwegian).](docs/contributing.md#hvilke-bidrag-passer-her)

After setup, open **Strøm** in the Home Assistant sidebar. See your estimated monthly grid charges, which hours determine your capacity charge and how the figures compare with your grid invoice.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/oversikt-dark.png">
  <img src="images/strom/oversikt-light.png" alt="The Strøm overview in Home Assistant showing the current price, daily cost, a comparison of subsidised spot pricing and Norgespris, estimated grid charges and last month’s invoice">
</picture>

*In this example, grid charges and taxes account for nearly a third of the price per kWh. Figures are based on anonymised readings from July 2026.*

<!-- ha-marketplace:exclude-start -->
## Installation

[![Open Strømkalkulator in Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

Open Strømkalkulator in **Settings > Marketplace**, select **Install** and confirm. Before Home Assistant 2026.11, you find it in HACS. Restart Home Assistant if prompted.

For manual installation, copy `custom_components/stromkalkulator` to `/config/custom_components/` and restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Setup

1. Go to **Settings > Devices & Services > Add Integration > Strømkalkulator**. Select the grid company named on your grid invoice, and your property type. If you have Norgespris, choose when your agreement started. Otherwise leave **Norgespris** set to **Off**. [See the Norgespris options (Norwegian).](docs/beregninger.md#norgespris-fra-2027)
2. Select a **power meter** (W) from your electricity meter and a **spot price sensor** (NOK/kWh), such as **Current price** from [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Add an **energy meter** (kWh) for a better invoice comparison. If you use Nord Pool, Tibber Pulse or Energy in Home Assistant, some fields may already contain suggestions. Check that they are right. [How to choose sensors (Norwegian).](docs/input-sensorer.md)
3. Open **Strøm** in the sidebar. Switch between properties at the top of the page.

[See all settings (Norwegian).](docs/innstillinger.md) [See what the integration can access and how to check it yourself (Norwegian).](SECURITY.md)

With **Tibber Pulse**, choose **Last meter consumption** as the energy meter, not **Accumulated consumption**, which resets at midnight. [More about Tibber Pulse and meter jump warnings (Norwegian).](docs/input-sensorer.md#tibber-pulse)

With the built-in Nord Pool integration, leave **Spot price sensor delivers prices incl. VAT** off. [Check VAT settings for other price sources (Norwegian).](docs/input-sensorer.md#spotpris-og-mva)

## Using the integration

**Vis prisledd** under **Pris nå med nettleie** splits the price per kWh into electricity, variable grid charge, electricity tax and Enova levy. **Vis poster** under **I dag** (today) and **Hittil i måneden** (month to date) does the same for the amounts in NOK. There the electricity subsidy is deducted from the energy price, while the invoice deducts it from the grid charges.

Each tab in the panel answers a question:

<details>
<summary>Nettleie · What would the next capacity tier cost?</summary>

See which hours determine your capacity charge and how much more the next tier would cost. The margin applies to the monthly calculation, not to how much power you can switch on right now.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="BKK grid charges broken down by tariff period, taxes and capacity charge, alongside the three peak hours used to determine the tier">
</picture>

</details>

<details>
<summary>Fakturakontroll · Does your grid invoice match?</summary>

After the first month ends, [check your grid invoice line by line](docs/fakturaer/verifiser-din-faktura.md) (Norwegian guide). Start with the kWh total. Amounts are provisional until the readings cover the full month.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/faktura-dark.png">
  <img src="images/strom/faktura-light.png" alt="Consumption and grid charges for June 2026 with the Norgespris adjustment shown separately">
</picture>

</details>

<details>
<summary>Subsidised spot pricing or Norgespris · Which cost less?</summary>

The overview shows your estimated electricity subsidy or how much you saved or paid extra with Norgespris. The **Sammenlign** tab compares both options for the same consumption.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/norgespris-dark.png">
  <img src="images/strom/norgespris-light.png" alt="Cost of the same consumption under Norgespris and subsidised spot pricing, with the consumption cap and invoice credit">
</picture>

</details>

<details>
<summary>Datakvalitet · Do the readings and prices cover the full month?</summary>

See which sensors supply consumption and prices, how many hours have data, and how much consumption lacks a price. [How gaps are handled (Norwegian).](docs/input-sensorer.md#når-en-input-dør)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Meter coverage, consumption without spot prices for July and June, and the status of this year’s rates">
</picture>

</details>

<details>
<summary>When are amounts provisional or unknown?</summary>

- The monthly estimate can be hidden if you start mid-month or data is missing.
- Without spot prices, the panel shows a provisional partial Norgespris adjustment, or “Ukjent” (unknown) when there is nothing to calculate from.
- Switching to Norgespris mid-month hides the adjustment for that month. If you [enter the agreement later](docs/beregninger.md#norgespris-fra-2027) (Norwegian), the current and previous months are recalculated when hourly records exist.
- If the hourly archive is missing after a restore, affected amounts become “Ukjent”. Check **Settings > Repairs** and the [restore instructions (Norwegian)](docs/development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg).

</details>

Strømkalkulator is designed for households with their own electricity meter. The panel is in Norwegian and requires read access to all Home Assistant entities, because it also shows figures from disabled sensors.

## Prefer your own dashboard?

- [Show prices, costs and the comparison in one card](docs/dashboard-eksempler.md#strøm-i-hverdagen) (Norwegian).
- [Set up the Energy Dashboard](docs/sensors.en.md#energy-dashboard) with your meter's kWh sensor and **Accumulated electricity cost**.
- [Find all sensors](docs/sensors.en.md) and [browse the documentation](docs/README.md).

## Removing Strømkalkulator

Delete the entry under **Settings > Devices & Services > Strømkalkulator**, then uninstall it in Marketplace. [See what is left behind (Norwegian).](docs/innstillinger.md#fjern-strømkalkulator)

## Sources and license

Grid tariffs are cross-checked against [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) by kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See [official sources](docs/domain-rules.md#offisielle-kilder) and [verified invoices](docs/fakturaer/referanse.md) (Norwegian). The integration is MIT-licensed.
