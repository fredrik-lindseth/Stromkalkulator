<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="images/logo-dark.png">
    <img src="images/logo-light.png" alt="Strømkalkulator" width="400">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-Custom-41BDF5.svg" alt="HACS"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/releases"><img src="https://img.shields.io/github/release/fredrik-lindseth/Stromkalkulator.svg" alt="GitHub release"></a>
  <img src="https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=Installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.stromkalkulator.total" alt="Installs">
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/validate.yml/badge.svg" alt="HACS Validation"></a>
  <a href="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml"><img src="https://github.com/fredrik-lindseth/Stromkalkulator/actions/workflows/hassfest.yml/badge.svg" alt="Hassfest"></a>
  <a href="https://codecov.io/gh/fredrik-lindseth/Stromkalkulator"><img src="https://codecov.io/gh/fredrik-lindseth/Stromkalkulator/graph/badge.svg" alt="codecov"></a>
  <a href="SECURITY.md"><img src="https://slsa.dev/images/gh-badge-level1.svg" alt="SLSA 1"></a>
</p>

[Norsk](README.md)

Strømkalkulator shows Norwegian grid charges in Home Assistant. Track monthly consumption and costs, compare spot pricing after the electricity subsidy with Norgespris, and check the previous month against your grid invoice. The integration is for households with their own electricity meter. Supplier markups and subscriptions are separate.

## Getting started

[![Open Strømkalkulator in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

1. Open the integration in HACS, select **Download** and restart Home Assistant. For manual installation, copy `custom_components/stromkalkulator` to `/config/custom_components/` before restarting.
2. Go to **Settings > Devices & Services > Add Integration > Strømkalkulator**. Select your grid company and property type. Choose when Norgespris should apply if you have an agreement. [See the Norgespris options (Norwegian).](docs/beregninger.md#norgespris-fra-2027)
3. Select a **power meter** (W) from your electricity meter and a **spot price sensor** (NOK/kWh), such as **Current price** from [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Add an **energy meter** (kWh) for a better invoice comparison. [How to choose sensors (Norwegian).](docs/input-sensorer.md)

## Using the integration

- [Set up the Energy Dashboard](docs/sensors.en.md#energy-dashboard) with your meter's kWh sensor and **Accumulated electricity cost**.
- [Check your grid invoice](docs/fakturaer/verifiser-din-faktura.md) with the previous month's figures (Norwegian guide).
- [Find all sensors](docs/sensors.en.md) and [browse the documentation](docs/README.md).

## Screenshots

The screenshots from Strømkalkulator 1.8.0 show Home Assistant device pages with BKK as the grid company. The prices and consumption figures are examples from that setup. To display the sensors on your own dashboard, see the [card examples (Norwegian)](docs/dashboard-eksempler.md).

<details>
<summary>Grid charges – energy rate, capacity tier and margin to the next tier</summary>

![BKK grid charges with the daytime tariff active and 2.9 kW left before the next capacity tier](images/nettleie.png)

</details>

<details>
<summary>Electricity subsidy – subsidy per kWh and spot price after subsidy</summary>

![Subsidy per kWh, spot price after subsidy and remaining eligible consumption for the month](images/strømstøtte.png)

</details>

<details>
<summary>Norgespris – price difference compared with the subsidised spot price</summary>

![Price difference per kWh, total price with Norgespris and whether the scheme is active](images/norgespris.png)

</details>

<details>
<summary>Current month – daytime and night/weekend consumption and costs so far</summary>

![Consumption by tariff period, monthly grid charges and electricity subsidy](images/månedlig_forbruk.png)

</details>

<details>
<summary>Previous month – consumption, grid charges and peak demand for checking your invoice</summary>

![Previous month's calculated consumption, grid charges and Norgespris adjustment](images/forrige_måned.png)

</details>

## Sources and license

Grid tariffs are cross-checked against [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) by kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). See [official sources](docs/domain-rules.md#offisielle-kilder) and [verified invoices](docs/fakturaer/referanse.md) (Norwegian). The integration is MIT-licensed.
