# Legg til en fakturamåned

## Hent grunnlaget

1. Arkiver prisene med `just snapshot-kurs` mens måneden er tilgjengelig hos Nord Pool.
2. Lagre originalfakturaen og [Elhub-CSV for samme periode](../research/maaling/elhub-api.md) privat. Legg CSV i `_private/Måleverdier/elhub_<måned>_<år>.csv` og behold kvalitetsmerking.
3. Eksporter timeverdier fra recorderen med [eksportskriptet](../../scripts/research/export_invoice_hourly.py). Se [utviklerkontrollen](utviklerkontroll.md#kontroller-han-data-fra-home-assistant). Bruk filnavnet `tests/fixtures/bkk_<måned>_<år>_hourly.json` for den anonymiserte fixturen.

## Fyll dokumenterte hull

Bruk `scripts/research/fyll_datahull_fra_elhub.py --fixture … --elhub …` for forbruk og `scripts/research/fyll_spothull_fra_nordpool.py --fixture …` for spotpris. Verktøyene merker kilden per time. Ved bekreftet feil i en eksisterende verdi bruker du `--overstyr TIME=BEGRUNNELSE`. Bruk `--angre TIME` for å gjenopprette en overstyrt pris.

Kontroller første time ved månedsskifte mot Elhub. En frossen målerstand siste time forrige måned kan flytte forbruk inn i den nye. Mangler `metadata.tpi_start_kwh`, beregn startverdien fra første målte tellersaldo minus Elhub-forbruket fram dit. Se [HAN-råd](../research/maaling/han-maling.md) og [eksempelet fra september](bkk-september-2026.md#0109-kl-00-bar-med-seg-augusts-siste-time).

## Registrer og test måneden

- Legg fakturatall i `tests/test_faktura_bkk.py` og registrer måneden i `FAKTURAER` i `scripts/research/verify_invoice_hourly.py`.
- Legg måneden til i `MANEDER` i `scripts/research/lag_replay_fixtures.py` og kjør skriptet for Elhub- og Final-fixturer. Oppdater replay-parametriseringen i `tests/test_coordinator_replay.py` og `tests/test_replay_hendelser.py`, og før måneden inn i `tests/replay/inventory.py` slik at releaseporten krever den.
- Kjør [utviklerkontrollen](utviklerkontroll.md), inkludert `just test` og `just verify-norgespris`. Regenerer tabellene med `python3 scripts/research/verify_norgespris_eksakt.py --emit-markdown` og `python3 scripts/research/inject_generated.py`.

## Vurder avvik

Ved komplett Elhub-grunnlag og endelige priser er avvik over 0,01 kr i Norgespris avstemmingsfeil. Vurder recorder-priser og HAN-forbruk separat. Undersøk tariffgrenser, avrunding, målehull og estimerte Elhub-verdier. Se [prisgrunnlaget](../research/priser/norgespris-eksakt-match.md) og [april-rapporten](bkk-april-2026.md) for referanse.

## Publiser rapporten

Legg inn en rapport med fakturalinjer, datadekning og forklaring på avvik. Oppdater [fakturaoversikten](referanse.md) og eventuelle tellinger i dokumentasjonen.

Kjør `python3 scripts/anonymize_invoices.py --inplace --dry-run` før `--inplace`. Bruk lokal `.anonymize_config.json` til å erstatte reelle identifikatorer. Kontroller diffen for navn, adresser, faktura- og kundenumre og målepunkt-ID. Legg bare anonymiserte rapporter og fixturer i git.
