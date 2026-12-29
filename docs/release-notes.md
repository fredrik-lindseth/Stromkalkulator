# Endringslogg og release

## En sluppet seksjon er historikk

Kjør `gh release list` før du skriver. Er øverste CHANGELOG-seksjon publisert, oppretter du `## [Ikke sluppet]`. Versjonen i manifestet er ikke nok til å avgjøre det. Formatet ser du med `gh release view <tagg> --json body -q .body`.

## Skriv for Marketplace i Home Assistant

`CHANGELOG.md` er kilden til både full endringslogg og Marketplace-noten. Skriv det brukeren merker, på vanlig språk og med ett punkt per endring. Krediter feilrapporter med `@brukernavn` og sak.

- Merk brukerrettede punkter med `<!--kort-->` på slutten. De vises i oppdateringsvarselet i Home Assistant. En ny seksjon har ett til åtte slike punkter, hvert på én eller to setninger og høyst 200 tegn om hva som blir annerledes. Detaljer, grenseverdier og attributtnavn står i et eget, umerket punkt.
- Bruk `### Dette må du gjøre selv` bare når oppgraderingen krever en handling. Punktene her kommer først i Marketplace og trenger ikke merke.
- Bruk kategoriene **Fikset**, **Lagt til**, **Endret**, **Verifisert** og **Dokumentert** etter behov. Skriv avsnitt og punkter på én linje.
- Bruk relative lenker til filer som finnes. Generatoren binder dem til releasetaggen.

Les teksten slik brukeren får den før publisering.

```bash
python3 scripts/release_notes.py "Ikke sluppet" --kort
python3 scripts/release_notes.py X.Y.Z
```

Med `--kort` ser du Marketplace-noten, uten ser du hele seksjonen. Tomme seksjoner og ugyldige lenker stopper genereringen.

## Publisering

1. Gi `## [Ikke sluppet]` versjonsnummer og les den korte noten med `python3 scripts/release_notes.py X.Y.Z --kort`.
2. Oppdater `manifest.json` og `pyproject.toml`. Kjør `uv lock` og ta med `uv.lock`.
3. Kjør [testene](testing.md#testmiljøer). Ved endringer i releaseflyten, les også resultatet fra `just release-plan`.
4. Commit på en gren, push grenen og åpne en PR mot `main`. Vent til `Releaseport` er grønn.
5. Merge PR-en. **Mergen slipper versjonen**: den starter `release.yml`, som kjører CI på nytt for mergecommiten og publiserer når porten er grønn.

### Pull requests

`main` tar ikke imot direkte push, heller ikke fra eieren. En PR kan merges når `Releaseport` er grønn og grenen er oppdatert mot `main`. Godkjenning kreves ikke.

- Bruk merge eller squash. GitHub signerer ikke commitene når du velger rebase, og da stemmer ikke [SECURITY.md](../SECURITY.md) lenger.
- Ikke skriv `[skip ci]`. I siste commit på grenen gjør det at `Releaseport` aldri kjører, så PR-en blir stående til du pusher en ny commit. I mergecommiten gjør det at `release.yml` ikke starter.

### Releaseporten

Full unit-suite, kvalitetssjekker, begge HA-målene, current-E2E, HACS-validering og Hassfest må lykkes for samme kandidat-SHA. [Testbeviset](testing.md#testbevis-fra-fakturaavstemmingen) fra unit-suiten valideres og legges ved som `domain-evidence.zip`. Docker-labens [oppgradering og vakthold](../tests_e2e/README.md#hva-som-sjekkes) kjøres separat.

`release.yml` publiserer fra `main` eller en `v*`-tagg, og `scripts/release_publish.py` kontrollerer at commiten ligger på hovedgrenen. Scriptet bygger ZIP fra git-objektene, verifiserer attestasjonen mot repo, SHA, workflow og ZIP-hash og binder taggen til samme SHA. ZIP, attestasjonen som `stromkalkulator.zip.intoto.jsonl` og testbevis lastes opp til et utkast og leses tilbake før utgivelsen publiseres. En låst utgivelse kan ikke få filer i ettertid.

Dispatch med `proveslipp` er for versjon `0.0.0`, som publiseres som prerelease uten `latest`.

### Når noe feiler halvveis

Kjør **Re-run failed jobs** på samme SHA, eller start workflowen på taggen. Riktig tagg, utkast og gyldige vedlegg gjenbrukes. Jobben stopper hvis taggen eller utkastet gjelder en annen SHA, eller hvis ZIP eller testbevis ikke kan valideres. Finn ut hvorfor før du fjerner et feilaktig utkast eller vedlegg. Publiserte tagger skal ligge fast.

### Se hva som ville skjedd

```bash
just release-zip
just release-plan
just release-verify vX.Y.Z
```

Disse kommandoene skriver ingenting til GitHub. Dispatch med `dry_run` stanser før publisering, men workflowen kan fortsatt opprette en attestasjon. Brukere som vil kontrollere en utgivelse, følger [verifiseringsveiledningen](../SECURITY.md#verifiser-en-utgivelse).

ZIP-er til og med v1.16.0 er ikke bygget reproduserbart og må sammenlignes fil for fil. I v1.16.0 stemmer filinnholdet med taggen, men taggen peker på `9dad0dd` og attestasjonen på `c7e7c70`, så `just release-verify v1.16.0` feiler.

## Retting etter publisering

Må en publisert note korrigeres, retter du CHANGELOG og gjør samme endring i release-teksten. `gh release edit --notes` erstatter hele teksten, så hent den først og behold eldre verifiserings- og commit-deler.
