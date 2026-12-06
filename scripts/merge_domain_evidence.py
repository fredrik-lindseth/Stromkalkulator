"""Slå sammen delbevisene fra en delt testkjøring til ett fakturabevis.

CI kjører unit-suiten i deler, én per referansemåned og én for resten, slik at
tiden ikke vokser med antall måneder. Releaseporten skal likevel ha ett bevis
for kandidaten, på samme form og med samme krav som en udelt kjøring gir.

Sammenslåingen stoler ikke på at workflowen startet de riktige delene. Hver del
har skrevet kontrollsummen av hele samlingen og hvilken del hver test hører
til. Her regnes den samme summen av det delene faktisk kjørte. Mangler en del,
er en test kjørt to ganger, eller har delene samlet ulike tester, stemmer ikke
summen, og det skrives ikke noe bevis. Fakturainventaret regnes så på nytt over
alle delene samlet, fra kandidatens egen liste over obligatoriske caser.

Det ferdige beviset valideres til slutt med `release_evidence`, som er den
samme kontrollen publiseringen gjør.

    python3 scripts/merge_domain_evidence.py \
        --parts dist/domain-evidence-parts --output dist/domain-evidence
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import release_evidence  # noqa: E402

from tests.replay.evidence import inventory_failed, inventory_result, provenance, write_reports  # noqa: E402
from tests.replay.inventory import required_cases  # noqa: E402
from tests.replay.shards import plan_digest  # noqa: E402

#: Det som binder et bevis til kilden. Skal være likt i alle delene og i
#: utsjekken sammenslåingen kjører fra.
KILDEFELT = ("commit_sha", "source_key", "fixtures", "lock_sha256")


class MergeError(ValueError):
    """Delene utgjør ikke et gyldig bevis for hele suiten."""


def _les_del(path: Path) -> dict[str, Any]:
    """Les ett delbevis og kontroller at filene hører sammen."""
    entries = sorted(path.iterdir())
    if any(p.is_symlink() or not p.is_file() for p in entries):
        raise MergeError(f"{path.name}: delbeviset skal bare inneholde vanlige filer")
    if {p.name for p in entries} != set(release_evidence.FILES):
        raise MergeError(f"{path.name}: forventet {release_evidence.FILES}, fant {[p.name for p in entries]}")
    try:
        report = json.loads((path / release_evidence.FILES[0]).read_text())
        for name in release_evidence.FILES[1:]:
            if report["file_sha256"][name] != hashlib.sha256((path / name).read_bytes()).hexdigest():
                raise MergeError(f"{path.name}: {name} har feil kontrollsum")
        _krev_gyldig_del(report)
    except (KeyError, TypeError, json.JSONDecodeError) as err:
        raise MergeError(f"{path.name}: delbeviset kan ikke leses: {err!r}") from err
    return report


def _krev_gyldig_del(report: dict[str, Any]) -> None:
    shard = report["shard"]
    navn = shard["name"]
    if report["schema_version"] != 1:
        raise MergeError(f"{navn}: ukjent skjemaversjon")
    if report["status"] != "passed":
        raise MergeError(f"{navn}: testkjøringen besto ikke")
    if report["source_clean"] is not True or report["source_changed_during_run"] is not False:
        raise MergeError(f"{navn}: kilden er skitten eller endret under kjøringen")
    if report["inventory"]["required"] is not True or inventory_failed(report["inventory"]):
        raise MergeError(f"{navn}: delen ble ikke kjørt med komplett inventar")
    if any(test["status"] not in ("passed", "skipped") for test in report["tests"]):
        raise MergeError(f"{navn}: delen har feilede tester")
    if any(row["status"] != "passed" for row in report["results"]):
        raise MergeError(f"{navn}: delen har fakturaresultater utenfor grensen")
    if len(report["tests"]) != shard["sizes"].get(navn):
        raise MergeError(
            f"{navn}: delen kjørte {len(report['tests'])} tester, planen sier {shard['sizes'].get(navn)}"
        )


def _krev_like(parts: list[dict[str, Any]], hent, hva: str) -> Any:
    forste = hent(parts[0])
    for part in parts[1:]:
        if hent(part) != forste:
            raise MergeError(f"delene {parts[0]['shard']['name']} og {part['shard']['name']} har ulik {hva}")
    return forste


def merge(parts: list[dict[str, Any]], kilde: dict[str, Any]) -> dict[str, Any]:
    """Ett bevis av delene, eller `MergeError` hvis de ikke er hele suiten.

    `kilde` er proveniensen til utsjekken sammenslåingen kjører fra. Inventaret
    leses derfra, så den må være den samme kilden som delene testet.
    """
    if not parts:
        raise MergeError("ingen delbevis funnet")
    for felt in KILDEFELT:
        _krev_like(parts, lambda part, felt=felt: part[felt], felt)
        if parts[0][felt] != kilde[felt]:
            raise MergeError(f"delene gjelder en annen kilde enn denne utsjekken ({felt})")
    if kilde["source_clean"] is not True:
        raise MergeError("utsjekken sammenslåingen kjører fra er ikke ren")
    versions = _krev_like(parts, lambda part: part["versions"], "verktøyversjoner")
    plan_sha = _krev_like(parts, lambda part: part["shard"]["plan_sha256"], "plan")
    sizes = _krev_like(parts, lambda part: part["shard"]["sizes"], "plan")

    navn = [part["shard"]["name"] for part in parts]
    if len(navn) != len(set(navn)):
        raise MergeError(f"samme del finnes flere ganger: {sorted(navn)}")
    if set(navn) != set(sizes):
        mangler, ukjente = sorted(set(sizes) - set(navn)), sorted(set(navn) - set(sizes))
        raise MergeError(f"delene er ikke hele suiten: mangler {mangler}, ukjente {ukjente}")

    etter_navn = {part["shard"]["name"]: part for part in parts}
    plan: dict[str, str] = {}
    tests: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for del_navn in sizes:
        part = etter_navn[del_navn]
        for test in part["tests"]:
            if test["nodeid"] in plan:
                raise MergeError(f"{test['nodeid']} er kjørt i både {plan[test['nodeid']]} og {del_navn}")
            plan[test["nodeid"]] = del_navn
            tests[test["nodeid"]] = test
        results.extend(part["results"])
    if plan_digest(plan) != plan_sha:
        raise MergeError("testene delene kjørte er ikke de samme som planen de samlet")

    inventory = inventory_result(required_cases(), set(tests), tests, results)
    inventory["required"] = True
    if inventory_failed(inventory):
        feil = {k: v for k, v in inventory.items() if k not in ("expected", "executed", "required") and v}
        raise MergeError(f"fakturainventaret er ikke komplett: {json.dumps(feil, ensure_ascii=False)}")

    return {
        "schema_version": 1,
        **{felt: parts[0][felt] for felt in KILDEFELT},
        "source_clean": True,
        "source_changed_during_run": False,
        "status": "passed",
        "inventory": inventory,
        "versions": versions,
        "commands": [command for del_navn in sizes for command in etter_navn[del_navn]["commands"]],
        "parts": {"plan_sha256": plan_sha, "sizes": sizes},
        "results": results,
        "tests": [tests[nodeid] for nodeid in sorted(tests)],
    }


def les_deler(directory: Path) -> list[dict[str, Any]]:
    """Hver undermappe er ett delbevis. Mappenavnet betyr ingenting."""
    try:
        mapper = sorted(directory.iterdir())
    except OSError as err:
        raise MergeError(f"kan ikke lese {directory}: {err}") from err
    if any(p.is_symlink() or not p.is_dir() for p in mapper):
        raise MergeError(f"{directory} skal bare inneholde én mappe per del")
    try:
        return [_les_del(path) for path in mapper]
    except OSError as err:
        raise MergeError(f"kan ikke lese delbevis i {directory}: {err}") from err


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--parts", type=Path, required=True, help="mappe med én undermappe per delbevis")
    parser.add_argument("--output", type=Path, required=True, help="mappen det samlede beviset skrives til")
    args = parser.parse_args(argv)

    # Et gammelt bevis skal ikke bli liggende og se ut som resultatet av en
    # sammenslåing som feilet.
    for name in release_evidence.FILES:
        (args.output / name).unlink(missing_ok=True)
    try:
        parts = les_deler(args.parts)
        report = merge(parts, provenance(ROOT))
        write_reports(args.output, report)
        release_evidence.from_directory(args.output, report["commit_sha"])
    except (MergeError, release_evidence.EvidenceError) as err:
        for name in release_evidence.FILES:
            (args.output / name).unlink(missing_ok=True)
        print(f"Fakturabeviset kan ikke settes sammen: {err}", file=sys.stderr)
        return 2
    print(
        f"Fakturabevis for {report['commit_sha'][:12]}: {len(parts)} deler, {len(report['tests'])} tester, "
        f"{len(report['inventory']['expected'])} obligatoriske caser, {len(report['results'])} målinger"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
