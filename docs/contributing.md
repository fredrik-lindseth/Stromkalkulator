# Bidra

- [Meld feil på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues). Legg ved lenke til prislisten ved feil sats.
- [Bidra med en faktura](fakturaer/bidra-med-faktura.md) for å verifisere ditt nettselskap.
- [Sett opp utviklingsmiljøet](development.md) for kodeendringer.

## Egendefinert nettselskap

Nettselskapslisten har 74 oppføringer med satser, som dekker 72 norske nettselskap. Velg **Egendefinert** for å bruke egen prisliste. [Slik oppgir du satsene.](begrensninger.md#egendefinert-nettselskap)

## Oppdatere priser (PR)

Oppdater `DSO_LIST` i [`dso.py`](../custom_components/stromkalkulator/dso.py). Bruk nettselskapets egen prisliste, eller [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) hvis satsene kan dokumenteres der. Oppgi URL og virkningsdato ved hvert tariffelt. Mangler fastleddet kilde, lar du oppføringen stå med `supported: False` og tomme trinn. [Krav til tariffkilder.](domain-rules.md#endre-satser)

Energiledd oppgis i NOK/kWh uten mva og avgifter. Kapasitetstrinn oppgis i kr/mnd inkl. eventuell mva og gjengis fra prislisten. Bruk samme sats i begge energiledd-feltene ved flat tariff.

```python
"ditt_nettselskap": {
    "name": "Eksempel Nett",
    "prisomrade": "NO1",
    "supported": True,
    # Kilde: https://www.eksempelnett.no/nettleiepriser, tariff fra ÅÅÅÅ-MM-DD
    "energiledd_dag_eks_mva": 0.0,      # NOK/kWh, ren nettleie eks. avgifter
    "energiledd_natt_eks_mva": 0.0,     # NOK/kWh, ren nettleie eks. avgifter
    "url": "https://www.eksempelnett.no/nettleiepriser",
    # Kilde: samme prisliste, tariff fra ÅÅÅÅ-MM-DD
    "kapasitetstrinn": [
        (0, 0),   # (øvre kW-grense, kr/mnd inkl. mva)
        # én rad per trinn i prislisten, i stigende rekkefølge
        (float("inf"), 0),  # øverste trinn, høyere pris enn raden over
    ],
},
```

### Tariff som gjelder fra en dato

Toppnivået er nettselskapets grunntariff. En tariff som gjelder fra en bestemt dato, kan legges til i den valgfrie listen `tariffversjoner`, med nye versjoner nederst og eldre linjer urørt. En versjon er en hel tariff med de samme tariffeltene som toppnivået, pluss `gyldig_fra` (lokal dato, fra og med), `kilde` og `kontrollert` (datoen du kontrollerte satsene mot kilden). Felt du utelater, får standardverdien og arves ikke fra versjonen før. Navn, prisområde, URL og avgiftssone dateres ikke. Testene stiller de samme kravene til innholdet i hver versjon som til toppnivået.

Energileddet og dag/natt-regelen (tidsvinduet `dag_start_time` til `dag_slutt_time`, helgeregelen og ekstra helligdager) slås opp på timens lokale dato, så en versjon gjelder fra midnatt den datoen. Fastleddet (trinnene, fastleddmetoden og dataene til den) følger versjonen for fakturamåneden. En versjon fra den 1. gjelder hele måneden. Starter den midt i måneden, deles månedens fastledd etter antall dager med hver versjon. En måned som alt er lukket, regnes ikke om når katalogen endres.

`kontrollert` kan ikke være fram i tid. Id-ene i `fastledd_sikringstrinn` er lagret hos brukerne, så en id skal bety samme rad i alle versjoner og kan ikke forsvinne fra en senere versjon som fakturerer etter sikring.

```python
    "tariffversjoner": [
        {
            "gyldig_fra": "ÅÅÅÅ-MM-DD",
            "kilde": "https://www.eksempelnett.no/nettleiepriser",
            "kontrollert": "ÅÅÅÅ-MM-DD",  # datoen satsene ble kontrollert mot kilden
            "energiledd_dag_eks_mva": 0.0,
            "energiledd_natt_eks_mva": 0.0,
            "kapasitetstrinn": [(0, 0), (float("inf"), 0)],
        },
    ],
```

## Sesongpriser

Bruk `energiledd_perioder` med `fra` og `til` som `MM-DD` (inklusive) og satsene `dag_eks_mva` og `natt_eks_mva`. Periodene skal følge prislisten og dekke året uten hull og overlapp, også 29. februar. Testene sjekker det for toppnivået og for hver versjon. En periode fra `11-01` til `04-30` krysser nyttår.

## Drift-vakten mot fri-nettleie

Kjør denne før du endrer satser. CI kjører også sjekken ukentlig.

```bash
uv run --with pyyaml python scripts/sjekk_mot_fri_nettleie.py --bare-avvik
```

| Exit | Utfall |
| --- | --- |
| 0 | Sammenlignbare priser og metoder stemmer. |
| 1 | Pris, fastleddmetode eller dagvindu avviker, også i en kommende tariff. |
| 2 | Minst én kontroll er ufullstendig, for eksempel ved manglende tariff eller nettverksfeil. Eventuelle avvik listes også. |

Vakten sammenligner også kommende tariffer, altså perioder fri-nettleie har lagt inn med en dato fram i tid, og hver tariffversjon i dso.py fra og med forrige måned. En kommende tariff som mangler i dso.py, gir avvik med en gang. Før den inn som tariffversjon fra datoen når prislisten er kontrollert.

### Kjente avvik har utløpsdato

`KJENTE_AVVIK` krever felt, signatur, begrunnelse og utløpsdato. Et avvik som endrer seg, meldes på nytt. Sjekk om datasettets filnavn har endret seg før du unntar manglende treff med `FELT_MATCH`. Fjern utløpte unntak når grunnlaget er avklart.

### Når vakten er rød

CI samler gjentatte funn i saken merket `pris-drift`. En fullstendig kjøring med exit 0 lukker saken.

## Testing

Kjør `just test` før en tariffendring. Oppgi nettselskap, kildelenke, virkningsdato og endrede satser i PR-en. Se [testguiden](testing.md).

## Fusjon av nettselskaper

Legg inn gammel og ny ID i `DSO_MIGRATIONS` og fjern den utfasede oppføringen fra `DSO_LIST`. Ved reversert fusjon kan du fjerne migreringsregelen og legge tilbake det aktive selskapet.
