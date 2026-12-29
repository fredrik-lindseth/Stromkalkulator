# Endringslogg og release

## En sluppet seksjon er historikk

Kjør `gh release list` før du skriver. Er øverste CHANGELOG-seksjon publisert, opprett `## [Ikke sluppet]`. Hent siste brukertekst med `gh release view <tagg> --json body -q .body` for å se formatet. Manifestversjonen alene avgjør ikke hvor en ny endring hører hjemme.

## Skriv for Marketplace i Home Assistant

`CHANGELOG.md` er kilden til både full endringslogg og Marketplace-noten. Bruk vanlig språk og ett punkt per konkret endring. Ta med det brukeren merker, og krediter feilrapporter med `@brukernavn` og sak. Legg tekniske detaljer i full logg eller lenk til dokumentasjonen.

- Merk brukerrettede punkter med `<!--kort-->` på slutten. En ny seksjon må ha minst ett merket punkt, og høyst åtte. De merkede punktene er det brukeren leser i oppdateringsvarselet i Home Assistant, så hvert av dem er én eller to setninger på høyst 200 tegn om hva som blir annerledes. Detaljer, grenseverdier og attributtnavn står i et eget, umerket punkt.
- Bruk `### Dette må du gjøre selv` når oppgraderingen krever en handling. Punktene her blir med først i Marketplace uten merke. Utelat overskriften hvis ingen handling kreves.
- Bruk kategoriene **Fikset**, **Lagt til**, **Endret**, **Verifisert** og **Dokumentert** etter behov. Skriv avsnitt og punkter på én linje.
- Legg relative lenker til filer som finnes. Generatoren binder dem til releasetaggen. En lenke som bare har et anker, peker på endringsloggen for taggen.

Les teksten slik brukeren får den før publisering.

```bash
python3 scripts/release_notes.py "Ikke sluppet" --kort
python3 scripts/release_notes.py X.Y.Z
```

Uten `--kort` vises hele seksjonen. Marketplace får de merkede punktene, oppgraderingshandlinger og lenke til full logg. Manglende eller tom seksjon, ugyldig relativ lenke eller tom handlingskategori stopper genereringen.

## Publisering

1. Gi `## [Ikke sluppet]` versjonsnummer og les den korte noten med `python3 scripts/release_notes.py X.Y.Z --kort`.
2. Oppdater `manifest.json` og `pyproject.toml`. Kjør `uv lock` og ta med `uv.lock`.
3. Kjør [testene](testing.md#testmiljøer). Ved endringer i releaseflyten, les også resultatet fra `just release-plan`.
4. Commit og push til main. `release.yml` kjører CI og publiserer når porten er grønn.

### Releaseporten

Full unit-suite, kvalitetssjekker, begge HA-målene, current-E2E, HACS-validering og Hassfest må lykkes for samme kandidat-SHA. Docker-labens [oppgradering og vakthold](../tests_e2e/README.md#hva-som-sjekkes) kjøres separat. CI kjører unit-suiten i deler og setter delbevisene sammen til ett [testbevis](testing.md#testbevis-fra-fakturaavstemmingen) med samme innhold som `just test-evidence` gir. Mangler en del, skrives det ikke noe bevis, og porten stopper. Beviset valideres og legges ved som `domain-evidence.zip`.

`release.yml` tillater publisering fra `main` eller en `v*`-tagg. `release_publish.py` kontrollerer at commiten ligger på hovedgrenen. Dispatch med `proveslipp` er for versjon `0.0.0`, som publiseres som prerelease uten `latest`.

`scripts/release_publish.py` bygger ZIP fra git-objektene for kandidaten og verifiserer attestasjon mot repo, SHA, workflow og ZIP-hash. Taggen bindes til samme SHA. ZIP og testbevis lastes opp til et utkast og kontrolleres ved å lese dem tilbake. Publisering er siste steg.

### Når noe feiler halvveis

Kjør **Re-run failed jobs** på samme SHA, eller start workflowen på taggen. Flyten gjenbruker riktig tagg, utkast og gyldige vedlegg. En tagg eller et utkast for en annen SHA stopper jobben. Det gjør også en ZIP eller et testbevis som ikke kan valideres. Undersøk forskjellen før du eventuelt fjerner et feilaktig utkast eller vedlegg. Publiserte tagger skal ligge fast.

### Se hva som ville skjedd

```bash
just release-zip
just release-plan
just release-verify vX.Y.Z
```

Disse kommandoene skriver ingenting til GitHub. Dispatch med `dry_run` stanser før publisering, men workflowen kan fortsatt opprette en attestasjon. Brukere som vil kontrollere en utgivelse, følger [verifiseringsveiledningen](../SECURITY.md#verifiser-en-utgivelse).

ZIP-er til og med v1.16.0 er ikke bygget reproduserbart og må sammenlignes fil for fil. I v1.16.0 stemmer filinnholdet med taggen, men taggen peker på `9dad0dd` og attestasjonen på `c7e7c70`, så `just release-verify v1.16.0` feiler.

## Retting etter publisering

Bevar publisert historikk. Hvis en publisert note må korrigeres, rett kilden i CHANGELOG og speil endringen i release-bodyen. `gh release edit --notes` erstatter hele teksten. Hent den eksisterende teksten først og behold eldre verifiserings- og commit-deler.
