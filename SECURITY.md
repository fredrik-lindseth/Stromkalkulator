# Sikkerhet og verifisering

## Verifiser en utgivelse

Last ned `stromkalkulator.zip` fra [utgivelsen på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/releases/latest). Dette er filen Marketplace installerer. Verifiser [byggattestasjonen](https://docs.github.com/en/actions/security-for-github-actions/using-artifact-attestations/using-artifact-attestations-to-establish-provenance-for-builds) med GitHub CLI.

```bash
gh attestation verify stromkalkulator.zip --repo fredrik-lindseth/Stromkalkulator
```

Se etter `Verification succeeded!` og sjekk commit og workflow i resultatet.

Fra en klone kan du kontrollere tagg, ZIP og attestasjon samlet.

```bash
just release-verify vX.Y.Z
```

Fra versjonen etter v1.16.0 kan du også bygge ZIP på nytt og sammenligne SHA256.

```bash
python3 scripts/release_publish.py build --sha vX.Y.Z --output /tmp/stromkalkulator.zip
sha256sum stromkalkulator.zip /tmp/stromkalkulator.zip
```

ZIP-er til og med v1.16.0 verifiseres fil for fil. I v1.16.0 stemmer filinnholdet med taggen, men taggen peker på `9dad0dd` og attestasjonen på `c7e7c70`. Den strenge kontrollen feiler på denne forskjellen.

## Rapportere sikkerhetsproblemer

Kontakt vedlikeholderen direkte eller opprett en [sak på GitHub](https://github.com/fredrik-lindseth/Stromkalkulator/issues).
