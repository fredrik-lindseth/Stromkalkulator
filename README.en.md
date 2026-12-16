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

[Norsk](README.md)

**What does one kWh cost right now, including grid charges and taxes?**

A spot price sensor such as Nord Pool supplies the market price. Strømkalkulator uses your local grid tariff to show the cost per kWh including grid charges, taxes and any applicable electricity subsidy or Norgespris adjustment. The fixed monthly charge is shown separately. Supplier markups and subscriptions are extra.

After setup, open **Strøm** in the Home Assistant sidebar. See your estimated monthly grid charges, which hours determine your capacity charge and how the figures compare with your grid invoice.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/oversikt-dark.png">
  <img src="images/strom/oversikt-light.png" alt="The Strøm overview in Home Assistant showing the current price, daily cost, a comparison of subsidised spot pricing and Norgespris, estimated grid charges and last month’s invoice" width="100%">
</picture>

*In this example, grid charges and taxes account for nearly a third of the price per kWh. Figures are based on anonymised readings from July 2026.*

## Getting started

[![Open Strømkalkulator in Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

1. Open Strømkalkulator in **Settings > Marketplace**. Select **Install** and confirm. Restart Home Assistant if prompted. For manual installation, copy `custom_components/stromkalkulator` to `/config/custom_components/` before restarting.
2. Go to **Settings > Devices & Services > Add Integration > Strømkalkulator**. Select your grid company and property type. For the electricity subsidy, select **Off** under **Norgespris**. For Norgespris, choose when your agreement started. [See the Norgespris options (Norwegian).](docs/beregninger.md#norgespris-fra-2027)
3. Select a **power meter** (W) from your electricity meter and a **spot price sensor** (NOK/kWh), such as **Current price** from [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Add an **energy meter** (kWh) for a better invoice comparison. [How to choose sensors (Norwegian).](docs/input-sensorer.md)
4. Open **Strøm** in the sidebar. If you have several properties, select one at the top of the page.

## Using the integration

Select **Vis prisledd** under **Pris nå med nettleie** to see the electricity price, variable grid charge, electricity tax and Enova levy per kWh.

Expand a section to see the corresponding tab. The panel is in Norwegian.

<details>
<summary><strong>Nettleie · What would the next capacity tier cost?</strong></summary>

See which hours determine your capacity charge and how much more the next tier would cost. The margin applies to the monthly calculation. It does not tell you how much power you can switch on right now.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/nettleie-dark.png">
  <img src="images/strom/nettleie-light.png" alt="BKK grid charges broken down by tariff period, taxes and capacity charge, alongside the three peak hours used to determine the tier" width="100%">
</picture>

</details>

<details>
<summary><strong>Fakturakontroll · Does your grid invoice match?</strong></summary>

After the first month ends, [check your grid invoice line by line](docs/fakturaer/verifiser-din-faktura.md) (Norwegian guide). Start with the kWh total. Amounts remain provisional until the readings cover the full month.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/faktura-dark.png">
  <img src="images/strom/faktura-light.png" alt="Consumption and grid charges for June 2026 with the Norgespris adjustment shown separately" width="100%">
</picture>

</details>

<details>
<summary><strong>Subsidised spot pricing or Norgespris · Which cost less?</strong></summary>

The overview shows your estimated electricity subsidy or how much you saved or paid extra with Norgespris. The **Sammenlign** tab compares both options for the same consumption.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/norgespris-dark.png">
  <img src="images/strom/norgespris-light.png" alt="Cost of the same consumption under Norgespris and subsidised spot pricing, with the consumption cap and invoice credit" width="100%">
</picture>

</details>

<details>
<summary><strong>Datakvalitet · Do the readings and prices cover the full month?</strong></summary>

See which sensors supply your consumption and spot price, and how much consumption is missing a price. An hour with data can still have partial readings. The panel flags price gaps once the hour ends and shows the age of a cached spot price when it uses one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/strom/datakvalitet-dark.png">
  <img src="images/strom/datakvalitet-light.png" alt="Meter coverage, consumption without spot prices for July and June, and the status of this year’s rates" width="100%">
</picture>

</details>

<details>
<summary>When are amounts provisional or unknown?</summary>

- Starting mid-month or missing data can prevent the panel from showing a monthly estimate.
- If spot prices are missing, the panel shows a provisional Norgespris adjustment or “Ukjent” (unknown) when there is no basis for a calculation.
- Switching to Norgespris mid-month hides the adjustment for that month. If you [enter the agreement later](docs/beregninger.md), the integration recalculates costs for the current and previous months when hourly records are available.

</details>

Strømkalkulator is designed for households with their own electricity meter. The panel requires read access to all Home Assistant entities.

## Prefer your own dashboard?

- [Show prices, costs and the comparison in one card](docs/dashboard-eksempler.md#strøm-i-hverdagen) (Norwegian).
- [Set up the Energy Dashboard](docs/sensors.en.md#energy-dashboard) with your meter's kWh sensor and **Accumulated electricity cost**.
- [Find all sensors](docs/sensors.en.md) and [browse the documentation](docs/README.md).

## Sources and license

Grid tariffs are cross-checked against [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) by kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See [official sources](docs/domain-rules.md#offisielle-kilder) and [verified invoices](docs/fakturaer/referanse.md) (Norwegian). The integration is MIT-licensed.
