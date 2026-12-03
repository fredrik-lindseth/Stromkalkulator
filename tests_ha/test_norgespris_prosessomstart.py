"""Norgespris over prosessbytte med ekte HA Store."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_norgespris_overlever_ekte_prosessomstart(tmp_path):
    (tmp_path / "custom_components").symlink_to(ROOT / "custom_components", target_is_directory=True)
    for fase in ("bokfor", "bekreft", "kontroller"):
        # Workerens HA lastes uten tests_ha sin hass-fixture, som ellers simulerer lagringen.
        resultat = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--noconftest",
                "-o",
                "asyncio_mode=auto",
                "-q",
                "tests_ha/_norgespris_prosessomstart.py::test_prosessfase",
            ],
            cwd=ROOT,
            env={
                **os.environ,
                "STROMKALKULATOR_TEST_PROSESSFASE": fase,
                "STROMKALKULATOR_TEST_PROSESSMAPPE": str(tmp_path),
            },
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert resultat.returncode == 0, f"{fase}\n{resultat.stdout}\n{resultat.stderr}"
        if fase == "bokfor":
            assert (tmp_path / ".storage/core.config_entries").is_file()
            assert len(list((tmp_path / ".storage").glob("stromkalkulator_*"))) == 1
