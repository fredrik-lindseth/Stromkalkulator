# Sensors

Sensor names in the tables are shown in Norwegian. The integration uses translated labels where available. Sensors marked _(optional)_ are disabled by default. You can enable them in the device’s entity list.

[Energy Dashboard](#energy-dashboard) · [Invoice check (Norwegian)](fakturaer/verifiser-din-faktura.md) · [Examples](dashboard-eksempler.md) · [Norsk](sensorer.md)

## Energy Dashboard

1. Enable **Accumulated electricity cost** (**Akkumulert strømkostnad**) on the **Månedlig forbruk** device.
2. Go to **Settings > Dashboards > Energy** and select **Add grid connection**. Select your electricity meter’s kWh sensor under **Energy imported from grid**, preferably the same cumulative meter reading you use as the energy meter in Strømkalkulator. Older versions of Home Assistant call these **Add consumption** and **Consumed energy**.
3. Select **Use an entity tracking the total costs** and **Accumulated electricity cost**.

If you select **Use an entity with current price** and **Total price incl. fees** instead, the monthly amount can be off, because the fixed charge is then spread per kWh. [See the example calculation (Norwegian).](beregninger.md#totalpris)

### Suggested meters

From Home Assistant 2026.12, Energy suggests meters that are not set up yet. Only add your electricity meter. The consumption sensors from Strømkalkulator show the same electricity, so adding one of them as well counts it twice.

The suggestions disappear when the same meter is selected as the energy meter in Strømkalkulator and in Energy. Use the cumulative meter reading in both places. With Tibber Pulse it is called **Last meter consumption**, and on Pow-U its name ends in `_tpi`. If you change the meter in Energy, it shows the history of the new sensor, which may be shorter than what you have now.

If you do not want to change, select **Dismiss** on the suggestions from Strømkalkulator, including the export sensors. The choice is stored per user and can be undone under **Show dismissed meters**.

### Fixed costs

Home Assistant 2027.1 is expected to add **Fixed costs** to Energy. **Accumulated electricity cost** already includes the fixed grid charge. Use either that sensor or the grid charge as a fixed cost, never both.

Your electricity supplier's monthly fee is not included. You can add it with **Use a fixed amount** and **Every month**.

Do not pick a sensor from Strømkalkulator under **Use an entity with the current amount**. Energy reads the amount when the period starts, before the month's fixed charge is known.

## Grid tariff (Nettleie)

The device is named "Nettleie ({grid company})".

### Energy component

| Sensor     | Unit    | Description                                                      |
| ---------- | ------- | ---------------------------------------------------------------- |
| Energiledd | NOK/kWh | What you pay per kWh right now (switches between day/night rate) |
| Tariff     | -       | "dag" (day) or "natt" (night), controls the utility_meter        |

Tariff hours vary by grid company. The night rate can also apply all weekend. [See tariff rules (Norwegian).](beregninger.md#energiledd) **Tariff** shows the rule that applies today:

| Attribute                          | Contents                                                                                                                             |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `dag_start_time`, `dag_slutt_time` | The day period in whole hours                                                                                                        |
| `helg_som_natt`                    | Whether weekends and public holidays are night all day                                                                               |
| `helligdager_ekstra`               | The grid company's own extra holidays as `MM-DD`, for example `12-24` and `12-31` at BKK. Only applies when `helg_som_natt` is true. |
| `dag_periode`, `natt_periode`      | The same rule in Norwegian words                                                                                                     |

**Energiledd** has extra attributes when the grid company has seasonal prices or tariffs that apply from a given date:

| Attribute                                    | Contents                                                                                                                                                        |
| -------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sesongprising`, `aktiv_periode`, `perioder` | The seasonal prices and the period that applies now                                                                                                             |
| `tariff_gjelder_fra`                         | The date the current tariff took over                                                                                                                           |
| `neste_tariff`                               | The next tariff: `gyldig_fra`, `energiledd_dag` and `energiledd_natt` incl. taxes and VAT, `dag_start_time`, `dag_slutt_time`, `fastledd_metode` and `fastledd` |

`fastledd` in `neste_tariff` is what the new tariff would charge in NOK per month for this month's power peaks so far. It is empty when the amount is unknown.

To split consumption into day and night with `utility_meter`, use the ready-made package in [`packages/stromkalkulator_utility.yaml`](../packages/stromkalkulator_utility.yaml). Copy it to `/config/packages/`, replace the sensor names, and enable `packages` in `configuration.yaml`.

### Capacity

| Sensor                                   | Unit   | Description                                                       |
| ---------------------------------------- | ------ | ----------------------------------------------------------------- |
| Kapasitetstrinn                          | kr/mnd | Fixed monthly cost based on the average of the top-3 power days   |
| Snitt toppforbruk                        | kW     | Average of the top-3, determines the tier                         |
| Toppforbruk #1, #2, #3                   | kW     | The three highest power days this month                           |
| Margin til neste trinn                   | kW     | Distance from the billing demand to the next tier threshold       |
| Kapasitetsvarsel (binary_sensor)         | on/off | On when the margin is below the threshold, for alerts/automations |
| _(optional)_ Kapasitetstrinn (nummer)    | -      | The tier you're on (1, 2, 3, ...)                                 |
| _(optional)_ Kapasitetstrinn (intervall) | -      | The kW range for your tier (e.g. "2-5 kW")                        |

Toppforbruk #1-3 have the attributes `dato` (YYYY-MM-DD) and `time` (0-23).

**Kapasitetsvarsel** turns on when the margin is below 2.0 kW. You can change the limit under **Configure**. It has the attributes `margin_kw`, `fastledd_metode` and `trinnforskjell_kr_mnd`, which is the next tier minus the current one in NOK per month, or empty when the next tier is unknown. [See a ready-made automation (Norwegian).](dashboard-eksempler.md#kapasitetsvarsel-og-opphør)

**Margin til neste trinn** applies to the monthly calculation. It says nothing about how much more the current hour can take. `naavarende_trinn_pris` and `neste_trinn_pris` use today's tariff, even if the tariff changed during the month.

**Kapasitetstrinn** shows the grid company's method in `fastledd_metode` and the kW value it looks up in `fastledd_grunnlag_kw`. Two attributes appear only when they apply:

| Attribute                   | When                                                               |
| --------------------------- | ------------------------------------------------------------------ |
| `mangler_sikringsstorrelse` | Alut and Netera with no main fuse selected. The sensor is Unknown. |
| `metode_uverifisert`        | Tinfos, which does not publish its method.                         |

[See the different methods (Norwegian).](beregninger.md#nettselskap-med-en-annen-metode)

### Electricity price

| Sensor                                     | Unit    | Description                                                                                                                                                                |
| ------------------------------------------ | ------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Total strømpris (før støtte)               | NOK/kWh | Spot price + grid tariff, before the subsidy is deducted                                                                                                                   |
| Strømpris per kWh                          | NOK/kWh | Spot price before subsidy plus the energy component. If you have Norgespris, it is used below the cap. Excludes the fixed charge. [Card example (Norwegian)](dashboard-eksempler.md#pris-nå) |
| _(optional)_ Total strømpris (strømavtale) | NOK/kWh | Using your provider's price instead of the spot price                                                                                                                      |

### Diagnostics (taxes)

| Sensor                            | Unit    | Description                                |
| --------------------------------- | ------- | ------------------------------------------ |
| _(optional)_ Energiledd dag       | NOK/kWh | Day rate incl. all taxes and VAT           |
| _(optional)_ Energiledd natt/helg | NOK/kWh | Night/weekend rate incl. all taxes and VAT |
| _(optional)_ Offentlige avgifter  | NOK/kWh | Consumption tax + Enova levy incl. VAT     |
| _(optional)_ Forbruksavgift       | NOK/kWh | Electricity tax incl. VAT                  |
| _(optional)_ Enovaavgift          | NOK/kWh | Enova levy incl. VAT                       |

If this year's rates are missing from the integration, the last confirmed year is used and the attribute `avgifter_sats_kjent` is `false`. It is on the tax sensors above, on "Månedlig avgifter", "Månedlig nettleie total", "Totalpris inkl. avgifter", "Total strømpris etter støtte" and "Strømpris per kWh (etter støtte)".

## Electricity subsidy (Strømstøtte)

| Sensor                                        | Unit    | Description                                                                                                                     |
| --------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------- |
| Strømstøtte                                   | NOK/kWh | Subsidy per kWh above the [threshold for your tax zone (Norwegian)](beregninger.md#strømstøtte)                                 |
| Spotpris etter støtte                         | NOK/kWh | Spot price minus the subsidy                                                                                                    |
| Total strømpris etter støtte                  | NOK/kWh | Spot price + grid tariff - subsidy                                                                                              |
| Totalpris inkl. avgifter                      | NOK/kWh | Same figure as above. The fixed charge is spread per kWh, so use [Akkumulert strømkostnad](#energy-dashboard) in Energy instead |
| Strømstøtte aktiv nå (binary_sensor)          | on/off  | On when the spot price is above the threshold                                                                                   |
| Strømstøtte gjenstående                       | kWh     | How much of the monthly subsidy cap remains (residence=5000, holiday home=0)                                                    |
| _(optional)_ Strømpris per kWh (etter støtte) | NOK/kWh | Like "Strømpris per kWh", but with the subsidy deducted                                                                         |

If this year's threshold is missing, the last confirmed one is used and the attribute `stromstotte_sats_kjent` is `false`. It is on the subsidy sensors above, except "Strømstøtte aktiv nå" and "Strømstøtte gjenstående", and on "Månedlig strømstøtte" and "Månedlig nettleie total". "Forrige måned nettleie" has both this flag and `avgifter_sats_kjent`, for the month it shows.

## Norgespris

| Sensor                           | Unit    | Description                                                 |
| -------------------------------- | ------- | ----------------------------------------------------------- |
| Total strømpris (Norgespris)     | NOK/kWh | Electricity price under the scheme plus grid charges        |
| Strømpris (Norgespris-ordningen) | NOK/kWh | Norgespris below the consumption cap, spot price above it   |
| Prisforskjell (Norgespris)       | NOK/kWh | Positive means your current scheme is cheaper at this price |
| Norgespris aktiv nå              | on/off  | On if you have selected Norgespris                          |

Without an adopted rate, the Norgespris amounts are unknown and `norgespris_sats_kjent` is `false`. [See rates and consumption caps (Norwegian).](beregninger.md#norgespris)

## Monthly consumption

Resets automatically at the change of month.

### Consumption

| Sensor                     | Unit | Description                                        |
| -------------------------- | ---- | -------------------------------------------------- |
| Månedlig forbruk dagtariff | kWh  | Consumption on the day tariff this month           |
| Månedlig forbruk natt/helg | kWh  | Consumption on the night/weekend tariff this month |
| Månedlig forbruk totalt    | kWh  | Sum of day and night                               |

Attributes on "Månedlig forbruk totalt": `dag_kwh`, `natt_kwh`, `dag_pct`, `natt_pct`.

The consumption sensors here and under **Forrige måned** have the attribute `source` with the energy meter you selected. Without an energy meter the attribute is missing. [How Energy uses it.](#suggested-meters)

### Costs

| Sensor                               | Unit | Description                                                                                                  |
| ------------------------------------ | ---- | ------------------------------------------------------------------------------------------------------------ |
| Månedlig nettleie total              | NOK  | Booked grid charges including public fees, minus subsidy                                                     |
| Dagens kostnad                       | NOK  | Accumulated cost since midnight                                                                              |
| Estimert månedskostnad               | NOK  | Forecast for the whole month: booked so far divided by the elapsed share of the month, plus the fixed charge |
| Norgespris besparelse                | NOK  | Accumulated savings/loss vs. the alternative plan                                                            |
| Norgespris-kompensasjon              | NOK  | Accumulated (norgespris - spot price) x kWh this month                                                       |
| _(optional)_ Månedlig nettleie       | NOK  | Booked energy charge, public fees and fixed charge so far                                                    |
| _(optional)_ Månedlig avgifter       | NOK  | Booked consumption tax + Enova levy incl. VAT                                                                |
| _(optional)_ Månedlig strømstøtte    | NOK  | Booked subsidy this month                                                                                    |
| _(optional)_ Akkumulert strømkostnad | NOK  | For the Energy Dashboard with correct monthly totals                                                         |

**Norgespris besparelse** is positive when your scheme has been the cheaper one. `kwh_uten_pris` is consumption without a spot price, which may be missing from the comparison, and `kwh_delvis_pris` is consumption where only some of the prices are known. [Show the comparison on your dashboard (Norwegian).](dashboard-eksempler.md#strøm-i-hverdagen)

| Sensor                  | Attributes                                                                                                                                    |
| ----------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Akkumulert strømkostnad | `strompris_kr`, `energiledd_kr`, `kapasitetsledd_kr`, `total_kwh`                                                                             |
| Månedlig nettleie total | `nettleie_kr`, `stromstotte_kr`, `forbruk_dag_kwh`, `forbruk_natt_kwh`, `forbruk_total_kwh`, `vektet_snittpris_kr_per_kwh`                    |
| Månedlig nettleie       | `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr`, `kapasitetsledd_kr`. The energy components exclude public fees.                     |
| Månedlig avgifter       | `forbruksavgift_kr`, `enovaavgift_kr`, `avgiftssone`. If the consumption tax changes mid-month, the total is exact and the split an estimate. |

[How the monthly amounts are calculated (Norwegian).](beregninger.md#månedlige-kostnadssensorer)

## Previous month (Forrige måned)

Stored at the change of month. [Compare the figures with the invoice (Norwegian).](fakturaer/verifiser-din-faktura.md)

| Sensor                                | Unit | Description                                        |
| ------------------------------------- | ---- | -------------------------------------------------- |
| Forrige måned forbruk dagtariff       | kWh  | Day consumption last month                         |
| Forrige måned forbruk natt/helg       | kWh  | Night/weekend consumption last month               |
| Forrige måned forbruk totalt          | kWh  | Total consumption last month                       |
| Forrige måned nettleie                | NOK  | Compare with the invoice                           |
| Forrige måned toppforbruk             | kW   | Average of the top-3, determined the capacity tier |
| Forrige måned Norgespris-kompensasjon | NOK  | Norgespris compensation for the previous month     |

All have a `maaned` attribute (e.g. "januar 2026").

The "Forrige måned nettleie" sensor also has `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr`, `stromstotte_kr`, `kapasitetsledd_kr`, `snitt_topp_3_kw`, `norgespris_differanse_kr` and `bokforte_kroner`.

The "Forrige måned toppforbruk" sensor has `topp_1_dato`, `topp_1_kw`, `topp_1_time`, `topp_2_dato`, `topp_2_kw`, `topp_2_time`, `topp_3_dato`, `topp_3_kw`, `topp_3_time`.

Late readings can update the month, and months from older versions may be **Unknown**. [See limitations (Norwegian).](begrensninger.md#prisdekning-og-historiske-kostnader)

## Export (Eksport, solar)

For households that export electricity and have selected an export power meter.

| Sensor                                    | Unit | Description                           |
| ----------------------------------------- | ---- | ------------------------------------- |
| _(optional)_ Månedlig eksport             | kWh  | Exported energy this month            |
| _(optional)_ Månedlig eksportinntekt      | NOK  | Revenue (spot price x kWh)            |
| _(optional)_ Månedlig nettokostnad        | NOK  | Consumption cost minus export revenue |
| _(optional)_ Forrige måned eksport        | kWh  | Exported energy last month            |
| _(optional)_ Forrige måned eksportinntekt | NOK  | Export revenue last month             |

If prices are missing, revenue and net cost can be partial amounts. `kwh_uten_pris` on the revenue sensor shows how much is left out. [See the export calculation (Norwegian).](beregninger.md#eksportinntekt-plusskunder)

## Measurement data watchdog

| Sensor                           | Unit   | Description                        |
| -------------------------------- | ------ | ---------------------------------- |
| Måledata-problem (binary_sensor) | on/off | On when an input sensor has failed |

See **Settings > Repairs** for the cause and affected sensors. [How to read the alert (Norwegian).](input-sensorer.md#når-en-input-dør)

| Attribute               | Contents                                                         |
| ----------------------- | ---------------------------------------------------------------- |
| `problemer`             | One row per active problem: type, input, entity_id, since, hours |
| `antall_problemer`      | Number of active problems                                        |
| `berorte_inputer`       | The failing roles, e.g. `["energi"]`                             |
| `sist_energi_okning`    | When the energy counter last increased                           |
| `spotpris_gyldig`       | Whether the spot price can be used right now                     |
| `leverandorpris_gyldig` | Whether the provider sensor delivers, `null` if it is not set up |
| `frossen_terskel_timer` | The threshold in effect                                          |
