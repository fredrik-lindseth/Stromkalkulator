"""Hjelperne testene bruker, fra den HA-testpakken miljøet har.

`ha-current` har `pytest-homeassistant`, som HA selv gir ut med samme
versjonsnummer som HA. `ha-minimum` må bli på forgjengeren
`pytest-homeassistant-custom-component`, fordi den nye ikke finnes for så gamle
HA-versjoner. De to kan ikke ligge i samme miljø. Testene importerer herfra, så
de er like for begge målene.
"""

try:
    from pytest_homeassistant.common import (
        MockConfigEntry,
        async_fire_time_changed,
        async_mock_service,
        async_test_home_assistant,
        flush_store,
    )
except ModuleNotFoundError as feil:
    # Bare en manglende pakke gir forgjengeren. Mangler noe inni den, er miljøet galt.
    if feil.name != "pytest_homeassistant":
        raise
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
        async_mock_service,
        async_test_home_assistant,
        flush_store,
    )

__all__ = [
    "MockConfigEntry",
    "async_fire_time_changed",
    "async_mock_service",
    "async_test_home_assistant",
    "flush_store",
]
