# Sensors

Sensor names in the tables are shown in Norwegian. The integration uses translated labels where available.

Sensors marked _(optional)_ are disabled by default.

[Energy Dashboard](#energy-dashboard) · [Invoice check (Norwegian)](fakturaer/verifiser-din-faktura.md) · [Examples](dashboard-eksempler.md) · [Norsk](sensorer.md)

## Energy Dashboard

1. Enable **Accumulated electricity cost** (**Akkumulert strømkostnad**) on the **Månedlig forbruk** device.
2. Go to **Settings > Dashboards > Energy** and select **Add grid connection**. Select your electricity meter’s kWh sensor under **Energy imported from grid**, preferably the same cumulative meter reading you use as the energy meter in Strømkalkulator. Older versions of Home Assistant call these **Add consumption** and **Consumed energy**.
3. Select **Use an entity tracking the total costs** and **Accumulated electricity cost**.

If you use **Total price incl. fees** with **Use an entity with current price**, the fixed charge is spread per kWh and the monthly amount can be off. [See the example calculation (Norwegian).](beregninger.md#totalpris)

### Suggested meters

From Home Assistant 2026.12, Energy suggests meters that are not set up yet. Only add your electricity meter. The consumption sensors from Strømkalkulator show the same electricity, so adding one of them as well counts it twice.

If you have selected an energy meter in Strømkalkulator and use the same meter in Energy, the consumption sensors are not suggested. If you still get the suggestions, select the cumulative meter reading in both places. With Tibber Pulse it is called **Last meter consumption**, and on Pow-U its name ends in `_tpi`. In Strømkalkulator, do not select a counter that restarts every hour or every day.

If you change the meter in Energy, it shows the history of the new sensor, which may be shorter than what you have now.

If you do not want to change, or have no such sensor, select **Dismiss** on the suggestions from Strømkalkulator. Do the same for suggested export sensors. The choice is stored per user and can be undone under **Show dismissed meters**.

### Fixed costs

Home Assistant 2027.1 is expected to add **Fixed costs** to Energy. **Accumulated electricity cost** already includes the fixed grid charge. Use either that sensor or the grid charge as a fixed cost, never both.

Your electricity supplier's monthly fee is not included in Strømkalkulator. You can add it with **Use a fixed amount** and **Every month**.

Do not pick a sensor from Strømkalkulator under **Use an entity with the current amount**. Energy reads the amount when the period starts, before the month's capacity charge is known. **Kapasitetstrinn** also has a unit that Energy does not accept.

## Grid tariff (Nettleie)

Main device, named "Nettleie ({grid company})".

### Energy component

| Sensor     | Unit    | Description                                                      |
| ---------- | ------- | ---------------------------------------------------------------- |
| Energiledd | NOK/kWh | What you pay per kWh right now (switches between day/night rate) |
| Tariff     | -       | "dag" (day) or "natt" (night), controls the utility_meter        |

Tariff hours vary by grid company. The night rate can also apply all weekend. [See tariff rules (Norwegian).](beregninger.md#energiledd)

The Tariff sensor shows the rule in the grid company's tariff for today's date. `dag_start_time` and `dag_slutt_time` are the day hours as whole hours, `helg_som_natt` says whether weekends and public holidays are night all day, and `helligdager_ekstra` lists the grid company's own extra holidays on top of the public ones, as `MM-DD`, for example `12-24` and `12-31` at BKK. They only apply when `helg_som_natt` is true. `dag_periode` and `natt_periode` describe the same rule in Norwegian. When the grid company switches tariff from a date, the attributes follow from that date.

When the grid company has a tariff that applies from a date, the Energiledd sensor shows `tariff_gjelder_fra` with the date the current tariff took over, and `neste_tariff` with `gyldig_fra`, `energiledd_dag` and `energiledd_natt` for the next one. The rates in `neste_tariff` include taxes and VAT as they apply from that date. `dag_start_time` and `dag_slutt_time` are the day hours in the new tariff, `fastledd_metode` is its fixed-charge method, and `fastledd` is what the new tariff would charge in NOK per month for this month's power peaks so far, or empty when the amount is unknown. The energy component and the day/night hours for each hour follow the tariff on that hour's date, and the fixed charge follows the tariff for the billing month.

### Capacity

| Sensor                                   | Unit     | Description                                                       |
| ---------------------------------------- | -------- | ----------------------------------------------------------------- |
| Kapasitetstrinn                          | kr/mnd | Fixed monthly cost based on the average of the top-3 power days   |
| Snitt toppforbruk                        | kW       | Average of the top-3, determines the tier                         |
| Toppforbruk #1, #2, #3                   | kW       | The three highest power days this month                           |
| Margin til neste trinn                   | kW       | Distance from the billing demand to the next tier threshold   |
| Kapasitetsvarsel (binary_sensor)         | on/off   | On when the margin is below the threshold, for alerts/automations |
| _(optional)_ Kapasitetstrinn (nummer)    | -        | The tier you're on (1, 2, 3, ...)                                 |
| _(optional)_ Kapasitetstrinn (intervall) | -        | The kW range for your tier (e.g. "2-5 kW")                        |

Toppforbruk #1-3 have the attributes `dato` (YYYY-MM-DD) and `time` (0-23).

**Margin til neste trinn** measures the distance from billing demand to the next tier. It does not measure spare capacity in the current hour. Both `naavarende_trinn_pris` and `neste_trinn_pris` use today's tariff, even if the tariff changed during the month.

**Kapasitetsvarsel** exposes `margin_kw`, `fastledd_metode` and `trinnforskjell_kr_mnd`. The last attribute is the next tier's monthly rate minus the current rate in NOK. It is null when no next tier is known.

### Electricity price

| Sensor                                     | Unit    | Description                                                |
| ------------------------------------------ | ------- | ---------------------------------------------------------- |
| Total strømpris (før støtte)               | NOK/kWh | Spot price + grid tariff, before the subsidy is deducted   |
| Strømpris per kWh                          | NOK/kWh | Norgespris below the consumption cap when active, otherwise spot price before subsidy. Includes the energy component and excludes the capacity charge. |
| _(optional)_ Total strømpris (strømavtale) | NOK/kWh | Using your provider's price instead of the spot price      |

### Diagnostics (taxes)

| Sensor                            | Unit    | Description                                |
| --------------------------------- | ------- | ------------------------------------------ |
| _(optional)_ Energiledd dag       | NOK/kWh | Day rate incl. all taxes and VAT           |
| _(optional)_ Energiledd natt/helg | NOK/kWh | Night/weekend rate incl. all taxes and VAT |
| _(optional)_ Offentlige avgifter  | NOK/kWh | Consumption tax + Enova levy incl. VAT     |
| _(optional)_ Forbruksavgift       | NOK/kWh | Electricity tax incl. VAT                  |
| _(optional)_ Enovaavgift          | NOK/kWh | Enova levy incl. VAT                       |

Consumption tax, Enova levy and VAT are looked up on the date of the consumption, so December consumption uses this year's rates even after next year's have been added. If this year's rates are not in the integration yet, the last verified year is used and the attribute `avgifter_sats_kjent` is `false`. It is on the tax sensors above, on "Månedlig avgifter", "Månedlig nettleie total", "Totalpris inkl. avgifter", "Total strømpris etter støtte" and "Strømpris per kWh (etter støtte)".

## Electricity subsidy (Strømstøtte)

| Sensor                                        | Unit    | Description                                                                                                                                                                          |
| --------------------------------------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Strømstøtte                                   | NOK/kWh | Subsidy per kWh above the threshold for your tax zone |
| Spotpris etter støtte                         | NOK/kWh | Spot price minus the subsidy                                                                                                                                                         |
| Total strømpris etter støtte                  | NOK/kWh | Calculated total: spot price + grid tariff - subsidy                                                                                                                             |
| Totalpris inkl. avgifter                      | NOK/kWh | Price sensor for the Energy Dashboard. Capacity charge spread per kWh (inaccurate with deviating consumption). For a correct total: use [Akkumulert strømkostnad](#energy-dashboard) |
| Strømstøtte aktiv nå (binary_sensor)          | on/off  | On when the spot price is above the threshold                                                                                                                                        |
| Strømstøtte gjenstående kWh                   | kWh     | How much of the monthly subsidy cap remains (residence=5000, holiday home=0)                                                                                                         |
| _(optional)_ Strømpris per kWh (etter støtte) | NOK/kWh | Like "Strømpris per kWh", but with the subsidy deducted                                                                                                                              |

The threshold is looked up on the date of the consumption. For a year whose threshold has not been added yet, the subsidy is calculated with the last verified threshold and the attribute `stromstotte_sats_kjent` is `false`. It is on the subsidy sensors above, except "Strømstøtte aktiv nå" and "Strømstøtte gjenstående kWh", and on "Månedlig strømstøtte" and "Månedlig nettleie total". "Forrige måned nettleie" carries both flags for the month it shows. Norgespris has no such fallback: without an adopted rate the Norgespris amounts are unknown, with `norgespris_sats_kjent` set to `false`.

## Norgespris

| Sensor                           | Unit    | Description                                                                     |
| -------------------------------- | ------- | ------------------------------------------------------------------------------- |
| Total strømpris (norgespris)     | NOK/kWh | What you'd pay with Norgespris: electricity price under the scheme plus grid charges                      |
| Strømpris (Norgespris-ordningen) | NOK/kWh | Norgespris below the consumption cap, spot price above it |
| Prisforskjell (Norgespris)       | NOK/kWh | Positive means your current scheme is cheaper at this price                 |
| Norgespris aktiv nå              | on/off  | On if you have selected Norgespris                                              |

[See Norgespris rates and consumption caps (Norwegian).](beregninger.md#norgespris)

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

| Sensor                               | Unit | Description                                                        |
| ------------------------------------ | ---- | ------------------------------------------------------------------ |
| Månedlig nettleie total              | NOK  | Booked grid charges including public fees, minus subsidy                     |
| Dagens kostnad                       | NOK  | Accumulated cost since midnight                                    |
| Estimert månedskostnad               | NOK  | Forecast for the whole month: booked so far divided by the elapsed share of the month, plus the fixed charge |
| Norgespris besparelse                | NOK  | Accumulated savings/loss vs. the alternative plan                  |
| Norgespris-kompensasjon              | NOK  | Accumulated (norgespris - spot price) x kWh this month             |
| _(optional)_ Månedlig nettleie       | NOK  | Booked energy charge, public fees and fixed charge so far      |
| _(optional)_ Månedlig avgifter       | NOK  | Booked consumption tax + Enova levy incl. VAT                      |
| _(optional)_ Månedlig strømstøtte    | NOK  | Booked subsidy this month                                          |
| _(optional)_ Akkumulert strømkostnad | NOK  | For the Energy Dashboard with correct monthly totals               |

**Norgespris besparelse** is positive when your chosen scheme cost less. The attributes `kwh_uten_pris` and `kwh_delvis_pris` show consumption in intervals with missing and partial spot price coverage respectively.

Attributes on "Akkumulert strømkostnad": `strompris_kr`, `energiledd_kr`, `kapasitetsledd_kr`, `total_kwh`.

Attributes on "Månedlig nettleie total": `nettleie_kr`, `stromstotte_kr`, `forbruk_dag_kwh`, `forbruk_natt_kwh`, `forbruk_total_kwh`, `vektet_snittpris_kr_per_kwh`.

Attributes on "Månedlig nettleie": `energiledd_dag_kr`, `energiledd_natt_kr`, `avgifter_kr`, `kapasitetsledd_kr`. The split follows the invoice: the energy components exclude the public levies, which are listed separately. The four add up to the sensor value.

Attributes on "Månedlig avgifter": `forbruksavgift_kr`, `enovaavgift_kr`, `avgiftssone`. The bookkeeping records the two levies together, so the split is the total distributed by the ratio between the rates. When the consumption tax changes mid-month (New Year and 1 April), the split is an estimate while the total is exact.

All the monthly sensors above read kroner the cost core has booked per settled interval. They do not multiply rates by the month's kilowatt-hours, so they stay correct when a rate or the subsidy changed during the month.

## Previous month (Forrige måned)

Stored at the change of month. Used for invoice verification.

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

Previous-month totals use the rates recorded for that month. Older archives without recorded amounts show **Unknown**. Late readings can update the previous month. [See limitations (Norwegian).](begrensninger.md#prisdekning-og-historiske-kostnader)

## Export (Eksport, solar)

For prosumers. Requires a configured export power sensor. All disabled by default.

| Sensor                                     | Unit | Description                           |
| ------------------------------------------ | ---- | ------------------------------------- |
| _(optional)_ Månedlig eksport kWh          | kWh  | Exported energy this month            |
| _(optional)_ Månedlig eksport inntekt      | NOK  | Revenue (spot price x kWh)            |
| _(optional)_ Månedlig nettokostnad         | NOK  | Consumption cost minus export revenue |
| _(optional)_ Forrige måned eksport kWh     | kWh  | Exported energy last month            |
| _(optional)_ Forrige måned eksport inntekt | NOK  | Export revenue last month             |

Revenue and net cost can show a subtotal when prices are missing. The revenue sensor reports unpriced energy in `kwh_uten_pris`. [See the export calculation (Norwegian).](beregninger.md#eksportinntekt-plusskunder)

## Measurement data watchdog

| Sensor                                   | Unit   | Description                        |
| ---------------------------------------- | ------ | ---------------------------------- |
| Measurement data problem (binary_sensor) | on/off | On when an input sensor has failed |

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

## Examples

[Home Assistant cards and automations (Norwegian).](dashboard-eksempler.md)

## Invoice verification

[Use the previous month's report (Norwegian).](fakturaer/verifiser-din-faktura.md)
