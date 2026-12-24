"""Handicap je Seite: Punktvorgabe (Tischtennis), ohne Double Out (Dart)."""

import pytest
from hilfen import REG, punkte, wurf

from kern.spiel import Spiel, UngueltigesEreignis
from kern.zentrale import Zentrale


def tt_vorgabe(v0, v1, **optionen):
    seiten = [
        {"spieler": [{"id": "a", "name": "Anna"}], "handicap": {"vorgabe": v0}},
        {"spieler": [{"id": "b", "name": "Bert"}], "handicap": {"vorgabe": v1}},
    ]
    return Spiel(REG["tischtennis"], {"seiten": seiten, "optionen": optionen})


def stand(s):
    return s.ansicht()["stand"]


def test_vorgabe_je_seite_und_satz():
    s = tt_vorgabe(4, 2, gewinnsaetze=2, seitenwechsel=False)
    assert stand(s)["punkte"] == [4, 2]
    assert stand(s)["vorgabe"] == [4, 2]
    punkte(s, "a" * 7)  # 11:2
    assert stand(s)["saetze"] == [[11, 2]]
    # Nächster Satz beginnt wieder mit Vorgabe
    assert stand(s)["punkte"] == [4, 2]


def test_nur_abweichende_werte_gespeichert():
    s = tt_vorgabe(0, 3)
    assert "handicap" not in s.einstellungen["seiten"][0]
    assert s.einstellungen["seiten"][1]["handicap"] == {"vorgabe": 3}


def test_vorgabe_grenzen():
    with pytest.raises(UngueltigesEreignis):
        tt_vorgabe(10, 0)


def test_aufschlag_wechselt_nach_gespielten_punkten():
    s = tt_vorgabe(5, 0, seitenwechsel=False)
    erster = stand(s)["aufschlag"]["seite"]
    assert stand(s)["aufschlag_waehlbar"]
    assert stand(s)["aufschlaege_uebrig"] == 2
    punkte(s, "b")
    assert not stand(s)["aufschlag_waehlbar"]
    assert stand(s)["aufschlag"]["seite"] == erster
    punkte(s, "b")
    assert stand(s)["aufschlag"]["seite"] == 1 - erster


def test_ab_10_10_wechsel_nach_jedem_punkt():
    s = tt_vorgabe(6, 0, seitenwechsel=False)
    punkte(s, "a" * 4 + "b" * 10)  # 10:10 nach 14 gespielten Punkten
    assert stand(s)["punkte"] == [10, 10]
    assert stand(s)["aufschlaege_uebrig"] == 1
    vorher = stand(s)["aufschlag"]["seite"]
    punkte(s, "a")
    assert stand(s)["aufschlag"]["seite"] == 1 - vorher


def test_ohne_vorgabe_wie_bisher():
    s = tt_vorgabe(0, 0, seitenwechsel=False)
    folge = []
    for _ in range(10):
        folge.append(stand(s)["aufschlag"]["seite"])
        punkte(s, "ab"[len(folge) % 2])
    assert folge == [folge[0], folge[0], 1 - folge[0], 1 - folge[0], folge[0], folge[0], 1 - folge[0], 1 - folge[0], folge[0], folge[0]]


def dart_hc(ohne, double_out=True):
    seiten = [{"spieler": [{"id": f"s{i}", "name": f"S{i}"}], "handicap": {"ohne_double_out": i in ohne}} for i in range(2)]
    return Spiel(REG["dart_x01"], {"seiten": seiten, "optionen": {"startwert": 301, "double_out": double_out, "gewinn_legs": 1}})


def test_dart_ohne_double_out_je_spieler():
    s = dart_hc({1})
    assert stand(s)["ohne_double_out"] == [False, True]
    # S0: 180, S1: 180, S0: 121 -> 1 = Bust, S1: 121 -> 0 mit Single = Sieg
    for t in ["T20"] * 8:
        wurf(s, t)
    assert stand(s)["rest"][0] == 121
    for t in ["T20", "T20", "1"]:
        wurf(s, t)
    assert s.entschieden
    assert stand(s)["sieger"] == 1


def test_archiv_markiert_handicap_und_zaehlt_normal():
    z = Zentrale(REG, uhr=lambda: 1000.0)
    z.stationen_setzen([{"id": "platte", "name": "Platte"}])
    z.befehl("spieler_anlegen", {"name": "Kind"})
    z.befehl("spieler_anlegen", {"name": "Papa"})
    a, b = (next(sp["id"] for sp in z.spieler if sp["name"] == n) for n in ("Kind", "Papa"))
    z.befehl("spiel_starten", {"station": "platte", "modul": "tischtennis", "seiten": [{"spieler": [a], "handicap": {"vorgabe": 8}}, {"spieler": [b]}], "optionen": {"gewinnsaetze": 1, "seitenwechsel": False}})
    for _ in range(3):
        z.befehl("ereignis", {"station": "platte", "typ": "punkt", "daten": {"seite": 0}})
    z.befehl("abschliessen", {"station": "platte", "revision": z.spiele["platte"].revision})
    eintrag = z.archiv_spiele[-1]
    assert eintrag["handicap"] is True
    assert eintrag["seiten"][0]["handicap"] == {"vorgabe": 8}
    beste = {r["name"]: r for r in z.bestenliste("tischtennis")}
    assert beste["Kind"]["siege"] == 1


def test_dart_ausnahme_entfaellt_ohne_double_out():
    s = dart_hc({0}, double_out=False)
    assert all("handicap" not in seite for seite in s.einstellungen["seiten"])


def _turnier_z():
    import random

    z = Zentrale(REG, uhr=lambda: 1000.0, rng=random.Random(3))
    z.stationen_setzen([{"id": "tt", "name": "Platte"}, {"id": "dart", "name": "Scheibe"}])
    for n in ["Papa", "Kind1", "Kind2"]:
        z.befehl("spieler_anlegen", {"name": n})
    return z, {sp["name"]: sp["id"] for sp in z.spieler}


def test_turnier_vorgabe_als_differenz_je_partie():
    z, i = _turnier_z()
    r = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": list(i.values()), "optionen": {"gruppen": 1, "ko": 0}, "spiel_optionen": {"gewinnsaetze": 1}, "handicap": {i["Kind1"]: {"vorgabe": 6}, i["Kind2"]: {"vorgabe": 3}, i["Papa"]: {"vorgabe": 0}}})
    t = z.turniere[r["turnier"]]
    assert t.ansicht()["handicap"] == {i["Kind1"]: {"vorgabe": 6}, i["Kind2"]: {"vorgabe": 3}}
    gesehen = {}
    for p in t.d["partien"]:
        z.befehl("turnier_partie_starten", {"turnier": t.id, "partie": p["id"], "revision": t.revision})
        spiel = z.spiele["tt"]
        namen = [s["name"] for s in spiel.einstellungen["seiten"]]
        gesehen[frozenset(namen)] = dict(zip(namen, spiel.ansicht()["stand"]["punkte"]))
        z.befehl("spiel_abbrechen", {"station": "tt", "revision": spiel.revision})
    assert gesehen[frozenset(["Papa", "Kind1"])] == {"Papa": 0, "Kind1": 6}
    assert gesehen[frozenset(["Kind1", "Kind2"])] == {"Kind1": 3, "Kind2": 0}


def test_turnier_direktes_ergebnis_mit_handicap_im_archiv():
    z, i = _turnier_z()
    r = z.befehl("turnier_anlegen", {"station": "dart", "modul": "dart_x01", "spieler": list(i.values()), "optionen": {"gruppen": 1, "ko": 0}, "spiel_optionen": {"double_out": True, "gewinn_legs": 1}, "handicap": {i["Kind1"]: {"ohne_double_out": True}}})
    t = z.turniere[r["turnier"]]
    p = next(p for p in t.d["partien"] if i["Kind1"] in (p["a"], p["b"]))
    z.befehl("turnier_ergebnis", {"turnier": t.id, "partie": p["id"], "revision": t.revision, "daten": {"legs": [1, 0]}})
    assert z.archiv_spiele[-1]["handicap"] is True


def test_turnier_handicap_ungueltig():
    z, i = _turnier_z()
    with pytest.raises(UngueltigesEreignis):
        z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": list(i.values()), "optionen": {"gruppen": 1, "ko": 0}, "handicap": {i["Kind1"]: {"vorgabe": 12}}})


def test_turnier_archiv_mit_ablauf():
    z, i = _turnier_z()
    r = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": list(i.values()), "optionen": {"gruppen": 1, "ko": 2}, "spiel_optionen": {"gewinnsaetze": 1}})
    t = z.turniere[r["turnier"]]
    while t.ansicht()["phase"] != "fertig":
        ans = t.ansicht()
        if ans["ko_startbar"]:
            z.befehl("turnier_ko_starten", {"turnier": t.id, "revision": t.revision})
            continue
        z.befehl("turnier_ergebnis", {"turnier": t.id, "partie": ans["naechste"], "revision": t.revision, "daten": {"saetze": [[11, 5]]}})
    z.befehl("turnier_abschliessen", {"turnier": t.id, "revision": t.revision})
    e = z.archiv_turniere[-1]
    ab = e["ablauf"]
    assert ab["optionen"]["ko"] == 2
    assert len(ab["tabellen"][0]) == 3
    finale = [p for p in ab["partien"] if p["runde"] == "F"][0]
    assert finale["status"] == "beendet" and finale["ergebnis"]["sieger"] in ("a", "b")
    assert finale["name_a"] and finale["name_b"]
