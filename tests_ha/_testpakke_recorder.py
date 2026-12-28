"""Recorder-hjelperne fra HA-testpakken. Se `_testpakke.py`.

Egen modul, så bare testene som trenger recorderen, laster den.
"""

try:
    from pytest_homeassistant.components.recorder.common import (
        async_wait_recording_done,
        do_adhoc_statistics,
        statistics_during_period,
    )
except ModuleNotFoundError as feil:
    if feil.name != "pytest_homeassistant":
        raise
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
        do_adhoc_statistics,
        statistics_during_period,
    )

__all__ = ["async_wait_recording_done", "do_adhoc_statistics", "statistics_during_period"]
