"""Holder quality_scale.yaml komplett og ærlig.

hassfest hopper over filen for integrasjoner utenfor Core, så ingen andre
sjekker den. Regellisten er kopiert fra script/hassfest/quality_scale.py i
home-assistant/core på dev, commit e3ce3581, 29. desember 2026. Kommer det en ny
regel der, legges den inn her og får en status i filen.

Formen sjekkes som i hassfest. I tillegg prøves påstandene koden kan svare på:
en regel som står som done eller exempt, skal ikke overleve at grunnen
forsvinner. Reglene om dokumentasjon må leses av et menneske.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
import yaml

from scripts import dekningskrav
from tests.vakter import PAKKEN

REPO = PAKKEN.parents[1]
FILEN = PAKKEN / "quality_scale.yaml"

BRONZE = [
    "action-setup",
    "appropriate-polling",
    "brands",
    "common-modules",
    "config-flow",
    "config-flow-test-coverage",
    "dependency-transparency",
    "docs-actions",
    "docs-conditions",
    "docs-high-level-description",
    "docs-installation-instructions",
    "docs-removal-instructions",
    "docs-triggers",
    "entity-event-setup",
    "entity-unique-id",
    "has-entity-name",
    "runtime-data",
    "test-before-configure",
    "test-before-setup",
    "unique-config-entry",
]
SILVER = [
    "action-exceptions",
    "config-entry-unloading",
    "docs-configuration-parameters",
    "docs-installation-parameters",
    "entity-unavailable",
    "integration-owner",
    "log-when-unavailable",
    "parallel-updates",
    "reauthentication-flow",
    "test-coverage",
]
GOLD = [
    "devices",
    "diagnostics",
    "discovery",
    "discovery-update-info",
    "docs-data-update",
    "docs-examples",
    "docs-known-limitations",
    "docs-supported-devices",
    "docs-supported-functions",
    "docs-troubleshooting",
    "docs-use-cases",
    "dynamic-devices",
    "entity-category",
    "entity-device-class",
    "entity-disabled-by-default",
    "entity-translations",
    "exception-translations",
    "icon-translations",
    "reconfiguration-flow",
    "repair-issues",
    "stale-devices",
]
PLATINUM = ["async-dependency", "inject-websession", "strict-typing"]
REGLER = [*BRONZE, *SILVER, *GOLD, *PLATINUM]


class _UtenDuplikater(yaml.SafeLoader):
    """PyYAML lar siste nøkkel vinne. Da kunne en regel stått både som todo og done."""


def _oppslag(laster: _UtenDuplikater, node: yaml.MappingNode) -> dict[str, Any]:
    nokler = [laster.construct_object(nokkel) for nokkel, _ in node.value]
    if dobbelt := {n for n in nokler if nokler.count(n) > 1}:
        raise ValueError(f"står flere ganger: {', '.join(sorted(dobbelt))}")
    return laster.construct_mapping(node, deep=True)


_UtenDuplikater.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _oppslag)


def les(tekst: str) -> dict[str, Any]:
    return yaml.load(tekst, _UtenDuplikater)


def formfeil(data: dict[str, Any]) -> list[str]:
    if set(data) != {"rules"}:
        return [f"øverst skal bare rules stå, ikke {sorted(data)}"]
    regler = data["rules"]
    feil = [f"{regel} mangler" for regel in REGLER if regel not in regler]
    for regel, verdi in regler.items():
        if regel not in REGLER:
            feil.append(f"{regel} finnes ikke i kvalitetsskalaen")
        elif isinstance(verdi, str):
            if verdi not in {"done", "todo"}:
                feil.append(f"{regel}: {verdi} må ha status og comment")
        elif set(verdi) != {"status", "comment"}:
            feil.append(f"{regel}: skal ha status og comment, ikke {sorted(verdi)}")
        elif verdi["status"] not in {"done", "todo", "exempt"}:
            feil.append(f"{regel}: ukjent status {verdi['status']}")
        elif not str(verdi["comment"] or "").strip():
            feil.append(f"{regel}: tom begrunnelse")
    return feil


STATUS = {
    regel: verdi if isinstance(verdi, str) else verdi["status"]
    for regel, verdi in les(FILEN.read_text("utf-8"))["rules"].items()
}


def _json(navn: str) -> dict[str, Any]:
    return json.loads((PAKKEN / navn).read_text("utf-8"))


def _kode() -> dict[str, str]:
    return {fil.name: fil.read_text("utf-8") for fil in PAKKEN.glob("*.py")}


def test_filen_har_alle_reglene_i_rekkefoelgen_fra_hassfest() -> None:
    assert len(REGLER) == len(set(REGLER)) == 54
    data = les(FILEN.read_text("utf-8"))
    assert formfeil(data) == []
    assert list(data["rules"]) == REGLER


def test_ingen_paastaar_et_nivaa() -> None:
    """Home Assistant gir ikke nivå til custom-integrasjoner."""
    assert "quality_scale" not in _json("manifest.json")
    for navn in ("README.md", "README.en.md"):
        assert "quality scale" not in (REPO / navn).read_text("utf-8").lower()


@pytest.mark.parametrize(
    ("tekst", "feil"),
    [
        ("done", []),
        ("todo", []),
        ("{status: exempt, comment: Har ingen}", []),
        ("exempt", ["brands: exempt må ha status og comment"]),
        ("{status: exempt}", ["brands: skal ha status og comment, ikke ['status']"]),
        ("{status: exempt, comment: ' '}", ["brands: tom begrunnelse"]),
        ("{status: kanskje, comment: x}", ["brands: ukjent status kanskje"]),
    ],
)
def test_formsjekken_ser_ugyldig_status(tekst: str, feil: list[str]) -> None:
    data = {"rules": {**dict.fromkeys(REGLER, "done"), "brands": yaml.safe_load(tekst)}}
    assert formfeil(data) == feil


def test_formsjekken_ser_manglende_ukjent_og_dobbel_regel() -> None:
    regler = dict.fromkeys(REGLER, "done")
    del regler["brands"]
    assert formfeil({"rules": regler}) == ["brands mangler"]
    assert formfeil({"rules": {**regler, "brands": "done", "ny": "done"}}) == [
        "ny finnes ikke i kvalitetsskalaen"
    ]
    with pytest.raises(ValueError, match="brands"):
        les("rules:\n  brands: todo\n  brands: done\n")


def test_dekningsreglene_foelger_kravene_ci_stiller() -> None:
    assert (STATUS["test-coverage"] == "done") is (dekningskrav.KRAV >= 95)
    # Skrus kravet til 100, er regelen oppfylt. Skrus det ned igjen, er den ikke det.
    assert (STATUS["config-flow-test-coverage"] == "done") is (
        dekningskrav.EGNE_KRAV.get("config_flow.py") == 100
    )


def test_integrasjonen_har_ikke_det_unntakene_sier_mangler() -> None:
    kode = "\n".join(_kode().values())
    for regel in ("action-setup", "docs-actions"):
        assert STATUS[regel] == "exempt"
    assert not (PAKKEN / "services.yaml").exists()
    assert not re.search(r"services\.async_register|async_register_entity_service", kode)

    assert STATUS["docs-triggers"] == STATUS["docs-conditions"] == "exempt"
    for navn in ("trigger", "device_trigger", "condition", "device_condition"):
        assert not (PAKKEN / f"{navn}.py").exists()

    assert STATUS["reauthentication-flow"] == STATUS["discovery"] == "exempt"
    assert not re.search(r"async_step_(reauth|zeroconf|dhcp|ssdp|usb|bluetooth|mqtt|homekit)", kode)
    assert "ConfigEntryAuthFailed" not in kode

    assert STATUS["async-dependency"] == STATUS["inject-websession"] == "exempt"
    assert _json("manifest.json")["requirements"] == []
    assert not re.search(r"aiohttp|httpx", kode)


def test_det_som_staar_som_ferdig_finnes_i_koden() -> None:
    kode = _kode()
    assert STATUS["common-modules"] == "done" and {"coordinator.py", "entity.py"} <= set(kode)
    assert STATUS["diagnostics"] == "done" and "async_get_config_entry_diagnostics" in kode["diagnostics.py"]
    assert STATUS["reconfiguration-flow"] == "done" and "async_step_reconfigure" in kode["config_flow.py"]
    assert STATUS["config-entry-unloading"] == "done" and "async_unload_entry" in kode["__init__.py"]
    assert STATUS["runtime-data"] == "done" and "entry.runtime_data = " in kode["__init__.py"]
    assert STATUS["has-entity-name"] == "done" and "_attr_has_entity_name = True" in kode["entity.py"]
    assert STATUS["brands"] == "done" and (PAKKEN / "brand" / "icon.png").exists()
    assert STATUS["integration-owner"] == "done" and _json("manifest.json")["codeowners"]
    assert STATUS["parallel-updates"] == "done"
    for plattform in ("sensor.py", "binary_sensor.py", "button.py"):
        assert "PARALLEL_UPDATES = " in kode[plattform], plattform
    ci = (REPO / ".github" / "workflows" / "ci.yml").read_text("utf-8")
    assert STATUS["strict-typing"] == "done" and "just check-ha-typer" in ci


def test_tekstene_er_komplette() -> None:
    tekster = _json("strings.json")
    assert STATUS["config-flow"] == STATUS["entity-translations"] == STATUS["icon-translations"] == "done"
    for flyt in ("config", "options"):
        for steg, innhold in tekster[flyt]["step"].items():
            uten_hjelp = set(innhold.get("data", {})) - set(innhold.get("data_description", {}))
            assert not uten_hjelp, f"{flyt}.{steg}"
    ikoner = _json("icons.json")["entity"]
    for plattform, entiteter in tekster["entity"].items():
        assert set(entiteter) == set(ikoner[plattform]), plattform

    # Det brukeren ser av feil, kommer fra unntak med oversettelsesnøkkel.
    assert STATUS["exception-translations"] == "done"
    for navn, kilde in _kode().items():
        for kall in re.findall(
            r"raise (?:\w*UpdateFailed|ConfigEntry\w+|\w*HomeAssistantError)\(([^)]*)", kilde
        ):
            nokkel = re.search(r'translation_key="(\w+)"', kall)
            assert nokkel and nokkel[1] in tekster["exceptions"], f"{navn}: {kall}"
