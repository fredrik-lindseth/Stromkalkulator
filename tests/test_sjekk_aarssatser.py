"""Tester for kalendervakten i scripts/sjekk_aarssatser.py.

Vakten skal fange et glemt år før brukerne gjør det. Testene som trenger et år
uten satser, bytter de offentlige oppslagene i const.py med monkeypatch, så de
ekte tabellene står urørt og testene ikke ryker den dagen neste års satser blir
lagt inn. Testene som leser de ekte tabellene, bruker bare år som alt er ført.
"""

from __future__ import annotations

import importlib
import json
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

sjekk = importlib.import_module("sjekk_aarssatser")

SATSNAVN = ("nasjonale_avgifter", "stromstotte_terskel", "norgespris")


@pytest.fixture
def tabell_til(monkeypatch):
    """Lar oppslagene i const svare som om tabellene slutter med `siste_aar`."""

    def sett(siste_aar: int) -> None:
        monkeypatch.setattr(sjekk.const, "nasjonale_avgifter_kjent", lambda d: d.year <= siste_aar)
        monkeypatch.setattr(sjekk.const, "stromstotte_terskel_kjent", lambda d: d.year <= siste_aar)
        monkeypatch.setattr(
            sjekk.const, "get_norgespris_eks_mva_ved", lambda d: 0.40 if d.year <= siste_aar else None
        )

    return sett


def _venter(aar: int, gyldig_til: date, satser=SATSNAVN) -> tuple:
    return tuple(
        sjekk.Venter(sats=navn, aar=aar, vedtak="https://lovdata.no/", gyldig_til=gyldig_til)
        for navn in satser
    )


def _tilstander(resultat, aar: int) -> dict[str, tuple]:
    return {f.sats.navn: (f.tilstand, f.feil) for f in resultat.funn if f.aar == aar}


class TestEkteTabeller:
    """Kjører de ekte oppslagene i const.py, for år som alt står der."""

    def test_sommeren_er_stille(self, capsys):
        assert sjekk.main(["--dato", "2026-06-01"]) == 0
        assert "Ingen feil." in capsys.readouterr().out

    def test_aaret_som_gaar_er_fort(self):
        resultat = sjekk.kontroller(date(2026, 3, 1), unntak=())
        assert _tilstander(resultat, 2026) == dict.fromkeys(SATSNAVN, (sjekk.Tilstand.FORT, False))

    def test_neste_aar_kontrolleres_fra_1_november(self):
        assert sjekk.kontrollerte_aar(date(2026, 10, 31)) == (2026,)
        assert sjekk.kontrollerte_aar(date(2026, 11, 1)) == (2026, 2027)


class TestTreTilstander:
    def test_mangler_er_feil_fra_november_og_viser_kilden(self, tabell_til, monkeypatch, capsys):
        tabell_til(2026)
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", ())
        assert sjekk.main(["--dato", "2026-12-05"]) == 1

        ut = capsys.readouterr().out
        for sats in sjekk.SATSER:
            assert f"[FEIL] {sats.tittel}: mangler" in ut
            for kilde in sats.kilder:
                assert f"kilde: {kilde}" in ut

    def test_mangler_i_oktober_er_ikke_feil(self, tabell_til, monkeypatch):
        tabell_til(2026)
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", ())
        assert sjekk.main(["--dato", "2026-10-31"]) == 0

    def test_venter_demper_i_desember(self, tabell_til, monkeypatch):
        tabell_til(2026)
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", _venter(2027, date(2027, 1, 1)))
        resultat = sjekk.kontroller(date(2026, 12, 5), unntak=())
        assert _tilstander(resultat, 2027) == dict.fromkeys(SATSNAVN, (sjekk.Tilstand.VENTER, False))
        assert sjekk.main(["--dato", "2026-12-05"]) == 0

    def test_fort_neste_aar_gir_ingen_feil(self, tabell_til, monkeypatch):
        tabell_til(2027)
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", ())
        resultat = sjekk.kontroller(date(2026, 12, 5), unntak=())
        assert _tilstander(resultat, 2027) == dict.fromkeys(SATSNAVN, (sjekk.Tilstand.FORT, False))
        assert resultat.feil == ()

    def test_venter_er_feil_naar_aaret_har_begynt(self, tabell_til, monkeypatch):
        tabell_til(2026)
        # Oppføringen er gyldig langt inn i året, men brukerne regner alt uten satsen.
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", _venter(2027, date(2027, 6, 1)))
        resultat = sjekk.kontroller(date(2027, 1, 2), unntak=())
        assert _tilstander(resultat, 2027) == dict.fromkeys(SATSNAVN, (sjekk.Tilstand.VENTER, True))
        assert sjekk.main(["--dato", "2027-01-02"]) == 1

    def test_uten_neste_aar_feiler_2_januar_uansett_venteliste(self, tabell_til, monkeypatch):
        tabell_til(2026)
        for venteliste in ((), _venter(2027, date(2027, 1, 1)), _venter(2027, date(2028, 1, 1))):
            monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", venteliste)
            assert sjekk.main(["--dato", "2027-01-02"]) == 1


class TestVentelisteUtloper:
    def test_utlopt_oppforing_gir_mangler(self, tabell_til):
        tabell_til(2026)
        venteliste = _venter(2027, date(2026, 12, 15))
        resultat = sjekk.kontroller(date(2026, 12, 20), venteliste=venteliste, unntak=())
        funn = [f for f in resultat.funn if f.aar == 2027]
        assert all(f.tilstand == sjekk.Tilstand.MANGLER and f.feil for f in funn)
        assert {f.utlopt_venter for f in funn} == set(venteliste)

    def test_utlopsdatoen_er_eksklusiv(self, tabell_til):
        tabell_til(2026)
        venteliste = _venter(2027, date(2026, 12, 15))
        dagen_for = sjekk.kontroller(date(2026, 12, 14), venteliste=venteliste, unntak=())
        dagen = sjekk.kontroller(date(2026, 12, 15), venteliste=venteliste, unntak=())
        assert dagen_for.feil == ()
        assert len(dagen.feil) == len(SATSNAVN)

    def test_ventelisten_beholdes_fram_til_aaret_blir_kontrollert(self, tabell_til):
        tabell_til(2026)
        gamle = _venter(2025, date(2025, 1, 1))
        neste = _venter(2027, date(2027, 1, 1))
        senere = _venter(2028, date(2028, 1, 1))
        for dato in (date(2026, 6, 1), date(2026, 10, 31), date(2026, 11, 1)):
            resultat = sjekk.kontroller(dato, venteliste=gamle + neste + senere, unntak=())
            assert resultat.overflodige_venter == gamle

    def test_oppforing_for_fort_sats_meldes_som_overflodig(self, tabell_til):
        tabell_til(2027)
        venteliste = _venter(2027, date(2027, 1, 1), satser=("norgespris",))
        resultat = sjekk.kontroller(date(2026, 12, 5), venteliste=venteliste, unntak=())
        assert resultat.overflodige_venter == venteliste
        assert resultat.feil == ()

    def test_ukjent_sats_i_ventelisten_stopper(self):
        venteliste = (sjekk.Venter("finnes_ikke", 2027, "https://lovdata.no/", date(2027, 1, 1)),)
        with pytest.raises(ValueError, match="finnes_ikke"):
            sjekk.kontroller(date(2026, 12, 5), venteliste=venteliste, unntak=())


class TestKjenteAvvik:
    def test_lesningen_er_lik_den_importerte_listen(self):
        # Drift-vakten importerer pyyaml, som unit-miljøet har. Testen skal feile
        # uten den, ikke hoppes over.
        fri = importlib.import_module("sjekk_mot_fri_nettleie")
        forventet = {(dso, u.felt, u.gyldig_til) for dso, liste in fri.KJENTE_AVVIK.items() for u in liste}
        lest = {(f.dso_id, f.felt, f.gyldig_til) for f in sjekk.les_kjente_avvik()}
        assert lest == forventet
        assert lest, "KJENTE_AVVIK er tom, så testen viser ikke at lesningen virker"

    def test_unntak_innen_30_dager_listes(self):
        frister = (
            sjekk.UnntakFrist("innen", "fastledd", date(2027, 1, 4)),
            sjekk.UnntakFrist("utenfor", "fastledd", date(2027, 1, 5)),
            sjekk.UnntakFrist("utlopt", "match", date(2026, 12, 1)),
        )
        resultat = sjekk.kontroller(date(2026, 12, 5), unntak=frister)
        assert [f.dso_id for f in resultat.utlopende_unntak] == ["utlopt", "innen"]

    def test_utlopende_unntak_endrer_ikke_exit_koden(self, tabell_til, monkeypatch, capsys):
        tabell_til(2027)
        monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", ())
        monkeypatch.setattr(
            sjekk, "les_kjente_avvik", lambda: (sjekk.UnntakFrist("area_x", "fastledd", date(2027, 1, 1)),)
        )
        assert sjekk.main(["--dato", "2026-12-05"]) == 0
        assert "area_x [fastledd] løper ut 2027-01-01" in capsys.readouterr().out


class TestSluttaar:
    def test_ingen_merknad_foer_siste_aar_nermer_seg(self, tabell_til):
        tabell_til(2029)
        assert sjekk.kontroller(date(2028, 10, 31), unntak=()).merknader == ()

    def test_merknad_fra_november_aaret_foer(self, tabell_til):
        tabell_til(2029)
        merknader = sjekk.kontroller(date(2028, 11, 1), unntak=()).merknader
        assert len(merknader) == 2
        assert all("2029-12-31" in m for m in merknader)

    def test_aar_etter_ordningen_er_ikke_feil(self, tabell_til):
        tabell_til(2030)
        resultat = sjekk.kontroller(date(2029, 12, 5), venteliste=(), unntak=())
        tilstander = _tilstander(resultat, 2030)
        assert tilstander["stromstotte_terskel"] == (sjekk.Tilstand.UTENFOR, False)
        assert tilstander["norgespris"] == (sjekk.Tilstand.UTENFOR, False)
        assert tilstander["nasjonale_avgifter"] == (sjekk.Tilstand.FORT, False)
        assert any("gjelder til 2029-12-31" in m for m in resultat.merknader)


def test_json_sammendrag(tabell_til, monkeypatch, tmp_path):
    tabell_til(2026)
    monkeypatch.setattr(sjekk, "VENTER_PAA_VEDTAK", _venter(2027, date(2027, 1, 1), satser=("norgespris",)))
    ut = tmp_path / "resultat.json"
    assert sjekk.main(["--dato", "2026-12-05", "--json-ut", str(ut)]) == 1

    data = json.loads(ut.read_text())
    assert data["status"] == "feil"
    aar_2027 = {s["sats"]: s for s in data["satser"] if s["aar"] == 2027}
    assert aar_2027["norgespris"]["tilstand"] == "venter"
    assert aar_2027["norgespris"]["vedtak"] == "https://lovdata.no/"
    assert aar_2027["stromstotte_terskel"]["tilstand"] == "mangler"
    assert aar_2027["stromstotte_terskel"]["kilder"] == [
        "https://lovdata.no/dokument/SF/forskrift/2025-09-08-1791"
    ]
