# Eksempler for Home Assistant

[Sensoroversikt](sensorer.md) · [Energy Dashboard](sensorer.md#energy-dashboard)

Bytt entitets-ID-ene i eksemplene med ID-ene fra ditt eget oppsett.

## Pris nå

Vis **Strømpris per kWh** med et [flisekort](https://www.home-assistant.io/dashboards/tile/).
Legg til et manuelt kort i dashboardet og lim inn YAML-en.

```yaml
type: tile
entity: sensor.nettleie_bkk_electricity_price_per_kwh
name: Pris nå
```

Med Norgespris under forbrukstaket viser kortet Norgespris pluss gjeldende
energiledd. Med 50 øre/kWh i Norgespris og 46,13 øre/kWh i energiledd blir det
96,13 øre/kWh, vist som 0,96 NOK/kWh med to desimaler.

Med spotpris viser samme sensor spotpris pluss energiledd før strømstøtte.
Vil du ha strømstøtten trukket fra, aktiver og velg **Strømpris per kWh (etter støtte)**.
Begge sensorene utelater kapasitetsleddet og eventuelle påslag fra strømleverandøren.

## Topp-3 effektdager

```yaml
type: entities
title: Topp-3 effektdager
entities:
  - entity: sensor.toppforbruk_1
  - entity: sensor.toppforbruk_2
  - entity: sensor.toppforbruk_3
  - entity: sensor.snitt_toppforbruk
  - entity: sensor.kapasitetstrinn
```

## Kapasitetsvarsel og opphør

Lim inn YAML-en i én automasjon. **Kapasitetsvarsel** bruker terskelen i **Configure** (standard 2,0 kW).

```yaml
alias: Kapasitetsvarsel
triggers:
  - trigger: state
    entity_id: binary_sensor.nettleie_bkk_kapasitetsvarsel
    to: "on"
    id: warning
  - trigger: state
    entity_id: binary_sensor.nettleie_bkk_kapasitetsvarsel
    from: "on"
    to: "off"
    id: cleared
actions:
  - choose:
      - conditions:
          - condition: trigger
            id: warning
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: stromkalkulator_bkk_kapasitet
              title: "Kapasitetsvarsel"
              message: "{{ state_attr('binary_sensor.nettleie_bkk_kapasitetsvarsel', 'margin_kw') }} kW til neste kapasitetstrinn."
      - conditions:
          - condition: trigger
            id: cleared
        sequence:
          - action: persistent_notification.create
            data:
              notification_id: stromkalkulator_bkk_kapasitet
              title: "Kapasitetsvarsel opphørt"
              message: "Kapasitetsvarselet er ikke lenger aktivt."
mode: queued
```

Varselet oppdateres ved `on` → `off`. Bruk ulik `notification_id` for hvert anlegg. I nyere editorer kan du også velge triggeren under **Triggered by**. [Juli-notene](https://www.home-assistant.io/blog/2026/07/01/release-20267/) · [Oktober-notene](https://www.home-assistant.io/blog/2026/10/07/release-202610/)

## Margin som gauge

```yaml
type: gauge
entity: sensor.nettleie_bkk_margin_til_neste_trinn
name: Margin til neste trinn
min: 0
max: 10
needle: true
severity:
  red: 0
  yellow: 1
  green: 2
```

Tilpass fargegrensene til oppsettet ditt. Ved høyeste trinn kan marginen være 0 selv om det ikke finnes et dyrere trinn. [Om målerkortet.](https://www.home-assistant.io/blog/2026/04/01/release-20264/#gauge-card-redesign)

## Måleproblemer på dashboardet

Vis dette kortet mens **Måledata-problem** er på. Trykk på entiteten for å
se attributtet `problemer`; reparasjoner finnes også under Innstillinger.

```yaml
type: conditional
conditions:
  - entity: binary_sensor.nettleie_bkk_maledata_problem
    state: "on"
card:
  type: entities
  title: Sjekk input-sensorene
  entities:
    - entity: binary_sensor.nettleie_bkk_maledata_problem
    - entity: binary_sensor.nettleie_bkk_kapasitetsvarsel
```

[Om synlighetsvilkår i korteditoren.](https://www.home-assistant.io/blog/2026/10/07/release-202610/#show-a-card-only-when-it-matters)
