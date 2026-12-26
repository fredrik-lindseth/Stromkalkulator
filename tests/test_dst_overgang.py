"""DST-overgang i Norge: vår 29.03.2026 og høst 25.10.2026.

Sjekker at coordinator.py:
- `_is_day_rate` bruker lokal time, ikke UTC
- Akkumulator hopper ikke over eller dobbelttelle energi
- Topp-3 datoer henger ikke fast i feil dato
- Vaktholdet på input-sensorene måler ekte tid, ikke veggklokke
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from tests.conftest import _make_entry, _make_hass, _run_update
from tests.test_vakthold import Sensorbenk, _lag_coordinator, _poll, _typer

_real_datetime = datetime
OSLO = ZoneInfo("Europe/Oslo")

# 2026: vår-DST 29.03 (CET -> CEST), høst-DST 25.10 (CEST -> CET)
VAR_SONDAG = (2026, 3, 29)
VAR_MANDAG = (2026, 3, 30)
HOST_SONDAG = (2026, 10, 25)
HOST_MANDAG = (2026, 10, 26)


def _coord(coord_module, dso_id="bkk", power_w=5000):
    hass = _make_hass(power_w=power_w)
    entry = _make_entry(dso_id=dso_id)
    return coord_module.NettleieCoordinator(hass, entry)


class TestIsDayRateDstSondag:
    """DST-overgangs-søndager er helg = natt-tariff hele døgnet."""

    def test_var_sondag_alltid_natt(self, coord_module):
        """29.03.2026 (søndag) er natt-tariff for alle eksisterende timer."""
        coord = _coord(coord_module)
        for hour in range(24):
            if hour == 2:
                continue  # 02:00 eksisterer ikke ved vår-DST
            dt = _real_datetime(*VAR_SONDAG, hour, 0)
            assert coord._is_day_rate(dt) is False, f"kl {hour:02d}"

    def test_host_sondag_alltid_natt(self, coord_module):
        """25.10.2026 (søndag) er natt-tariff hele døgnet."""
        coord = _coord(coord_module)
        for hour in range(24):
            dt = _real_datetime(*HOST_SONDAG, hour, 0)
            assert coord._is_day_rate(dt) is False, f"kl {hour:02d}"

    def test_host_doblet_time_begge_ganger_natt(self, coord_module):
        """02:30 på høst-DST-søndag oppstår to ganger, begge er natt."""
        coord = _coord(coord_module)
        # Naiv samt fold=0 (CEST før omstilling) og fold=1 (CET etter)
        for fold in (0, 1):
            dt = _real_datetime(*HOST_SONDAG, 2, 30, tzinfo=OSLO, fold=fold)
            assert coord._is_day_rate(dt) is False
        assert coord._is_day_rate(_real_datetime(*HOST_SONDAG, 2, 30)) is False


class TestIsDayRateMandagEtterDst:
    """Mandag etter DST: vanlige tariff-grenser kl 06:00 og 22:00 lokal."""

    def test_var_mandag_grenser(self, coord_module):
        """30.03.2026: 05:59 natt, 06:00 dag, 21:59 dag, 22:00 natt."""
        coord = _coord(coord_module)
        assert coord._is_day_rate(_real_datetime(*VAR_MANDAG, 5, 59)) is False
        assert coord._is_day_rate(_real_datetime(*VAR_MANDAG, 6, 0)) is True
        assert coord._is_day_rate(_real_datetime(*VAR_MANDAG, 21, 59)) is True
        assert coord._is_day_rate(_real_datetime(*VAR_MANDAG, 22, 0)) is False

    def test_host_mandag_grenser(self, coord_module):
        """26.10.2026: samme grenser som ellers."""
        coord = _coord(coord_module)
        assert coord._is_day_rate(_real_datetime(*HOST_MANDAG, 5, 59)) is False
        assert coord._is_day_rate(_real_datetime(*HOST_MANDAG, 6, 0)) is True
        assert coord._is_day_rate(_real_datetime(*HOST_MANDAG, 21, 59)) is True
        assert coord._is_day_rate(_real_datetime(*HOST_MANDAG, 22, 0)) is False

    def test_aware_oslo_tid_gir_samme_resultat(self, coord_module):
        """Aware Oslo-tid gir samme tariff som naiv lokal tid."""
        coord = _coord(coord_module)
        dt = _real_datetime(*VAR_MANDAG, 12, 0, tzinfo=OSLO)
        assert coord._is_day_rate(dt) is True


class TestAkkumulatorOverDst:
    """Energi rundt DST-skifte for en bruker uten energisensor.

    Vinduet måles i absolutt tid, ikke på veggklokken, og et vindu lengre enn
    `MAX_ELAPSED_HOURS` (6 min) bokføres ikke i det hele tatt
    (avregningskontrakten B1). Antakelsen om konstant effekt gjennom vinduet
    holder ikke over et gap, og energien forkastes framfor å gjettes.
    """

    def test_var_klokkehopp_forkastes(self, coord_module):
        """Vår-DST: 01:30 til 03:30 er en ekte time, og en time er for langt.

        Veggklokken viser to timer, den absolutte tiden én. Begge er over
        seksminuttersgrensen, så ingenting bokføres, og det som *ikke* skjer er
        at et kappet vindu bokfører en energi ingen har målt.
        """
        coord = _coord(coord_module, power_w=6000)
        _run_update(coord_module, coord, now=_real_datetime(*VAR_SONDAG, 1, 30))
        result = _run_update(coord_module, coord, now=_real_datetime(*VAR_SONDAG, 3, 30))
        assert result["monthly_consumption_total_kwh"] == 0.0

    def test_kort_intervall_over_var_dst_akkumulerer(self, coord_module):
        """5 min reell tid over vår-DST gir normal akkumulering."""
        coord = _coord(coord_module, power_w=6000)
        # 01:58 -> 03:03 lokalt = 5 min reell tid (1 t 5 min naivt)
        _run_update(coord_module, coord, now=_real_datetime(*VAR_SONDAG, 1, 58))
        result = _run_update(coord_module, coord, now=_real_datetime(*VAR_SONDAG, 3, 3))
        total = result["monthly_consumption_total_kwh"]
        assert 0.0 < total <= 0.7

    def test_host_doblet_tid_ikke_dobbelttellet(self, coord_module):
        """Samme naive tid to ganger gir ingen ny akkumulering."""
        coord = _coord(coord_module, power_w=3000)
        first = _real_datetime(*HOST_SONDAG, 2, 30)
        _run_update(coord_module, coord, now=first)

        next_step = _real_datetime(*HOST_SONDAG, 2, 35)
        first_total = _run_update(coord_module, coord, now=next_step)["monthly_consumption_total_kwh"]
        assert 0.2 < first_total < 0.3  # 3 kW * 5/60 t = 0.25 kWh

        # Andre passering av samme klokketid -> ingen ny energi
        second = _run_update(coord_module, coord, now=next_step)
        assert second["monthly_consumption_total_kwh"] == first_total

    def test_aldri_negativ_energi(self, coord_module):
        """Korte oppdateringer rundt DST gir aldri negativ energi."""
        coord = _coord(coord_module, power_w=2000)
        before = _real_datetime(*HOST_SONDAG, 1, 30, tzinfo=OSLO)
        after = _real_datetime(*HOST_SONDAG, 1, 35, tzinfo=OSLO)
        _run_update(coord_module, coord, now=before)
        result = _run_update(coord_module, coord, now=after)
        assert result["monthly_consumption_total_kwh"] >= 0.0


class TestHostDstDobleltTimeBucket:
    """Høst-DST 25.10.2026: timme 02:xx skjer to ganger fysisk.

    Bug: `now.hour == self._current_hour` trigger ikke hour-bytte ved
    gjentatt time 02:xx, så de to fysiske timene 02:00 CEST + 02:00 CET
    smelter sammen til én logisk time i `_current_hour_energy`. Resultat:
    `_daily_max_power` for 2026-10-25 kan få kunstig høy kW.

    Sekvenser nedenfor bruker aware Oslo-tid med eksplisitt `fold` for å
    skille de to fysiske passeringene. Reelle intervaller holdes <= 6 min
    (MAX_ELAPSED_HOURS) så cappen ikke maskerer bugen.
    """

    def test_to_fysiske_timer_telles_som_to_separate_buckets(self, coord_module):
        """5 kW konstant over begge fysiske 02-timer skal gi maks-time = 5 kW.

        Med bugen: bucket akkumulerer over hele 2-timersperioden og lagres
        som ~10 kW når klokken endelig blir 03:00 CET. Med fix: hver
        fysisk time flushes separat, maks-time blir ~5 kW.
        """
        coord = _coord(coord_module, power_w=5000)

        # Polling annet hvert 5. minutt gjennom første time 02 (CEST, fold=0)
        # Starter 02:00 for å bootstrap _last_update, så akkumulerer fra 02:05
        for minute in (0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55):
            _run_update(
                coord_module,
                coord,
                now=_real_datetime(*HOST_SONDAG, 2, minute, tzinfo=OSLO, fold=0),
            )

        # DST-skifte: 02:55 CEST -> 02:00 CET er 5 min reell tid (fold=1)
        for minute in (0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55):
            _run_update(
                coord_module,
                coord,
                now=_real_datetime(*HOST_SONDAG, 2, minute, tzinfo=OSLO, fold=1),
            )

        # Flush ved 03:00 CET (fold irrelevant, time bytter til 3)
        _run_update(coord_module, coord, now=_real_datetime(*HOST_SONDAG, 3, 0, tzinfo=OSLO, fold=1))

        entry = coord._daily_max_power.get("2026-10-25")
        assert entry is not None, "maks-time for 25.10 burde være lagret"
        # 5 kW i 1 fysisk time = 5 kWh. To timer slått sammen ville gitt ~10.
        # Slakk margin for capping/første-poll-effekter.
        assert entry.kw < 7.0, (
            f"maks-time {entry.kw} kW for 2026-10-25 antyder at to fysiske "
            f"timer 02:xx CEST + 02:xx CET ble slått sammen i samme bucket"
        )

    def test_current_hour_energy_flushes_ved_dst_skifte(self, coord_module):
        """_current_hour_energy skal nullstilles når 02 CEST blir til 02 CET.

        Direkte sjekk på intern state: etter at vi krysser DST-grensen
        skal den forrige times akkumulator være flushet til
        _daily_max_power, ikke fortsatt liggende i _current_hour_energy.
        """
        coord = _coord(coord_module, power_w=5000)

        # Fyll opp _current_hour_energy gjennom første time 02 (CEST)
        for minute in (0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55):
            _run_update(
                coord_module,
                coord,
                now=_real_datetime(*HOST_SONDAG, 2, minute, tzinfo=OSLO, fold=0),
            )
        energy_etter_forste_time = coord._current_hour_energy
        assert energy_etter_forste_time > 0, "burde ha akkumulert energi i time 2 CEST"

        # Krysser DST-grensen til 02:00 CET (fold=1). Forventet: forrige
        # times bucket flushes til _daily_max_power, ny bucket starter.
        _run_update(
            coord_module,
            coord,
            now=_real_datetime(*HOST_SONDAG, 2, 0, tzinfo=OSLO, fold=1),
        )

        # Med fix: bucket skal være flushet (ny time startet).
        # Energien fra første time 2 CEST skal nå ligge i _daily_max_power.
        assert "2026-10-25" in coord._daily_max_power, (
            "første fysiske time 02 (CEST) skal flushes til daily_max_power "
            "når DST tar oss inn i andre fysiske time 02 (CET)"
        )

    def test_to_separate_buckets_gir_riktig_topp_for_dagen(self, coord_module):
        """Konstant 4 kW over begge 02-timene skal gi topp-time = ca 4 kW.

        Hvis bucketene slås sammen blir topp-tiden ~8 kW, som flytter
        dagen feilaktig inn i en høyere kapasitetstrinn.
        """
        coord = _coord(coord_module, power_w=4000)

        # Hele første time 02 CEST + bytte til 02 CET + hele andre time + 03 CET
        timestamps = []
        for minute in range(0, 60, 5):
            timestamps.append(_real_datetime(*HOST_SONDAG, 2, minute, tzinfo=OSLO, fold=0))
        for minute in range(0, 60, 5):
            timestamps.append(_real_datetime(*HOST_SONDAG, 2, minute, tzinfo=OSLO, fold=1))
        timestamps.append(_real_datetime(*HOST_SONDAG, 3, 0, tzinfo=OSLO, fold=1))

        for dt in timestamps:
            _run_update(coord_module, coord, now=dt)

        entry = coord._daily_max_power.get("2026-10-25")
        assert entry is not None
        # 4 kW i 1 time = 4 kWh maks-time. Sammenslått = ~8 kWh.
        assert entry.kw < 6.0, (
            f"maks-time {entry.kw} kW for 25.10 indikerer sammenslåtte buckets "
            f"(forventet ~4 kW for 4 kW konstant effekt)"
        )


class TestTopp3RundtDst:
    """Topp-3-datoer bruker lokal dato og flippes ikke pga tidssone."""

    def test_keys_holder_lokal_dato(self, coord_module):
        """Plantede entries beholder lokale datostrenger."""
        coord = _coord(coord_module)
        coord._daily_max_power = {
            "2026-03-30": coord_module.DailyMaxEntry(kw=8.5, hour=10),
            "2026-03-29": coord_module.DailyMaxEntry(kw=4.0, hour=12),
            "2026-10-26": coord_module.DailyMaxEntry(kw=9.2, hour=18),
        }
        top_3 = coord._get_top_3_days()
        assert set(top_3.keys()) == {"2026-03-30", "2026-03-29", "2026-10-26"}
        assert next(iter(top_3)) == "2026-10-26"  # høyeste først

    def test_timegrense_pa_var_mandag_riktig_dato(self, coord_module):
        """Time fullført kl 07:00 mandag 30.03 lagres som 2026-03-30.

        Pollene ligger fem minutter fra hverandre. Lenger enn seks ville lagt
        hvert vindu over `MAX_ELAPSED_HOURS`, og da bokføres ingen energi i det
        hele tatt (B1). I drift polles det hvert minutt.
        """
        coord = _coord(coord_module, power_w=4000)
        for minutt in range(0, 60, 5):
            _run_update(coord_module, coord, now=_real_datetime(*VAR_MANDAG, 6, minutt))
        _run_update(coord_module, coord, now=_real_datetime(*VAR_MANDAG, 7, 0))
        assert "2026-03-30" in coord._daily_max_power
        assert "2026-03-29" not in coord._daily_max_power


class TestTidsstempelKonsistens:
    """Coordinator-løkken tåler DST uten exceptions, månedstracking holder."""

    def test_full_update_pa_var_sondag(self, coord_module):
        """Full _async_update_data på DST-søndag returnerer natt-tariff."""
        coord = _coord(coord_module, power_w=3000)
        result = _run_update(coord_module, coord, now=_real_datetime(*VAR_SONDAG, 14, 0))
        assert result["is_day_rate"] is False
        assert "monthly_consumption_total_kwh" in result

    def test_sekvens_over_var_dst_holder_maned(self, coord_module):
        """Oppdateringer 28.03 -> 30.03 holder current_month = 2026-03."""
        coord = _coord(coord_module, power_w=2000)
        for dt in [
            _real_datetime(2026, 3, 28, 23, 0),
            _real_datetime(*VAR_SONDAG, 12, 0),
            _real_datetime(*VAR_MANDAG, 8, 0),
        ]:
            _run_update(coord_module, coord, now=dt)
        assert coord._current_month == "2026-03"

    def test_naiv_subtraksjon_er_klokke_delta(self):
        """Naiv datetime-subtraksjon gir klokke-delta, ikke reell tid."""
        before = _real_datetime(*VAR_SONDAG, 1, 30)
        after = _real_datetime(*VAR_SONDAG, 3, 30)
        assert (after - before) == timedelta(hours=2)


class TestVaktholdOverDst:
    """Vaktholdet skal måle ekte tid, ikke veggklokke.

    Python hopper over utcoffset når begge datetimes har samme tzinfo-objekt,
    og dt_util.now() gir nettopp det. En rett subtraksjon måler derfor
    veggklokke. Ved vårskiftet ble ett ekte minutt til 61 og to ekte timer til
    tre, altså utfall og frossen-varsel hos alle med en input som glapp rett før
    02:00. Ved høstskiftet forsvant en time den andre veien.

    Testene går gjennom `_async_update_data`, samme vei som en ekte poll, og
    bruker aware Oslo-tid. Naive datetimes ser aldri feilen.
    """

    @staticmethod
    def _coord_med_klokke(coord_module, benk, na):
        coord_module.dt_util.now.return_value = na
        coord = _lag_coordinator(coord_module, benk)
        coord._current_month = na.strftime("%Y-%m")
        coord._current_date = na.strftime("%Y-%m-%d")
        return coord

    def test_var_ett_ekte_minutt_er_ikke_utfall(self, coord_module):
        """29.03: 01:59 CET til 03:00 CEST er ett minutt, ikke 61."""
        benk = Sensorbenk()
        start = _real_datetime(*VAR_SONDAG, 1, 59, tzinfo=OSLO)
        coord = self._coord_med_klokke(coord_module, benk, start)
        _poll(coord_module, coord, start)

        benk.sett("sensor.power", "unavailable")
        resultat = _poll(coord_module, coord, _real_datetime(*VAR_SONDAG, 3, 0, tzinfo=OSLO))

        assert _typer(resultat) == set()
        assert resultat["maaledata_problem"] is False

    def test_var_utfall_meldes_etter_ekte_halvtime(self, coord_module):
        """Motprøve: klokken stilles, men 36 ekte minutter er fortsatt utfall."""
        benk = Sensorbenk()
        start = _real_datetime(*VAR_SONDAG, 1, 59, tzinfo=OSLO)
        coord = self._coord_med_klokke(coord_module, benk, start)
        _poll(coord_module, coord, start)

        benk.sett("sensor.power", "unavailable")
        resultat = _poll(coord_module, coord, _real_datetime(*VAR_SONDAG, 3, 35, tzinfo=OSLO))

        problem = next(p for p in resultat["input_problemer"] if p["type"] == "utfall")
        assert problem["minutter"] == 36

    def test_var_to_ekte_timer_er_ikke_frossen(self, coord_module):
        """29.03: telleren står stille i to timer, terskelen er tre."""
        benk = Sensorbenk()
        start = _real_datetime(*VAR_SONDAG, 0, 31, tzinfo=OSLO)
        coord = self._coord_med_klokke(coord_module, benk, start)
        _poll(coord_module, coord, start)

        resultat = _poll(coord_module, coord, _real_datetime(*VAR_SONDAG, 3, 32, tzinfo=OSLO))
        assert "frossen" not in _typer(resultat)

        # Og etter tre ekte timer skal den melde.
        resultat = _poll(coord_module, coord, _real_datetime(*VAR_SONDAG, 4, 35, tzinfo=OSLO))
        assert "frossen" in _typer(resultat)

    def test_host_utfall_gaar_ikke_tapt_i_den_doble_timen(self, coord_module):
        """25.10: 02:30 CEST til 02:15 CET er 45 minutter fram, ikke 15 tilbake."""
        benk = Sensorbenk()
        start = _real_datetime(*HOST_SONDAG, 2, 30, tzinfo=OSLO, fold=0)
        coord = self._coord_med_klokke(coord_module, benk, start)
        _poll(coord_module, coord, start)

        benk.sett("sensor.power", "unavailable")
        resultat = _poll(coord_module, coord, _real_datetime(*HOST_SONDAG, 2, 15, tzinfo=OSLO, fold=1))

        problem = next(p for p in resultat["input_problemer"] if p["type"] == "utfall")
        assert problem["minutter"] == 45

    def test_host_frossen_maaler_den_ekstra_timen(self, coord_module):
        """25.10: veggklokken viser 2 t 5 min, men det gikk 3 t 5 min."""
        benk = Sensorbenk()
        start = _real_datetime(*HOST_SONDAG, 2, 0, tzinfo=OSLO, fold=0)
        coord = self._coord_med_klokke(coord_module, benk, start)
        _poll(coord_module, coord, start)

        resultat = _poll(coord_module, coord, _real_datetime(*HOST_SONDAG, 4, 5, tzinfo=OSLO))
        problem = next(p for p in resultat["input_problemer"] if p["type"] == "frossen")
        assert problem["timer"] == 3.1


class TestLagretTidspunktVisesLokalt:
    """Lagrede tidsstempel skrives i UTC, men skal vises som klokken på veggen.

    Baselinens `observed_at` er tidspunktet varselet om forkastede kWh måler
    spranget fra. Lastes det tilbake uten omregning, viser varselet UTC etter en omstart,
    altså to timer feil om sommeren. Omregningen skal bruke offseten som gjaldt
    da avlesningen ble gjort, ikke den som gjelder nå.
    """

    @staticmethod
    def _coord_etter_omstart(coord_module, benk, na, lagret_utc):
        coord_module.dt_util.now.return_value = na
        coord_module.dt_util.as_local = lambda tidspunkt: tidspunkt.astimezone(OSLO)
        coord = _lag_coordinator(coord_module, benk)
        coord._current_month = na.strftime("%Y-%m")
        coord._current_date = na.strftime("%Y-%m-%d")
        coord._store.async_load.return_value = {
            "energi_baseline": {
                "schema_version": 2,
                "source_identity": None,
                "entity_id": "sensor.tpi",
                "value_kwh": 1000.0,
                "observed_at": lagret_utc,
            },
            "last_update": lagret_utc,
            "last_energy_increase": lagret_utc,
        }
        return coord

    @staticmethod
    def _plassholdere(coord_module, coord):
        kall = next(
            k
            for k in coord_module.ir.async_create_issue.call_args_list
            if k.args[2] == f"energi_delta_forkastet_{coord.entry.entry_id}"
        )
        return kall.kwargs["translation_placeholders"]

    def test_sommertid_vises_i_lokal_tid(self, coord_module):
        """Lagret 08:00 UTC er 10:00 i Bergen, og det er klokkeslettet brukeren kjenner."""
        benk = Sensorbenk()
        na = _real_datetime(2026, 6, 15, 10, 5, tzinfo=OSLO)
        coord = self._coord_etter_omstart(coord_module, benk, na, "2026-06-15T08:00:00+00:00")

        # 200 kWh over grensen, så spranget forkastes og varselet reises.
        benk.sett("sensor.tpi", 1200.0)
        _poll(coord_module, coord, na)

        plassholdere = self._plassholdere(coord_module, coord)
        assert (plassholdere["dato"], plassholdere["tid"]) == ("15.06.2026", "10:00")

    def test_over_sommertidsskiftet_brukes_offseten_som_gjaldt_da(self, coord_module):
        """29.03: avlesningen ble gjort i CET, omstarten skjer i CEST.

        Lagret 00:30 UTC er 01:30 norsk tid, ikke 02:30. Skyver man bare med
        offseten som gjelder nå, bommer man med den ene timen skiftet la til.
        """
        benk = Sensorbenk()
        na = _real_datetime(*VAR_SONDAG, 3, 30, tzinfo=OSLO)
        coord = self._coord_etter_omstart(coord_module, benk, na, "2026-03-29T00:30:00+00:00")

        # Én time siden avlesningen: over 500 kWh for at det skal være et sprang.
        benk.sett("sensor.tpi", 2000.0)
        _poll(coord_module, coord, na)

        plassholdere = self._plassholdere(coord_module, coord)
        assert (plassholdere["dato"], plassholdere["tid"]) == ("29.03.2026", "01:30")

    def test_sist_energi_okning_leses_tilbake_i_lokal_tid(self, coord_module):
        """Samme feil, annen utgang: attributtet `sist_energi_okning`.

        Uten `last_update` i filen er det ingen nedetid å skyve klokken med, så
        stempelet fra lagringen står urørt hele veien ut til attributtet. Er det
        ikke regnet om, viser dashbordet og diagnostikken 08:00 der brukeren så
        telleren tikke 10:00.
        """
        benk = Sensorbenk()
        na = _real_datetime(2026, 6, 15, 12, 0, tzinfo=OSLO)
        coord_module.dt_util.now.return_value = na
        coord_module.dt_util.as_local = lambda tidspunkt: tidspunkt.astimezone(OSLO)
        coord = _lag_coordinator(coord_module, benk)
        coord._store.async_load.return_value = {
            "last_energy_increase": "2026-06-15T08:00:00+00:00",
            "energi_baseline": {
                "schema_version": 2,
                "source_identity": "maaler-1",
                "entity_id": "sensor.tpi",
                "value_kwh": 1000.0,
                "observed_at": "2026-06-15T08:00:00+00:00",
            },
        }

        resultat = _poll(coord_module, coord, na)

        assert resultat["sist_energi_okning"] == "2026-06-15T10:00:00+02:00"
