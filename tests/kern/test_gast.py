"""Gast-Kennzeichen: Gäste zählen nicht in der Langzeitstatistik."""

import json
import random

import pytest
from test_zentrale import Uhr, ids, punkt, tt_starten

import kern.zentrale as zentrale_modul
from kern.module import standard_registry
from kern.zentrale import Zentrale


@pytest.fixture
def z():
    zentrale = Zentrale(standard_registry(), uhr=Uhr(), rng=random.Random(5))
    zentrale.stationen_setzen([{"id": "tt", "name": "Tischtennisplatte"}, {"id": "dart", "name": "Dartscheibe"}])
    for name in ["Jonas", "Ben", "Anna", "Bert"]:
        zentrale.befehl("spieler_anlegen", {"name": name})
    zentrale.befehl("spieler_anlegen", {"name": "Gast Gustav", "gast": True})
    return zentrale


def tt_spielen(z, a, b, sieger=0):
    tt_starten(z, a, b, gewinnsaetze=1)
    for _ in range(11):
        punkt(z, sieger)
    z.befehl("abschliessen", {"station": "tt", "revision": z.spiele["tt"].revision})


def test_gast_nicht_in_bestenliste_und_sensoren(z):
    tt_spielen(z, "Jonas", "Gast Gustav", sieger=1)
    beste = z.bestenliste("tischtennis")
    assert [b["name"] for b in beste] == ["Jonas"]
    assert beste[0]["spiele"] == 1 and beste[0]["siege"] == 0
    stat = z.statistik_spieler()
    gast_id = ids(z, "Gast Gustav")[0]
    assert gast_id not in stat
    assert stat[ids(z, "Jonas")[0]]["module"]["tischtennis"] == {"spiele": 1, "siege": 0, "turniersiege": 0, "letzte": {}}
    # Archiv zeigt das Spiel trotzdem
    assert z.archiv()["gesamt"] == 1
    assert z.archiv()["eintraege"][0]["seiten"][1]["spieler"][0]["gast"] is True


def test_kennzeichen_wirkt_ab_dem_naechsten_spiel(z):
    tt_spielen(z, "Jonas", "Ben")
    tim = ids(z, "Ben")[0]
    z.befehl("spieler_umbenennen", {"id": tim, "name": "Ben", "gast": True})
    tt_spielen(z, "Jonas", "Ben", sieger=1)
    namen = {b["name"]: b for b in z.bestenliste("tischtennis")}
    # Das erste Spiel als Nicht-Gast bleibt gezählt, das zweite nicht
    assert namen["Ben"]["spiele"] == 1
    assert namen["Jonas"]["spiele"] == 2
    # Als Gast keine Sensorwerte mehr
    assert tim not in z.statistik_spieler()
    z.befehl("spieler_umbenennen", {"id": tim, "name": "Benno"})
    assert next(s for s in z.spieler if s["id"] == tim)["gast"] is True


def test_umbenennen_ohne_gast_laesst_kennzeichen_stehen(z):
    max_id = ids(z, "Jonas")[0]
    z.befehl("spieler_umbenennen", {"id": max_id, "name": "Maximilian"})
    assert next(s for s in z.spieler if s["id"] == max_id)["gast"] is False


def test_frei_eingetippter_name_ist_gast(z):
    sa = ids(z, "Jonas")[0]
    z.befehl("spiel_starten", {"station": "tt", "modul": "tischtennis", "seiten": [{"spieler": [sa]}, {"spieler": [{"name": "Besuch"}]}], "optionen": {"gewinnsaetze": 1}})
    for _ in range(11):
        punkt(z, 1)
    z.befehl("abschliessen", {"station": "tt", "revision": z.spiele["tt"].revision})
    assert [b["name"] for b in z.bestenliste("tischtennis")] == ["Jonas"]


def test_dart_average_und_letzter_wert(z):
    s = ids(z, "Jonas", "Gast Gustav")
    z.befehl("spiel_starten", {"station": "dart", "modul": "dart_x01", "seiten": [{"spieler": [x]} for x in s], "optionen": {"startwert": 301, "gewinn_legs": 1}})
    spiel_id = z.spiele["dart"].id
    # Jonas: T20 T20 T20 (121), Gast: dreimal daneben, Jonas: T20 T11 D14 = Checkout
    for feld, faktor in [(20, 3)] * 3 + [(0, 0)] * 3 + [(20, 3), (11, 3), (14, 2)]:
        z.befehl("ereignis", {"station": "dart", "typ": "wurf", "daten": {"feld": feld, "faktor": faktor}})
    assert z.spiele["dart"].entschieden
    z.befehl("abschliessen", {"station": "dart", "revision": z.spiele["dart"].revision})
    stat = z.statistik_spieler()
    assert s[1] not in stat
    letzte = stat[s[0]]["module"]["dart_x01"]["letzte"]["average"]
    assert letzte[0] == spiel_id and letzte[1] > 0
    assert [b["name"] for b in z.bestenliste("dart_x01")] == ["Jonas"]


def test_turniersieg_eines_gasts_zaehlt_nicht(z):
    z.befehl("spieler_umbenennen", {"id": ids(z, "Anna")[0], "name": "Anna", "gast": True})
    t = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": ids(z, "Jonas", "Ben", "Anna"), "optionen": {"gruppen": 1, "ko": 0}, "spiel_optionen": {"gewinnsaetze": 1}})["turnier"]
    while True:
        tu = z.turniere[t]
        nr = tu.ansicht()["naechste"]
        if not nr:
            break
        p = next(x for x in tu.d["partien"] if x["id"] == nr)
        # Anna gewinnt immer
        anna = ids(z, "Anna")[0]
        a_gewinnt = p["a"] == anna or (p["b"] != anna and p["a"] == ids(z, "Jonas")[0])
        saetze = [[11, 3]] if a_gewinnt else [[3, 11]]
        z.befehl("turnier_ergebnis", {"turnier": t, "partie": nr, "revision": tu.revision, "daten": {"saetze": saetze}})
    z.befehl("turnier_abschliessen", {"turnier": t, "revision": z.turniere[t].revision})
    eintrag = z.archiv(art="turniere")["eintraege"][0]
    assert eintrag["platzierung"][0]["name"] == "Anna" and eintrag["platzierung"][0]["gast"] is True
    assert all(b["turniersiege"] == 0 for b in z.bestenliste("tischtennis"))


def test_herausfallende_spiele_bleiben_in_der_statistik(z, monkeypatch):
    monkeypatch.setattr(zentrale_modul, "MAX_ARCHIV_SPIELE", 2)
    for _ in range(4):
        tt_spielen(z, "Jonas", "Ben")
    assert z.archiv()["gesamt"] == 2
    namen = {b["name"]: b for b in z.bestenliste("tischtennis")}
    assert namen["Jonas"]["siege"] == 4 and namen["Ben"]["spiele"] == 4
    # übersteht Speichern und Laden
    neu = Zentrale(standard_registry(), uhr=Uhr())
    neu.stationen_setzen([{"id": "tt", "name": "T"}])
    neu.laden(json.loads(json.dumps(z.export_laufend())), json.loads(json.dumps(z.export_archiv())))
    assert {b["name"]: b["siege"] for b in neu.bestenliste("tischtennis")} == {"Jonas": 4, "Ben": 0}


def test_alte_spieler_ohne_kennzeichen_sind_keine_gaeste():
    neu = Zentrale(standard_registry(), uhr=Uhr())
    neu.laden({"spieler": [{"id": "x", "name": "Alt"}]}, None)
    assert neu.spieler[0]["gast"] is False
    assert "x" in neu.statistik_spieler()
