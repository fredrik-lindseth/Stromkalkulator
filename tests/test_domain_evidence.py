"""Evidens må avvise ufullstendig dekning og kunne knyttes til faktisk kilde."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tests.replay.evidence import (
    digest,
    inventory_failed,
    inventory_result,
    measurement,
    provenance,
    write_reports,
)
from tests.replay.inventory import LEGACY_MONTHS, SETTLEMENT_MONTHS, required_cases

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import merge_domain_evidence  # noqa: E402
import release_evidence  # noqa: E402


def _row(**overrides):
    values = {
        "nodeid": "test.py::test_month",
        "month": "juni_2026",
        "metric": "energy",
        "expected": 1,
        "actual": 1,
        "tolerance": 0.1,
        "unit": "kWh",
    }
    return measurement(**(values | overrides))


def test_exact_comparison_boundaries_and_signed_deviation():
    assert _row(actual=1.5, tolerance=0.5)["status"] == "passed"
    assert _row(actual=1.5, tolerance=0.5, comparison="abs_lt")["status"] == "failed"
    assert _row(actual=0.75, tolerance=0.5)["deviation"] == -0.25
    assert _row(actual=2, expected=[1, 2], tolerance=0, comparison="range_inclusive")["status"] == "passed"
    assert _row(actual=2, expected=[1, 2], tolerance=0, comparison="range_exclusive")["status"] == "failed"


@pytest.mark.parametrize(
    "values",
    [
        {"actual": float("nan")},
        {"expected": float("inf")},
        {"tolerance": -1},
        {"comparison": "unknown"},
        {"expected": [2, 1], "tolerance": 0, "comparison": "range_inclusive"},
    ],
)
def test_invalid_numeric_evidence_is_rejected(values):
    with pytest.raises(ValueError):
        _row(**values)


@pytest.mark.parametrize(
    "fault", ["missing", "uncollected", "skipped", "failed", "no_evidence", "wrong_month"]
)
def test_inventory_is_independent_of_collection_and_pass_count(fault):
    node = "test.py::test_month"
    required = {node: ("juni_2026",)}
    collected = {node}
    tests = {node: {"executed": True, "status": "passed"}}
    rows = [_row()]
    if fault == "missing":
        tests = {}
    elif fault == "uncollected":
        collected = set()
    elif fault in ("skipped", "failed"):
        tests[node]["status"] = fault
    elif fault == "no_evidence":
        rows = []
    else:
        rows[0]["month"] = "juli_2026"
    assert inventory_failed(inventory_result(required, collected, tests, rows))


def test_explicit_inventory_covers_both_replay_paths_and_invoice_reference():
    cases = required_cases()
    assert len(cases) == 146
    assert {m for months in cases.values() for m in months} == {
        "desember_2025",
        "februar_2026",
        "mars_2026",
        "april_2026",
        "mai_2026",
        "juni_2026",
        "juli_2026",
        "august_2026",
        "september_2026",
        "oktober_2026",
        "november_2026",
    }
    for month in SETTLEMENT_MONTHS:
        assert cases[f"tests/test_replay_hendelser.py::test_coordinatoren_treffer_fasiten[{month}]"] == (
            month,
        )


def test_inventory_names_every_month_the_replay_tests_run():
    """En måned som legges til i testene skal også kreves av releaseporten.

    Inventaret står for seg selv med vilje, så en slettet parameter gir en
    manglende case. Den andre veien trenger samme vern: november 2026 ble
    avspilt uten å være obligatorisk, fordi ingenting sammenlignet de to
    listene.
    """
    from tests import test_coordinator_replay, test_replay_hendelser

    assert test_replay_hendelser.AVSTEMBARE == SETTLEMENT_MONTHS
    (parametre,) = [
        mark
        for mark in test_coordinator_replay.TestReplayParametrized.pytestmark
        if mark.name == "parametrize"
    ]
    assert tuple(parametre.kwargs["ids"]) == LEGACY_MONTHS


def _git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = str(root / ".git/config-empty-global")
    env["GIT_CONFIG_SYSTEM"] = str(root / ".git/config-empty-system")
    return subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def evidence_repo(tmp_path):
    (tmp_path / "tests/fixtures").mkdir(parents=True)
    (tmp_path / "tests/fixtures/month.json").write_text('{"energy": 1}\n')
    (tmp_path / "uv.lock").write_text("version = 1\n")
    (tmp_path / ".gitignore").write_text("__pycache__/\n.pytest_cache/\ndist/\n_private/\n")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "Evidence test")
    _git(tmp_path, "config", "user.email", "test@example.invalid")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "fixture")
    return tmp_path


def test_provenance_uses_bytes_and_excludes_private_files(evidence_repo):
    root = evidence_repo
    first = provenance(root)
    assert first["source_clean"]
    assert len(first["commit_sha"]) == 40
    assert first == provenance(root)
    (root / "_private").mkdir()
    (root / "_private/token").write_text("SECRET_NOT_FOR_REPORT")
    assert first == provenance(root)
    (root / "tests/fixtures/month.json").write_text('{"energy": 2}\n')
    second = provenance(root)
    assert not second["source_clean"]
    assert first["source_key"] != second["source_key"]
    assert first["fixtures"] != second["fixtures"]
    (root / "uv.lock").write_text("version = 2\n")
    assert provenance(root)["lock_sha256"] != first["lock_sha256"]
    serialized = json.dumps(provenance(root))
    assert "SECRET_NOT_FOR_REPORT" not in serialized
    assert str(root) not in serialized


def _run_plugin(root, body, *args, required=None, evidence_dir="dist/evidence"):
    if required is None:
        required = {"test_case.py::test_month": ("juni_2026",)}
    (root / "conftest.py").write_text(
        f"import tests.replay.evidence_plugin as plugin\nplugin.required_cases = lambda: {required!r}\n"
    )
    (root / "test_case.py").write_text(body)
    _git(root, "add", ".")
    if _git(root, "status", "--porcelain"):
        _git(root, "commit", "-qm", "test case")
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "tests.replay.evidence_plugin",
            "test_case.py",
            "-q",
            "--domain-evidence-dir",
            evidence_dir,
            *args,
        ],
        cwd=root,
        env=env,
        text=True,
        capture_output=True,
    )
    path = root / evidence_dir / "domain-evidence.json"
    return result, json.loads(path.read_text()) if path.exists() else None


GOOD_CASE = """def test_month(record_domain_evidence):
    record_domain_evidence(month='juni_2026', metric='energy', expected=1, actual=1, tolerance=0, unit='kWh')
"""


def test_plugin_produces_bound_json_junit_and_log(evidence_repo):
    result, report = _run_plugin(evidence_repo, GOOD_CASE, "--require-domain-inventory")
    assert result.returncode == 0, result.stdout + result.stderr
    assert report["status"] == "passed"
    assert report["source_clean"]
    assert report["commit_sha"] == _git(evidence_repo, "rev-parse", "HEAD")
    assert report["inventory"]["required"]
    assert not inventory_failed(report["inventory"])
    assert report["results"][0]["deviation"] == 0
    assert report["versions"]["pytest"]
    assert report["commands"][0][:3] == ["python", "-m", "pytest"]
    directory = evidence_repo / "dist/evidence"
    xml = ET.parse(directory / "domain-evidence-junit.xml").getroot()
    assert xml.attrib["failures"] == "0"
    assert "juni_2026" in xml.find("testcase/system-out").text
    assert report["commit_sha"] in (directory / "domain-evidence.log").read_text()
    assert report["file_sha256"] == {
        name: digest(directory / name) for name in ("domain-evidence.log", "domain-evidence-junit.xml")
    }


@pytest.mark.parametrize(
    "case,args",
    [
        ("import pytest\ndef test_month(): pytest.skip('unavailable')\n", []),
        ("def test_other(): pass\n", []),
        (GOOD_CASE, ["-k", "absent"]),
        ("def test_month(): pass\n", []),
        (GOOD_CASE.replace("actual=1", "actual=2"), []),
    ],
)
def test_plugin_rejects_skipped_missing_deselected_or_unrecorded_case(evidence_repo, case, args):
    result, report = _run_plugin(evidence_repo, case, "--require-domain-inventory", *args)
    assert result.returncode != 0
    assert report["status"] == "failed"
    assert inventory_failed(report["inventory"])


def test_partial_run_can_report_but_cannot_claim_full_inventory(evidence_repo):
    result, report = _run_plugin(evidence_repo, "def test_other(): pass\n")
    assert result.returncode == 0
    assert not report["inventory"]["required"]
    assert report["inventory"]["missing"]


def test_changed_source_during_run_invalidates_evidence(evidence_repo):
    body = GOOD_CASE + "    from pathlib import Path\n    Path('uv.lock').write_text('changed')\n"
    result, report = _run_plugin(evidence_repo, body, "--require-domain-inventory")
    assert result.returncode != 0
    assert report["source_changed_during_run"]
    assert report["status"] == "failed"


def test_hook_git_environment_cannot_redirect_provenance_or_test_repository(evidence_repo, monkeypatch):
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.setenv(name, str(evidence_repo / "not-the-repository"))
    result, report = _run_plugin(evidence_repo, GOOD_CASE, "--require-domain-inventory")
    assert result.returncode == 0, result.stdout + result.stderr
    assert report["source_clean"]
    assert report["commit_sha"] == _git(evidence_repo, "rev-parse", "HEAD")


# ---------------------------------------------------------------------------
# Deling av suiten


SHARDED_CASE = """import pytest

def _record(record, month):
    record(month=month, metric='energy', expected=1, actual=1, tolerance=0, unit='kWh')

def test_formula(record_domain_evidence):
    _record(record_domain_evidence, 'juni_2026')

def test_plain():
    pass

@pytest.mark.full_replay
def test_short_replay():
    pass

@pytest.mark.full_replay
@pytest.mark.parametrize('navn', ['juni_2026', 'juli_2026'])
class TestMonth:
    def test_energy(self, navn, record_domain_evidence):
        _record(record_domain_evidence, navn)

    def test_cost(self, navn, record_domain_evidence):
        _record(record_domain_evidence, navn)
"""

SHARDED_REQUIRED = {
    "test_case.py::test_formula": ("juni_2026",),
    "test_case.py::TestMonth::test_energy[juni_2026]": ("juni_2026",),
    "test_case.py::TestMonth::test_energy[juli_2026]": ("juli_2026",),
}

SHARDS = ["ovrige", "juni_2026", "juli_2026"]


def _run_shard(root, name, *args, body=SHARDED_CASE, required=SHARDED_REQUIRED, **kwargs):
    return _run_plugin(
        root,
        body,
        "--require-domain-inventory",
        "--domain-shard",
        name,
        *args,
        required=required,
        evidence_dir=f"dist/parts/{name}",
        **kwargs,
    )


def _merge(root, monkeypatch, required=SHARDED_REQUIRED):
    monkeypatch.setattr(merge_domain_evidence, "required_cases", lambda: required)
    parts = merge_domain_evidence.les_deler(root / "dist/parts")
    return merge_domain_evidence.merge(parts, provenance(root))


def test_shard_list_names_every_part_and_runs_nothing(evidence_repo):
    result, report = _run_plugin(
        evidence_repo,
        SHARDED_CASE,
        "--domain-shard-list",
        "dist/shards.json",
        required=SHARDED_REQUIRED,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert report is None
    assert json.loads((evidence_repo / "dist/shards.json").read_text()) == SHARDS
    assert "no tests ran" in result.stdout


def test_shard_runs_only_its_own_tests_and_answers_for_its_own_cases(evidence_repo):
    result, report = _run_shard(evidence_repo, "juni_2026")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [t["nodeid"] for t in report["tests"]] == [
        "test_case.py::TestMonth::test_cost[juni_2026]",
        "test_case.py::TestMonth::test_energy[juni_2026]",
    ]
    assert report["inventory"]["expected"] == ["test_case.py::TestMonth::test_energy[juni_2026]"]
    assert report["shard"]["name"] == "juni_2026"
    assert report["shard"]["sizes"] == {"ovrige": 3, "juni_2026": 2, "juli_2026": 2}

    result, report = _run_shard(evidence_repo, "ovrige")
    assert result.returncode == 0, result.stdout + result.stderr
    assert {t["nodeid"] for t in report["tests"]} == {
        "test_case.py::test_formula",
        "test_case.py::test_plain",
        # Et månedsløp som ikke er parametrisert på måned, er ikke en egen del.
        "test_case.py::test_short_replay",
    }


def test_a_part_is_never_accepted_as_complete_evidence(evidence_repo):
    result, report = _run_shard(evidence_repo, "juni_2026")
    assert result.returncode == 0
    directory = evidence_repo / "dist/parts/juni_2026"
    with pytest.raises(release_evidence.EvidenceError, match="én del"):
        release_evidence.from_directory(directory, report["commit_sha"])


@pytest.mark.parametrize(
    "args", [["-k", "energy"], ["-m", "not full_replay"], ["--deselect", "test_case.py"]]
)
def test_shard_cannot_be_narrowed_by_another_selection(evidence_repo, args):
    result, report = _run_shard(evidence_repo, "juni_2026", *args)
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert "kan ikke kombineres" in result.stderr
    assert report["status"] == "failed"


def test_unknown_shard_and_unusable_month_name_are_usage_errors(evidence_repo):
    result, report = _run_shard(evidence_repo, "august_2026")
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert "Ukjent del" in result.stderr
    assert report["status"] == "failed"
    body = SHARDED_CASE.replace("'juli_2026'", "'../juli'")
    result, report = _run_shard(evidence_repo, "juni_2026", body=body)
    assert result.returncode == pytest.ExitCode.USAGE_ERROR
    assert report["status"] == "failed"


def test_required_case_missing_from_collection_fails_every_shard(evidence_repo):
    required = SHARDED_REQUIRED | {"test_case.py::TestMonth::test_energy[august_2026]": ("august_2026",)}
    for name in SHARDS:
        result, report = _run_shard(evidence_repo, name, required=required)
        assert result.returncode != 0, name
        assert report["inventory"]["uncollected"] == ["test_case.py::TestMonth::test_energy[august_2026]"]


def test_merged_shards_equal_the_undivided_run(evidence_repo, monkeypatch):
    result, whole = _run_plugin(
        evidence_repo, SHARDED_CASE, "--require-domain-inventory", required=SHARDED_REQUIRED
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for name in SHARDS:
        result, _ = _run_shard(evidence_repo, name)
        assert result.returncode == 0, result.stdout + result.stderr

    merged = _merge(evidence_repo, monkeypatch)

    def key(row):
        return row["nodeid"], row["month"], row["metric"]

    assert sorted(merged["results"], key=key) == sorted(whole["results"], key=key)
    assert [t["nodeid"] for t in merged["tests"]] == [t["nodeid"] for t in whole["tests"]]
    assert merged["inventory"] == whole["inventory"]
    for field in ("commit_sha", "source_key", "fixtures", "lock_sha256", "source_clean", "status"):
        assert merged[field] == whole[field]
    assert len(merged["commands"]) == len(SHARDS)

    output = evidence_repo / "dist/merged"
    write_reports(output, merged)
    release_evidence.from_directory(output, whole["commit_sha"])


def test_merge_rejects_a_missing_part(evidence_repo, monkeypatch):
    for name in SHARDS[:-1]:
        _run_shard(evidence_repo, name)
    with pytest.raises(merge_domain_evidence.MergeError, match=r"mangler \['juli_2026'\]"):
        _merge(evidence_repo, monkeypatch)


def test_merge_rejects_a_failed_month(evidence_repo, monkeypatch):
    body = SHARDED_CASE.replace("_record(record_domain_evidence, navn)", "assert navn != 'juli_2026'", 1)
    for name in SHARDS:
        result, _ = _run_shard(evidence_repo, name, body=body, required={})
        assert (result.returncode != 0) == (name == "juli_2026")
    with pytest.raises(merge_domain_evidence.MergeError, match="juli_2026: testkjøringen besto ikke"):
        _merge(evidence_repo, monkeypatch, required={})


def test_merge_rejects_a_skipped_month(evidence_repo, monkeypatch):
    body = SHARDED_CASE.replace(
        "_record(record_domain_evidence, navn)",
        "pytest.skip('unavailable') if navn == 'juli_2026' else None",
        1,
    )
    for name in SHARDS:
        # Uten krav i delene, slik at det er sammenslåingen som må oppdage det.
        _run_shard(evidence_repo, name, body=body, required={})
    with pytest.raises(merge_domain_evidence.MergeError, match="inventaret er ikke komplett"):
        _merge(evidence_repo, monkeypatch)


def test_merge_rejects_parts_from_different_collections(evidence_repo, monkeypatch):
    _run_shard(evidence_repo, "ovrige")
    _run_shard(evidence_repo, "juni_2026")
    report_path = evidence_repo / "dist/parts/juni_2026/domain-evidence.json"
    report = json.loads(report_path.read_text())
    report["shard"]["plan_sha256"] = "0" * 64
    report_path.write_text(json.dumps(report))
    _run_shard(evidence_repo, "juli_2026")
    with pytest.raises(merge_domain_evidence.MergeError, match="ulik plan"):
        _merge(evidence_repo, monkeypatch)


def test_merge_rejects_parts_from_another_commit(evidence_repo, monkeypatch):
    for name in SHARDS:
        _run_shard(evidence_repo, name)
    (evidence_repo / "uv.lock").write_text("version = 3\n")
    _git(evidence_repo, "commit", "-qam", "new lock")
    with pytest.raises(merge_domain_evidence.MergeError, match="annen kilde"):
        _merge(evidence_repo, monkeypatch)


def test_merge_command_writes_valid_evidence_or_nothing(evidence_repo, monkeypatch, capsys):
    monkeypatch.setattr(merge_domain_evidence, "ROOT", evidence_repo)
    monkeypatch.setattr(merge_domain_evidence, "required_cases", lambda: SHARDED_REQUIRED)
    parts, output = evidence_repo / "dist/parts", evidence_repo / "dist/merged"
    arguments = ["--parts", str(parts), "--output", str(output)]
    for name in SHARDS:
        _run_shard(evidence_repo, name)

    assert merge_domain_evidence.main(arguments) == 0
    report = release_evidence.from_directory(output, _git(evidence_repo, "rev-parse", "HEAD"))[1]
    assert report["parts"]["sizes"] == {"ovrige": 3, "juni_2026": 2, "juli_2026": 2}

    # Beviset fra forrige forsøk skal ikke bli liggende når en del er borte.
    for path in (parts / "juli_2026").iterdir():
        path.unlink()
    (parts / "juli_2026").rmdir()
    assert merge_domain_evidence.main(arguments) == 2
    assert "mangler ['juli_2026']" in capsys.readouterr().err
    assert list(output.iterdir()) == []
