"""Fuzz-målene finnes, og workflowen kjører alle. Selve fuzzingen er `just fuzz`."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROT = Path(__file__).resolve().parent.parent


def _maal() -> list[str]:
    # Leses som tekst: modulen importerer atheris, som bare finnes for Linux.
    treet = ast.parse((ROT / "fuzz" / "run.py").read_text(encoding="utf-8"))
    return next(
        list(ast.literal_eval(node.value))
        for node in treet.body
        if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "MAAL"
    )


def test_hvert_maal_er_en_testfil_med_egenskapstester() -> None:
    for maal in _maal():
        assert "@given" in (ROT / "tests" / f"test_{maal}.py").read_text(encoding="utf-8")


def test_workflowen_kjorer_alle_maalene() -> None:
    workflow = (ROT / ".github" / "workflows" / "fuzz.yml").read_text(encoding="utf-8")
    liste = workflow.split("        maal:\n", 1)[1].split("    steps:", 1)[0]
    assert re.findall(r"- (\w+)", liste) == _maal()
