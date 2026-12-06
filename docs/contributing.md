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

Energileddet og dag/natt-regelen (tidsvinduet `dag_start_time` til `dag_slutt_time`, helgeregelen og ekstra helligdager) slås opp på timens lokale dato, så en versjon gjelder fra midnatt den datoen. Fastleddet leser ennå bare toppnivået. Til det også følger versjonene, stopper en test enhver versjon i `DSO_LIST`, ellers ville fastleddet stille brukt den gamle tariffen.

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

Bruk `energiledd_perioder` med `fra` og `til` som `MM-DD` (inklusive) og satsene `dag_eks_mva` og `natt_eks_mva`. Periodene skal følge prislisten og dekke året uten overlapp. En periode fra `11-01` til `04-30` krysser nyttår. Grunnsatsene brukes på datoer uten en aktiv periode.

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

CI samler gjentatte funn i saken merket `pris-drift`. En fullstendig kjøring der ingenting står igjen til saken, lukker den: alle funn er verifisert, eller hvert avvik har en åpen sats-PR.

### Sats-PR fra den ukentlige jobben

Avvik som kan uttrykkes som nye tall i dso.py, blir en pull request per nettselskap og gyldighetsdato, på grenen `satser/<dso_id>/<gyldig_fra>` med etiketten `satser`. `scripts/satsforslag.py` lager forslagene, `scripts/dso_skriver.py` fører dem inn i dso.py, og `scripts/sats_pr.py` legger endringen på grenen og åpner PR-en. Jobbens commit rører bare dso.py.

En ny tariff legges inn som tariffversjon med kilden `fri-nettleie:<slug>@<sha>` og uten `kontrollert`. Valideringen krever `kontrollert` på hver versjon, så PR-en er rød til satsene er kontrollert. En retting av tall som alt gjelder, har ingen slik port og åpnes derfor som utkast.

Kontrollen gjøres i PR-grenen:

1. Les nettselskapets prisliste, som PR-en lenker til, og sammenlign hvert tall i tabellen. Har prislisten en månedskolonne med mva, er det den som gjelder, også når den runder annerledes enn forslaget.
2. Sjekk gyldighetsdatoen, dagvinduet og helgeregelen. Står `helligdager_ekstra` som videreført, må dagene bekreftes for den nye perioden eller fjernes.
3. Sett `kontrollert` til datoen du kontrollerte, og bytt `kilde` med adressen til prislisten. Ved en retting retter du kommentarene ved de endrede tallene og markerer PR-en klar for review.
4. Godta aldri kapasitetstrinn uten kilde ([incident 006](incidents/006-kapasitetstrinn-uten-kilde.md)). Et forslag som endrer antall trinn, avvises av skriveren og går til saken.

En merget sats-PR publiserer ingenting av seg selv. Releaseflyten slipper bare når manifestversjonen heves ([publisering](release-notes.md#publisering)), så satsen når brukerne med neste release.

Ved neste kjøring sammenlignes grenen med det jobben ville skrevet. Commits du har lagt i grenen, blir med når main flytter seg, så lenge tallene i forslaget er de samme. Endrer tallene seg, lages grenen på nytt fra main, og en kommentar på PR-en sier hvilken commit det gamle innholdet ligger på. En PR uten forslag lukkes, men ikke når grenen er endret for hånd. En PR som lukkes uten merge, åpnes ikke igjen for de samme tallene. Avviket går da til saken, og er det villet, er et unntak i `KJENTE_AVVIK` veien videre. Unntak demper både sak og PR. En sats-PR som har stått åpen i 21 dager, får etiketten `pris-drift-eskalert` og en kommentar.

Saken merket `pris-drift` får det en PR ikke kan uttrykke, med grunnen: ufullstendige kontroller, metodebytte, utløpte unntak, endret antall kapasitetstrinn og forslag skriveren avviser.

Start workflowen for hånd med `torrkjoring` for å se planen, PR-teksten og diffen i kjøringens sammendrag uten at noe pushes, opprettes eller lukkes. Lokalt, mot en klone av fri-nettleie:

```bash
uv run --with pyyaml python scripts/satsforslag.py --mappe <klone>/tariffer --sha <sha> --json-ut forslag.json
uv run --with pyyaml python scripts/sats_pr.py --dry-run --forslag forslag.json
```

### Tokenet til sats-PR-ene

En PR som lages med workflowens `GITHUB_TOKEN`, starter ikke CI. Jobben bruker derfor hemmeligheten `SATS_PR_TOKEN`. Uten den står PR-delen stille med en melding i loggen, og saksflyten går som før.

Tokenet er et fine-grained personal access token, opprettet under Settings, Developer settings, Personal access tokens, Fine-grained tokens:

- Resource owner er eieren av repoet, og Repository access er Only select repositories med bare dette repoet.
- Repository permissions er Contents med Read and write og Pull requests med Read and write. Metadata med Read følger med av seg selv. Ingen andre, heller ikke Workflows, så tokenet kan ikke endre workflowene.
- Utløpsdatoen settes så langt fram som kontoen tillater, med en påminnelse om å fornye tokenet.

Tokenet lagres som repository secret med navnet `SATS_PR_TOKEN`, under repoets Settings, Secrets and variables, Actions. Innstillingen «Allow GitHub Actions to create and approve pull requests» trengs ikke, fordi PR-ene ikke lages med `GITHUB_TOKEN`. PR-ene får tokenets eier som forfatter.

Contents med skrivetilgang gjelder alle grener og tagger, og et push til main kan publisere en release. Jobben skriver bare til grener under `satser/`, men tokenet kan mer enn jobben, og det handler med eierens rettigheter. En regel som krever pull request for main, holder derfor tokenet unna main bare når den også gjelder eieren. Kan eieren omgå regelen, kan tokenet det også. Kjør workflowen med `torrkjoring` og les planen før første ekte kjøring.

## Testing

Kjør `just test` før en tariffendring. Oppgi nettselskap, kildelenke, virkningsdato og endrede satser i PR-en. Se [testguiden](testing.md).

## Fusjon av nettselskaper

Legg inn gammel og ny ID i `DSO_MIGRATIONS` og fjern den utfasede oppføringen fra `DSO_LIST`. Ved reversert fusjon kan du fjerne migreringsregelen og legge tilbake det aktive selskapet.
