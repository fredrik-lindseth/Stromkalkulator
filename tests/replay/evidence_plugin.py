"""Pytest-integrasjon for fullstendighetsvakt, fakturaevidens og deling av suiten."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.replay.evidence import (
    inventory_failed,
    inventory_result,
    measurement,
    provenance,
    versions,
    write_reports,
)
from tests.replay.inventory import required_cases
from tests.replay.shards import ShardError, plan_digest, plan_for, shard_names, shard_sizes


def pytest_addoption(parser):
    group = parser.getgroup("domain-evidence")
    group.addoption("--domain-evidence-dir", help="Write domain JSON, JUnit and result log here")
    group.addoption("--require-domain-inventory", action="store_true", help="Require every invoice case")
    group.addoption("--domain-shard", help="Run only this part of the suite; see tests/replay/shards.py")
    group.addoption("--domain-shard-list", help="Write the parts of the suite as JSON here, run nothing")


def pytest_configure(config):
    config.addinivalue_line("markers", "full_replay: complete monthly coordinator replay")
    options = ("domain_evidence_dir", "require_domain_inventory", "domain_shard", "domain_shard_list")
    if any(config.getoption(name) for name in options):
        config.pluginmanager.register(EvidencePlugin(config), "domain_evidence_recorder")


@pytest.fixture
def record_domain_evidence(request):
    """Registrer før assert; targeted pytest trenger ingen rapportinnstilling."""
    recorder = request.config.pluginmanager.get_plugin("domain_evidence_recorder")

    def record(**values):
        row = measurement(nodeid=request.node.nodeid, **values)
        if recorder is not None:
            recorder.results.append(row)

    return record


class EvidencePlugin:
    def __init__(self, config):
        self.config = config
        self.root = Path(config.rootpath)
        self.results = []
        self.collected = set()
        self.tests = {}
        self.before = provenance(self.root)
        self.problems = []
        self.shard = config.getoption("domain_shard")
        self.shard_list = config.getoption("domain_shard_list")
        if self.shard and self.shard_list:
            raise pytest.UsageError("--domain-shard og --domain-shard-list kan ikke brukes sammen")
        self.plan = {}
        #: Delens tester. `None` til planen er lagt, så en feil under
        #: planleggingen ikke også meldes som et for snevert utvalg.
        self.selected = None

    @pytest.hookimpl(tryfirst=True)
    def pytest_collection_modifyitems(self, config, items):
        """Planen leses av hele samlingen, før `-k` og `-m` får fjernet noe.

        Alle delene må regne den samme planen for at sammenslåingen skal kunne
        se at de til sammen er hele suiten.
        """
        if not (self.shard or self.shard_list):
            return
        try:
            self.plan = plan_for(items)
        except ShardError as err:
            raise pytest.UsageError(str(err)) from err
        if not self.shard:
            return
        if self.shard not in shard_names(self.plan):
            raise pytest.UsageError(
                f"Ukjent del {self.shard!r}. Samlingen har {', '.join(shard_names(self.plan))}."
            )
        utenfor = [item for item in items if self.plan[item.nodeid] != self.shard]
        items[:] = [item for item in items if self.plan[item.nodeid] == self.shard]
        self.selected = {item.nodeid for item in items}
        config.hook.pytest_deselected(items=utenfor)

    def pytest_collection_finish(self, session):
        self.collected = {item.nodeid for item in session.items}
        if self.selected is not None and self.collected != self.selected:
            # Et snevrere utvalg ville gitt en del som ser hel ut i planen, men
            # som ikke kjørte alt planen sier den skulle.
            raise pytest.UsageError(
                "--domain-shard kan ikke kombineres med -k, -m, --deselect eller --last-failed: "
                f"{len(self.selected - self.collected)} av delens tester ble valgt bort"
            )

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtestloop(self, session):
        """Med `--domain-shard-list` skrives delene, og ingen tester kjøres."""
        if not self.shard_list or session.testsfailed:
            return None
        path = Path(self.shard_list)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(shard_names(self.plan)) + "\n")
        return True

    def pytest_runtest_logreport(self, report):
        test = self.tests.setdefault(
            report.nodeid,
            {"nodeid": report.nodeid, "status": "passed", "executed": False, "duration_seconds": 0.0},
        )
        test["duration_seconds"] += report.duration
        if report.when == "call":
            test["executed"] = True
        if report.failed or (hasattr(report, "wasxfail") and report.passed):
            test["status"] = "failed"
        elif report.skipped and test["status"] != "failed":
            test["status"] = "skipped"

    def _required_cases(self):
        """Casene denne kjøringen svarer for.

        En del svarer for sine egne. En case som ikke finnes i samlingen i det
        hele tatt, hører ikke til noen del og skal derfor felle alle.
        """
        cases = required_cases()
        if not self.shard:
            return cases
        return {n: months for n, months in cases.items() if self.plan.get(n, self.shard) == self.shard}

    def pytest_sessionfinish(self, session, exitstatus):
        if self.shard_list:
            return
        required = self.config.getoption("require_domain_inventory")
        inventory = inventory_result(self._required_cases(), self.collected, self.tests, self.results)
        inventory["required"] = required
        if required and inventory_failed(inventory):
            self.problems.append("Required invoice cases missing, skipped, failed or without evidence")
        if any(row["status"] != "passed" for row in self.results):
            self.problems.append("Numeric domain evidence failed")
        if self.selected is not None and exitstatus == 0 and set(self.tests) != self.selected:
            self.problems.append("Tests in this part were never run")
        after = provenance(self.root)
        changed = self.before["source_key"] != after["source_key"]
        if changed:
            self.problems.append("Sources changed during validation")
        if self.problems and exitstatus == 0:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        report = {
            "schema_version": 1,
            **self.before,
            "source_changed_during_run": changed,
            "status": "passed" if session.exitstatus == 0 else "failed",
            "inventory": inventory,
            "versions": versions(self.root),
            "commands": [
                [
                    "python",
                    "-m",
                    "pytest",
                    *(
                        str(arg).replace(str(self.root), ".").replace(str(Path.home()), "~")
                        for arg in self.config.invocation_params.args
                    ),
                ]
            ],
            "results": self.results,
            "tests": [self.tests[n] for n in sorted(self.tests)],
        }
        if self.shard:
            # Merket gjør at en del aldri kan leses som et helt bevis, og gir
            # sammenslåingen det den trenger for å se at delene er hele suiten.
            report["shard"] = {
                "name": self.shard,
                "plan_sha256": plan_digest(self.plan),
                "sizes": shard_sizes(self.plan),
            }
        directory = self.config.getoption("domain_evidence_dir")
        if directory:
            write_reports(Path(directory), report)

    def pytest_terminal_summary(self, terminalreporter):
        for problem in self.problems:
            terminalreporter.write_sep("!", problem, red=True)
