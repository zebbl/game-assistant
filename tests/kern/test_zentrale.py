"""Zentrale: Befehle, Aktions-ID, Revision, Taster, Turnier, Archiv, Speichern."""

import random

import pytest
from testmodul import Rennen

from kern.module import Registry, standard_registry
from kern.spiel import SpielFehler
from kern.zentrale import Zentrale


class Uhr:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        self.t += 1
        return self.t


@pytest.fixture
def z():
    zentrale = Zentrale(standard_registry(), uhr=Uhr(), rng=random.Random(5))
    zentrale.stationen_setzen([{"id": "tt", "name": "Tischtennisplatte"}, {"id": "dart", "name": "Dartscheibe"}])
    for name in ["Paul", "Lena", "Jonas", "Ben", "Anna", "Bert", "Clara", "Dora"]:
        zentrale.befehl("spieler_anlegen", {"name": name})
    return zentrale


def ids(z, *namen):
    return [next(s["id"] for s in z.spieler if s["name"] == n) for n in namen]


def tt_starten(z, a="Jonas", b="Ben", **opt):
    sa, sb = ids(z, a, b)
    return z.befehl("spiel_starten", {"station": "tt", "modul": "tischtennis", "seiten": [{"spieler": [sa]}, {"spieler": [sb]}], "optionen": opt})


def punkt(z, seite, aktion_id=None):
    return z.befehl("ereignis", {"station": "tt", "typ": "punkt", "daten": {"seite": seite}}, aktion_id=aktion_id)


def test_doppelte_aktions_id_zaehlt_einmal(z):
    tt_starten(z)
    punkt(z, 0, "abc")
    r = punkt(z, 0, "abc")
    assert r["doppelt"]
    assert z.spiele["tt"].ansicht()["stand"]["punkte"] == [1, 0]


def test_veraltete_revision_wird_abgelehnt_punkte_nicht(z):
    tt_starten(z)
    rev = z.spiele["tt"].revision
    punkt(z, 0)
    punkt(z, 1)  # zweites Gerät, ohne Revision
    with pytest.raises(SpielFehler) as f:
        z.befehl("rueckgaengig", {"station": "tt", "revision": rev})
    assert f.value.code == "veraltet"
    z.befehl("rueckgaengig", {"station": "tt", "revision": z.spiele["tt"].revision})
    assert z.spiele["tt"].ansicht()["stand"]["punkte"] == [1, 0]


def test_taster(z):
    ok, grund = z.taster("tt", "links")
    assert not ok and grund == "kein laufendes Spiel"
    tt_starten(z, gewinnsaetze=1, seitenwechsel=False)
    assert z.taster("tt", "links") == (True, "gezählt")
    assert z.taster("tt", "rechts")[0]
    assert z.spiele["tt"].ansicht()["stand"]["punkte"] == [1, 1]
    assert z.letzter_taster["tt"]["gezaehlt"]
    for _ in range(10):
        z.taster("tt", "links")
    assert z.spiele["tt"].entschieden
    assert z.taster("tt", "links") == (False, "Spielende erreicht")
    # Dart nutzt keine Taster
    s = ids(z, "Anna", "Bert")
    z.befehl("spiel_starten", {"station": "dart", "modul": "dart_x01", "seiten": [{"spieler": [s[0]]}, {"spieler": [s[1]]}]})
    assert not z.taster("dart", "links")[0]


def test_meldungen_und_abschliessen(z):
    gesehen = []
    z.beobachten(lambda a: gesehen.extend(a.meldungen))
    tt_starten(z, gewinnsaetze=1)
    for _ in range(11):
        punkt(z, 0)
    typen = [m[1] for m in gesehen]
    assert typen.count("punkt") == 11 and "satz_beendet" in typen
    assert z.sensor_daten("tt")["zustand"] == "beendet"
    # Korrektur am Spielende ohne Neustart
    z.befehl("rueckgaengig", {"station": "tt", "revision": z.spiele["tt"].revision})
    punkt(z, 1)
    for _ in range(1):
        punkt(z, 0)
    assert z.spiele["tt"].entschieden
    z.befehl("abschliessen", {"station": "tt", "revision": z.spiele["tt"].revision})
    assert "spiel_beendet" in [m[1] for m in gesehen]
    assert z.sensor_daten("tt")["zustand"] == "frei"
    assert z.archiv()["gesamt"] == 1
    assert z.letztes_ergebnis["tt"]["ergebnis"]["text"].startswith("1:0")
    beste = z.bestenliste("tischtennis")
    assert beste[0]["name"] == "Jonas" and beste[0]["siege"] == 1


def test_doppel_freies_spiel(z):
    a1, a2, b1, b2 = ids(z, "Paul", "Lena", "Jonas", "Ben")
    z.befehl(
        "spiel_starten",
        {"station": "tt", "modul": "tischtennis", "seiten": [{"spieler": [a1, a2]}, {"spieler": [b1, b2]}]},
    )
    st = z.spiele["tt"].ansicht()["stand"]
    assert st["doppel"]
    assert z.sensor_daten("tt")["seiten"] == ["Paul / Lena", "Jonas / Ben"]
    with pytest.raises(SpielFehler):
        z.befehl("spiel_starten", {"station": "tt", "modul": "tischtennis", "seiten": []})


def test_dart_leg_nur_ueber_aktionen(z):
    """Komplettes Leg nur über dart_wurf und aufnahme_beenden (wie ein Kamerasystem)."""
    s = ids(z, "Anna", "Bert")
    z.befehl(
        "spiel_starten",
        {"station": "dart", "modul": "dart_x01", "seiten": [{"spieler": [s[0]]}, {"spieler": [s[1]]}], "optionen": {"startwert": 301, "gewinn_legs": 1}},
    )

    def w(feld, faktor, aid=None):
        z.befehl(
            "ereignis",
            {"station": "dart", "typ": "wurf", "daten": {"feld": feld, "faktor": faktor, "quelle": "kamera", "position": {"winkel": 0.0, "abstand_mm": 100.0}, "sicherheit": 0.9}},
            aktion_id=aid,
            quelle="aktion",
        )

    def ende():
        z.befehl("ereignis", {"station": "dart", "typ": "aufnahme_beenden"}, quelle="aktion")

    w(20, 3, "k1"), w(20, 3, "k1"), w(20, 3), w(20, 3)  # k1 doppelt -> 3 Darts
    ende()  # nach drei Darts schon gewechselt: neue Aufnahme leer -> keine Wirkung
    st = z.spiele["dart"].ansicht()["stand"]
    assert st["am_zug"] == 1 and st["rest"] == [121, 301]
    w(5, 1)
    ende()  # Bert: 5 + zwei daneben
    w(20, 3), w(19, 3), w(2, 2)
    assert z.spiele["dart"].entschieden
    erg = z.spiele["dart"].ergebnis()
    assert erg["platzierung"] == [1, 2]
    assert erg["kennzahlen"][0]["hoechstes_finish"] == 121
    z.befehl("abschliessen", {"station": "dart", "revision": z.spiele["dart"].revision})
    beste = z.bestenliste("dart_x01")
    assert beste[0]["name"] == "Anna" and beste[0]["hoechstes_finish"] == 121


def test_dart_vier_spieler(z):
    s = ids(z, "Paul", "Lena", "Jonas", "Ben")
    z.befehl("spiel_starten", {"station": "dart", "modul": "dart_x01", "seiten": [{"spieler": [x]} for x in s], "optionen": {"startwert": 301, "gewinn_legs": 1}})
    st = z.spiele["dart"].ansicht()["stand"]
    assert len(st["rest"]) == 4


def test_speichern_und_laden(z):
    tt_starten(z, gewinnsaetze=3)
    for i in range(15):
        punkt(z, i % 2)
    z.befehl("rueckgaengig", {"station": "tt"})
    t = z.befehl("turnier_anlegen", {"station": "dart", "modul": "dart_x01", "spieler": ids(z, "Anna", "Bert", "Clara", "Dora"), "optionen": {"gruppen": 1, "ko": 2}})
    laufend, archiv = z.export_laufend(), z.export_archiv()
    import json

    laufend = json.loads(json.dumps(laufend))
    neu = Zentrale(standard_registry(), uhr=Uhr())
    neu.stationen_setzen([{"id": "tt", "name": "T"}, {"id": "dart", "name": "D"}])
    assert neu.laden(laufend, archiv) == []
    assert neu.spiele["tt"].ansicht()["stand"] == z.spiele["tt"].ansicht()["stand"]
    assert neu.spiele["tt"].ansicht()["kann_wiederholen"]
    assert neu.turniere[t["turnier"]].ansicht()["partien"] == z.turniere[t["turnier"]].ansicht()["partien"]


def test_turnier_acht_spieler_gemischt_dashboard_und_taster(z):
    rng = random.Random(1)
    alle = [s["id"] for s in z.spieler]
    r = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": alle, "optionen": {"gruppen": 2, "ko": 4, "platz3": True}, "spiel_optionen": {"gewinnsaetze": 1}})
    tid = r["turnier"]
    with pytest.raises(SpielFehler):
        tt_starten(z)
    gespielt = 0
    while True:
        t = z.turniere[tid]
        ans = t.ansicht()
        if ans["phase"] == "fertig":
            break
        if ans["ko_startbar"]:
            z.befehl("turnier_ko_starten", {"turnier": tid, "revision": t.revision})
            continue
        pid = ans["naechste"]
        if gespielt % 3 == 2:
            # direkt eingetragenes Ergebnis
            z.befehl("turnier_ergebnis", {"turnier": tid, "partie": pid, "revision": t.revision, "daten": {"saetze": [[11, 7]]}})
        else:
            z.befehl("turnier_partie_starten", {"turnier": tid, "partie": pid, "revision": t.revision})
            while not z.spiele["tt"].entschieden:
                if rng.random() < 0.5:
                    z.taster("tt", rng.choice(["links", "rechts"]))
                else:
                    punkt(z, rng.choice([0, 1]))
            z.befehl("abschliessen", {"station": "tt", "revision": z.spiele["tt"].revision})
        gespielt += 1
    assert gespielt == 12 + 4
    platz = z.turniere[tid].platzierung()
    assert len(platz) == 8
    gesehen = []
    z.beobachten(lambda a: gesehen.extend(a.meldungen))
    z.befehl("turnier_abschliessen", {"turnier": tid, "revision": z.turniere[tid].revision})
    assert tid not in z.turniere
    assert [m[1] for m in gesehen] == ["turnier_beendet"]
    assert z.archiv(art="turniere")["gesamt"] == 1
    assert z.archiv()["gesamt"] == 16
    assert sum(b["turniersiege"] for b in z.bestenliste("tischtennis")) == 1


def test_turnier_zurueck_und_abbrechen_brauchen_bestaetigung(z):
    alle = [s["id"] for s in z.spieler][:4]
    tid = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": alle, "optionen": {"gruppen": 1, "ko": 2}})["turnier"]
    t = z.turniere[tid]
    with pytest.raises(SpielFehler) as f:
        z.befehl("turnier_abbrechen", {"turnier": tid, "revision": t.revision})
    assert f.value.code == "bestaetigung_noetig"
    z.befehl("turnier_abbrechen", {"turnier": tid, "revision": t.revision, "bestaetigt": True})
    assert not z.turniere


def test_testmodul_mit_vier_seiten_ohne_aenderung_am_kern():
    reg = Registry()
    reg.registrieren(Rennen())
    z = Zentrale(reg, uhr=Uhr())
    z.stationen_setzen([{"id": "tv", "name": "Fernseher"}])
    for n in ["A", "B", "C", "D"]:
        z.befehl("spieler_anlegen", {"name": n})
    s = [x["id"] for x in z.spieler]
    z.befehl("spiel_starten", {"station": "tv", "modul": "test_rennen", "seiten": [{"spieler": [x]} for x in s], "optionen": {"rennen": 2}})
    z.befehl("ereignis", {"station": "tv", "typ": "rennen", "daten": {"reihenfolge": [2, 0, 1, 3]}})
    z.befehl("ereignis", {"station": "tv", "typ": "rennen", "daten": {"reihenfolge": [3, 1, 2, 0]}})
    z.befehl("rueckgaengig", {"station": "tv"})
    z.befehl("ereignis", {"station": "tv", "typ": "rennen", "daten": {"reihenfolge": [2, 1, 0, 3]}})
    spiel = z.spiele["tv"]
    assert spiel.entschieden
    assert spiel.ergebnis()["platzierung"] == [2, 2, 1, 4]  # Gleichstand teilt Platz 2
    z.befehl("abschliessen", {"station": "tv", "revision": spiel.revision})
    assert z.bestenliste("test_rennen")[0]["name"] == "C"
    assert z.taster("tv", "links") == (False, "kein laufendes Spiel")
