"""Vokter at det bare finnes én måte å kjøre testene på.

Bakgrunnen er konkret: `just test` og docs kjørte ekte-HA-testen i unit-miljøet
og feilet på collection, mens CI ekskluderte den riktig, og `ruff check` i
AGENTS.md var smalere enn det pre-commit faktisk kjørte. Begge deler er sprik
mellom filer som skal si det samme, og begge fikk stå fordi ingenting leste dem
sammen.

Denne fila leser justfile, AGENTS.md, docs/testing.md, docs/development.md,
docs/aarsskifte.md, .pre-commit-config.yaml og .github/workflows/ci.yml, og
feiler når de ikke er enige. Den kjører ingen tester; den sjekker at
kommandoene er de samme.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]

JUSTFILE = REPO / "justfile"
AGENTS = REPO / "AGENTS.md"
TESTING = REPO / "docs" / "testing.md"
DEVELOPMENT = REPO / "docs" / "development.md"
AARSSKIFTE = REPO / "docs" / "aarsskifte.md"
PRECOMMIT = REPO / ".pre-commit-config.yaml"
CI = REPO / ".github" / "workflows" / "ci.yml"
HACS = REPO / "hacs.json"
UV_LOCK = REPO / "uv.lock"

# Filene som har lov til å nevne en HA-versjon i klartekst. Hver forekomst
# sjekkes mot hacs.json og uv.lock, så en kopi som ikke er oppdatert feller.
FILER_MED_HA_VERSJON = (JUSTFILE, AGENTS, TESTING, DEVELOPMENT, REPO / "pyproject.toml", HACS)

HA_VERSJON = re.compile(r"\b20\d\d\.\d+\.\d+\b")

# Flagg som velger bort tester. Settes et av dem likt i planen og i hver del,
# krymper suiten likt overalt, og sammenslåingen ser ingen forskjell.
KRYMPER_SUITEN = ("-m", "-k", "--lf", "--last-failed", "--ignore", "--ignore-glob", "--deselect")


def _krympeflagg(kommando: str) -> list[str]:
    """Flaggene i kommandoen som velger bort tester, også skrevet som `--flagg=verdi`."""
    return [ord_ for ord_ in kommando.split() if ord_.split("=", 1)[0] in KRYMPER_SUITEN]


# Oppskriftene som utgjør testinngangen. Andre just-oppskrifter (deploy,
# snapshot, verify) er ikke denne filas ansvar.
TEST_RECIPES = {
    "test",
    "test-unit",
    "test-fast",
    "test-push",
    "test-unit-fast",
    "test-evidence",
    "test-shards",
    "test-evidence-shard",
    "test-evidence-merge",
    "test-coverage-merge",
    "check",
    "check-ha-typer",
    "test-ha",
    "test-e2e",
}

HA_TARGETS = {"minimum", "current"}

# HAs egen testpakke finnes ikke for minimumsversjonen. Det ene navnet er
# prefiks av det andre, så de sammenlignes hele.
HA_TESTPAKKER = {
    "ha-minimum": "pytest-homeassistant-custom-component",
    "ha-current": "pytest-homeassistant",
}

# Det `just check` faktisk skal gjøre. Vakten sjekket at oppskriften het
# «check», ikke at den kjørte noe, så mypy, ruff format eller vulture kunne
# falle ut uten at noe felte. Bredden står med: `ruff check .` dekker hele
# repoet, og en smalning til custom_components/ ville gått grønt på scripts/.
CHECK_KOMMANDOER: tuple[tuple[str, str], ...] = (
    ("ruff check .", "ruff"),
    ("ruff format --check .", "format"),
    ("mypy custom_components/stromkalkulator/", "mypy"),
    ("vulture custom_components/stromkalkulator", "vulture"),
)

DOCS_MED_KOMMANDOER = (AGENTS, TESTING, DEVELOPMENT, AARSSKIFTE)

# Testpakkescriptet importerer yaml, og systemets python3 har ikke pyyaml.
# Oppskriften stoppet derfor på importen før noe ble sjekket. Unit-miljøet har
# pyyaml låst i uv.lock, så oppskriftene kjører scriptet der. Verdien er
# flagget oppskriften må sende videre.
TESTPAKKE_OPPSKRIFTER = {
    "sjekk-testpakke": "--host",
    "oppdater-testpakke-aar": "--oppdater-aar",
}
UNIT_MILJO = "UV_PROJECT_ENVIRONMENT=.venv-unit uv run --frozen --python 3.13 --group unit"


def _ha_versjon_per_mal(recipes: dict[str, list[str]]) -> dict[str, str]:
    """HA-versjonen hver ha-gruppe faktisk løser til, lest ut av uv.lock.

    Gruppene pinner en plugin-versjon, og det er den som drar inn
    homeassistant. Uten dette oppslaget kan noen heve hacs.json uten at
    `just test-ha target=minimum` tester noe annet enn før.
    """
    lock = tomllib.loads(_les(UV_LOCK))
    pakker = [p for p in lock["package"] if p["name"] == "homeassistant"]
    assert pakker, "uv.lock har ingen homeassistant. Da vakter denne testen ingenting."

    kropp = "\n".join(recipes["test-ha"])
    per_mal: dict[str, str] = {}
    for mal in sorted(HA_TARGETS):
        (python,) = re.findall(rf"^\s*{mal}\)\s*python=(3\.\d+)", kropp, re.MULTILINE)
        treff = [p for p in pakker if any(python in m for m in p.get("resolution-markers", []))]
        assert len(treff) == 1, (
            f"fant {len(treff)} homeassistant i uv.lock for Python {python} ({mal}); forventet nøyaktig én"
        )
        per_mal[mal] = treff[0]["version"]
    return per_mal


def _les(sti: Path) -> str:
    assert sti.is_file(), f"{sti.relative_to(REPO)} finnes ikke"
    return sti.read_text(encoding="utf-8")


def _just_recipes() -> dict[str, list[str]]:
    """Oppskriftsnavn til kroppslinjer, lest rett fra justfile.

    Parseren er med vilje enkel: en oppskrift starter i kolonne 0 på formen
    `navn [parametre]:` (ikke `:=`, som er variabeltilordning), og kroppen er
    de innrykkede linjene under.
    """
    recipes: dict[str, list[str]] = {}
    gjeldende: str | None = None
    for linje in _les(JUSTFILE).splitlines():
        if linje.startswith((" ", "\t")):
            if gjeldende:
                recipes[gjeldende].append(linje.strip())
            continue
        if not linje.strip() or linje.startswith("#"):
            continue
        treff = re.match(r"^([a-zA-Z][\w-]*)((?:\s+[^:\n]*)?):(?!=)\s*(.*)$", linje)
        if treff:
            gjeldende = treff.group(1)
            recipes.setdefault(gjeldende, [])
            # `test: test-unit check` har avhengighetene etter kolonet.
            if treff.group(3):
                recipes[gjeldende].append("# avhengigheter: " + treff.group(3))
        else:
            gjeldende = None
    return recipes


@pytest.fixture(scope="module")
def recipes() -> dict[str, list[str]]:
    return _just_recipes()


def test_justfile_har_hele_testinngangen(recipes: dict[str, list[str]]) -> None:
    mangler = TEST_RECIPES - recipes.keys()
    assert not mangler, f"justfile mangler oppskriftene {sorted(mangler)}"


def test_just_test_er_unit_pluss_kvalitet(recipes: dict[str, list[str]]) -> None:
    """`just test` skal ikke kunne bli noe annet enn de to andre til sammen."""
    kropp = " ".join(recipes["test"])
    assert "test-unit" in kropp and "check" in kropp, (
        "`just test` skal være test-unit + check, ellers betyr AGENTS.md sin "
        f"ene kommando noe annet enn den sier. Fant: {kropp!r}"
    )
    assert "test-e2e" not in kropp, "Docker skal ikke inngå i vanlig lokal just test"
    assert "--require-domain-inventory" in kropp, "Full kontroll må kreve alle referansemåneder"


def test_hurtigkontrollen_har_samme_miljo_og_beholder_kvalitet(recipes):
    full = " ".join(recipes["test-unit"])
    fast = " ".join(recipes["test-unit-fast"])
    assert fast == full.replace("pytest tests/", 'pytest tests/ -m "not full_replay"')
    assert "test-unit-fast" in " ".join(recipes["test-fast"])
    assert "check" in " ".join(recipes["test-fast"])
    config = tomllib.loads(_les(REPO / "pyproject.toml"))["tool"]["pytest"]["ini_options"]
    assert "--strict-markers" in config["addopts"]
    assert any(marker.startswith("full_replay:") for marker in config["markers"])
    assert not _krympeflagg(config["addopts"])


@pytest.mark.parametrize(
    "flagg",
    [
        "-m slow",
        "-k avregning",
        "--lf",
        "--last-failed",
        "--ignore tests/test_avregning.py",
        "--ignore=tests/test_avregning.py",
        "--ignore-glob=tests/test_a*",
        "--deselect tests/test_avregning.py::test_x",
        "--deselect=tests/test_avregning.py::test_x",
    ],
)
def test_flagg_som_velger_bort_tester_oppdages(flagg: str) -> None:
    assert _krympeflagg(f"just test-unit --require-domain-inventory {flagg}")


def test_fulltestens_egne_flagg_regnes_ikke_som_bortvalg() -> None:
    assert not _krympeflagg(
        "just test-unit --require-domain-inventory --domain-evidence-dir dist/domain-evidence"
        " --domain-shard juni_2026 --cov=custom_components/stromkalkulator --cov-report="
    )


def test_evidens_krever_hele_suiten_og_maanedsinventaret(recipes):
    kropp = " ".join(recipes["test-evidence"])
    assert kropp.startswith("just test-unit ")
    assert "--require-domain-inventory" in kropp
    assert "--domain-evidence-dir dist/domain-evidence" in kropp
    assert not _krympeflagg(kropp)
    full = " ".join(recipes["test-unit"])
    assert not _krympeflagg(full)


def test_en_del_er_fulltesten_med_samme_krav_og_bare_delvalget_i_tillegg(recipes):
    """Delene til sammen skal være `just test-evidence`, ikke en slankere kontroll."""
    full = " ".join(recipes["test-evidence"])
    del_ = " ".join(recipes["test-evidence-shard"])
    assert del_.startswith("just test-unit ")
    assert "--require-domain-inventory" in full and "--require-domain-inventory" in del_
    assert "--domain-evidence-dir dist/domain-evidence-parts/{{quote(shard)}}" in del_
    assert "--domain-shard {{quote(shard)}}" in del_
    assert not _krympeflagg(del_)

    liste = " ".join(recipes["test-shards"])
    assert liste.startswith("just test-unit --domain-shard-list ")
    assert not _krympeflagg(liste)

    samle = " ".join(recipes["test-evidence-merge"])
    assert "scripts/merge_domain_evidence.py" in samle
    assert "--output dist/domain-evidence" in samle.replace("dist/domain-evidence-parts", "")


def test_dekningen_maales_med_sporeren_som_taaler_maanedslopene() -> None:
    """Standardsporeren tredobler tiden for et månedsløp. Se pyproject.toml."""
    coverage = tomllib.loads(_les(REPO / "pyproject.toml"))["tool"]["coverage"]["run"]
    assert coverage["core"] == "sysmon"
    # Delene måles hver for seg og settes sammen, så filnavnene må være
    # uavhengige av hvor utsjekken ligger, og filer ingen del rørte må telle.
    assert coverage["relative_files"] is True
    assert coverage["source"] == ["custom_components/stromkalkulator"]


def test_just_check_kjorer_alle_fire_sjekkene(recipes: dict[str, list[str]]) -> None:
    """AGENTS.md lover fire sjekker. Faller én ut, skal vakten felle det."""
    kropp = "\n".join(recipes["check"])
    for kommando, _ in CHECK_KOMMANDOER:
        assert kommando in kropp, (
            f"`just check` kjører ikke {kommando!r}. AGENTS.md lover ruff check, "
            "ruff format --check, mypy og vulture, og det er denne oppskriften "
            "som er lovet."
        )


def test_agents_md_navngir_de_samme_fire_sjekkene() -> None:
    """Teksten skal ikke kunne love tre av fire uten at noe sier fra."""
    tekst = _les(AGENTS)
    for _, verktoy in CHECK_KOMMANDOER:
        assert verktoy in tekst, (
            f"AGENTS.md nevner ikke {verktoy} i «Før commit», men `just check` kjører den"
        )


def test_just_test_unit_kjorer_hele_testtreet(recipes: dict[str, list[str]]) -> None:
    """En smalning til én fil ville gitt grønt på resten uten å si fra."""
    kropp = " ".join(recipes["test-unit"])
    assert re.search(r"pytest tests/(?:\s|$|\{)", kropp), (
        f"`just test-unit` kjører ikke hele tests/. Fant: {kropp!r}"
    )


def test_alle_just_kommandoer_i_docs_finnes(recipes: dict[str, list[str]]) -> None:
    """En doc som viser til en oppskrift som ikke finnes, er verre enn ingen doc."""
    for sti in DOCS_MED_KOMMANDOER:
        for navn in re.findall(r"just ([a-zA-Z][\w-]*)", _les(sti)):
            assert navn in recipes, (
                f"{sti.relative_to(REPO)} viser til `just {navn}`, som ikke finnes i justfile"
            )


def test_docs_har_ingen_gammel_pipx_kommando() -> None:
    """pipx-kommandoen var den gamle inngangen, og den samlet ekte-HA-testen."""
    for sti in DOCS_MED_KOMMANDOER:
        tekst = _les(sti)
        assert "pipx run" not in tekst, (
            f"{sti.relative_to(REPO)} står igjen med den gamle pipx-kommandoen. "
            "Den er erstattet av just-oppskriftene."
        )
        assert "test_smoke_ha" not in tekst, (
            f"{sti.relative_to(REPO)} viser til tests/test_smoke_ha.py, som er flyttet til tests_ha/"
        )


def test_ekte_ha_testen_er_flyttet_ut_av_unit_treet() -> None:
    assert not (REPO / "tests" / "test_smoke_ha.py").exists(), (
        "tests/test_smoke_ha.py er flyttet til tests_ha/; den kan ikke samles i unit-miljøet"
    )
    ha_tester = sorted((REPO / "tests_ha").glob("test_*.py"))
    assert ha_tester, "tests_ha/ har ingen testfiler. Tom collection er rødt, ikke grønt."
    assert (REPO / "tests_ha" / "conftest.py").is_file()
    assert (REPO / "tests_e2e" / "README.md").is_file()


def test_gruppene_i_pyproject_er_de_justfile_bruker(recipes: dict[str, list[str]]) -> None:
    pyproject = tomllib.loads(_les(REPO / "pyproject.toml"))
    grupper = set(pyproject["dependency-groups"])
    assert grupper == {"unit", "kvalitet", "ha-minimum", "ha-current"}, (
        f"uventede dependency-grupper: {sorted(grupper)}"
    )

    brukt = set()
    for kropp in recipes.values():
        brukt |= set(re.findall(r"--group \"?([\w-]+)", " ".join(kropp)))
    # `ha-$mal` settes fra target-variabelen, så den kommer ikke ut av regexen.
    brukt.discard("ha-$mal")
    assert {"unit", "kvalitet"} <= brukt, f"justfile bruker ikke unit og kvalitet: {sorted(brukt)}"


def test_ha_matrisen_er_den_samme_i_justfile_ci_og_docs(recipes: dict[str, list[str]]) -> None:
    kropp = "\n".join(recipes["test-ha"])
    i_justfile = {m for m in HA_TARGETS if re.search(rf"^\s*{m}\)", kropp, re.MULTILINE)}
    assert i_justfile == HA_TARGETS, (
        f"`just test-ha` godtar {sorted(i_justfile)}, forventet {sorted(HA_TARGETS)}"
    )

    ci = yaml.safe_load(_les(CI))
    i_ci = set(ci["jobs"]["test-ha"]["strategy"]["matrix"]["target"])
    assert i_ci == HA_TARGETS, f"ci.yml kjører {sorted(i_ci)}, justfile godtar {sorted(HA_TARGETS)}"

    testing = _les(TESTING)
    for mal in HA_TARGETS:
        assert f"just test-ha target={mal}" in testing, (
            f"docs/testing.md nevner ikke `just test-ha target={mal}`"
        )


def test_python_versjonene_i_justfile_star_i_docs(recipes: dict[str, list[str]]) -> None:
    """Matrisen i docs/testing.md skal ikke kunne råtne bort fra justfile."""
    tabell = _les(TESTING)
    for navn in ("test-unit", "check", "test-ha"):
        for versjon in re.findall(r"--python \"?3\.(\d+)", " ".join(recipes[navn])):
            assert f"3.{versjon}" in tabell, (
                f"justfile kjører {navn} på Python 3.{versjon}, men docs/testing.md nevner den ikke"
            )
    for versjon in re.findall(r"python=(3\.\d+)", "\n".join(recipes["test-ha"])):
        assert versjon in tabell, (
            f"`just test-ha` kjører Python {versjon}, men docs/testing.md nevner den ikke"
        )


def test_testpakkene_er_laast_og_star_i_docs(recipes: dict[str, list[str]]) -> None:
    """HA-versjonen følger av testpakken, så begge må stå samme sted."""
    grupper = tomllib.loads(_les(REPO / "pyproject.toml"))["dependency-groups"]
    testing = _les(TESTING)
    for gruppe, pakke in HA_TESTPAKKER.items():
        testpakker = [krav for krav in grupper[gruppe] if krav.startswith("pytest-homeassistant")]
        assert len(testpakker) == 1, f"{gruppe} skal ha nøyaktig én testpakke, har {testpakker}"
        navn, _, versjon = testpakker[0].partition("==")
        assert navn == pakke, f"{gruppe} skal bruke {pakke}, ikke {navn}"
        assert versjon, f"{gruppe} må låse {pakke} til en eksakt versjon"
        assert f"`{pakke}` {versjon}" in testing, (
            f"{gruppe} er låst til {pakke} {versjon}, men docs/testing.md nevner den ikke"
        )
        if gruppe == "ha-current":
            assert versjon == _ha_versjon_per_mal(recipes)["current"], (
                "pytest-homeassistant har samme versjonsnummer som HA, men uv.lock løser en annen HA"
            )


def test_ha_testene_henter_hjelpere_bare_via_testpakke_modulene() -> None:
    """En direkte import av den ene pakken virker bare i det ene HA-miljøet."""
    direkte = {
        sti.name
        for sti in (REPO / "tests_ha").glob("*.py")
        if re.search(r"^\s*(?:from|import) pytest_homeassistant", _les(sti), re.MULTILINE)
    }
    assert direkte == {"_testpakke.py", "_testpakke_recorder.py"}


def test_typesjekken_bruker_samme_ha_som_current(recipes: dict[str, list[str]]) -> None:
    """Uten HA i miljøet blir alt derfra Any, og sjekken går grønt uten å se noe."""
    kropp = " ".join(recipes["check-ha-typer"])
    assert "--group ha-current" in kropp
    assert "mypy --strict" in kropp
    assert "--ignore-missing-imports" not in kropp
    assert "just check-ha-typer" in _les(CI)


def test_docker_e2e_kjorer_samme_ha_som_current(recipes: dict[str, list[str]]) -> None:
    current = _ha_versjon_per_mal(recipes)["current"]
    for navn in ("compose.yaml", "run.py", "README.md"):
        versjoner = re.findall(r"home-assistant/home-assistant:([\w.]+)", _les(REPO / "tests_e2e" / navn))
        assert versjoner == [current], f"tests_e2e/{navn} bruker HA {versjoner}, men current er {current}"


def test_hooken_kjorer_samme_oppskrift_som_justfile(recipes: dict[str, list[str]]) -> None:
    config = yaml.safe_load(_les(PRECOMMIT))
    (pytest_hook,) = [hook for repo in config["repos"] for hook in repo["hooks"] if hook["id"] == "pytest"]
    entry = pytest_hook["entry"].strip()
    assert entry.startswith("just "), (
        f"pre-commit-hooken kjører {entry!r} og ikke en just-oppskrift. Da kan den gå grønn "
        "på noe annet enn det AGENTS.md ber om."
    )
    navn = entry.split()[1]
    assert navn in recipes, f"pre-commit-hooken kaller `just {navn}`, som ikke finnes"
    assert entry == "just test-push", "Push skal bruke den dokumenterte hurtigkontrollen"
    assert recipes["test-push"][-1].strip() == "just test-fast"
    assert pytest_hook["stages"] == ["pre-push"]
    for repo in config["repos"]:
        for hook in repo["hooks"]:
            assert "test-e2e" not in hook.get("entry", ""), "Docker skal ikke inngå i git-hookene"


def _git(repo: Path, *args: str) -> str:
    miljo = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    ferdig = subprocess.run(
        [
            "git",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            *args,
        ],
        cwd=repo,
        env=miljo,
        capture_output=True,
        text=True,
        check=True,
    )
    return ferdig.stdout.strip()


@pytest.mark.parametrize("committet_feil", [False, True])
def test_push_prover_committen_og_ikke_arbeidstreet(tmp_path: Path, committet_feil: bool) -> None:
    """En halvferdig fil i arbeidstreet skal ikke stoppe push, en committet feil skal."""
    if shutil.which("just") is None:
        pytest.skip("just er ikke installert")
    # Hurtigkontrollen byttes ut med et søk etter filen som skal felle den.
    kilde, antall = re.subn(
        r"^test-fast: .*$",
        "test-fast:\n    test ! -e halvferdig.py",
        _les(JUSTFILE),
        flags=re.MULTILINE,
    )
    assert antall == 1
    _git(tmp_path, "init", "--quiet")
    (tmp_path / "justfile").write_text(kilde, encoding="utf-8")
    (tmp_path / "halvferdig.py").write_text("raise SystemExit", encoding="utf-8")
    _git(tmp_path, "add", "justfile", *(["halvferdig.py"] if committet_feil else []))
    _git(tmp_path, "commit", "--quiet", "-m", "prøve")

    miljo = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    miljo["PRE_COMMIT_TO_REF"] = _git(tmp_path, "rev-parse", "HEAD")
    ferdig = subprocess.run(["just", "test-push"], cwd=tmp_path, env=miljo, capture_output=True, text=True)

    assert (ferdig.returncode != 0) == committet_feil, ferdig.stderr
    assert list((tmp_path / ".worktrees").iterdir()) == [], "Utsjekken skal ryddes også når testene feiler"


def test_ci_kjorer_bare_just_oppskrifter(recipes: dict[str, list[str]]) -> None:
    ci = yaml.safe_load(_les(CI))
    for navn in ("unit-plan", "unit-del", "test-unit", "check", "test-ha"):
        assert navn in ci["jobs"], f"ci.yml mangler jobben {navn}"

    kalt = set()
    for jobb in ci["jobs"].values():
        for steg in jobb.get("steps", []):
            kommando = steg.get("run", "")
            for treff in re.findall(r"\bjust ([a-zA-Z][\w-]*)", kommando):
                kalt.add(treff)
            if any(verktoy in kommando for verktoy in ("pytest ", "ruff ", "mypy ", "coverage ")):
                raise AssertionError(
                    f"ci.yml kjører verktøyet direkte i steget {steg.get('name')!r}. "
                    "Alt som også kjøres lokalt skal gå gjennom en just-oppskrift."
                )
    for navn in kalt:
        assert navn in recipes, f"ci.yml kaller `just {navn}`, som ikke finnes i justfile"
    forventet = {"test-shards", "test-evidence-shard", "test-evidence-merge", "check", "test-ha"}
    assert forventet <= kalt, f"ci.yml kaller bare {sorted(kalt)}; forventet {sorted(forventet)}"


def _just_steg(jobb: dict, oppskrift: str) -> dict:
    (steg,) = [s for s in jobb["steps"] if f"just {oppskrift}" in s.get("run", "")]
    return steg


def test_ci_kjorer_hver_del_av_suiten_med_inventar_og_delbevis() -> None:
    """Delene er det som faktisk kjører testene, så kravene til fulltesten gjelder dem."""
    ci = yaml.safe_load(_les(CI))
    plan = ci["jobs"]["unit-plan"]
    planlinjer = _just_steg(plan, "test-shards")["run"]
    assert "just test-shards dist/domain-shards.json" in planlinjer
    assert not _krympeflagg(planlinjer)
    assert plan["outputs"] == {"shards": "${{ steps.plan.outputs.shards }}"}

    del_ = ci["jobs"]["unit-del"]
    assert del_["needs"] == ["unit-plan"]
    # Delene leses av samlingen. En liste skrevet for hånd her ville kunne
    # mangle en måned; sammenslåingen ville felt det, men først etter kjøringen.
    assert del_["strategy"]["matrix"] == {"shard": "${{ fromJSON(needs.unit-plan.outputs.shards) }}"}
    assert del_["strategy"]["fail-fast"] is False
    assert del_["env"]["SHARD"] == "${{ matrix.shard }}"
    test_steps = [step for step in del_["steps"] if "just test" in step.get("run", "")]
    assert len(test_steps) == 1
    kommando = test_steps[0]["run"]
    assert kommando.startswith('just test-evidence-shard "$SHARD" ')
    assert "${{" not in kommando, "Delnavnet skal inn som miljøvariabel, ikke som tekst i kommandoen"
    assert not _krympeflagg(kommando)
    assert not test_steps[0].get("continue-on-error")
    (artifact,) = [
        step
        for step in del_["steps"]
        if "upload-artifact@" in step.get("uses", "") and "evidence" in step["with"]["name"]
    ]
    assert artifact["if"] == "always()"
    assert artifact["with"]["name"] == "domain-evidence-part-${{ matrix.shard }}-${{ github.sha }}"
    assert artifact["with"]["path"] == "dist/domain-evidence-parts/${{ matrix.shard }}/"
    assert artifact["with"]["if-no-files-found"] == "error"
    assert artifact["with"]["overwrite"] is True, "Samme del må kunne kjøres på nytt"


def test_oppskriftene_for_den_oppdelte_flyten_er_beskrevet() -> None:
    testing = _les(TESTING)
    for oppskrift in ("test-shards", "test-evidence-shard", "test-evidence-merge", "test-coverage-merge"):
        assert f"`just {oppskrift}" in testing, f"docs/testing.md beskriver ikke `just {oppskrift}`"


@pytest.mark.parametrize(("oppskrift", "flagg"), sorted(TESTPAKKE_OPPSKRIFTER.items()))
def test_testpakkescriptet_kjorer_i_det_laaste_unit_miljoet(
    recipes: dict[str, list[str]], oppskrift: str, flagg: str
) -> None:
    assert oppskrift in recipes, f"justfile mangler `just {oppskrift}`"
    kropp = " ".join(recipes[oppskrift])
    assert f"{UNIT_MILJO} python scripts/sjekk_testpakke.py {flagg}" in kropp, (
        f"`just {oppskrift}` kjører ikke scripts/sjekk_testpakke.py {flagg} i unit-miljøet. "
        f"Med systemets python3 stopper den på `import yaml`. Fant: {kropp!r}"
    )


def test_ingen_oppskrift_henter_upinnede_pakker(recipes: dict[str, list[str]]) -> None:
    """`uv run --with` henter nyeste versjon ved kjøring, utenom uv.lock."""
    for navn, kropp in recipes.items():
        assert not re.search(r"uv run\b.*\s--with\b", " ".join(kropp)), (
            f"`just {navn}` bruker `uv run --with`. Legg pakken i en låst gruppe og bruk --group."
        )


def test_testpakkeoppskriftene_er_beskrevet() -> None:
    testing = _les(TESTING)
    for oppskrift in TESTPAKKE_OPPSKRIFTER:
        assert f"`just {oppskrift}" in testing, f"docs/testing.md beskriver ikke `just {oppskrift}`"
    assert "just oppdater-testpakke-aar" in _les(AARSSKIFTE), (
        "docs/aarsskifte.md viser ikke at testpakken skal skrives fra const.py når et år føres inn"
    )


def test_verten_til_testpakken_vises_uten_navnet_paa_parameteren() -> None:
    """`just sjekk-testpakke host=x` sender teksten «host=x» som vertsnavn. Verten skrives alene."""
    for sti in (TESTING, AARSSKIFTE, REPO / "packages" / "stromkalkulator_test.yaml"):
        for linje in _les(sti).splitlines():
            assert not re.search(r"testpakke\s+host=", linje), f"{sti.name}: {linje.strip()}"
    for linje in _les(REPO / "scripts" / "sjekk_testpakke.py").splitlines():
        assert not re.search(r"just \S*testpakke\S*\s+host=", linje), linje.strip()


def test_delene_og_sammenslaaingen_bruker_samme_pinnede_verktoy() -> None:
    """Sammenslåingen krever like verktøyversjoner, så ingen av jobbene kan hente nyeste."""
    ci = yaml.safe_load(_les(CI))
    for navn in ("UV_VERSION", "JUST_VERSION"):
        assert re.fullmatch(r"\d+\.\d+\.\d+", ci["env"][navn]), f"{navn} må være en eksakt versjon"
    for jobb in ("unit-plan", "unit-del", "test-unit"):
        steg = ci["jobs"][jobb]["steps"]
        (uv,) = [s for s in steg if "setup-uv@" in s.get("uses", "")]
        (just,) = [s for s in steg if "setup-just@" in s.get("uses", "")]
        assert uv["with"]["version"] == "${{ env.UV_VERSION }}", jobb
        assert just["with"]["just-version"] == "${{ env.JUST_VERSION }}", jobb


def test_e2e_har_samme_just_versjon_som_ci() -> None:
    """e2e.yml arver ikke env fra ci.yml og må gjenta versjonen. Kopien skal følge kilden."""
    ci = yaml.safe_load(_les(CI))
    e2e = yaml.safe_load(_les(CI.with_name("e2e.yml")))
    (just,) = [s for s in e2e["jobs"]["test-e2e"]["steps"] if "setup-just@" in s.get("uses", "")]
    assert just["with"]["just-version"] == ci["env"]["JUST_VERSION"]


def test_ci_kjorer_sikkerhetssjekken_av_workflowene() -> None:
    """Pinningen av actions håndheves av `just zizmor`. Faller steget ut av CI, gjelder regelen ikke."""
    steg = yaml.safe_load(_les(CI))["jobs"]["check"]["steps"]
    assert any(s.get("run", "").strip() == "just zizmor" for s in steg)
    assert "\nzizmor:\n" in _les(JUSTFILE)


def test_codecov_faar_samlet_dekning_fra_unit_og_begge_ha_maal(recipes: dict[str, list[str]]) -> None:
    jobber = yaml.safe_load(_les(CI))["jobs"]
    ha = jobber["test-ha"]
    steg = _just_steg(ha, "test-ha")
    assert "--cov=custom_components/stromkalkulator" in steg["run"]
    assert not steg.get("continue-on-error")
    assert ha["env"]["COVERAGE_FILE"] == "dist/coverage-parts/coverage.ha-${{ matrix.target }}"
    (arkiv,) = [s for s in ha["steps"] if "upload-artifact@" in s.get("uses", "")]
    assert arkiv["with"]["path"] == "${{ env.COVERAGE_FILE }}"
    assert arkiv["with"]["name"] == "coverage-part-ha-${{ matrix.target }}-${{ github.sha }}"
    assert not arkiv.get("continue-on-error")

    samle = jobber["test-unit"]
    (hent,) = [s for s in samle["steps"] if s.get("with", {}).get("pattern", "").startswith("coverage-")]
    assert hent["with"]["pattern"] == "coverage-part-*-${{ github.sha }}"
    assert hent["with"]["merge-multiple"] is True
    flett = _just_steg(samle, "test-coverage-merge")
    for mal in HA_TARGETS:
        assert f"ha-{mal}" in flett["run"]
    (send,) = [s for s in samle["steps"] if "codecov/codecov-action@" in s.get("uses", "")]
    assert send["if"] == f"steps.{flett['id']}.outcome == 'success'"
    assert send["with"]["files"] == "./coverage.xml"
    assert all(not s.get("continue-on-error") for s in (hent, flett))
    assert send["continue-on-error"]
    flettet = " ".join(recipes["test-coverage-merge"])
    assert "coverage report --show-missing --precision=2 --fail-under=96" in flettet
    # Summen skjuler en svak modul, så kravet per modul må kjøre på samme data.
    assert "coverage json" in flettet
    assert "python3 scripts/dekningskrav.py coverage.json" in flettet
    assert "96 % linjedekning" in _les(REPO / "docs/testing.md")


def test_ci_setter_delene_sammen_til_ett_bevis_for_kandidaten() -> None:
    ci = yaml.safe_load(_les(CI))
    samle = ci["jobs"]["test-unit"]
    assert set(samle["needs"]) == {"unit-plan", "unit-del", "test-ha"}
    (hent,) = [
        step
        for step in samle["steps"]
        if "download-artifact@" in step.get("uses", "") and "evidence" in step["with"]["pattern"]
    ]
    assert hent["with"]["pattern"] == "domain-evidence-part-*-${{ github.sha }}"
    assert hent["with"]["path"] == "dist/domain-evidence-parts"
    assert "merge-multiple" not in hent["with"], "Delbevisene har like filnavn og må ligge i hver sin mappe"
    steg = _just_steg(samle, "test-evidence-merge")
    assert steg["run"].strip() == "just test-evidence-merge dist/domain-evidence-parts"
    for step in (hent, steg):
        assert not step.get("continue-on-error")
        assert "if" not in step

    (artifact,) = [step for step in samle["steps"] if "upload-artifact@" in step.get("uses", "")]
    # Beviset lastes bare opp når sammenslåingen lyktes. Et artefakt med dette
    # navnet skal alltid være et helt og gyldig bevis.
    assert "if" not in artifact
    assert artifact["with"]["name"] == "domain-evidence-${{ github.sha }}"
    assert artifact["with"]["path"] == "dist/domain-evidence/"
    assert artifact["with"]["if-no-files-found"] == "error"
    assert artifact["with"]["overwrite"] is True, "Samme testjobb må kunne kjøres på nytt"
    rekkefolge = [samle["steps"].index(step) for step in (hent, steg, artifact)]
    assert rekkefolge == sorted(rekkefolge)

    port = ci["jobs"]["release-gate"]
    unit_jobber = {"unit-plan", "unit-del", "test-unit"}
    assert unit_jobber <= set(port["needs"])
    (kontroll,) = [step["run"] for step in port["steps"] if "run" in step]
    for jobb in port["needs"]:
        assert f'"{jobb}"' in kontroll, f"Releaseporten venter på {jobb}, men krever ikke at den er grønn"


def test_hacs_json_er_kilden_til_minimumsversjonen(recipes: dict[str, list[str]]) -> None:
    """`just test-ha target=minimum` må teste det hacs.json lover brukerne.

    Uten denne koblingen kan hacs.json heves uten at minimum-miljøet endrer
    seg, og da tester vi noe annet enn løftet.
    """
    lovet = json.loads(_les(HACS))["homeassistant"]
    testet = _ha_versjon_per_mal(recipes)["minimum"]
    assert lovet == testet, (
        f"hacs.json lover HA {lovet}, men ha-minimum i uv.lock løser til {testet}. Hev begge, eller ingen."
    )


def test_ingen_ha_versjon_star_skrevet_for_hand(recipes: dict[str, list[str]]) -> None:
    """Ni kopier av «2025.1.0» hadde ingenting som holdt dem i synk.

    Nå har de det: hver HA-versjon som står i klartekst i justfile, AGENTS.md,
    docs eller pyproject må være en av de to uv.lock faktisk løser.
    """
    gyldige = set(_ha_versjon_per_mal(recipes).values())
    for sti in FILER_MED_HA_VERSJON:
        for linjenr, linje in enumerate(_les(sti).splitlines(), start=1):
            for funnet in HA_VERSJON.findall(linje):
                assert funnet in gyldige, (
                    f"{sti.relative_to(REPO)}:{linjenr} nevner HA {funnet}, men uv.lock "
                    f"løser {sorted(gyldige)}. Rett kopien eller lås gruppen på nytt."
                )


def test_begge_ha_versjonene_star_i_versjonstabellen(recipes: dict[str, list[str]]) -> None:
    tabell = _les(TESTING)
    for mal, versjon in _ha_versjon_per_mal(recipes).items():
        assert versjon in tabell, (
            f"`just test-ha target={mal}` kjører HA {versjon}, men docs/testing.md nevner den ikke"
        )
