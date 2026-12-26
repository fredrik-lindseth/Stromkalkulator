# Bidra

- [Meld feil på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues). Legg ved lenke til prislisten ved feil sats.
- [Bidra med en faktura](fakturaer/bidra-med-faktura.md) for å verifisere ditt nettselskap.
- [Sett opp utviklingsmiljøet](development.md) for kodeendringer.

## Hvilke bidrag passer her?

Bidrag til målegrunnlag, nettleie, avgifter, strømstøtte og Norgespris er velkomne. Bruk spotpris uten påslag som grunnlag for støtte og sammenligning. Vil du se leverandørens pris, kan du legge den ved siden av Strømkalkulator på eget dashbord. Personlige avtalevilkår, påslag, abonnement og leverandørens avtalehistorikk ligger utenfor beregningene.

Ved eksport viser integrasjonen spotverdien av strømmen. Nettselskapets tariff for innmating og strømleverandørens plusskundeavtale er egne oppgjør.

## Egendefinert nettselskap

Finner du ikke nettselskapet ditt i listen, velg **Egendefinert** og legg inn satsene selv. [Slik oppgir du satsene.](begrensninger.md#egendefinert-nettselskap)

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

Toppnivået er nettselskapets grunntariff. En tariff som gjelder fra en bestemt dato, kan legges til i den valgfrie listen `tariffversjoner`, med nye versjoner nederst og eldre linjer urørt. En versjon er en hel tariff med de samme tariffeltene som toppnivået, pluss `gyldig_fra` (lokal dato, fra og med), `kilde` (https-adressen til nettselskapets egen prisliste) og `kontrollert` (datoen du kontrollerte satsene mot kilden). Versjoner fra den ukentlige satsjobben har i tillegg `forslag_fra`, jobbens referanse `fri-nettleie:<slug>@<sha>`, som viser hvor tallene kom fra. Felt du utelater, får standardverdien og arves ikke fra versjonen før. Navn, prisområde, URL og avgiftssone dateres ikke. Testene stiller de samme kravene til innholdet i hver versjon som til toppnivået.

Energileddet og dag/natt-regelen (tidsvinduet `dag_start_time` til `dag_slutt_time`, helgeregelen og ekstra helligdager) slås opp på timens lokale dato, så en versjon gjelder fra midnatt den datoen. Fastleddet (trinnene, fastleddmetoden og dataene til den) følger versjonen for fakturamåneden. En versjon fra den 1. gjelder hele måneden. Starter den midt i måneden, deles månedens fastledd etter antall dager med hver versjon. En måned som alt er lukket, regnes ikke om når katalogen endres.

`kontrollert` kan ikke være fram i tid. `kilde` må være en https-adresse og kan ikke peke på fri-nettleie, som er en avskrift av prislistene og ikke kan bekrefte seg selv. Id-ene i `fastledd_sikringstrinn` er lagret hos brukerne, så en id skal bety samme rad i alle versjoner og kan ikke forsvinne fra en senere versjon som fakturerer etter sikring.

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

Har du klonet fri-nettleie, kan du legge til `--mappe fri-nettleie/tariffer` for å sjekke filene uten nettverk. I CI leser vakten og satsforslagene fra samme klone, så de bruker samme versjon av tariffene.

| Exit | Utfall |
| --- | --- |
| 0 | Sammenlignbare priser og metoder stemmer. |
| 1 | Pris, fastleddmetode eller dagvindu avviker, også i en kommende tariff. |
| 2 | Minst én kontroll er ufullstendig, for eksempel ved manglende tariff eller nettverksfeil. Eventuelle avvik listes også. |

Vakten sammenligner også kommende tariffer, altså perioder fri-nettleie har lagt inn med en dato fram i tid, og hver tariffversjon i dso.py fra og med forrige måned. En kommende tariff som mangler i dso.py, gir avvik med en gang. Før den inn som tariffversjon fra datoen når prislisten er kontrollert.

For Area Nett sammenlignes boligpriser i 2026 med områdefilene og fastleddet for hytter med `area-alle.yml`. Fra 1. januar 2027 gjelder `area-alle.yml` for alle områdene. Januarkontrollen trenger fortsatt områdefilene for å sjekke desemberfakturaen.

### Kjente avvik har utløpsdato

`KJENTE_AVVIK` krever felt, signatur, begrunnelse og utløpsdato. Et avvik som endrer seg, meldes på nytt. Sjekk om datasettets filnavn har endret seg før du unntar manglende treff med `FELT_MATCH`. Fjern utløpte unntak når grunnlaget er avklart.

### Når vakten er rød

CI samler gjentatte funn i saken merket `pris-drift`. En fullstendig kjøring der ingenting står igjen til saken, lukker den: alle funn er verifisert, eller hvert avvik har en åpen sats-PR.

### Sats-PR fra den ukentlige jobben

Avvik som kan uttrykkes som nye tall i dso.py, blir en pull request per nettselskap og gyldighetsdato, på grenen `satser/<dso_id>/<gyldig_fra>` med etiketten `satser`. `scripts/satsforslag.py` lager forslagene, `scripts/dso_skriver.py` fører dem inn i dso.py, og `scripts/sats_pr.py` legger endringen på grenen og åpner PR-en. Jobbens commit rører bare dso.py.

En ny tariff legges inn som tariffversjon med `forslag_fra` satt til `fri-nettleie:<slug>@<sha>`, tom `kilde` og uten `kontrollert`. Valideringen krever `kontrollert` og en https-adresse til nettselskapets egen prisliste i `kilde` på hver versjon, så PR-en er rød til satsene er kontrollert. Retter jobben tall i en versjon som alt er kontrollert, fjerner skriveren `kontrollert`, fordi datoen gjaldt de gamle tallene, og PR-en er rød på samme måte. `forslag_fra` settes da til commiten rettingen kom fra, og `kilde` står urørt. En retting i toppnivået har ingen kontrolldato og dermed ingen port, og åpnes derfor som utkast.

Kontrollen gjøres i PR-grenen:

1. Les nettselskapets prisliste, som PR-en lenker til, og sammenlign hvert tall i tabellen. Har prislisten en månedskolonne med mva, er det den som gjelder, også når den runder annerledes enn forslaget.
2. Sjekk gyldighetsdatoen, dagvinduet og helgeregelen. Står `helligdager_ekstra` som videreført, må dagene bekreftes for den nye perioden eller fjernes.
3. Før inn https-adressen til nettselskapets egen prisliste i `kilde`, og sett `kontrollert` til datoen du kontrollerte. En adresse til fri-nettleie godtas ikke som kilde. La `forslag_fra` stå, så det går an å se hvilken commit i fri-nettleie tallene kom fra. Ved en retting i toppnivået retter du kommentarene ved de endrede tallene og markerer PR-en klar for review.
4. Godta aldri kapasitetstrinn uten kilde ([incident 006](incidents/006-kapasitetstrinn-uten-kilde.md)). Et forslag som endrer antall trinn, avvises av skriveren og går til saken.

En merget sats-PR publiserer ingenting av seg selv. Releaseflyten slipper bare når manifestversjonen heves ([publisering](release-notes.md#publisering)), så satsen når brukerne med neste release.

Ved neste kjøring sammenlignes grenen med det jobben ville skrevet. Commits du har lagt i grenen, blir med når main flytter seg, så lenge tallene i forslaget er de samme, og det samme gjør kryssene i sjekklisten. PR-teksten skrives bare på nytt når den er endret. Endrer tallene seg, lages grenen på nytt fra main, og kryssene tas bort. Det som sto i grenen, tas vare på i grenen `satser-forrige/<dso_id>/<gyldig_fra>`, og en kommentar på PR-en sier hvordan det hentes tilbake med `git fetch` og `git cherry-pick`. De grenene ryddes for hånd. En PR uten forslag lukkes, men ikke når grenen er endret for hånd. En PR som lukkes uten merge, åpnes ikke igjen for de samme tallene. Avviket går da til saken, og er det villet, er et unntak i `KJENTE_AVVIK` veien videre. Unntak demper både sak og PR. En sats-PR som har stått åpen i 21 dager, får etiketten `pris-drift-eskalert` og en kommentar, og fra da ender den ukentlige jobben rød og nevner PR-en hver uke til den er merget eller lukket.

Saken merket `pris-drift` får det en PR ikke kan uttrykke, med grunnen: ufullstendige kontroller, metodebytte, utløpte unntak, endret antall kapasitetstrinn og forslag skriveren avviser.

Start workflowen for hånd med `torrkjoring` for å se planen, PR-teksten og diffen i kjøringens sammendrag uten at noe pushes, opprettes eller lukkes. Lokalt, mot en klone av fri-nettleie:

```bash
uv run --with pyyaml python scripts/satsforslag.py --mappe <klone>/tariffer --sha <sha> --json-ut forslag.json
uv run --with pyyaml python scripts/sats_pr.py --dry-run --forslag forslag.json
```

I workflowen er jobben delt i to steg. Forberedelsen (`--forbered`) leser fri-nettleie, skriver dso.py og lager PR-tekstene uten noe token, og nekter å kjøre med et token i miljøet. Publiseringen (`--publiser`) har tokenet, leser bare planen og tilstanden på GitHub, og kjører verken skriveren eller satsforslag.

### Appen til sats-PR-ene

En PR som lages med workflowens `GITHUB_TOKEN`, starter ikke CI. Jobben bruker derfor en GitHub App med et kortlevd installasjonstoken, hentet i workflowen og trukket tilbake når jobben er ferdig. Uten appen står PR-delen stille med en melding i loggen, og saksflyten går som før. En app er en egen aktør, så regelsett kan stenge den ute fra main og tagger uten å ramme eieren. Et personlig token ville handlet med eierens rettigheter.

1. Opprett appen under Settings, Developer settings, GitHub Apps, New GitHub App. Gi den et navn og repoets adresse som Homepage URL, og slå av Webhook (Active).
2. Under Repository permissions settes Contents til Read and write og Pull requests til Read and write. Metadata med Read følger med av seg selv. Ingen andre, heller ikke Workflows, så appen kan ikke endre workflowene, og ingen Organization eller Account permissions.
3. Under Where can this GitHub App be installed velges Only on this account. Opprett appen.
4. Noter Client ID på appens side, og lag en privatnøkkel under Private keys (Generate a private key). Nøkkelfilen lastes ned én gang.
5. Installer appen under Install App, og velg Only select repositories med bare dette repoet.
6. Lagre to repository secrets under repoets Settings, Secrets and variables, Actions: `SATS_PR_APP_CLIENT_ID` med Client ID og `SATS_PR_APP_PRIVATE_KEY` med hele innholdet i nøkkelfilen. Slett nøkkelfilen lokalt etterpå.
7. Lag et regelsett for main under repoets Settings, Rules, Rulesets, New branch ruleset: Target branches er Include default branch, Enforcement status er Active, og reglene er Restrict updates, Restrict deletions og Block force pushes. Bypass list er Repository admin, så eieren slipper gjennom og appen ikke gjør det.
8. Lag et regelsett for tagger under New tag ruleset: Target tags er Include all tags, og reglene er Restrict updates og Restrict deletions. Bypass list er Repository admin. Restrict creations kan ikke brukes på et repo eid av en personlig konto, fordi release-workflowen lager taggen som GitHub Actions, og GitHub tillater bare den aktøren i unntakslisten for repoer i en organisasjon. Appen kan derfor opprette en ny tagg, men ikke flytte eller slette en som finnes.
9. Kjør workflowen for hånd fra main med `torrkjoring` og les planen i sammendraget før første ekte kjøring.

Innstillingen «Allow GitHub Actions to create and approve pull requests» trengs ikke, fordi PR-ene ikke lages med `GITHUB_TOKEN`. PR-ene får appen som forfatter.

Dette er fortsatt risiko etter oppsettet:

- Appen kan pushe, force-pushe og slette alle grener som ikke er dekket av et regelsett, ikke bare grenene under `satser/`, og den kan opprette, endre og lukke alle pull requests i repoet. Jobben gjør bare det første for sine egne grener, men tokenet kan mer enn jobben.
- Privatnøkkelen ligger som secret. Den som kan endre workflowene eller kjøre en workflow med secrets, kan hente den ut og lage tokens selv, med appens rettigheter, til nøkkelen er slettet under appens Private keys.
- Tokenet lever i jobben til den er ferdig. Kode som kjører i publiseringssteget, kan bruke det. Det steget kjører bare repoets eget script fra main med runnerens python3, gh og git. Actions er pinnet på commit-SHA, men en feil i dem eller i runneren rammer også dette.
- En PR fra appen får CI som andre PR-er, og en sats-PR som eieren merger, går til main som vanlig. Kontrollen av tallene er fortsatt eierens.

## Testing

[Start en lokal Home Assistant med testdata](testlab.md) for å prøve en endring eller gjenskape en feil.

Kjør `just test` før en tariffendring. Oppgi nettselskap, kildelenke, virkningsdato og endrede satser i PR-en. Se [testguiden](testing.md).

## Fusjon av nettselskaper

Legg inn gammel og ny ID i `DSO_MIGRATIONS` og fjern den utfasede oppføringen fra `DSO_LIST`. Ved reversert fusjon kan du fjerne migreringsregelen og legge tilbake det aktive selskapet.
