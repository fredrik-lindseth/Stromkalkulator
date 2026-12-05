"""Estimert månedskostnad skal skaleres med forløpt tid, ikke med datoen.

Den variable delen er det som er bokført så langt i måneden. Skal den bli til
et månedsestimat, må den deles på den delen av måneden som faktisk er gått.
Kl. 06:00 den 2. er det gått 30 timer, altså 1,25 døgn og ikke 2.

De første timene av måneden har estimatet et gulv, se `ESTIMAT_GULV_TIMER`.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.kostnad import ESTIMAT_GULV_TIMER, andel_for_maanedsestimat

from tests.test_monthly_sensors import (
    EstimertMaanedskostnadSensor,
    _bok,
    _make_coordinator,
    _make_entry,
)

OSLO = ZoneInfo("Europe/Oslo")

#: Jevnt forbruk: 4 kr i energiledd og avgifter per døgn, hele april (30 døgn).
KR_PER_DOGN = 4.0
DOGN_I_APRIL = 30
FASTLEDD = 415.0
HEL_MAANED = KR_PER_DOGN * DOGN_I_APRIL + FASTLEDD


def _estimat(naa: datetime) -> float | None:
    forlopt_dogn = (naa - datetime(2026, 4, 1, tzinfo=OSLO)).total_seconds() / 86400
    data = _bok(dag_kr=KR_PER_DOGN * forlopt_dogn, kapasitetsledd=FASTLEDD)
    sensor = EstimertMaanedskostnadSensor(_make_coordinator(data), _make_entry("standard"))
    with patch("stromkalkulator.sensor.dt_util") as dt_util:
        dt_util.now.return_value = naa
        return sensor.native_value


@pytest.mark.parametrize(
    "naa",
    [
        datetime(2026, 4, 2, 6, 0, tzinfo=OSLO),
        datetime(2026, 4, 2, 0, 5, tzinfo=OSLO),
        datetime(2026, 4, 1, 12, 0, tzinfo=OSLO),
        datetime(2026, 4, 15, 12, 0, tzinfo=OSLO),
        datetime(2026, 4, 30, 23, 0, tzinfo=OSLO),
    ],
    ids=["2._kl_06", "2._like_etter_midnatt", "1._kl_12", "15._kl_12", "30._kl_23"],
)
def test_jevnt_forbruk_gir_samme_estimat_hele_maaneden(naa):
    """Med jevnt forbruk er estimatet hele månedens beløp, uansett klokkeslett."""
    assert _estimat(naa) == pytest.approx(HEL_MAANED, abs=1.0)


def test_en_time_etter_midnatt_den_1_ganges_ikke_opp_til_hele_maaneden():
    """En elbil som lader første time i måneden: 16 kr bokført kl. 01:00 den 1.

    Uten gulv ville de 16 kronene vært ganget med 720 timer. Gulvet på seks
    timer gir 16 kr / (6/720) i stedet, og estimatet stiger derfra.
    """
    naa = datetime(2026, 4, 1, 1, 0, tzinfo=OSLO)
    data = _bok(dag_kr=16.0, kapasitetsledd=FASTLEDD)
    sensor = EstimertMaanedskostnadSensor(_make_coordinator(data), _make_entry("standard"))
    with patch("stromkalkulator.sensor.dt_util") as dt_util:
        dt_util.now.return_value = naa
        verdi = sensor.native_value

    assert ESTIMAT_GULV_TIMER == 6.0
    assert verdi == pytest.approx(16.0 * 720 / 6 + FASTLEDD, abs=1.0)


def test_gulvet_gjelder_bare_de_forste_timene():
    """Fra kl. 06 den 1. er det den faktiske andelen som brukes."""
    assert andel_for_maanedsestimat(datetime(2026, 4, 1, 3, 0, tzinfo=OSLO)) == pytest.approx(6 / 720)
    assert andel_for_maanedsestimat(datetime(2026, 4, 1, 9, 0, tzinfo=OSLO)) == pytest.approx(9 / 720)
