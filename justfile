# Strømkalkulator: repro-targets for research-verifisering.
#
# Krever `just` (https://github.com/casey/just). På macOS: `brew install just`.
# Lag en Makefile-shim om `just` ikke er ønskelig i miljøet ditt.

set shell := ["bash", "-uc"]

default:
    @just --list

# Kjør alle verify-scripts som støtter --emit-markdown og oppdater
# docs/research/_generated/. Krever ikke internett, bruker kun lokale
# fixturer i tests/fixtures/.
verify-all:
    @echo "→ match_norgespris_variants (april 2026)"
    python3 scripts/research/match_norgespris_variants.py --emit-markdown
    @echo "→ match_norgespris_alle_maaneder (alle måneder m/faktura)"
    python3 scripts/research/match_norgespris_alle_maaneder.py --emit-markdown
    @echo "→ match_strommstotte_variants (april 2026)"
    python3 scripts/research/match_strommstotte_variants.py --emit-markdown
    @echo "→ oppdater GENERATED-blokker i docs/research/**/*.md"
    python3 scripts/research/inject_generated.py

# Bare april (raskt fornuftssjekk).
verify-april:
    python3 scripts/research/match_norgespris_variants.py --emit-markdown
    python3 scripts/research/match_strommstotte_variants.py --emit-markdown

# Regenerer snapshot-fixturer (Nord Pool EUR/MWh + Norges Bank EUR/NOK).
# Krever internett.
regen-fixtures start="2026-01-01" end="2026-05-22" area="NO5":
    python3 scripts/research/snapshot_nordpool_eur.py \
        --start {{start}} --end {{end}} --area {{area}} \
        --output tests/fixtures/nordpool_eur_no5_2026.json
    python3 scripts/research/snapshot_nb_eur_nok.py \
        --start {{start}} --end {{end}} \
        --output tests/fixtures/nb_eur_nok_2026.json

# Arkiver Nord Pools daglige EUR/NOK (exchangeRate) og publiserte NOK-kvarterpriser.
# Kjør hver gang du er i repoet (minst månedlig): gratis-API-et rekker bare ~2 mnd
# bakover, så ferske data må fanges før de faller ut. Merger inn i arkivene under
# _private/. Kvarterprisene trengs for eksakt Norgespris-verifisering, se
# docs/research/priser/norgespris-eksakt-match.md.
snapshot-kurs area="NO5":
    python3 scripts/research/snapshot_nordpool_exchangerate.py --area {{area}}
    python3 scripts/research/snapshot_nordpool_nok.py --area {{area}}

# Verifiser Norgespris-linjen mot publiserte Final-priser (alle måneder med dekning).
verify-norgespris:
    python3 scripts/research/verify_norgespris_eksakt.py

# ---------------------------------------------------------------------------
# Testmiljøer
#
# Fire miljøer, fire venv-er, ingen av dem deler sys.modules med hverandre:
#
#   unit + kvalitet   tests/ med stubbet Home Assistant, Python 3.13
#   ha-minimum        tests_ha/ mot ekte HA 2025.1.0 (Python 3.13)
#   ha-current        tests_ha/ mot ekte HA 2026.12.4 (Python 3.14)
#
# Gruppene står i pyproject.toml og er låst i uv.lock. Versjonstabellen med
# begrunnelse står i docs/testing.md. Pre-commit og CI kaller de samme
# oppskriftene, så det finnes ikke en «annen» kommando de kjører.
# ---------------------------------------------------------------------------

# Unit- og replay-testene. Ekstra argumenter sendes videre til pytest.
test-unit *args:
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit pytest tests/ {{args}}

# Raske tester beholder kontrakter, fakturaformler og korte hendelsesreplay.
test-unit-fast *args:
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit pytest tests/ -m "not full_replay" {{args}}

# Komplett fakturakontroll med inventarvakt og etterprøvbare resultatfiler.
test-evidence *args:
    just test-unit --require-domain-inventory --domain-evidence-dir dist/domain-evidence {{args}}

# Delene CI kjører unit-suiten i, som JSON: én per referansemåned og én for resten.
test-shards output="dist/domain-shards.json":
    just test-unit --domain-shard-list {{quote(output)}}

# Én del av suiten med inventarvakt og delbevis. Alle delene til sammen er `just test-evidence`.
test-evidence-shard shard *args:
    just test-unit --require-domain-inventory --domain-evidence-dir dist/domain-evidence-parts/{{quote(shard)}} --domain-shard {{quote(shard)}} {{args}}

# Sett delbevisene sammen til ett fakturabevis. Feiler hvis delene ikke er hele suiten.
test-evidence-merge parts="dist/domain-evidence-parts":
    python3 scripts/merge_domain_evidence.py --parts {{quote(parts)}} --output dist/domain-evidence

# Samlet dekning fra delene, og krav til hver modul.
test-coverage-merge parts="dist/coverage-parts":
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit coverage combine --keep {{quote(parts)}}/coverage.*
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit coverage xml
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit coverage json
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit coverage report --show-missing --precision=2 --fail-under=96
    python3 scripts/dekningskrav.py coverage.json

# Lint, formatsjekk, typer og død kode. Samme verktøyversjoner som hookene.
check:
    UV_PROJECT_ENVIRONMENT=.venv-kvalitet uv run --frozen --python 3.13 --group kvalitet ruff check .
    UV_PROJECT_ENVIRONMENT=.venv-kvalitet uv run --frozen --python 3.13 --group kvalitet ruff format --check .
    UV_PROJECT_ENVIRONMENT=.venv-kvalitet uv run --frozen --python 3.13 --group kvalitet mypy custom_components/stromkalkulator/ --ignore-missing-imports
    UV_PROJECT_ENVIRONMENT=.venv-kvalitet uv run --frozen --python 3.13 --group kvalitet vulture custom_components/stromkalkulator vulture_whitelist.py --min-confidence 80 --exclude "*test*"

# `just check` kjører uten Home Assistant og ser alt derfra som Any, så et feil
# kall mot HA går grønt der.
# Streng typesjekk mot ekte Home Assistant, samme versjon som test-ha current.
check-ha-typer:
    UV_PROJECT_ENVIRONMENT=.venv-ha-typer uv run --frozen --managed-python --python 3.14 --group ha-current --group kvalitet mypy --strict --python-version 3.14 custom_components/stromkalkulator/

# Fuzz egenskapstestene i én testfil med Atheris i så mange sekunder du vil.
# fuzz/run.py har listen over mål. En feil skrives til fuzz/funn/ og blir en
# vanlig test sammen med rettingen.
fuzz maal="avregning_property" sekunder="60":
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p "fuzz/funn/korpus-{{maal}}"
    kjor=(uv run --locked --script fuzz/run.py "{{maal}}" "fuzz/funn/korpus-{{maal}}"
          -max_total_time={{sekunder}} -max_len=1000 -timeout=20 -artifact_prefix=fuzz/funn/)
    if [ "$(uname -sm)" = "Linux x86_64" ]; then
        PYTHONPATH=. "${kjor[@]}"
    else
        docker run --rm --platform linux/amd64 -v "$PWD":/src -w /src \
            -e PYTHONPATH=. -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp --user "$(id -u):$(id -g)" \
            ghcr.io/astral-sh/uv:python3.13-bookworm-slim "${kjor[@]}"
    fi

# Sikkerhetssjekk av workflowene og Dependabot-oppsettet. Feller funn på middels
# og høy; unntakene står med begrunnelse i .github/zizmor.yml. Offline, så en ny
# sårbarhetsmelding hos andre ikke stopper en release uten at noe er endret her.
zizmor:
    uvx zizmor==1.33.1 --offline --strict-collection --min-severity medium .github/

# Full kontroll av kode og referansemåneder. Krever ikke Home Assistant.
test: (test-unit "--require-domain-inventory") check

# Vanlig lokal kontroll før commit og push.
test-fast: test-unit-fast check

# Uten den rene utsjekken samler testene opp uversjonerte filer i arbeidstreet,
# og en halvferdig testfil stopper push av commits den ikke har noe med å gjøre.
# Uten pre-commit prøves HEAD.
# Hurtigkontrollen på committen som pushes, i en ren utsjekk.
test-push:
    #!/usr/bin/env bash
    set -euo pipefail
    sha="$(git rev-parse --verify "${PRE_COMMIT_TO_REF:-HEAD}^{commit}")"
    rot="$(cd "$(git rev-parse --git-common-dir)/.." && pwd)"
    # Git setter disse for hooker i et worktree, og da ville testene som lager
    # egne repoer, skrevet til dette.
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX
    mkdir -p "$rot/.worktrees"
    utsjekk="$(mktemp -d "$rot/.worktrees/push.XXXXXXXX")"
    trap 'git -C "$rot" worktree remove --force "$utsjekk"' EXIT
    git -C "$rot" worktree add --quiet --detach "$utsjekk" "$sha"
    cd "$utsjekk"
    just test-fast

# Ekte Home Assistant. target=minimum er versjonen hacs.json lover,
# target=current er nyeste vi har sett på. Begge skal være grønne.
test-ha target="current" *args:
    #!/usr/bin/env bash
    set -euo pipefail
    # just tar argumenter posisjonelt, men skrivemåten `target=minimum` er den
    # dokumenterte, så prefikset strippes her framfor å bli lest som et navn.
    mal="{{target}}"; mal="${mal#target=}"
    case "$mal" in
        minimum) python=3.13 ;;
        current) python=3.14 ;;
        *) echo "Ukjent target '$mal'. Bruk minimum eller current." >&2; exit 2 ;;
    esac
    # Bare uv sine egne Python-bygg. Med Homebrews 3.14.10 segfaultet tolkeren
    # under avslutningen etter hver kjøring (desember 2026), og fordi den starter
    # som Python.app, ga hver krasj en macOS-dialog.
    UV_PROJECT_ENVIRONMENT=".venv-ha-$mal" uv run --frozen --managed-python --python "$python" \
        --group "ha-$mal" pytest tests_ha -o asyncio_mode=auto {{args}}

# Isolert HA-server fra release-ZIP + anonymiserte timeverdier. Krever Docker.
test-e2e target="current":
    #!/usr/bin/env bash
    set -euo pipefail
    mal="{{target}}"; mal="${mal#target=}"
    python3 tests_e2e/run.py run --target "$mal"

# Filen skal være identisk, alle entitetsreferanser skal finnes, og
# test-sensorene skal stå i en grei tilstand. Exit 1 hvis ikke.
# Scriptet trenger pyyaml, som systemets python3 ikke har, så det kjører i
# unit-miljøet der pyyaml er låst i uv.lock.
# Verten gis som argument alene: `just sjekk-testpakke <vert>`, ikke `host=<vert>`.
# Sjekk at testpakken i repoet er i takt med den som kjører på HA.
sjekk-testpakke host="ha-vert":
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit python scripts/sjekk_testpakke.py --host {{quote(host)}}

# Kjør når et nytt år er ført i const.py, og ved nyttår, så helligdagene dekker
# inneværende og neste år. Kontakter ikke HA. Etterpå: just deploy-testpakke.
# Skriv satsene og helligdagene i testpakken fra const.py.
oppdater-testpakke-aar:
    UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit python scripts/sjekk_testpakke.py --oppdater-aar

# Viser diff først, kopierer bare hvis den er ulik, og ber om restart etterpå
# (HA laster ikke packages på nytt av seg selv). Verten gis som argument alene:
# `just deploy-testpakke <vert>`, ikke `host=<vert>`.
# Legg repoets testpakke ut på HA.
deploy-testpakke host="ha-vert":
    #!/usr/bin/env bash
    set -euo pipefail
    fjern=/config/packages/stromkalkulator_test.yaml
    lokal=packages/stromkalkulator_test.yaml
    tmp=/tmp/stromkalkulator_test_fjern.yaml
    feil=/tmp/stromkalkulator_test_ssh.err
    # ssh svarer 255 på sine egne feil (vert nede, auth, ukjent host). Da vet vi
    # ikke om pakken ligger på HA, og skal ikke vise en diff som later som den
    # mangler. Alt annet enn 0 kommer fra `cat` og betyr at filen ikke finnes.
    set +e
    ssh -o IdentitiesOnly=yes {{host}} "cat $fjern" > "$tmp" 2>"$feil"
    kode=$?
    set -e
    if [[ $kode -eq 255 ]]; then
        echo "ssh mot {{host}} feilet (255). Vet ikke om pakken ligger der, så ingen diff. Avbryter." >&2
        cat "$feil" >&2
        exit 1
    fi
    if [[ $kode -ne 0 ]]; then
        echo "Fant ikke $fjern på {{host}} (cat ga $kode). Pakken er ikke lagt ut ennå."
        : > "$tmp"
    fi
    if diff -u "$tmp" "$lokal" > /tmp/stromkalkulator_test.diff; then
        echo "Testpakken på {{host}} er allerede identisk med repoets. Gjør ingenting."
        exit 0
    fi
    echo "Diff mot {{host}} (fjern → repo):"
    cat /tmp/stromkalkulator_test.diff
    read -r -p "Kopier repoets pakke til {{host}}? [j/N] " svar
    [[ "$svar" == "j" ]] || { echo "Avbrutt."; exit 1; }
    ssh -o IdentitiesOnly=yes {{host}} "cat > $fjern" < "$lokal"
    echo "Kopiert. Start HA på nytt for at pakken skal leses:"
    echo "  ssh -o IdentitiesOnly=yes {{host}} 'ha core restart'"
    echo "Deretter: just sjekk-testpakke {{host}}"

# ---------------------------------------------------------------------------
# Release
#
# Samme kjerne som .github/workflows/release.yml kjører, altså
# scripts/release_publish.py. Ingen av oppskriftene under skriver noe på GitHub;
# publiseringen skjer bare i workflowen, på en commit CI har sett.
# ---------------------------------------------------------------------------

# Bygg HACS-ZIP-en for en commit og skriv sha256-en. Deterministisk: samme
# commit gir byte-lik fil, så den kan sammenlignes med den som ligger ute.
release-zip sha="HEAD":
    python3 scripts/release_publish.py build --sha {{sha}} --output dist/stromkalkulator.zip

# Hva ville releaseflyten gjort med denne commiten? Leser GitHub, skriver ingenting.
release-plan sha="HEAD":
    python3 scripts/release_publish.py plan --sha {{sha}}

# Etterprøv en release som alt er ute: peker taggen, ZIP-en og attestasjonen på
# samme artefakt? Exit 2 hvis ikke.
release-verify tag:
    python3 scripts/release_publish.py verify --sha {{tag}}
