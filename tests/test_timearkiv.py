"""Arkivet skal gi samme timeposter som en samlet lagringsfil."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from functools import wraps

import pytest

from custom_components.stromkalkulator.avregning import OSLO
from custom_components.stromkalkulator.kostnad import Kroner
from custom_components.stromkalkulator.norgespris_etterberegning import Avtalegrunnlag, Kraftpost
from custom_components.stromkalkulator.timearkiv import Timearkiv, samle
from tests.replay.harness import FalskStore


def _kjor(test):
    @wraps(test)
    def kjor(*args, **kwargs):
        asyncio.run(test(*args, **kwargs))

    return kjor


def _post(tid, kwh=1.25):
    return Kraftpost(tid, kwh, 1.2, 1, False, 1.25, 0.77, 5000, 5000, Kroner(strom_kr=kwh * 0.50))


def _json(data):
    return json.loads(json.dumps(data))


@pytest.mark.parametrize(("dag", "timer"), [("2026-03-29", 23), ("2026-10-25", 25)])
@_kjor
async def test_hele_lokaldoegnet_og_rettelse_etter_omstart(dag, timer):
    m = dag[:7]
    start = datetime.fromisoformat(dag).replace(tzinfo=OSLO).astimezone(UTC)
    dato = (start + timedelta(hours=timer)).astimezone(OSLO).date().isoformat()
    g = Avtalegrunnlag(m, start)
    for i in range(timer + 1):
        g.registrer(_post(start + timedelta(hours=i), i + 1.0), 0.5 if i else 0.4)
    disk = {}

    def fil(key):
        return FalskStore(disk, key)

    arkiv = Timearkiv("bolig", fil)
    await arkiv.lagre(fil(""), {"current_date": dato}, {m: g}, stopper=False)
    hoved = _json(disk[""])
    eldre = _json(disk["a"])
    assert sum(rad is not None for rad in eldre["timer"][m]) == timer
    assert len(hoved["avtalegrunnlag"][m]["dagstimer"]) == 1
    ny = Timearkiv("bolig", fil)
    lest = await ny.les(hoved)
    kopi = Avtalegrunnlag.fra_lagring(lest["avtalegrunnlag"][m], m)
    ny.koble({m: kopi}, hoved)
    assert kopi.til_lagring() == g.til_lagring()
    for i in (2, 3):
        kopi.registrer(_post(start + timedelta(hours=i), 9.6 + i), 0.6)
    await ny.lagre(fil(""), {"current_date": dato}, {m: kopi}, stopper=False)
    assert _json(disk["a"]) == eldre
    assert "b" not in disk
    assert len(disk[""]["avtalegrunnlag"][m]["rettelser"]) == 2
    assert samle(_json(disk[""]), eldre, "bolig")["avtalegrunnlag"][m] == _json(kopi.til_lagring())


@_kjor
async def test_endring_mens_arkivet_skrives_blir_med_ved_neste_lagring():
    disk = {}
    m = "2026-06"
    g = Avtalegrunnlag(m, None)
    g.ukjent = True
    tid = datetime(2026, 6, 1, 10, tzinfo=UTC)
    g.registrer(_post(tid), 0.5)
    foer = g.til_lagring()

    class Fil(FalskStore):
        async def async_save(self, data):
            if self._key == "a":
                g.registrer(_post(tid, 2.75), 0.5)
            await super().async_save(data)

    def fil(key):
        return Fil(disk, key)

    arkiv = Timearkiv("hytte", fil)
    data = {"current_date": "2026-06-02"}
    await arkiv.lagre(fil(""), data.copy(), {m: g}, stopper=False)
    assert samle(disk[""], disk["a"], "hytte")["avtalegrunnlag"][m] == foer
    await arkiv.lagre(fil(""), data.copy(), {m: g}, stopper=False)
    lest = Timearkiv("hytte", fil)
    samlet = await lest.les(disk[""])
    kopi = Avtalegrunnlag.fra_lagring(samlet["avtalegrunnlag"][m], m)
    lest.koble({m: kopi}, disk[""])
    assert not lest.skadet
    assert kopi.ukjent
    assert kopi.til_lagring(delt=True) == g.til_lagring(delt=True)


@pytest.mark.parametrize("stopper", [True, False])
@_kjor
async def test_maanedsskifte_med_utloept_arkivmaaned_ved_stopp_eller_diskfeil(stopper):
    disk = {}
    grunnlag = {}
    for m in ("2026-05", "2026-06"):
        g = Avtalegrunnlag(m, None)
        g.registrer(_post(datetime.fromisoformat(m + "-02T11:00:00+00:00")), 0.5)
        grunnlag[m] = g

    class Fil(FalskStore):
        async def async_save(self, data):
            if self._key == "b":
                raise OSError
            await super().async_save(data)

    def fil(key):
        return Fil(disk, key)

    arkiv = Timearkiv("bolig", fil)
    await arkiv.lagre(fil(""), {"current_date": "2026-06-30"}, grunnlag, stopper=False)
    assert len(disk["a"]["timer"]) == 2
    del grunnlag["2026-05"]
    await arkiv.lagre(fil(""), {"current_date": "2026-07-01"}, grunnlag, stopper=stopper)
    ny = Timearkiv("bolig", fil)
    assert (await ny.les(disk[""]))["avtalegrunnlag"] == {"2026-06": grunnlag["2026-06"].til_lagring()}
    assert not ny.skadet
    if not stopper:
        assert arkiv.skrivefeil
        await arkiv.lagre(fil(""), {"current_date": "2026-07-01"}, grunnlag, stopper=False)
        assert not arkiv.skrivefeil
        assert set(disk["a"]["timer"]) == {"2026-06"}


@pytest.mark.parametrize("bare_januargrunnlag", [True, False])
@_kjor
async def test_januar_beholder_prisproever_rettelser_og_maalekvalitet_i_februar(bare_januargrunnlag):
    from dataclasses import replace

    from custom_components.stromkalkulator.timearkiv import JANUAR

    disk = {}

    def fil(key):
        return FalskStore(disk, key)

    arkiv = Timearkiv("bolig", fil)
    m = "2027-01"
    g = Avtalegrunnlag(m, None)
    tid = datetime(2027, 1, 30, 18, tzinfo=UTC)
    post = replace(_post(tid), estimert=True, prisprover=3, observert_fra=tid + timedelta(minutes=3))
    siste = _post(tid + timedelta(days=1))
    if not bare_januargrunnlag:
        for p in (post, siste):
            g.registrer(p, 0.5)
    januar = [p.til_lagring() for p in (post, siste)]
    await arkiv.lagre(fil(""), {"current_date": "2027-01-31", JANUAR: januar}, {m: g}, stopper=False)
    assert disk["a"]["januar"] == januar[:1]
    assert disk[""][JANUAR]["dagstimer"] == januar[1:]
    ny = Timearkiv("bolig", fil)
    lest = await ny.les(_json(disk[""]))
    assert lest[JANUAR] == januar
    kopi = Avtalegrunnlag.fra_lagring(lest["avtalegrunnlag"][m], m)
    ny.koble({m: kopi}, disk[""])
    # En avtalekorreksjon endrer både bokført bidrag og satsgrunnlag.
    korrigert = replace(post, bokfort=Kroner(strom_kr=0.55), prisprover=4)
    if not bare_januargrunnlag:
        kopi.registrer(korrigert, 0.44)
    endret = [korrigert.til_lagring(), januar[1]]
    data = {"current_date": "2027-02-01", JANUAR: endret}
    await ny.lagre(fil(""), data.copy(), {m: kopi}, stopper=True)
    assert disk[""][JANUAR]["rettelser"] == {"0": endret[0]}
    assert samle(disk[""], disk["a"], "bolig")[JANUAR] == endret
    await ny.lagre(fil(""), data.copy(), {m: kopi}, stopper=False)
    assert disk["b"]["januar"] == endret
    assert disk[""][JANUAR] == {"dagstimer": [], "rettelser": {}}
    assert samle(disk[""], disk["b"], "bolig")[JANUAR] == endret
    disk["b"]["januar"][0][3] = 0
    skadet = Timearkiv("bolig", fil)
    await skadet.les(disk[""])
    assert skadet.skadet == {m}


async def _delt_lagring(januar=False):
    """Hovedfil og arkiv etter ett døgnskifte, med én time i arkivet og én i hovedfilen."""
    from custom_components.stromkalkulator.timearkiv import JANUAR

    disk = {}
    m = "2027-01" if januar else "2026-06"
    tid = datetime.fromisoformat(f"{m}-01T10:00:00+00:00")
    g = Avtalegrunnlag(m, None)
    poster = [_post(tid), _post(tid + timedelta(days=1))]
    for post in poster:
        g.registrer(post, 0.5)
    data = {"current_date": f"{m}-02", "monthly_consumption": {"dag": 2.5, "natt": 0.0}}
    if januar:
        data[JANUAR] = [p.til_lagring() for p in poster]
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    await arkiv.lagre(FalskStore(disk, ""), data, {m: g}, stopper=False)
    return _json(disk), m


def _sett(data, sti, verdi):
    *foran, siste = sti
    for ledd in foran:
        data = data[ledd]
    data[siste] = verdi


@pytest.mark.parametrize(
    ("sti", "verdi"),
    [
        (("avtalegrunnlag", "M", "dagstimer"), None),
        (("avtalegrunnlag", "M", "rettelser"), []),
        (("avtalegrunnlag", "M", "rettelser"), {"9999": [1]}),
        (("avtalegrunnlag", "M", "rettelser"), {"-1": [1]}),
        (("avtalegrunnlag", "M", "rettelser"), {"010": [1]}),
        (("avtalegrunnlag", "M", "rettelser"), {"10": None}),
        (("timearkiv", "antall", "M"), 1),
        (("timearkiv", "versjon"), 2),
        (("timearkiv", "plass"), "c"),
        (("timearkiv", "januar"), 5),
        (("norgespris_januargrunnlag",), {"dagstimer": [], "rettelser": {}}),
    ],
    ids=lambda v: ".".join(v) if isinstance(v, tuple) else repr(v)[:30],
)
@_kjor
async def test_hovedfil_som_ikke_passer_med_arkivet_gir_ukjent_maaned(sti, verdi):
    """Settes feil timer sammen, blir oppgjøret galt uten at noen ser det. Forbruket skal bli stående."""
    disk, m = await _delt_lagring()
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    assert (await arkiv.les(_json(disk[""])))["avtalegrunnlag"][m]["timer"]

    _sett(disk[""], [m if ledd == "M" else ledd for ledd in sti], verdi)
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    lest = await arkiv.les(disk[""])
    assert arkiv.skadet == {m}
    assert lest["avtalegrunnlag"][m] is None
    assert lest["monthly_consumption"] == {"dag": 2.5, "natt": 0.0}


@_kjor
async def test_arkiv_uten_maaneden_hovedfilen_venter_gir_ukjent_maaned():
    disk, m = await _delt_lagring()
    disk[""]["avtalegrunnlag"]["2026-05"] = disk[""]["avtalegrunnlag"][m]
    disk[""]["timearkiv"]["antall"]["2026-05"] = 11
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    await arkiv.les(disk[""])
    assert arkiv.skadet == {m, "2026-05"}


@_kjor
async def test_januargrunnlag_med_feil_antall_timer_gir_ukjent_januar():
    disk, m = await _delt_lagring(januar=True)
    disk[""]["timearkiv"]["januar"] += 1
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    await arkiv.les(disk[""])
    assert arkiv.skadet == {m}


@_kjor
async def test_maaned_som_ikke_lar_seg_validere_merkes_skadet():
    disk, m = await _delt_lagring()
    arkiv = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    await arkiv.les(disk[""])
    arkiv.koble({}, disk[""])
    assert arkiv.skadet == {m}


@_kjor
async def test_nytt_doegn_uten_nye_timer_skriver_ikke_arkivet_paa_nytt():
    disk, m = await _delt_lagring()
    skrevet = []

    class Fil(FalskStore):
        async def async_save(self, data):
            skrevet.append(self._key)
            await super().async_save(data)

    def fil(key):
        return Fil(disk, key)

    arkiv = Timearkiv("bolig", fil)
    lest = await arkiv.les(_json(disk[""]))
    g = Avtalegrunnlag.fra_lagring(lest["avtalegrunnlag"][m], m)
    arkiv.koble({m: g}, disk[""])
    # Andre døgn flytter siste time. Tredje døgn har ikke noe nytt å flytte.
    for dag, ventet in (("03", ["b", ""]), ("04", [""])):
        skrevet.clear()
        await arkiv.lagre(fil(""), {"current_date": f"{m}-{dag}"}, {m: g}, stopper=False)
        assert skrevet == ventet
    assert samle(_json(disk[""]), _json(disk["b"]), "bolig")["avtalegrunnlag"][m] == _json(g.til_lagring())


@_kjor
async def test_uten_bekreftet_hovedfil_beholdes_plassen_den_kan_peke_paa():
    """Kan hovedfilen ikke leses etter lagring, vet vi ikke hvilket arkiv den bruker."""
    disk, m = await _delt_lagring()
    uleselig = False

    class Fil(FalskStore):
        async def async_load(self):
            if uleselig and self._key == "":
                raise OSError
            return await super().async_load()

        async def async_save(self, data):
            nonlocal uleselig
            await super().async_save(data)
            uleselig = uleselig or self._key == ""

    def fil(key):
        return Fil(disk, key)

    arkiv = Timearkiv("bolig", fil)
    lest = await arkiv.les(_json(disk[""]))
    g = Avtalegrunnlag.fra_lagring(lest["avtalegrunnlag"][m], m)
    arkiv.koble({m: g}, disk[""])
    foer = _json(disk["a"])
    await arkiv.lagre(fil(""), {"current_date": f"{m}-03"}, {m: g}, stopper=False)
    assert arkiv.skrivefeil
    assert disk[""]["timearkiv"]["plass"] == "b"

    # Hovedfilen på disk peker på b mens arkivet fortsatt regner med a. Da skal ingen av dem overskrives.
    b = _json(disk["b"])
    uleselig = False
    await arkiv.lagre(fil(""), {"current_date": f"{m}-04"}, {m: g}, stopper=False)
    assert (_json(disk["a"]), _json(disk["b"])) == (foer, b)
    ny = Timearkiv("bolig", lambda key: FalskStore(disk, key))
    assert (await ny.les(_json(disk[""])))["avtalegrunnlag"][m] == _json(g.til_lagring())
