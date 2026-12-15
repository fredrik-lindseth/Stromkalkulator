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

[English](README.en.md)

Strømkalkulator viser hva nettleien koster i Home Assistant. Følg månedens forbruk og kostnader, sammenlign spotpris med strømstøtte mot Norgespris, og sjekk forrige måned mot nettleiefakturaen. Integrasjonen er laget for husholdninger med egen strømmåler. Strømleverandørens påslag og abonnement kommer i tillegg.

## Kom i gang

[![Åpne Strømkalkulator i HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=fredrik-lindseth&repository=Stromkalkulator&category=integration)

1. Åpne integrasjonen i HACS, velg **Download** og start Home Assistant på nytt. Ved manuell installasjon kopierer du `custom_components/stromkalkulator` til `/config/custom_components/` før omstart.
2. Gå til **Settings > Devices & Services > Add Integration > Strømkalkulator**. Velg nettselskap og boligtype. Velg når eventuell Norgespris skal gjelde i beregningen. [Se valgene for Norgespris.](docs/beregninger.md#norgespris-fra-2027)
3. Velg en **effektmåler** (W) fra strømmåleren og en **spotpris-sensor** (NOK/kWh), for eksempel **Current price** fra [Nord Pool](https://www.home-assistant.io/integrations/nordpool/). Legg gjerne til en **energimåler** (kWh) for bedre fakturakontroll. [Slik velger du sensorer.](docs/input-sensorer.md)

## Bruk

Åpne **Strøm** i sidemenyen i Home Assistant. Panelet vises automatisk når du har satt opp Strømkalkulator. Har du flere anlegg, velger du anlegg øverst på siden. Under **Fakturakontroll** finner du forrige måned etter første månedsskifte. **Datakvalitet** viser blant annet hvor mye forbruk som mangler spotpris.

Trykk på **Pris nå** for å se hva én kWh koster. Du ser strømprisen etter eventuell støtte eller justering til Norgespris, og hva energiledd, forbruksavgift og Enova-avgift utgjør. Fastleddet vises separat i kroner per måned.

Under **Datakvalitet** ser du hvilke måneder som har lagrede måledata, hvor mange avsluttede timer som har data og hvor mye forbruk som mangler pris. En time kan ha data for bare deler av timen. Panelet skjuler månedsanslaget ved oppstart etter månedens start eller hull i datagrunnlaget.

Panelet varsler om prishull i avsluttede timer. Mens timen pågår, kan det fortsatt komme nye kvarterpriser. Brukes siste kjente spotpris, viser panelet hvor gammel den er.

Ved manglende spotpriser viser panelet et foreløpig delbeløp for Norgespris eller «Ukjent» hvis grunnlaget mangler helt. Byttet du til Norgespris midt i en måned, skjules kompensasjonen for den måneden. [Etterregistrerer du avtalen](docs/beregninger.md), regnes kostnadene om for denne og forrige måned når timegrunnlaget finnes. Fakturakontrollen viser foreløpige beløp fram til måleren har dekket hele måneden.

Panelet krever lesetilgang til alle entiteter. Du trenger ikke aktivere ekstra sensorer eller redigere et dashbord.

- [Vis pris, kostnader og Norgespris på ett kort](docs/dashboard-eksempler.md#strøm-i-hverdagen).
- [Sett opp Energy Dashboard](docs/sensorer.md#energy-dashboard) med strømmålerens kWh-sensor og **Akkumulert strømkostnad**.
- [Kontroller nettleiefakturaen](docs/fakturaer/verifiser-din-faktura.md) med enheten **Forrige måned**.
- [Se alle sensorer og veiledninger](docs/README.md), inkludert beregninger, begrensninger og utvikling.

## Skjermbilder

Bildene fra Strømkalkulator 1.8.0 viser enhetssidene i Home Assistant med BKK som nettselskap. Prisene og forbruket er eksempler fra dette oppsettet. Vil du vise sensorene på ditt eget dashbord, se [eksempler på kort](docs/dashboard-eksempler.md).

<details>
<summary>Nettleie – energiledd, kapasitetstrinn og margin til neste trinn</summary>

![Nettleie hos BKK med dagtariff og 2,9 kW igjen til neste kapasitetstrinn](images/nettleie.png)

</details>

<details>
<summary>Strømstøtte – støtte per kWh og spotpris etter støtte</summary>

![Strømstøtte per kWh, spotpris etter støtte og antall kWh igjen før månedens forbrukstak](images/strømstøtte.png)

</details>

<details>
<summary>Norgespris – prisforskjellen mot spotpris med strømstøtte</summary>

![Prisforskjell per kWh, total strømpris med Norgespris og om ordningen er aktiv](images/norgespris.png)

</details>

<details>
<summary>Månedlig forbruk – forbruk på dag og natt/helg og kostnader hittil i måneden</summary>

![Forbruk fordelt på tariffperioder, månedlig nettleie og strømstøtte](images/månedlig_forbruk.png)

</details>

<details>
<summary>Forrige måned – forbruk, nettleie og toppforbruk til fakturakontroll</summary>

![Forrige måneds beregnede forbruk, nettleie og Norgespris-kompensasjon](images/forrige_måned.png)

</details>

## Kilder og lisens

Tariffene kryssjekkes mot [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) fra kraftsystemet ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). Se [offisielle kilder](docs/domain-rules.md#offisielle-kilder) og [fakturaer brukt til verifisering](docs/fakturaer/referanse.md). Integrasjonen har MIT-lisens.
