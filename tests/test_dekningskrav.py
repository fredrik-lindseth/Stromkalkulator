"""Dekningskravet gjelder hver modul, ikke bare summen."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from scripts import dekningskrav
from tests.vakter import PAKKEN

REPO = PAKKEN.parents[1]
MODULER = {fil.relative_to(PAKKEN).as_posix() for fil in PAKKEN.rglob("*.py")}


def _rapport(**prosent: float) -> dict:
    return {
        "files": {
            f"custom_components/stromkalkulator/{navn}": {
                "summary": {"percent_covered": prosent.get(navn.removesuffix(".py"), 100.0)}
            }
            for navn in MODULER
        }
    }


@pytest.mark.parametrize(
    ("prosent", "feil"),
    [
        ({}, []),
        ({"repairs": 95.01}, []),
        ({"repairs": 95.0}, ["repairs.py har 95.00 %, kravet er over 95 %"]),
        ({"repairs": 75.5, "timearkiv": 90}, ["repairs.py har 75.50 %", "timearkiv.py har 90.00 %"]),
        ({"config_flow": dekningskrav.EGNE_KRAV["config_flow.py"]}, []),
        ({"config_flow": 95.5}, ["config_flow.py har 95.50 %"]),
    ],
)
def test_en_lav_modul_feller_kravet(prosent: dict[str, float], feil: list[str]) -> None:
    funn = dekningskrav.mangler(_rapport(**prosent), MODULER)
    assert len(funn) == len(feil)
    assert all(linje.startswith(ventet) for linje, ventet in zip(funn, feil, strict=True))


def test_modul_som_ikke_er_maalt_feller_kravet() -> None:
    rapport = _rapport()
    del rapport["files"]["custom_components/stromkalkulator/repairs.py"]
    assert dekningskrav.mangler(rapport, MODULER) == ["repairs.py er ikke målt"]
    assert len(dekningskrav.mangler({"files": {}}, MODULER)) == len(MODULER)


@pytest.mark.parametrize(("prosent", "kode"), [(100.0, 0), (80.0, 1)])
def test_kommandoen_gir_feilkode(tmp_path, prosent: float, kode: int) -> None:
    fil = tmp_path / "coverage.json"
    fil.write_text(json.dumps(_rapport(repairs=prosent)), encoding="utf-8")
    kjort = subprocess.run(
        [sys.executable, "scripts/dekningskrav.py", str(fil)],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert kjort.returncode == kode, kjort.stderr
    assert ("repairs.py" in kjort.stderr) is (kode == 1)
