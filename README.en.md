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
[![Build attestation](https://img.shields.io/badge/build%20attestation-GitHub-41BDF5.svg)](https://github.com/fredrik-lindseth/Stromkalkulator/attestations)

[Norsk](README.md)

**What does one kWh cost right now, including grid charges and taxes?**

A spot price sensor such as Nord Pool supplies the market price. Strømkalkulator uses your local grid tariff to show the cost per kWh including grid charges, taxes and any applicable electricity subsidy or Norgespris adjustment. The fixed monthly charge is shown separately. Personal supply contracts, markups and subscription fees are outside these calculations. For exported energy, the spot value excludes grid feed-in tariffs and supplier buyback terms.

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

1. Go to **Settings > Devices & Services > Add Integration > Strømkalkulator**. Select your grid company and property type. For the electricity subsidy, select **Off** under **Norgespris**. For Norgespris, choose when your agreement started. [See the Norgespris options (Norwegian).](docs/beregninger.md#norgespris-fra-2027)
2. Select a **power meter** (W) from your electricity meter and a **spot price sensor** (NOK/kWh), such as **Current price** from [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Add an **energy meter** (kWh) for a better invoice comparison. [How to choose sensors (Norwegian).](docs/input-sensorer.md)
3. Open **Strøm** in the sidebar. If you have several properties, select one at the top of the page.

[See all settings (Norwegian).](docs/innstillinger.md) [See what the integration can access and how to check it yourself (Norwegian).](SECURITY.md)

With **Tibber Pulse**, choose **Last meter consumption** as the energy meter. **Accumulated consumption** resets at midnight. If the meter reading is unavailable, leave the field blank to estimate usage from power. If you see “The energy meter reading dropped” or the older “A jump in the energy meter was discarded”, check your selection under **Settings > Devices & Services > Strømkalkulator > Configure**. [Tibber Pulse troubleshooting (Norwegian).](docs/input-sensorer.md#tibber-pulse)

With the built-in Nord Pool integration, leave **Spot price sensor delivers prices incl. VAT** off. [Check VAT settings for other price sources (Norwegian).](docs/input-sensorer.md#spotpris-og-mva)

## Using the integration

Select **Vis prisledd** under **Pris nå med nettleie** to see the electricity price, variable grid charge, electricity tax and Enova levy per kWh.

Select **Vis poster** under **I dag** (today) or **Hittil i måneden** (month to date) for an itemised total. Any electricity subsidy is deducted from the energy price here. On the invoice it appears as a credit against grid charges.

Expand a section to see the corresponding tab. The panel is in Norwegian.

<details>
<summary>Nettleie · What would the next capacity tier cost?</summary>

See which hours determine your capacity charge and how much more the next tier would cost. The margin applies to the monthly calculation. It does not tell you how much power you can switch on right now.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="BKK grid charges broken down by tariff period, taxes and capacity charge, alongside the three peak hours used to determine the tier">
</picture>

</details>

<details>
<summary>Fakturakontroll · Does your grid invoice match?</summary>

After the first month ends, [check your grid invoice line by line](docs/fakturaer/verifiser-din-faktura.md) (Norwegian guide). Start with the kWh total. Amounts remain provisional until the readings cover the full month.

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

Check which sensors supply consumption and prices. Partially measured hours count as hours with data. After each hour, the panel shows how much consumption lacks full spot price coverage. Gaps affecting at most 0.5% of monthly consumption and at most 5 kWh appear in Datakvalitet and alongside affected amounts. A missing current spot price still triggers a warning.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Meter coverage, consumption without spot prices for July and June, and the status of this year’s rates">
</picture>

</details>

<details>
<summary>When are amounts provisional or unknown?</summary>

- Starting mid-month or missing data can prevent the panel from showing a monthly estimate.
- If spot prices are missing, the panel shows a provisional Norgespris adjustment or “Ukjent” (unknown) when there is no basis for a calculation.
- Switching to Norgespris mid-month hides the adjustment for that month. If you [enter the agreement later](docs/beregninger.md), the integration recalculates costs for the current and previous months when hourly records are available.
- If the hourly archive is missing after a restore, affected amounts appear as “Ukjent” (unknown). Check **Settings > Repairs** and the [restore instructions (Norwegian)](docs/development.md#sikkerhetskopi-og-gjenoppretting-av-ett-anlegg).

</details>

Strømkalkulator is designed for households with their own electricity meter. The panel includes figures from disabled sensors and requires read access to all Home Assistant entities. Users with restricted access see an access message without any site data. The panel uses Norwegian Bokmål, Norwegian kroner and local time in Norway.

## Prefer your own dashboard?

- [Show prices, costs and the comparison in one card](docs/dashboard-eksempler.md#strøm-i-hverdagen) (Norwegian).
- [Set up the Energy Dashboard](docs/sensors.en.md#energy-dashboard) with your meter's kWh sensor and **Accumulated electricity cost**.
- [Find all sensors](docs/sensors.en.md) and [browse the documentation](docs/README.md).

## Removing Strømkalkulator

Delete the entry under **Settings > Devices & Services > Strømkalkulator**, then uninstall it in Marketplace. [See what is left behind (Norwegian).](docs/innstillinger.md#fjern-strømkalkulator)

## Sources and license

Grid tariffs are cross-checked against [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) by kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See [official sources](docs/domain-rules.md#offisielle-kilder) and [verified invoices](docs/fakturaer/referanse.md) (Norwegian). The integration is MIT-licensed.
