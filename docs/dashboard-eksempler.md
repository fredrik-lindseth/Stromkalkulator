# Eksempler for Home Assistant

[Sensoroversikt](sensorer.md) · [Energy Dashboard](sensorer.md#energy-dashboard)

Legg til et manuelt kort på dashbordet, lim inn YAML-en og bytt entitets-ID-ene med dine egne. Kortene bruker bare innebygde funksjoner.

## Strøm i hverdagen

Aktiver **Strømpris per kWh (etter støtte)** under **Strømstøtte** først. De andre
sensorene er på som standard. Prisen nå er med energiledd, og dagens kostnad har
også med en andel av fastleddet. Leverandørens påslag og abonnement kommer i tillegg.

```yaml
type: vertical-stack
cards:
  - type: entities
    title: Strøm og nettleie
    entities:
      - entity: sensor.stromstotte_electricity_price_per_kwh_after_subsidy
        name: Pris nå uten fastledd
      - entity: sensor.manedlig_forbruk_today_s_cost
        name: Strøm og nettleie i dag
      - entity: sensor.manedlig_forbruk_monthly_grid_tariff_total
        name: Nettleie hittil i måneden etter strømstøtte
      - entity: sensor.manedlig_forbruk_estimated_monthly_cost
        name: Anslått nettleie for hele måneden
  - type: markdown
    title: Norgespris eller spotpris?
    content: >-
      {% set sensor = 'sensor.manedlig_forbruk_norgespris_savings' %}
      {% set belop = states(sensor) | float(none) %}
      {% set kwh = states('sensor.manedlig_forbruk_monthly_consumption_total') | float(none) %}
      {% set uten = state_attr(sensor, 'kwh_uten_pris') %}
      {% set delvis = state_attr(sensor, 'kwh_delvis_pris') %}
      {% if belop is none or kwh is none %}
        Sammenligningen er utilgjengelig.
      {% elif kwh == 0 %}
        Ingen registrert strømbruk denne måneden.
      {% elif uten is not number or delvis is not number %}
        Prisdekningen for måneden er ukjent.
      {% elif uten > 0.000001 %}
        **Ufullstendig sammenligning.** Det mangler spotpris for
        {{ 'under 0,01' if uten < 0.01 else '%.2f' | format(uten) | replace('.', ',') }} kWh denne måneden.
      {% elif belop == 0 %}
        Ordningene har kostet like mye hittil i måneden.
      {% else %}
        Hittil i måneden har din ordning kostet
        **{{ '%.2f' | format(belop | abs) | replace('.', ',') }} kr {{ 'mindre' if belop > 0 else 'mer' }}** enn alternativet.
      {% endif %}
      {% if belop is not none and kwh and delvis is number and delvis > 0.000001 %}
        Noen intervaller har bare delvis prisdekning.
      {% endif %}
```

Har du byttet ordning i løpet av måneden, sammenlignes hver periode med den andre
ordningen. [Nettleieanslaget](beregninger.md#månedlige-kostnadssensorer) er mest
usikkert tidlig i måneden. Norgespris-kompensasjonen er ikke med i de to
nettleiebeløpene.

## Pris nå

Vis **Strømpris per kWh** med et [flisekort](https://www.home-assistant.io/dashboards/tile/).

```yaml
type: tile
entity: sensor.nettleie_bkk_electricity_price_per_kwh
name: Pris nå
```

Kortet viser kraftprisen pluss energiledd. Med Norgespris på 50 øre/kWh og
energiledd på 46,13 øre/kWh blir det 96,13 øre/kWh, vist som 0,96 NOK/kWh.

Har du spotpris, er strømstøtten ikke trukket fra. Vil du ha den med, aktiverer og
velger du **Strømpris per kWh (etter støtte)**. Fastledd og påslag fra
strømleverandøren er ikke med i noen av dem.

## Hva består nettleien av?

Aktiver **Månedlig nettleie** under **Månedlig forbruk**. Kortet viser kroner
hittil i måneden, også for fastleddet. For avsluttede måneder bruker du
[fakturarapporten](fakturaer/verifiser-din-faktura.md).

```yaml
type: markdown
title: Nettleie hittil i måneden
content: |
  {% set leie = 'sensor.manedlig_forbruk_monthly_grid_tariff' %}
  {% set total = 'sensor.manedlig_forbruk_monthly_grid_tariff_total' %}
  {% macro kr(tall) -%}
    {{ ('%.2f' | format(tall) | replace('.', ',')) ~ ' kr' if tall is number else 'Ukjent' }}
  {%- endmacro %}
  {% if is_number(states(leie)) and is_number(states(total)) %}
  | Post | Beløp |
  | :--- | ---: |
  | Energiledd dag | {{ kr(state_attr(leie, 'energiledd_dag_kr')) }} |
  | Energiledd natt og helg | {{ kr(state_attr(leie, 'energiledd_natt_kr')) }} |
  | Avgifter | {{ kr(state_attr(leie, 'avgifter_kr')) }} |
  | Fastledd | {{ kr(state_attr(leie, 'kapasitetsledd_kr')) }} |
  | Fradrag for strømstøtte | {{ kr(state_attr(total, 'stromstotte_kr')) }} |
  | **Etter strømstøtte** | **{{ kr(states(total) | float) }}** |
  {% else %}
  Nettleien er ukjent. Sjekk at begge sensorene er aktive og at fastleddet er kjent.
  {% endif %}
```

## Topp-3 effektdager

Viser hvilke timer som bestemmer trinnet hos nettselskap som bruker snittet av
tre døgnmaks.

```yaml
type: markdown
title: Topp-3 effektdager
content: |
  {% for topp in ['sensor.nettleie_bkk_peak_demand', 'sensor.nettleie_bkk_peak_demand_2', 'sensor.nettleie_bkk_peak_demand_3'] %}
  {% set dato = state_attr(topp, 'dato') %}
  {% set time = state_attr(topp, 'time') %}
  {% if dato and time is number and is_number(states(topp)) %}
  - {{ dato }} kl. {{ '%02d' | format(time) }} – **{{ states(topp) | replace('.', ',') }} kW**
  {% elif loop.first %}
  Ingen registrerte topper ennå.
  {% endif %}
  {% endfor %}

  {% set snitt = states('sensor.nettleie_bkk_average_peak_demand') %}
  {% set trinn = states('sensor.nettleie_bkk_capacity_tier') %}
  {% if is_number(snitt) and is_number(trinn) %}
  Snitt **{{ snitt | replace('.', ',') }} kW** · Fastledd **{{ trinn | replace('.', ',') }} kr/mnd**
  {% endif %}
```

## Kapasitetsvarsel og opphør

Automasjonen varsler når marginen til neste trinn er under terskelen i **Configure**
(standard 2,0 kW), og bytter ut varselet når det er over. Bruk ulik `notification_id`
for hvert anlegg.[^utloser]

```yaml
alias: Kapasitetsvarsel
triggers:
  - trigger: state
    entity_id: binary_sensor.nettleie_bkk_capacity_warning
    to: "on"
    id: warning
  - trigger: state
    entity_id: binary_sensor.nettleie_bkk_capacity_warning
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
              message: >-
                {% set data = trigger.to_state.attributes %}
                {% set margin = data.get('margin_kw') %}
                {% set forskjell = data.get('trinnforskjell_kr_mnd') %}
                {% if margin is number %}
                  {% if data.get('fastledd_metode') == 'TRE_DØGNMAX_MND' %}
                    Snittet av månedens høyeste døgnmakser (opptil tre dager)
                  {% elif data.get('fastledd_metode') == 'MND_MAX' %}
                    Den høyeste timeeffekten denne måneden
                  {% else %}
                    Det beregnede effektgrunnlaget
                  {% endif %}
                  ligger {{ margin | string | replace('.', ',') }} kW fra neste trinngrense.
                {% else %}
                  Kapasitetsvarselet er aktivt.
                {% endif %}
                {% if forskjell is number and forskjell > 0 %}
                  Neste trinn koster {{ '%.2f' | format(forskjell) | replace('.', ',') }} kr
                  mer per måned med dagens tariff.
                {% endif %}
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

Marginen er den som gjaldt da varselet slo inn. Den gjelder månedens trinngrense og
sier ingenting om hvor mye effekt du kan slå på nå. Ved
[tariffbytte midt i måneden](begrensninger.md#ny-tariff-midt-i-måneden) kan
forskjellen på fakturaen bli en annen.

## Margin som gauge

```yaml
type: gauge
entity: sensor.nettleie_bkk_margin_to_next_tier
name: Margin til neste trinn
min: 0
max: 10
needle: true
severity:
  red: 0
  yellow: 1
  green: 2
```

Tilpass fargegrensene til ditt eget forbruk.[^maalerkort] På høyeste trinn kan
marginen være 0 selv om det ikke finnes et dyrere trinn.

## Måleproblemer på dashboardet

Kortet vises bare mens **Måledata-problem** er på.[^synlighet] Trykk på entiteten for å se
hva som er galt i attributtet `problemer`.

```yaml
type: conditional
conditions:
  - entity: binary_sensor.nettleie_bkk_measurement_data_problem
    state: "on"
card:
  type: entities
  title: Sjekk input-sensorene
  entities:
    - entity: binary_sensor.nettleie_bkk_measurement_data_problem
    - entity: binary_sensor.nettleie_bkk_capacity_warning
```

[^utloser]: I nyere utgaver av Home Assistant kan du også velge utløseren under
    **Triggered by** i editoren. Se utgivelsesnotatene for
    [juli 2026](https://www.home-assistant.io/blog/2026/07/01/release-20267/) og
    [oktober 2026](https://www.home-assistant.io/blog/2026/10/07/release-202610/).

[^maalerkort]: [Om målerkortet i utgivelsesnotatene for april 2026.](https://www.home-assistant.io/blog/2026/04/01/release-20264/#gauge-card-redesign)

[^synlighet]: Vilkåret kan også settes i korteditoren.
    [Om synlighetsvilkår i utgivelsesnotatene for oktober 2026.](https://www.home-assistant.io/blog/2026/10/07/release-202610/#show-a-card-only-when-it-matters)
