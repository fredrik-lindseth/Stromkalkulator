"""En sensor regnes bare som innebygd når plattform, rolle og eier stemmer."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from stromkalkulator import sensorkilder

KILDE = {"platform": "tibber", "translation_key": "accumulated_consumption", "config_entry_id": "bolig"}
EIER = SimpleNamespace(domain="tibber")


@pytest.mark.parametrize(
    ("kilde", "eier", "innebygd", "ventet"),
    [
        (KILDE, EIER, True, True),
        (KILDE, EIER, False, False),
        (KILDE, None, True, False),
        (KILDE, SimpleNamespace(domain="template"), True, False),
        ({**KILDE, "config_entry_id": None}, EIER, True, False),
        ({**KILDE, "platform": "template"}, EIER, True, False),
        (None, EIER, True, False),
    ],
    ids=["tibber", "tillegg", "slettet_oppsett", "annen_eier", "uten_oppsett", "mal", "uregistrert"],
)
def test_periodeteller_fra_tibber(kilde, eier, innebygd, ventet) -> None:
    hass = MagicMock()
    hass.config_entries.async_get_entry.return_value = eier
    with (
        patch.object(sensorkilder, "er") as register,
        patch.object(sensorkilder, "loader") as loader,
    ):
        register.async_get.return_value.async_get.return_value = kilde and SimpleNamespace(**kilde)
        loader.async_get_integration = AsyncMock(return_value=SimpleNamespace(is_built_in=innebygd))
        svar = asyncio.run(sensorkilder.async_er_tibber_periodeteller(hass, "sensor.energi"))
    assert svar is ventet
