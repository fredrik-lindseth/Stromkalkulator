"""Holder påstandene i SECURITY.md sanne.

SECURITY.md sier hva integrasjonen gjør og ikke gjør. Blir en test her rød, er
enten koden eller teksten feil, og de må rettes sammen. Vaktene fanger vanlige
skrivemåter, ikke kode noen skjuler med vilje.

Python leses som syntakstre, så ord i kommentarer og docstrings ikke teller.
Hver vakt prøves også mot kode den skal stoppe, ellers kunne den vært grønn
fordi den ikke ser noe.
"""

from __future__ import annotations

import ast
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from tests.vakter import PAKKEN

REPO = Path(__file__).resolve().parents[1]

# Standardbiblioteket er tillatt, bortsett fra det som åpner nettverk, starter
# prosesser, kjører kode eller leser serialiserte objekter som kan kjøre kode.
FORBUDTE_MODULER = frozenset(
    [
        "_socket",
        "_ssl",
        "asyncore",
        "builtins",
        "code",
        "codeop",
        "ctypes",
        "dbm",
        "ftplib",
        "http",
        "imaplib",
        "marshal",
        "multiprocessing",
        "nntplib",
        "os",
        "pickle",
        "poplib",
        "posix",
        "pty",
        "runpy",
        "shelve",
        "shutil",
        "smtplib",
        "socket",
        "socketserver",
        "ssl",
        "subprocess",
        "telnetlib",
        "tempfile",
        "urllib",
        "webbrowser",
        "xmlrpc",
    ]
)
# probatio er Home Assistants egen erstatning for voluptuous, og leses bare av typesjekken.
TREDJEPART = frozenset({"homeassistant", "voluptuous", "probatio"})
FORBUDTE_KALL = frozenset({"eval", "exec", "compile", "__import__", "open"})
FORBUDTE_NAVN = frozenset(
    {
        # Tjenester, hendelser og andres tilstander.
        "services",
        "async_fire",
        "async_fire_internal",
        # HAs egne HTTP-klienter og veier inn utenfra.
        "aiohttp_client",
        "httpx_client",
        "async_get_clientsession",
        "async_create_clientsession",
        "get_async_client",
        "HomeAssistantView",
        "register_view",
        "webhook",
        # asyncio kan åpne forbindelser og starte prosesser uten egen import.
        "open_connection",
        "create_connection",
        "create_datagram_endpoint",
        "create_subprocess_exec",
        "create_subprocess_shell",
        "subprocess_exec",
        "subprocess_shell",
        # Filskriving utenom HAs Store.
        "write_text",
        "write_bytes",
        "unlink",
        "rmdir",
        "rmtree",
    }
)
FILTYPER = frozenset({".py", ".json", ".js", ".png", ".yaml"})
PANELFORBUD = {
    "ekstern adresse": r"(?i)\b(?:https?|wss?):|[\"'`(=]\s*//\w",
    "nettverkskall": r"\bfetch\b|\bXMLHttpRequest\b|\bWebSocket\b|\bEventSource\b|\bsendBeacon\b",
    "lagring i nettleseren": r"\blocalStorage\b|\bsessionStorage\b|\bindexedDB\b|\bcookie\b",
    "kjøring av tekst": r"\beval\b|\bFunction\s*\(",
    "import": r"\bimport\b|\bimportScripts\b",
    "HA-kall utenom panelkommandoen": (
        r"\bcallService\b|\bcallApi\b|\bfetchWithAuth\b|\bsendMessage\w*\b|\bsubscribeMessage\b"
        r"|\bcallWS\((?!\{ type: \"stromkalkulator/panel\" \}\))"
    ),
}


def _kilder() -> dict[str, str]:
    return {str(fil.relative_to(PAKKEN)): fil.read_text("utf-8") for fil in sorted(PAKKEN.rglob("*.py"))}


def ulovlige_importer(kilde: str) -> list[str]:
    funn = []
    for node in ast.walk(ast.parse(kilde)):
        if isinstance(node, ast.Import):
            moduler = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            moduler = [node.module or ""]
        else:
            continue
        for modul in moduler:
            rot = modul.split(".")[0]
            if rot in FORBUDTE_MODULER or (rot not in sys.stdlib_module_names and rot not in TREDJEPART):
                funn.append(f"{node.lineno}: {modul}")
    return funn


def ulovlige_navn(kilde: str) -> list[str]:
    funn = []
    for node in ast.walk(ast.parse(kilde)):
        navn: list[str] = []
        if isinstance(node, ast.Name):
            # `compile` og `open` som bare navn er de innebygde. `re.compile` er et attributt.
            navn = [node.id] if node.id in FORBUDTE_NAVN | FORBUDTE_KALL else []
        elif isinstance(node, ast.Attribute):
            tilstand = node.attr in {"async_set", "async_remove"} and _siste_ledd(node.value) == "states"
            navn = [node.attr] if node.attr in FORBUDTE_NAVN | {"open"} or tilstand else []
        elif isinstance(node, ast.Import | ast.ImportFrom):
            ledd = [del_ for alias in node.names for del_ in alias.name.split(".")]
            ledd += (getattr(node, "module", None) or "").split(".")
            navn = [n for n in ledd if n in FORBUDTE_NAVN]
        funn += [f"{node.lineno}: {n}" for n in navn]
    return funn


def _siste_ledd(node: ast.expr) -> str | None:
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def dynamiske_importer(kilde: str) -> list[str | None]:
    """Modulnavnet for hver bruk av import_module, None når det ikke er en fast streng.

    Navnet sendes også som argument til async_add_executor_job, så modulen er
    argumentet rett etter import_module der, og det første i et vanlig kall.
    """
    tre = ast.parse(kilde)
    bruk = {
        id(node)
        for node in ast.walk(tre)
        if isinstance(node, ast.Name | ast.Attribute) and _siste_ledd(node) == "import_module"
    }
    funn: list[str | None] = []
    for node in ast.walk(tre):
        if not isinstance(node, ast.Call):
            continue
        rekke = [node.func, *node.args]
        for nr, uttrykk in enumerate(rekke):
            if id(uttrykk) in bruk:
                bruk.discard(id(uttrykk))
                neste = rekke[nr + 1] if nr + 1 < len(rekke) else None
                fast = isinstance(neste, ast.Constant) and isinstance(neste.value, str)
                funn.append(neste.value if fast else None)
    return funn + [None] * len(bruk)


def websocket_kommandoer(kilde: str) -> dict[str, bool]:
    """Hver websocket-kommando, og om den avviser brukere uten tilgang før alt annet."""
    funn = {}
    for node in ast.walk(ast.parse(kilde)):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        if any(
            isinstance(d, ast.Call) and _siste_ledd(d.func) == "websocket_command"
            for d in node.decorator_list
        ):
            funn[node.name] = _avviser_uten_tilgang(node)
    return funn


def _avviser_uten_tilgang(funksjon: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    vilkaar = "not (user.is_admin or user.permissions.access_all_entities(POLICY_READ))"
    for setning in funksjon.body:
        if isinstance(setning, ast.If):
            return (
                ast.unparse(setning.test) == vilkaar
                and "send_error" in ast.unparse(setning.body[0])
                and isinstance(setning.body[-1], ast.Return)
            )
        docstring = isinstance(setning, ast.Expr) and isinstance(setning.value, ast.Constant)
        if not docstring and ast.unparse(setning) != "user = connection.user":
            return False
    return False


def panelbrudd(kilde: str) -> list[str]:
    return [navn for navn, monster in PANELFORBUD.items() if re.search(monster, kilde)]


def ukjente_filer(rot: Path) -> list[str]:
    return [
        str(fil.relative_to(rot))
        for fil in sorted(rot.rglob("*"))
        if fil.is_file() and "__pycache__" not in fil.parts and fil.suffix not in FILTYPER
    ]


def nullsok(tekst: str) -> list[str]:
    """Alle grep-kommandoer i kodeblokkene. SECURITY.md lover null treff på hver av dem."""
    blokker = re.findall(r"^```bash\n(.*?)^```", tekst, re.MULTILINE | re.DOTALL)
    return [linje for blokk in blokker for linje in blokk.splitlines() if linje.startswith("grep ")]


def _kjor(kommando: str, rot: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(shlex.split(kommando), cwd=rot, capture_output=True, text=True, check=False)


SOK = nullsok((REPO / "SECURITY.md").read_text("utf-8"))


def test_manifestet_krever_ingen_pakker() -> None:
    manifest = json.loads((PAKKEN / "manifest.json").read_text("utf-8"))
    assert manifest["requirements"] == []
    assert manifest["dependencies"] == []


@pytest.mark.parametrize("vakt", [ulovlige_importer, ulovlige_navn])
def test_python_koden_holder_seg_innenfor(vakt) -> None:
    funn = {navn: treff for navn, kilde in _kilder().items() if (treff := vakt(kilde))}
    assert not funn


def test_bare_panelet_importeres_dynamisk() -> None:
    funn = {navn: treff for navn, kilde in _kilder().items() if (treff := dynamiske_importer(kilde))}
    assert funn == {"__init__.py": [".panel"]}


def test_en_websocket_kommando_med_tilgangskrav() -> None:
    funn = {navn: treff for navn, kilde in _kilder().items() if (treff := websocket_kommandoer(kilde))}
    assert funn == {"panel.py": {"_oversikt": True}}
    registreringer = [
        navn
        for navn, kilde in _kilder().items()
        for node in ast.walk(ast.parse(kilde))
        if isinstance(node, ast.Call) and _siste_ledd(node.func) == "async_register_command"
    ]
    assert registreringer == ["panel.py"]


def test_panelet_holder_seg_i_home_assistant() -> None:
    kilde = (PAKKEN / "panel.js").read_text("utf-8")
    assert not panelbrudd(kilde)
    assert kilde.count("callWS(") == 1


def test_pakken_har_bare_kjente_filtyper() -> None:
    assert not ukjente_filer(PAKKEN)


def test_security_har_sok_som_skal_vaere_tomme() -> None:
    assert len(SOK) == 3


@pytest.mark.parametrize("kommando", SOK)
def test_sokene_i_security_gir_null_treff(kommando: str) -> None:
    resultat = _kjor(kommando, REPO)
    # grep gir 1 uten treff og 2 ved feil, for eksempel når en sti er borte.
    assert (resultat.returncode, resultat.stdout, resultat.stderr) == (1, "", "")


@pytest.mark.parametrize(
    ("vakt", "kilde"),
    [
        (ulovlige_importer, "import requests"),
        (ulovlige_importer, "def f():\n    from urllib.request import urlopen"),
        (ulovlige_importer, "import pickle"),
        (ulovlige_importer, "import subprocess as s"),
        (ulovlige_navn, "from homeassistant.helpers.aiohttp_client import async_get_clientsession"),
        (ulovlige_navn, "hass.services.async_call('light', 'turn_on')"),
        (ulovlige_navn, "hass.bus.async_fire('x')"),
        (ulovlige_navn, "hass.states.async_set('sensor.x', 1)"),
        (ulovlige_navn, "asyncio.open_connection('x', 1)"),
        (ulovlige_navn, "eval('1')"),
        (ulovlige_navn, "exec('1')"),
        (ulovlige_navn, "compile('1', 'x', 'eval')"),
        (ulovlige_navn, "__import__('x')"),
        (ulovlige_navn, "Path('x').write_text('y')"),
    ],
)
def test_vaktene_stopper_brudd(vakt, kilde: str) -> None:
    assert vakt(kilde)


def test_re_compile_er_ikke_et_brudd() -> None:
    assert not ulovlige_navn("re.compile('x')")


@pytest.mark.parametrize(
    ("kilde", "ventet"),
    [
        ("import_module('.annet', p)", [".annet"]),
        ("job(import_module, navn, p)", [None]),
        ("importlib.import_module(navn)", [None]),
        ("f = import_module", [None]),
    ],
)
def test_dynamisk_import_vises(kilde: str, ventet: list[str | None]) -> None:
    assert dynamiske_importer(kilde) == ventet


@pytest.mark.parametrize(
    "kropp",
    [
        "connection.send_result(1, hass)",
        "if False:\n        return\n    connection.send_result(1, hass)",
        "connection.send_result(1, hass)\n"
        "    if not (user.is_admin or user.permissions.access_all_entities(POLICY_READ)):\n"
        "        connection.send_error(1)\n        return",
    ],
)
def test_websocket_uten_tilgangskrav_vises(kropp: str) -> None:
    kilde = f"@websocket_api.websocket_command({{}})\ndef f(hass, connection, msg):\n    {kropp}\n"
    assert websocket_kommandoer(kilde) == {"f": False}


@pytest.mark.parametrize(
    "kilde",
    [
        'const a = "https://example.org";',
        '<img src="//example.org/a.png">',
        'fetch("/api")',
        "new XMLHttpRequest()",
        "new WebSocket(a)",
        "navigator.sendBeacon(a)",
        "localStorage.x = 1",
        "sessionStorage.x = 1",
        "document.cookie",
        "eval(a)",
        "new Function(a)",
        'import a from "./a.js"',
        "await import(a)",
        'hass.callService("light", "turn_on")',
        'this.h.callWS({ type: "config/auth/list" })',
    ],
)
def test_panelvakten_stopper_brudd(kilde: str) -> None:
    assert panelbrudd(kilde)


def test_ukjent_filtype_vises(tmp_path: Path) -> None:
    (tmp_path / "a.py").touch()
    (tmp_path / "b.so").touch()
    assert ukjente_filer(tmp_path) == ["b.so"]


@pytest.mark.parametrize(
    ("nr", "fil", "innhold"),
    [
        (0, "x.py", "import requests\n"),
        (1, "x.py", "hass.services.async_call()\n"),
        (2, "panel.js", 'fetch("/x")\n'),
    ],
)
def test_sokene_i_security_finner_brudd(tmp_path: Path, nr: int, fil: str, innhold: str) -> None:
    mappe = tmp_path / "custom_components" / "stromkalkulator"
    mappe.mkdir(parents=True)
    (mappe / fil).write_text(innhold, encoding="utf-8")
    assert _kjor(SOK[nr], tmp_path).returncode == 0
