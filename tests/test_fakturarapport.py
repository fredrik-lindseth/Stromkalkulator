"""Fakturaverifiserings-rapporten for forrige måned.

Data-dictene kommer fra en ekte coordinator som har bokført noen timer og
lukket juni 2026, så rapporten prøves mot feltene slik produksjonskoden
arkiverer dem, ikke mot håndskrevne kopier. Nettselskapene er syntetiske, så
en satsoppdatering i den ekte katalogen ikke feller rapporttestene.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from stromkalkulator.const import DEFAULT_DSO
from stromkalkulator.dso import DSO_LIST
from stromkalkulator.fakturarapport import (
    DAGFORDELING_ANTAKELSE,
    INGEN_LUKKET_MAANED,
    INGEN_MAALINGER_KR,
    PERSONVERN,
    SEKSJONSOVERSKRIFTER,
    _fordel_ore,
    lag_fakturarapport,
    sum_nettleie,
)

from tests.conftest import _make_entry, _make_hass, _make_state, _run_update
from tests.test_forrige_maaned_grunnlag import NYE_FELT, _fyll_juni, _omstart

OSLO = ZoneInfo("Europe/Oslo")
VERSJON = "1.2.3"

# Syntetiske nettselskap, ett per fastledd-metode. Tallene er valgt for
# testen og finnes ikke hos noe ekte nettselskap.
TESTKATALOG: dict[str, dict] = {
    "testnett_dogn": {
        "name": "Testnett Døgnmaks",
        "prisomrade": "NO5",
        "supported": True,
        "energiledd_dag_eks_mva": 0.30,
        "energiledd_natt_eks_mva": 0.20,
        "url": "",
        "kapasitetstrinn": [(2, 100), (5, 200), (10, 300), (float("inf"), 500)],
    },
    "testnett_mnd": {
        "name": "Testnett Månedsmaks",
        "prisomrade": "NO1",
        "supported": True,
        "energiledd_dag_eks_mva": 0.25,
        "energiledd_natt_eks_mva": 0.25,
        "url": "",
        "fastledd_metode": "MND_MAX",
        "terskel_inkludert": False,
        "kapasitetstrinn": [(5, 150), (8, 250), (float("inf"), 350)],
    },
    "testnett_sikring": {
        "name": "Testnett Sikring",
        "prisomrade": "NO4",
        "tiltakssone": True,
        "supported": True,
        "energiledd_dag_eks_mva": 0.10,
        "energiledd_natt_eks_mva": 0.10,
        "url": "",
        "fastledd_metode": "OV_TREFASE",
        "fastledd_sikringstrinn": [
            {"id": "liten", "label": "Inntil 3 x 63 A", "kr_mnd": 120},
            {"id": "stor", "label": "Over 3 x 63 A", "kr_mnd": 240},
        ],
        "kapasitetstrinn": [],
    },
    "testnett_uke": {
        "name": "Testnett Ukestopp",
        "prisomrade": "NO3",
        "supported": True,
        "energiledd_dag_eks_mva": 0.15,
        "energiledd_natt_eks_mva": 0.15,
        "url": "",
        "fastledd_metode": "FEM_VEKTET_ÅR",
        "fastledd_lineaer": {"grunnbelop_aar_eks_mva": 1200, "sats_kw_aar_eks_mva": 600},
        "fastledd_sesongfaktor": {
            1: 1.0,
            2: 1.0,
            3: 0.8,
            4: 0.5,
            5: 0.3,
            6: 0.2,
            7: 0.2,
            8: 0.2,
            9: 0.3,
            10: 0.5,
            11: 0.7,
            12: 0.9,
        },
        "kapasitetstrinn": [],
    },
    "testnett_ukjent": {
        "name": "Testnett Ukjent",
        "prisomrade": "NO2",
        "supported": True,
        "energiledd_dag_eks_mva": 0.18,
        "energiledd_natt_eks_mva": 0.18,
        "url": "",
        "fastledd_metode": "UKJENT",
        "kapasitetstrinn": [(5, 111), (10, 222), (float("inf"), 333)],
    },
}

# Ett syntetisk nettselskap per metode, og sikringsvalget der metoden krever det.
METODER: dict[str, tuple[str, str | None]] = {
    "TRE_DØGNMAX_MND": ("testnett_dogn", None),
    "MND_MAX": ("testnett_mnd", None),
    "OV_TREFASE": ("testnett_sikring", "liten"),
    "FEM_VEKTET_ÅR": ("testnett_uke", None),
    "UKJENT": ("testnett_ukjent", None),
}


@pytest.fixture(autouse=True)
def _testkatalog(monkeypatch):
    for dso_id, oppforing in TESTKATALOG.items():
        monkeypatch.setitem(DSO_LIST, dso_id, oppforing)


# Fire timer siste kveld i juni: to dagtimer og to natt-timer. Toppene fra
# _fyll_juni er høyere, så de bestemmer trinnet.
TELLERSTAND: tuple[tuple[int, float], ...] = ((20, 1000.0), (21, 1003.2), (22, 1006.1), (23, 1008.0))
SLUTTSTAND = 1009.4


def _oppsett(coord_module, dso="testnett_dogn", entry_ekstra=None, maaned="2026-06", entry_id="test_entry"):
    states = {
        "sensor.power": _make_state(0, "W"),
        "sensor.spot_price": _make_state(2, "NOK/kWh"),
    }
    entry = _make_entry(entry_id=entry_id, dso_id=dso, energy_sensor="sensor.energy", extra_data=entry_ekstra)
    hass = _make_hass()
    hass.states.get.side_effect = states.get
    coord = coord_module.NettleieCoordinator(hass, entry)
    coord._current_month = maaned
    coord._store_loaded = True
    return coord, states


def _poll(coord_module, coord, states, lokal, energy):
    """Én oppdatering på et lokalt tidspunkt i norsk tid, sommer eller vinter."""
    now = datetime.fromisoformat(lokal).replace(tzinfo=OSLO)
    states["sensor.energy"] = _make_state(energy, "kWh", last_updated=now)
    return _run_update(coord_module, coord, now=now)


def _lukk(
    coord_module,
    coord,
    states,
    *,
    topper=True,
    maaling=True,
    uten_pris=(),
    aar_maaned=("2026-06-30", "2026-07-01"),
):
    """Bokfør kvelden, poll inn i neste måned og returner data-dicten.

    Timestart med tellerstanden, og så én poll i hvert kvarter for prisen, så
    timen får alle fire prisprøvene. Timene i `uten_pris` har ingen spotpris.
    """
    siste_dag, neste = aar_maaned
    if topper:
        _fyll_juni(coord_module, coord)
    if maaling:
        for time, stand in TELLERSTAND:
            pris = "unavailable" if time in uten_pris else 2
            states["sensor.spot_price"] = _make_state(pris, "NOK/kWh")
            for minutt in ("00", "02", "17", "32", "47"):
                _poll(coord_module, coord, states, f"{siste_dag}T{time}:{minutt}:00", stand)
        states["sensor.spot_price"] = _make_state(2, "NOK/kWh")
        sluttstand: float | str = SLUTTSTAND
    else:
        sluttstand = "unavailable"
    return _poll(coord_module, coord, states, f"{neste}T00:00:00", sluttstand)


def _maaned(coord_module, dso="testnett_dogn", entry_ekstra=None, entry_id="test_entry", **lukk):
    coord, states = _oppsett(coord_module, dso, entry_ekstra, entry_id=entry_id)
    return coord, _lukk(coord_module, coord, states, **lukk)


def _rapport(coord, data) -> str:
    return lag_fakturarapport(data, coord.entry.data, VERSJON)


def _seksjon(rapport: str, overskrift: str) -> str:
    """Teksten under én ##-overskrift, fram til neste."""
    del_ = rapport.split(f"## {overskrift}\n\n", 1)[1]
    return re.split(r"\n\n## |\n\n---\n", del_, maxsplit=1)[0]


def _beregnet(rapport: str) -> dict[str, str]:
    """Linjenavn til beregnet-kolonnen i tabellen «Beregnet og faktura»."""
    rader = {}
    for linje in _seksjon(rapport, "Beregnet og faktura").splitlines()[2:]:
        if not linje.startswith("|"):
            break
        celler = [celle.strip() for celle in linje.strip("|").split("|")]
        navn = re.sub(r" \((delbeløp|usikkert): .*\)$", "", celler[0].strip("*"))
        navn = re.sub(r", [\d,]+ kWh$", "", navn)
        rader[navn] = celler[1].strip("*")
    return rader


def _kr(tekst: str) -> float:
    return float(tekst.replace(",", "."))


# ---------------------------------------------------------------------------
# Gylne rapporter
# ---------------------------------------------------------------------------

SCENARIER = {
    "dognmaks_norgespris": {"entry_ekstra": {"har_norgespris": True}},
    "dognmaks_spot": {},
    "mnd_max": {"dso": "testnett_mnd"},
    # Tiltakssonen, uten forbruksavgift og mva.
    "ov_trefase_uten_sikringsvalg": {
        "dso": "testnett_sikring",
        "entry_ekstra": {"avgiftssone": "tiltakssone"},
    },
    "egendefinert": {
        "dso": "custom",
        "entry_ekstra": {
            "energiledd_dag": 0.3,
            "energiledd_natt": 0.15,
            "egendefinert_kapasitetstrinn": "2:155,5:250,10:415",
        },
    },
    "ingen_maalinger": {"topper": False, "maaling": False},
    # Spotprisen manglet i den siste dagtimen og den siste nattetimen.
    "delvis_pris": {"uten_pris": (21, 23)},
    "delvis_pris_norgespris": {"entry_ekstra": {"har_norgespris": True}, "uten_pris": (23,)},
}


def _uten_arkivgrunnlag(coord_module):
    """Måned lukket av en versjon uten verifiseringsgrunnlaget."""
    coord, _ = _maaned(coord_module)
    ny, lagret = _omstart(coord_module, coord)
    for felt in NYE_FELT:
        lagret.pop(felt, None)
    states = {"sensor.power": _make_state(0, "W"), "sensor.spot_price": _make_state(2, "NOK/kWh")}
    ny.hass.states.get.side_effect = states.get
    return ny, _poll(coord_module, ny, states, "2026-07-01T00:02:00", "unavailable")


def _scenario(coord_module, navn, **ekstra):
    if navn == "uten_arkivgrunnlag":
        return _uten_arkivgrunnlag(coord_module)
    return _maaned(coord_module, **SCENARIER[navn], **ekstra)


@pytest.mark.parametrize("navn", [*SCENARIER, "uten_arkivgrunnlag"])
def test_gylden_rapport(coord_module, navn):
    coord, data = _scenario(coord_module, navn)
    assert _rapport(coord, data) == GYLNE[navn]


@pytest.mark.parametrize("navn", [*SCENARIER, "uten_arkivgrunnlag"])
def test_seksjonene_staar_i_fast_rekkefolge(coord_module, navn):
    """Overskriftene er konstanter, så veiledningen kan holdes mot dem."""
    rapport = _rapport(*_scenario(coord_module, navn))
    overskrifter = re.findall(r"^## (.+)$", rapport, flags=re.MULTILINE)
    assert tuple(overskrifter) == SEKSJONSOVERSKRIFTER


# ---------------------------------------------------------------------------
# Alle fem fastledd-modellene
# ---------------------------------------------------------------------------


def _metode(coord_module, metode, **lukk):
    dso, sikring = METODER[metode]
    return _maaned(coord_module, dso, {"sikringstrinn": sikring} if sikring else None, **lukk)


@pytest.mark.parametrize("metode", sorted(METODER))
def test_effekttoppene_folger_metoden(coord_module, metode):
    coord, data = _metode(coord_module, metode)
    assert data["previous_month_fastledd_metode"] == metode
    assert _seksjon(_rapport(coord, data), "Effekttopper") == EFFEKTTOPPER[metode]


@pytest.mark.parametrize("metode", sorted(METODER))
def test_sum_nettleie_er_summen_av_linjene_og_av_feltene(coord_module, metode):
    coord, data = _metode(coord_module, metode)
    rader = _beregnet(_rapport(coord, data))
    linjer = [
        _kr(rader[navn])
        for navn in (
            "Energiledd dag",
            "Energiledd natt/helg",
            "Forbruksavgift og Enova-avgift",
            "Fastledd (kapasitetsledd)",
        )
    ]
    sum_ = _kr(rader["Sum nettleie"])

    assert sum_ == pytest.approx(sum(linjer), abs=1e-9)
    felt = (
        round(data["previous_month_energiledd_dag_kr"], 2)
        + round(data["previous_month_energiledd_natt_kr"], 2)
        + round(data["previous_month_avgifter_kr"], 2)
        + data["previous_month_kapasitetsledd"]
    )
    assert sum_ == pytest.approx(felt, abs=1e-9)
    assert sum_nettleie(data) == pytest.approx(felt, abs=1e-9)
    # Øreavrundingen per linje kan flytte summen høyst en halv øre per linje.
    urundet = (
        data["previous_month_energiledd_dag_kr"]
        + data["previous_month_energiledd_natt_kr"]
        + data["previous_month_avgifter_kr"]
        + data["previous_month_kapasitetsledd"]
    )
    assert abs(sum_ - urundet) <= 0.015
    assert data["previous_month_energiledd_dag_kr"] > 0
    assert data["previous_month_kapasitetsledd"] > 0


@pytest.mark.parametrize("metode", sorted(set(METODER) - {"OV_TREFASE"}))
def test_maaned_uten_maalinger_har_ingen_topper_ikke_null_kw(coord_module, metode):
    """Arkivet har 0,0 kW og tom toppliste. Det er fravær av grunnlag, ikke null kW."""
    coord, data = _metode(coord_module, metode, topper=False, maaling=False)
    assert data["previous_month_toppgrunnlag"] == []
    rapport = _rapport(coord, data)
    assert _seksjon(rapport, "Effekttopper") == (
        "Ingen målinger i måneden, så det finnes ingen topper og ikke noe effektgrunnlag."
    )
    assert "Effektgrunnlag" not in rapport
    assert re.search(r"\b0,000 kW(?!h)", rapport) is None


# ---------------------------------------------------------------------------
# Satser, avtale og kroner
# ---------------------------------------------------------------------------


def test_satser_som_ikke_er_bekreftet_for_aaret_er_merket(coord_module):
    """Januar 2028 lukkes før årets avgifter, terskel og Norgespris er lagt inn."""
    coord, states = _oppsett(coord_module, maaned="2028-01")
    data = _lukk(coord_module, coord, states, topper=False, aar_maaned=("2028-01-29", "2028-02-01"))
    assert data["previous_month_avgifter_sats_kjent"] is False
    assert data["previous_month_stromstotte_sats_kjent"] is False

    satser = _seksjon(_rapport(coord, data), "Satser brukt")
    rader = {
        linje.split(" | ")[0].lstrip("| "): linje for linje in satser.splitlines() if linje.startswith("|")
    }
    for navn in (
        "Forbruksavgift",
        "Enova-avgift",
        "Energiledd dag med avgifter",
        "Energiledd natt/helg med avgifter",
        "Strømstøtteterskel",
    ):
        assert rader[navn].endswith("| ikke bekreftet for året |"), navn
    assert rader["Energiledd dag, uten avgifter"].endswith("| |")
    assert rader["Norgespris"] == "| Norgespris | ikke vedtatt | ikke vedtatt | |"
    assert "- **Mva:** 25 %, ikke bekreftet for året" in satser
    assert "siste kjente sats er brukt" in satser


def test_bekreftede_satser_har_ingen_merknad(coord_module):
    coord, data = _maaned(coord_module)
    satser = _seksjon(_rapport(coord, data), "Satser brukt")
    assert "ikke bekreftet" not in satser
    assert "byttet" not in satser


def test_sats_som_byttet_i_maaneden_er_merket(coord_module, monkeypatch):
    perioder = [
        {"fra": "06-01", "til": "06-15", "dag_eks_mva": 0.30, "natt_eks_mva": 0.10},
        {"fra": "06-16", "til": "05-31", "dag_eks_mva": 0.40, "natt_eks_mva": 0.12},
    ]
    monkeypatch.setitem(
        DSO_LIST, "testnett_dogn", {**DSO_LIST["testnett_dogn"], "energiledd_perioder": perioder}
    )
    coord, states = _oppsett(coord_module)
    data = _lukk(coord_module, coord, states)
    satser = _seksjon(_rapport(coord, data), "Satser brukt")
    assert "| Energiledd dag, uten avgifter | 40,000 | 50,000 | |" in satser
    assert "- Minst én sats byttet i løpet av måneden" in satser


def test_kronene_regnes_ikke_ut_fra_satsen(coord_module):
    """Kronene er bokført per time. En sats som byttet etterpå endrer dem ikke."""
    coord, data = _maaned(coord_module)
    data = dict(data, previous_month_satser=dict(data["previous_month_satser"], energiledd_dag_eks_mva=0.9))
    rapport = _rapport(coord, data)
    assert "| Energiledd dag, uten avgifter | 90,000 |" in rapport
    assert (
        _beregnet(rapport)["Energiledd dag"] == _beregnet(_rapport(*_maaned(coord_module)))["Energiledd dag"]
    )


def test_byttet_til_norgespris_i_maaneden_viser_begge_ordningene(coord_module):
    coord, data = _maaned(
        coord_module, entry_ekstra={"norgespris_avtaler": {"2026": "2026-06-15T00:00:00+02:00"}}
    )
    assert data["previous_month_har_norgespris"] is True
    rapport = _rapport(coord, data)
    assert "- **Avtale i måneden:** byttet i måneden: spotpris med strømstøtte til 15.06.2026" in rapport
    rader = _beregnet(rapport)
    assert "Strømstøtte" in rader
    assert "Norgespris-kompensasjon" in rader


def test_norgespris_hele_maaneden_har_ingen_stromstotte(coord_module):
    coord, data = _maaned(coord_module, entry_ekstra={"har_norgespris": True})
    rader = _beregnet(_rapport(coord, data))
    assert "Strømstøtte" not in rader
    assert _kr(rader["Norgespris-kompensasjon"]) == pytest.approx(
        data["previous_month_norgespris_compensation_kr"], abs=0.005
    )


def test_fritidsbolig_uten_stotte_sier_det(coord_module):
    coord, data = _maaned(coord_module, entry_ekstra={"boligtype": "fritidsbolig"})
    rapport = _rapport(coord, data)
    assert "- **Boligtype:** Fritidsbolig" in rapport
    assert "- **Avtale i måneden:** spotpris, uten strømstøtte (fritidsbolig)" in rapport


def test_arkiv_uten_bokforte_kroner_gir_ukjent_ikke_null(coord_module):
    coord, data = _maaned(coord_module)
    ny, lagret = _omstart(coord_module, coord)
    for felt in (
        "previous_month_bokforte_kroner",
        "previous_month_energiledd_dag_kr",
        "previous_month_energiledd_natt_kr",
        "previous_month_avgifter_kr",
        "previous_month_stromstotte_kr",
    ):
        del lagret[felt]
    states = {"sensor.power": _make_state(0, "W"), "sensor.spot_price": _make_state(2, "NOK/kWh")}
    ny.hass.states.get.side_effect = states.get
    data = _poll(coord_module, ny, states, "2026-07-01T00:02:00", "unavailable")
    assert data["previous_month_bokforte_kroner"] is False

    rader = _beregnet(_rapport(ny, data))
    ukjent = "ukjent: arkivet er fra en eldre versjon uten bokførte kroner"
    for navn in ("Energiledd dag", "Energiledd natt/helg", "Forbruksavgift og Enova-avgift", "Sum nettleie"):
        assert rader[navn] == ukjent, navn
    assert rader["Strømstøtte"] == ukjent
    assert rader["Fastledd (kapasitetsledd)"] == "300,00"
    assert sum_nettleie(data) is None


def test_ukjent_fastledd_gir_ukjent_sum(coord_module):
    coord, data = _maaned(coord_module, "testnett_sikring")
    assert data["previous_month_kapasitetsledd"] is None
    rader = _beregnet(_rapport(coord, data))
    assert rader["Fastledd (kapasitetsledd)"].startswith("ukjent: ")
    assert rader["Sum nettleie"] == "ukjent: fastleddet er ikke regnet"
    assert sum_nettleie(data) is None


# ---------------------------------------------------------------------------
# Datakvalitet og manglende data
# ---------------------------------------------------------------------------


def test_januargrunnlaget_vises_bare_for_januar():
    data = {
        "previous_month_name": "januar 2027",
        "current_month": "2027-02",
        "previous_month_har_norgespris": True,
        "norgespris_januargrunnlag": {
            "mangler_timer": 5,
            "kwh_uten_spotpris": 2,
            "kwh_delvis_spotpris": 1,
            "kwh_estimert": 0.5,
        },
    }
    rad = "| Januargrunnlag | 5 timer uten målegrunnlag, 2,000 kWh uten spotpris"
    assert rad in lag_fakturarapport(data, {}, VERSJON)
    assert rad not in lag_fakturarapport(dict(data, current_month="2027-03"), {}, VERSJON)


def test_avgifter_bakt_inn_deles_paa_dag_og_natt(coord_module):
    """Beløpene for dag og natt med avgifter er de tre første linjene, fordelt."""
    coord, data = _maaned(coord_module)
    assert 0 < data["previous_month_avgifter_natt_kr"] < data["previous_month_avgifter_kr"]
    rapport = _rapport(coord, data)
    dag, natt = (
        _kr(tall)
        for tall in re.search(
            r"dag med avgifter ([\d,]+) kr og .* med avgifter ([\d,]+) kr", rapport
        ).groups()
    )
    linjer = _beregnet(rapport)
    navn = [n for n in linjer if n.startswith(("Energiledd", "Forbruksavgift"))]
    assert dag + natt == pytest.approx(sum(_kr(linjer[n]) for n in navn), abs=0.005)
    ventet = data["previous_month_energiledd_natt_kr"] + data["previous_month_avgifter_natt_kr"]
    assert natt == pytest.approx(ventet, abs=0.011)


def test_maaned_uten_delte_avgifter_ber_om_summen(coord_module):
    coord, data = _maaned(coord_module)
    rapport = _rapport(coord, {**data, "previous_month_avgifter_natt_kr": None})
    assert "sammenligner du summen av de tre første linjene" in rapport
    assert "energiledd dag med avgifter" not in rapport


@pytest.mark.parametrize("data", [None, {}])
def test_ny_installasjon_sier_det_en_gang_uten_tabeller(data):
    """Uten lukket måned finnes det ingenting å kontrollere, og nuller ville sett ut som tall."""
    assert (
        lag_fakturarapport(data, {}, VERSJON)
        == f"**Fakturaverifiserings-rapport**\n\n{INGEN_LUKKET_MAANED}\n"
    )


def test_flermaanedersgap_gir_samme_beskjed_som_ny_installasjon(coord_module):
    coord, states = _oppsett(coord_module, maaned="2026-04")
    data = _lukk(coord_module, coord, states, topper=False, maaling=False)
    assert data["previous_month_name"] is None
    rapport = _rapport(coord, data)
    assert INGEN_LUKKET_MAANED in rapport
    assert "|" not in rapport
    assert "0,00" not in rapport


def test_ukjent_nettselskap_faller_tilbake_til_standard(coord_module):
    coord, data = _maaned(coord_module)
    rapport = lag_fakturarapport(data, dict(coord.entry.data, tso="finnes_ikke"), VERSJON)
    assert f"- **Nettselskap:** {DSO_LIST[DEFAULT_DSO]['name']}" in rapport


# ---------------------------------------------------------------------------
# Måned uten målinger og spotpris som manglet
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("metode", sorted(METODER))
def test_maaned_uten_maalinger_viser_ikke_null_kroner(coord_module, metode):
    """Uten en eneste bokført time hviler ingen kronelinje på målinger. 0,00 ville sett beregnet ut."""
    coord, data = _metode(coord_module, metode, topper=False, maaling=False)
    assert data["previous_month_datakvalitet"]["bokforte_intervaller"] == 0
    rapport = _rapport(coord, data)
    rader = _beregnet(rapport)

    for navn in ("Energiledd dag", "Energiledd natt/helg", "Forbruksavgift og Enova-avgift", "Strømstøtte"):
        assert rader[navn] == INGEN_MAALINGER_KR, navn
    if metode == "OV_TREFASE":
        # Sikringsraden gir et beløp uten målinger, men summen mangler likevel energileddet.
        assert rader["Fastledd (kapasitetsledd)"] == "120,00"
    else:
        assert rader["Fastledd (kapasitetsledd)"] == INGEN_MAALINGER_KR
    assert rader["Sum nettleie"] == INGEN_MAALINGER_KR
    assert sum_nettleie(data) is None
    assert "0,00" not in rader.values()
    assert (
        _seksjon(rapport, "Forbruk")
        == "Ingen målinger i måneden, så det finnes ikke noe forbruk å kontrollere."
    )


def test_rapport_merker_foreloepige_beloep_naar_sluttmaaling_mangler(coord_module):
    coord, data = _maaned(coord_module)
    kvalitet = data["previous_month_datakvalitet"]
    assert kvalitet["sluttmaaling"] is True
    assert "Foreløpige beløp" not in _rapport(coord, data)
    kvalitet["sluttmaaling"] = False
    assert "Foreløpige beløp" in _rapport(coord, data)


def test_maaned_med_null_forbruk_er_ikke_uten_maalinger(coord_module):
    """En hytte med strømmen av har bokførte timer og 0 kWh. Det er et ekte beløp på null."""
    coord, states = _oppsett(coord_module)
    for time in (20, 21, 22, 23):
        for minutt in ("00", "02", "17", "32", "47"):
            _poll(coord_module, coord, states, f"2026-06-30T{time}:{minutt}:00", 1000.0)
    data = _poll(coord_module, coord, states, "2026-07-01T00:00:00", 1000.0)
    assert data["previous_month_datakvalitet"]["bokforte_intervaller"] > 0
    rapport = _rapport(coord, data)
    rader = _beregnet(rapport)
    assert rader["Energiledd dag"] == "0,00"
    assert rader["Strømstøtte"] == "0,00"
    assert rader["Fastledd (kapasitetsledd)"] == "mangler grunnlag: ingen effekttopper i måneden"
    assert rader["Sum nettleie"] == "ukjent: fastleddet er ikke regnet"
    assert INGEN_MAALINGER_KR not in rapport
    assert _seksjon(rapport, "Effekttopper").startswith("Ingen effekt over null i måneden")


def _radnavn(rapport: str) -> list[str]:
    tabell = _seksjon(rapport, "Beregnet og faktura").splitlines()[2:]
    return [linje.strip("|").split("|")[0].strip() for linje in tabell if linje.startswith("|")]


def test_strømstotte_er_merket_paa_linjen_naar_spotprisen_manglet(coord_module):
    coord, data = _maaned(coord_module, uten_pris=(21, 23))
    kvalitet = data["previous_month_datakvalitet"]
    assert kvalitet["kwh_uten_pris"] == pytest.approx(2.9 + 1.4)
    navn = _radnavn(_rapport(coord, data))
    assert "Strømstøtte (delbeløp: 4,300 kWh uten spotpris er ikke med)" in navn


def test_norgespris_er_merket_paa_linjen_naar_spotprisen_manglet(coord_module):
    coord, data = _maaned(coord_module, entry_ekstra={"har_norgespris": True}, uten_pris=(23,))
    navn = _radnavn(_rapport(coord, data))
    assert "Norgespris-kompensasjon (delbeløp: 1,400 kWh uten spotpris er ikke med)" in navn


def test_delvis_spotpris_er_merket_som_usikkert(coord_module):
    """Bare to prisprøver i timen: timeprisen er et snitt av færre prøver, ikke et hull."""
    coord, states = _oppsett(coord_module)
    for time, stand in TELLERSTAND:
        for minutt in ("00", "02"):
            _poll(coord_module, coord, states, f"2026-06-30T{time}:{minutt}:00", stand)
    data = _poll(coord_module, coord, states, "2026-07-01T00:00:00", SLUTTSTAND)
    assert data["previous_month_datakvalitet"]["kwh_delvis_pris"] > 0
    assert data["previous_month_datakvalitet"]["kwh_uten_pris"] == 0
    navn = _radnavn(_rapport(coord, data))
    assert "Strømstøtte (usikkert: 9,400 kWh har delvis spotpris)" in navn


def test_full_spotpris_gir_ingen_merknad(coord_module):
    coord, data = _maaned(coord_module)
    assert data["previous_month_datakvalitet"]["kwh_uten_pris"] == 0
    assert data["previous_month_datakvalitet"]["kwh_delvis_pris"] == 0
    assert "Strømstøtte" in _radnavn(_rapport(coord, data))


@pytest.mark.parametrize("navn", [*SCENARIER, "uten_arkivgrunnlag"])
def test_ingen_rapport_skriver_none(coord_module, navn):
    assert "None" not in _rapport(*_scenario(coord_module, navn))


# ---------------------------------------------------------------------------
# Personvern
# ---------------------------------------------------------------------------


def _strenger(verdi):
    """Alle strenger nede i en data-dict eller et entry, også i lister."""
    if isinstance(verdi, str):
        yield verdi
    elif isinstance(verdi, dict):
        for nokkel, del_ in verdi.items():
            yield from _strenger(nokkel)
            yield from _strenger(del_)
    elif isinstance(verdi, list | tuple):
        for del_ in verdi:
            yield from _strenger(del_)


@pytest.mark.parametrize("navn", [*SCENARIER, "uten_arkivgrunnlag"])
def test_rapporten_inneholder_ingen_identifikator(coord_module, navn):
    """Rapporten limes inn offentlig. Entry, sensorer og kildeidentitet skal ikke med."""
    entry_id = "01JQZ7HEMMELIGENTRY"
    if navn == "uten_arkivgrunnlag":
        coord, data = _uten_arkivgrunnlag(coord_module)
        coord.entry.entry_id = entry_id
    else:
        coord, data = _scenario(coord_module, navn, entry_id=entry_id)
    rapport = _rapport(coord, data)

    kilde = data["avregning_kilde"]
    if navn != "ingen_maalinger":
        assert kilde, "avspillingen skal ha en kildeidentitet å lekke"
    identifikatorer = {entry_id, kilde or entry_id} | {
        tekst for tekst in _strenger({**coord.entry.data, **data}) if "sensor." in tekst or entry_id in tekst
    }
    for identifikator in identifikatorer:
        assert identifikator not in rapport, identifikator
    assert "sensor." not in rapport
    assert entry_id not in rapport


def test_personvernlinjen_nevner_dato_og_time(coord_module):
    assert "Dato og time for effekttoppene er med" in PERSONVERN
    assert PERSONVERN in _rapport(*_maaned(coord_module))


# ---------------------------------------------------------------------------
# Fasit
# ---------------------------------------------------------------------------

EFFEKTTOPPER: dict[str, str] = {
    "FEM_VEKTET_ÅR": """\
### Fem høyeste vektede ukestopper, siste tolv måneder

| Dato | Time | kW | Vektet kW |
| --- | --- | ---: | ---: |
| 03.12.2025 | kl. 18-19 | 7,000 | 6,300 |
| 13.01.2026 | kl. 08-09 | 6,000 | 6,000 |
| 05.02.2026 | kl. 09-10 | 5,500 | 5,500 |
| 04.03.2026 | kl. 20-21 | 5,000 | 4,000 |
| 05.11.2025 | kl. 21-22 | 5,000 | 3,500 |

- **Effektgrunnlag:** 5,060 kW (snitt av de fem vektede)
- **Trinn:** 5.06 kW vektet årstopp
- Ukestoppene er fra de siste tolv månedene, så datoene kan ligge før måneden.
""",
    "MND_MAX": """\
### Månedens høyeste time

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |

- **Effektgrunnlag:** 6,600 kW (høyeste time)
- **Trinn:** 5-8 kW
""",
    "OV_TREFASE": """\
Fastleddet følger sikringsstørrelsen, ikke målt effekt. Sikringsrad: rad 1, Inntil 3 x 63 A (120,00 kr/mnd).
""",
    "TRE_DØGNMAX_MND": """\
### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW
""",
    "UKJENT": """\
### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW
""",
}
EFFEKTTOPPER = {metode: tekst.removesuffix("\n") for metode, tekst in EFFEKTTOPPER.items()}

GYLNE: dict[str, str] = {
    "dognmaks_norgespris": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** Norgespris
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 20,000 | 25,000 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 28,130 | 35,162 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,82 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 300,00 | | |
| **Sum nettleie** | **304,07** | | |
| Norgespris-kompensasjon | -14,10 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 1,16 kr.

Norgespris-kompensasjonen er (Norgespris - spotpris) ganger kWh, med samme fortegn som på BKKs faktura.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "dognmaks_spot": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 20,000 | 25,000 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 28,130 | 35,162 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,82 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 300,00 | | |
| **Sum nettleie** | **304,07** | | |
| Strømstøtte | -8,78 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 1,16 kr.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "mnd_max": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Månedsmaks
- **Prisområde:** NO1
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** månedens høyeste time (`MND_MAX`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Månedens høyeste time

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |

- **Effektgrunnlag:** 6,600 kW (høyeste time)
- **Trinn:** 5-8 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 25,000 | 31,250 | |
| Energiledd natt/helg, uten avgifter | 25,000 | 31,250 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 33,130 | 41,412 | |
| Energiledd natt/helg med avgifter | 33,130 | 41,412 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 1,91 | | |
| Energiledd natt/helg, 3,300 kWh | 1,03 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 250,00 | | |
| **Sum nettleie** | **253,90** | | |
| Strømstøtte | -8,78 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,53 kr og energiledd natt/helg med avgifter 1,37 kr.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "ov_trefase_uten_sikringsvalg": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Sikring
- **Prisområde:** NO4
- **Avgiftssone:** tiltakssone
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** sikringsstørrelse, valgt rad i nettselskapets prisliste (`OV_TREFASE`)
- **Sikringsrad:** ikke valgt, så fastleddet er ukjent
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

Fastleddet følger sikringsstørrelsen, ikke målt effekt. Sikringsrad: ikke valgt, så fastleddet er ukjent.

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 10,000 | 10,000 | |
| Energiledd natt/helg, uten avgifter | 10,000 | 10,000 | |
| Forbruksavgift | 0,000 | 0,000 | |
| Enova-avgift | 1,000 | 1,000 | |
| Energiledd dag med avgifter | 11,000 | 11,000 | |
| Energiledd natt/helg med avgifter | 11,000 | 11,000 | |
| Strømstøtteterskel | 77,000 | 77,000 | |
| Norgespris | 40,000 | 40,000 | |

- **Mva:** 0 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 0,61 | | |
| Energiledd natt/helg, 3,300 kWh | 0,33 | | |
| Forbruksavgift og Enova-avgift | 0,09 | | |
| Fastledd (kapasitetsledd) | ukjent: mangler kildebekreftet trinn eller sikringsvalg for måneden, så fastleddet er ikke regnet | | |
| **Sum nettleie** | ukjent: fastleddet er ikke regnet | | |
| Strømstøtte | -10,41 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 0,67 kr og energiledd natt/helg med avgifter 0,36 kr.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "egendefinert": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Egendefinert
- **Prisområde:** ikke kjent for Egendefinert
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** egne satser
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Egne energiledd uten mva og avgifter:** dag 30,000 øre/kWh, natt/helg 15,000 øre/kWh
- **Egne kapasitetstrinn (kr/mnd):** til 2 kW: 155,00 kr, til 5 kW: 250,00 kr, til 10 kW: 415,00 kr
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 15,000 | 18,750 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 23,130 | 28,913 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,62 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 415,00 | | |
| **Sum nettleie** | **418,87** | | |
| Strømstøtte | -8,78 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 0,96 kr.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "ingen_maalinger": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

Ingen målinger i måneden, så det finnes ikke noe forbruk å kontrollere.

## Effekttopper

Ingen målinger i måneden, så det finnes ingen topper og ikke noe effektgrunnlag.

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 20,000 | 25,000 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 28,130 | 35,162 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag | mangler grunnlag: ingen målinger i måneden | | |
| Energiledd natt/helg | mangler grunnlag: ingen målinger i måneden | | |
| Forbruksavgift og Enova-avgift | mangler grunnlag: ingen målinger i måneden | | |
| Fastledd (kapasitetsledd) | mangler grunnlag: ingen målinger i måneden | | |
| **Sum nettleie** | mangler grunnlag: ingen målinger i måneden | | |
| Strømstøtte | mangler grunnlag: ingen målinger i måneden | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du summen av de tre første linjene med fakturaens energiledd for dag og natt til sammen.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 0 av 720 |
| kWh uten pris | 0,000 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "delvis_pris": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 20,000 | 25,000 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 28,130 | 35,162 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,82 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 300,00 | | |
| **Sum nettleie** | **304,07** | | |
| Strømstøtte (delbeløp: 4,300 kWh uten spotpris er ikke med) | -4,76 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 1,16 kr.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 4,300 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "delvis_pris_norgespris": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** Norgespris
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** snitt av de tre høyeste døgnmaksene i måneden (`TRE_DØGNMAX_MND`)
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

### Tre høyeste døgnmakser

| Dato | Time | kW |
| --- | --- | ---: |
| 21.06.2026 | kl. 17-18 | 6,600 |
| 10.06.2026 | kl. 18-19 | 5,400 |
| 14.06.2026 | kl. 08-09 | 4,200 |

- **Effektgrunnlag:** 5,400 kW (snitt av de tre)
- **Trinn:** 5-10 kW

## Satser brukt

| Sats (øre/kWh) | Uten mva | Med mva | Merknad |
| --- | ---: | ---: | --- |
| Energiledd dag, uten avgifter | 30,000 | 37,500 | |
| Energiledd natt/helg, uten avgifter | 20,000 | 25,000 | |
| Forbruksavgift | 7,130 | 8,913 | |
| Enova-avgift | 1,000 | 1,250 | |
| Energiledd dag med avgifter | 38,130 | 47,662 | |
| Energiledd natt/helg med avgifter | 28,130 | 35,162 | |
| Strømstøtteterskel | 77,000 | 96,250 | |
| Norgespris | 40,000 | 50,000 | |

- **Mva:** 25 %
- Satsene er de som gjaldt ved månedens slutt.
- Kronene i neste tabell er bokført time for time med satsen integrasjonen hadde da, og er ikke regnet ut fra satsene over.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,82 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 300,00 | | |
| **Sum nettleie** | **304,07** | | |
| Norgespris-kompensasjon (delbeløp: 1,400 kWh uten spotpris er ikke med) | -12,00 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 1,16 kr.

Norgespris-kompensasjonen er (Norgespris - spotpris) ganger kWh, med samme fortegn som på BKKs faktura.

## Datakvalitet

| Kontroll | Verdi |
| --- | --- |
| Timer bokført | 4 av 720 |
| kWh uten pris | 1,400 |
| kWh med delvis pris | 0,000 |
| Avvist kWh (sprang, målerbytte, duplikat) | 0,000 |
| Ufullstendig avregning | nei |

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
    "uten_arkivgrunnlag": """\
**Fakturaverifisering for juni 2026**

Marker alt i feltet under, kopier, og lim inn i et nytt issue.

~~~markdown
## Oppsett

- **Nettselskap:** Testnett Døgnmaks
- **Prisområde:** NO5
- **Avgiftssone:** standard
- **Boligtype:** Bolig
- **Avtale i måneden:** spotpris med strømstøtte
- **Energiledd fra:** nettselskapets prisliste
- **Fastledd-metode:** ikke arkivert for måneden
- **Periode:** juni 2026
- **Integrasjonsversjon:** 1.2.3
- **Spotpris fra sensoren:** inkl. mva

## Forbruk

| Kategori | kWh |
| --- | ---: |
| Dag | 6,100 |
| Natt/helg | 3,300 |
| **Totalt** | **9,400** |

## Effekttopper

Ikke arkivert for denne måneden. Måneden ble lukket av en eldre versjon av integrasjonen, som ikke lagret dette grunnlaget.

- **Trinn:** 5-10 kW

## Satser brukt

Ikke arkivert for denne måneden. Måneden ble lukket av en eldre versjon av integrasjonen, som ikke lagret dette grunnlaget.

## Beregnet og faktura

| Linje | Beregnet (kr) | Faktura (kr) | Fakturaens sats |
| --- | ---: | ---: | --- |
| Energiledd dag, 6,100 kWh | 2,29 | | |
| Energiledd natt/helg, 3,300 kWh | 0,82 | | |
| Forbruksavgift og Enova-avgift | 0,96 | | |
| Fastledd (kapasitetsledd) | 300,00 | | |
| **Sum nettleie** | **304,07** | | |
| Strømstøtte | -8,78 | | |

Alle beløp er inkl. mva. Sum nettleie er summen av linjene over den. Fyll inn fakturaens beløp og sats i de tomme kolonnene.

Står forbruksavgift og Enova-avgift på hver sin linje på fakturaen, legger du dem sammen. Er avgiftene bakt inn i energileddet, sammenligner du med disse: energiledd dag med avgifter 2,91 kr og energiledd natt/helg med avgifter 1,16 kr.

## Datakvalitet

Ikke arkivert for denne måneden. Måneden ble lukket av en eldre versjon av integrasjonen, som ikke lagret dette grunnlaget.

## Konklusjon

- [ ] Alle linjer matcher (avrundingsavvik på øre-nivå er normalt)
- [ ] Avvik som bør undersøkes:

## Kreditering

Hvordan vil du krediteres? (fornavn / alias / handle / anonymt)

---

Personvern: rapporten har ikke navn, adresse, målepunkt-ID, sensornavn eller navnet du har gitt anlegget. Dato og time for effekttoppene er med, og de kan si noe om når noen er hjemme. Fjern tabellen hvis du ikke vil dele det. Ikke legg til navn, adresse, kundenummer, fakturanummer eller KID.
~~~
""",
}


# ---------------------------------------------------------------------------
# Tariffbytte midt i måneden
# ---------------------------------------------------------------------------


def _versjon_fra_20_juni(monkeypatch, **felt):
    """Testnett Døgnmaks får en oppdiktet tariff fra 20. juni 2026."""
    grunn = TESTKATALOG["testnett_dogn"]
    versjon = {
        "gyldig_fra": "2026-06-20",
        "kilde": "https://example.invalid/prisliste",
        "kontrollert": "2026-06-01",
        "energiledd_dag_eks_mva": grunn["energiledd_dag_eks_mva"],
        "energiledd_natt_eks_mva": grunn["energiledd_natt_eks_mva"],
        "kapasitetstrinn": [(2, 120), (5, 240), (10, 360), (float("inf"), 600)],
        **felt,
    }
    monkeypatch.setitem(DSO_LIST, "testnett_dogn", {**grunn, "tariffversjoner": [versjon]})


def test_bytte_midt_i_maaneden_viser_hvert_segment_og_antakelsen(coord_module, monkeypatch):
    """Snitt 5,4 kW: trinn 5-10 kW, 300 kr i 19 dager og 360 kr i 11 av 30."""
    _versjon_fra_20_juni(monkeypatch)
    rapport = _rapport(*_maaned(coord_module))
    beregnet = _seksjon(rapport, "Beregnet og faktura")
    assert _beregnet(rapport)["Fastledd (kapasitetsledd)"] == "322,00"
    assert (
        "Nettselskapet byttet tariff i måneden, og fastleddet er delt på 2 tariffer etter antall dager "
        "med hver av dem, med de samme effekttoppene.\n"
        "\n"
        "| Periode | Dager | Andel av måneden | Grunnlag | Trinn | Sats (kr/mnd) | Andel av fastleddet (kr) |\n"
        "| --- | ---: | ---: | --- | --- | ---: | ---: |\n"
        "| 01.06.2026-19.06.2026 | 19 | 19/30 | 5,400 kW | 5-10 kW | 300,00 | 190,00 |\n"
        "| 20.06.2026-30.06.2026 | 11 | 11/30 | 5,400 kW | 5-10 kW | 360,00 | 132,00 |\n"
        "| **Sum** | 30 | | | | | **322,00** |\n"
        "\n"
        f"{DAGFORDELING_ANTAKELSE}"
    ) in beregnet
    toppene = _seksjon(rapport, "Effekttopper")
    assert "- **Trinn ved månedens slutt:** 5-10 kW. Tariffen byttet i måneden" in toppene
    assert "None" not in rapport


def test_bytte_mellom_to_effektregler_navngir_grunnlaget_paa_hver_rad(coord_module, monkeypatch):
    _versjon_fra_20_juni(monkeypatch, fastledd_metode="MND_MAX")
    beregnet = _seksjon(_rapport(*_maaned(coord_module)), "Beregnet og faktura")
    assert "med de samme effekttoppene" not in beregnet
    assert "Tariffene har ulikt grunnlag, som står på hver rad." in beregnet
    assert "| 19/30 | 5,400 kW, snitt av de tre høyeste døgnmaksene i måneden |" in beregnet
    assert " kW, månedens høyeste time |" in beregnet


def test_ukjent_segment_gir_ukjent_fordeling(coord_module, monkeypatch):
    _versjon_fra_20_juni(
        monkeypatch,
        kapasitetstrinn=[],
        fastledd_metode="OV_TREFASE",
        fastledd_sikringstrinn=TESTKATALOG["testnett_sikring"]["fastledd_sikringstrinn"],
    )
    rapport = _rapport(*_maaned(coord_module))
    beregnet = _seksjon(rapport, "Beregnet og faktura")
    assert _beregnet(rapport)["Fastledd (kapasitetsledd)"].startswith("ukjent")
    assert "| 01.06.2026-19.06.2026 | 19 | 19/30 | 5,400 kW | 5-10 kW | 300,00 | ukjent |" in beregnet
    assert "| 20.06.2026-30.06.2026 | 11 | 11/30 | sikringsstørrelse | " in beregnet
    assert "| **Sum** | 30 | | | | | ukjent |" in beregnet
    assert DAGFORDELING_ANTAKELSE in beregnet


def test_en_tariff_i_maaneden_gir_ingen_fordeling(coord_module):
    rapport = _rapport(*_maaned(coord_module))
    assert DAGFORDELING_ANTAKELSE not in rapport
    assert "- **Trinn:** 5-10 kW" in _seksjon(rapport, "Effekttopper")


def test_andelene_summerer_til_fastleddlinjen():
    """500 kr i 19 og 600 kr i 9 av 28 dager er 532,142857 kr. Hver del rundet gir 532,15."""
    deler = [500 * 19 / 28, 600 * 9 / 28]
    assert [round(del_, 2) for del_ in deler] == [339.29, 192.86]
    assert _fordel_ore(round(sum(deler), 2), deler) == [339.28, 192.86]
    assert round(sum(_fordel_ore(round(sum(deler), 2), deler)), 2) == 532.14


@pytest.mark.parametrize("navn", ["bytte", "bytte_ukjent"])
def test_rapport_med_bytte_inneholder_ingen_identifikator(coord_module, monkeypatch, navn):
    entry_id = "01JQZ7HEMMELIGENTRY"
    if navn == "bytte":
        _versjon_fra_20_juni(monkeypatch)
    else:
        _versjon_fra_20_juni(
            monkeypatch,
            kapasitetstrinn=[],
            fastledd_metode="OV_TREFASE",
            fastledd_sikringstrinn=TESTKATALOG["testnett_sikring"]["fastledd_sikringstrinn"],
        )
    coord, data = _maaned(coord_module, entry_id=entry_id)
    rapport = _rapport(coord, data)
    identifikatorer = {entry_id, data["avregning_kilde"]} | {
        tekst for tekst in _strenger({**coord.entry.data, **data}) if "sensor." in tekst or entry_id in tekst
    }
    for identifikator in identifikatorer:
        assert identifikator not in rapport, identifikator
