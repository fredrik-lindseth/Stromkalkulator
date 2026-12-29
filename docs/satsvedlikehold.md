# Vedlikehold av satser

For deg som vedlikeholder Strømkalkulator. Vil du bare melde en feil nettleiepris, [gjør du det i fri-nettleie](contributing.md#nettleiepriser).

En ny pris føres inn i `DSO_LIST` i [`dso.py`](../custom_components/stromkalkulator/dso.py) med kilde og dato, som [tariffversjon](#tariff-som-gjelder-fra-en-dato) når den gjelder fra en bestemt dag. Som regel lager [den ukentlige jobben](#sats-pr-fra-den-ukentlige-jobben) en PR, og du kontrollerer tallene mot prislisten.

## Oppdatere priser

Bruk nettselskapets egen prisliste, eller [fri-nettleie](https://github.com/kraftsystemet/fri-nettleie) hvis satsene kan dokumenteres der. Oppgi URL og virkningsdato ved hvert tariffelt. Mangler fastleddet kilde, lar du oppføringen stå med `supported: False` og tomme trinn. [Krav til tariffkilder.](domain-rules.md#endre-satser)

Energiledd oppgis i NOK/kWh uten mva og avgifter. Kapasitetstrinn oppgis i kr/mnd inkl. eventuell mva, slik de står i prislisten. Ved flat tariff har begge energiledd-feltene samme sats.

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

Toppnivået er grunntariffen. Senere tariffer legges nederst i den valgfrie listen `tariffversjoner`, og eldre linjer røres ikke. En versjon er en hel tariff: felt du utelater, får standardverdien og arves ikke fra versjonen før. Navn, prisområde, URL og avgiftssone står bare på toppnivået.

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

| Felt | Krav |
| --- | --- |
| `gyldig_fra` | Lokal dato, fra og med |
| `kilde` | https-adressen til nettselskapets egen prisliste. Fri-nettleie godtas ikke, siden den er en avskrift og ikke kan bekrefte seg selv. |
| `kontrollert` | Datoen du kontrollerte satsene mot kilden. Kan ikke være fram i tid. |
| `forslag_fra` | Settes av den ukentlige jobben som `fri-nettleie:<slug>@<sha>` og viser hvor tallene kom fra |

Energileddet og dag/natt-regelen gjelder fra midnatt den datoen. Fastleddet følger fakturamåneden: en versjon fra den 1. gjelder hele måneden, og starter den midt i måneden, deles fastleddet etter antall dager. En lukket måned regnes ikke om når katalogen endres.

Id-ene i `fastledd_sikringstrinn` er lagret hos brukerne. En id må bety samme rad i alle versjoner og kan ikke forsvinne fra en senere versjon som fakturerer etter sikring.

## Sesongpriser

Bruk `energiledd_perioder` med `fra` og `til` som `MM-DD` (inklusive) og satsene `dag_eks_mva` og `natt_eks_mva`. Periodene skal dekke året uten hull og overlapp, også 29. februar. En periode kan krysse nyttår, som `11-01` til `04-30`. Testene sjekker hver versjon.

## Drift-vakten mot fri-nettleie

Kjør denne før du endrer satser. CI kjører den også hver uke.

```bash
uv run --with pyyaml python scripts/sjekk_mot_fri_nettleie.py --bare-avvik
```

Har du klonet fri-nettleie, kan du legge til `--mappe fri-nettleie/tariffer` og sjekke uten nettverk.

| Exit | Utfall |
| --- | --- |
| 0 | Sammenlignbare priser og metoder stemmer. |
| 1 | Pris, fastleddmetode eller dagvindu avviker, også i en kommende tariff. |
| 2 | Minst én kontroll er ufullstendig, for eksempel ved manglende tariff eller nettverksfeil. Eventuelle avvik listes også. |

En kommende tariff i fri-nettleie som mangler i dso.py, gir avvik med en gang. Kontroller prislisten og før den inn som tariffversjon. Vakten ser på versjonene i dso.py fra og med forrige måned.

For Area Nett brukes områdefilene for boligpriser i 2026 og `area-alle.yml` for hyttenes fastledd. Fra 1. januar 2027 gjelder `area-alle.yml` for alt, men januarkontrollen trenger fortsatt områdefilene for å sjekke desemberfakturaen.

### Kjente avvik har utløpsdato

`KJENTE_AVVIK` krever felt, signatur, begrunnelse og utløpsdato. Et unntak demper både sak og PR, og et avvik som endrer seg, meldes på nytt. Mangler vakten et treff, sjekker du om filen i fri-nettleie har fått nytt navn før du bruker `FELT_MATCH`. Fjern utløpte unntak når grunnlaget er avklart.

### Når vakten er rød

Funn samles i saken merket `pris-drift`. Saken lukkes av en fullstendig kjøring der alle funn er verifisert eller har en åpen sats-PR. Det en PR ikke kan uttrykke, blir stående i saken med grunnen: ufullstendige kontroller, metodebytte, utløpte unntak, endret antall kapasitetstrinn og forslag skriveren avviser.

### Sats-PR fra den ukentlige jobben

Jobben lager en PR per nettselskap og gyldighetsdato, på grenen `satser/<dso_id>/<gyldig_fra>` med etiketten `satser`. Den endrer bare dso.py. PR-en er rød til du har ført inn `kilde` og `kontrollert`. Retter jobben tall i en versjon som alt er kontrollert, fjernes `kontrollert`, og PR-en blir rød igjen. En retting i toppnivået har ingen slik port og åpnes derfor som utkast.

Kontrollen gjøres i PR-grenen:

1. Sammenlign hvert tall i tabellen med nettselskapets prisliste, som PR-en lenker til. Har prislisten en månedskolonne med mva, er det den som gjelder, også når den runder annerledes enn forslaget.
2. Sjekk gyldighetsdatoen, dagvinduet og helgeregelen. Står `helligdager_ekstra` som videreført, må dagene bekreftes for den nye perioden eller fjernes.
3. Før inn `kilde` og `kontrollert`, og la `forslag_fra` stå. Ved en retting i toppnivået retter du kommentarene ved tallene og markerer PR-en klar for review.
4. Godta aldri kapasitetstrinn uten kilde ([incident 006](incidents/006-kapasitetstrinn-uten-kilde.md)).

Satsen når brukerne med neste release. En merget sats-PR [publiserer ingenting selv](release-notes.md#publisering).

Dette skjer med en PR som blir liggende:

- Dine commits og kryss i sjekklisten beholdes så lenge tallene i forslaget er de samme.
- Endrer tallene seg, lages grenen på nytt fra main. Det som sto der, ligger i `satser-forrige/<dso_id>/<gyldig_fra>`, og en kommentar på PR-en viser hvordan du henter det tilbake. De grenene ryddes for hånd.
- Faller forslaget bort, lukkes PR-en, men ikke hvis du har endret grenen.
- Lukker du PR-en uten merge, åpnes den ikke igjen for de samme tallene, og avviket går til saken. Er avviket villet, legger du det i `KJENTE_AVVIK`.
- Etter 21 dager får PR-en etiketten `pris-drift-eskalert`, og den ukentlige jobben ender rød til PR-en er merget eller lukket.

Start workflowen for hånd med `torrkjoring` for å se planen, PR-teksten og diffen uten at noe endres på GitHub. Lokalt, mot en klone av fri-nettleie:

```bash
uv run --with pyyaml python scripts/satsforslag.py --mappe <klone>/tariffer --sha <sha> --json-ut forslag.json
uv run --with pyyaml python scripts/sats_pr.py --dry-run --forslag forslag.json
```

`scripts/satsforslag.py` lager forslagene, `scripts/dso_skriver.py` fører dem inn, og `scripts/sats_pr.py` åpner PR-ene. I workflowen leser `--forbered` fri-nettleie og skriver dso.py uten token, og nekter å kjøre hvis det finnes et i miljøet. `--publiser` har tokenet, men leser bare den ferdige planen og tilstanden på GitHub.

### Appen til sats-PR-ene

En PR laget med workflowens `GITHUB_TOKEN` starter ikke CI. Jobben bruker derfor en GitHub App med et kortlevd token, som trekkes tilbake når jobben er ferdig. En app kan dessuten stenges ute fra main og tagger med regelsett, mens et personlig token ville hatt eierens rettigheter. Uten appen lages ingen PR-er, men saken oppdateres som før.

1. Opprett appen under Settings, Developer settings, GitHub Apps, New GitHub App. Gi den et navn og repoets adresse som Homepage URL, og slå av Webhook (Active).
2. Under Repository permissions settes Contents til Read and write og Pull requests til Read and write. Metadata med Read følger med av seg selv. Gi ingen andre, verken Workflows, Organization eller Account permissions.
3. Under Where can this GitHub App be installed velges Only on this account. Opprett appen.
4. Noter Client ID på appens side, og lag en privatnøkkel under Private keys (Generate a private key). Nøkkelfilen lastes ned én gang.
5. Installer appen under Install App, og velg Only select repositories med bare dette repoet.
6. Lagre to repository secrets under repoets Settings, Secrets and variables, Actions: `SATS_PR_APP_CLIENT_ID` med Client ID og `SATS_PR_APP_PRIVATE_KEY` med hele innholdet i nøkkelfilen. Slett nøkkelfilen lokalt etterpå.
7. Lag et regelsett for main under repoets Settings, Rules, Rulesets, New branch ruleset: Target branches er Include default branch, Enforcement status er Active, og reglene er Restrict updates, Restrict deletions og Block force pushes. Bypass list er Repository admin, så eieren slipper gjennom og appen ikke gjør det. Det kommer i tillegg til regelsettet som krever pull request med grønn `Releaseport`, og som ikke har unntak for noen.
8. Lag et regelsett for tagger under New tag ruleset: Target tags er Include all tags, og reglene er Restrict updates og Restrict deletions. Bypass list er Repository admin. Restrict creations kan ikke brukes her, fordi release-workflowen lager taggen som GitHub Actions, og den aktøren kan bare unntas i repoer eid av en organisasjon. Appen kan derfor opprette en ny tagg, men ikke flytte eller slette en som finnes.
9. Kjør workflowen for hånd fra main med `torrkjoring` og les planen i sammendraget før første ekte kjøring.

Innstillingen «Allow GitHub Actions to create and approve pull requests» trengs ikke.

Dette er fortsatt risiko etter oppsettet:

- Appen kan pushe, force-pushe og slette alle grener uten regelsett, og opprette, endre og lukke alle pull requests i repoet. Jobben holder seg til sine egne, men tokenet kan mer enn jobben.
- Den som kan endre workflowene eller kjøre en workflow med secrets, kan hente ut privatnøkkelen og lage tokens til nøkkelen slettes under appens Private keys.
- Kode i publiseringssteget kan bruke tokenet mens jobben kjører. Steget kjører bare repoets eget script fra main med runnerens python3, gh og git. Actions er pinnet på commit-SHA, men en feil i dem eller i runneren rammer også dette.
- En sats-PR som merges, går til main som andre PR-er. Eieren må fortsatt kontrollere tallene.

## Fusjon av nettselskaper

Legg inn gammel og ny ID i `DSO_MIGRATIONS` og fjern den utfasede oppføringen fra `DSO_LIST`. Ved reversert fusjon kan du fjerne migreringsregelen og legge tilbake det aktive selskapet.
