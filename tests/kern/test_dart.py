"""Regeln Dart 301/501."""

import pytest
from hilfen import REG, dart, wurf

from kern.spiel import Spiel, UngueltigesEreignis


def st(spiel):
    return spiel.ansicht()["stand"]


def test_drei_darts_dann_naechster():
    s = dart(startwert=301)
    wurf(s, "T20")
    wurf(s, "T20")
    assert st(s)["am_zug"] == 0
    wurf(s, "20")
    assert st(s)["am_zug"] == 1
    assert st(s)["rest"] == [161, 301]
    assert st(s)["aufnahmen"][-1]["summe"] == 140


def test_ueberwerfen_unter_null():
    s = dart(startwert=301, double_out=True)
    for _ in range(3):
        wurf(s, "T20")  # 121
    wurf(s, "0"), wurf(s, "0"), wurf(s, "0")
    wurf(s, "T20")  # 61
    wurf(s, "T20")  # 1 -> mit Double Out überworfen
    assert st(s)["rest"][0] == 121
    assert st(s)["am_zug"] == 1
    assert st(s)["aufnahmen"][-1]["bust"]


def test_double_out_null_ohne_double_ist_ueberworfen():
    s = dart(startwert=301, double_out=True)
    for t in ["T20", "T20", "T20", "0", "0", "0", "T20", "T20"]:  # S0 121 -> 1? nein: 121-120 = 1
        wurf(s, t)
    # S0 hat überworfen (Rest 1), steht wieder auf 121
    for t in ["0", "0", "0"]:
        wurf(s, t)  # S1
    wurf(s, "T20"), wurf(s, "T19"), wurf(s, "4")  # 121 -> 0 ohne Double
    assert st(s)["rest"][0] == 121
    for t in ["0", "0", "0"]:
        wurf(s, t)
    wurf(s, "T20"), wurf(s, "T19"), wurf(s, "D2")  # Finish 121
    assert st(s)["legs"] == [1, 0]
    assert st(s)["hoechstes_finish"][0] == 121


def test_ohne_double_out():
    s = dart(startwert=301, double_out=False, gewinn_legs=1)
    for t in ["T20", "T20", "T20", "0", "0", "0", "T20", "T20", "1"]:
        wurf(s, t)
    assert s.entschieden
    assert s.ergebnis()["platzierung"] == [1, 2]


def test_bull_zaehlt_als_double():
    s = dart(startwert=301, gewinn_legs=1)
    # S0: 301 -> 50 über T20 T20 T20 / 0 0 0 / T20 T17 ? Einfacher: Rest 50 herstellen
    for t in ["T20", "T20", "T20"]:
        wurf(s, t)  # 121
    for t in ["0", "0", "0"]:
        wurf(s, t)
    wurf(s, "T20"), wurf(s, "11")  # 50
    wurf(s, "Bull")
    assert s.entschieden


def test_beginner_wechselt_je_leg_reihum():
    s = dart(spieler=3, startwert=301, gewinn_legs=3, double_out=False)

    def leg_fuer(am_zug_soll):
        assert st(s)["am_zug"] == am_zug_soll
        for t in ["T20", "T20", "T20"]:
            wurf(s, t)
        while st(s)["am_zug"] != am_zug_soll:
            wurf(s, "0")
        wurf(s, "T20"), wurf(s, "T20"), wurf(s, "1")

    assert st(s)["beginner"] == 0
    leg_fuer(0)
    assert st(s)["beginner"] == 1
    assert st(s)["am_zug"] == 1
    leg_fuer(1)
    assert st(s)["beginner"] == 2


def test_ab_drei_spielern_platzierung_nach_legs_dann_rest():
    s = dart(spieler=4, startwert=301, gewinn_legs=1)
    wurf(s, "T20"), wurf(s, "T20"), wurf(s, "T20")  # S0 121
    wurf(s, "20"), wurf(s, "0"), wurf(s, "0")  # S1 281
    wurf(s, "T20"), wurf(s, "0"), wurf(s, "0")  # S2 241
    wurf(s, "0"), wurf(s, "0"), wurf(s, "0")  # S3 301
    wurf(s, "T20"), wurf(s, "T17"), wurf(s, "D5")  # S0 121 -> 0
    assert s.entschieden
    assert s.ergebnis()["platzierung"] == [1, 3, 2, 4]


def test_average():
    s = dart(startwert=501)
    wurf(s, "T20"), wurf(s, "T20"), wurf(s, "T20")
    wurf(s, "1"), wurf(s, "1"), wurf(s, "1")
    assert st(s)["average"] == [180.0, 3.0]


def test_aufnahme_beenden():
    s = dart(startwert=301)
    # leere Aufnahme: keine Wirkung, kein Spieler wird übersprungen
    assert s.hinzufuegen("aufnahme_beenden") is None
    wurf(s, "20")
    s.hinzufuegen("aufnahme_beenden")
    assert st(s)["am_zug"] == 1
    assert st(s)["darts"][0] == 3
    assert [d["quelle"] for d in st(s)["aufnahmen"][-1]["darts"]] == ["tastenfeld", "auto", "auto"]
    assert s.hinzufuegen("aufnahme_beenden") is None
    assert st(s)["am_zug"] == 1


def test_ungueltige_wuerfe():
    s = dart()
    for feld, faktor in [(21, 1), (25, 3), (5, 4), (-1, 1)]:
        with pytest.raises(UngueltigesEreignis):
            s.hinzufuegen("wurf", {"feld": feld, "faktor": faktor})
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("wurf", {"feld": 5, "faktor": 1, "quelle": "unbekannt"})


def test_kamera_wurf_mit_position_und_sicherheit():
    s = dart()
    e = wurf(s, "T20", quelle="kamera", position={"winkel": 2.0, "abstand_mm": 103.0}, sicherheit=0.87)
    assert e.daten["position"] == {"winkel": 2.0, "abstand_mm": 103.0}
    assert st(s)["aufnahme"][0]["quelle"] == "kamera"
    assert st(s)["aufnahme"][0]["sicherheit"] == 0.87
    # Korrektur auf der Scheibe: Position und Sicherheit entfallen, Quelle wechselt
    s.bearbeiten(e.id, {"feld": 1, "faktor": 3, "quelle": "scheibe", "position": None, "sicherheit": None})
    d = st(s)["aufnahme"][0]
    assert (d["feld"], d["faktor"], d["quelle"]) == (1, 3, "scheibe")
    assert "position" not in s.ereignisse[0].daten


def test_frueheren_dart_korrigieren_bleibt_beim_spieler():
    s = dart(startwert=501)
    e = wurf(s, "20")
    wurf(s, "20"), wurf(s, "20")
    wurf(s, "1"), wurf(s, "1")
    s.bearbeiten(e.id, {"feld": 20, "faktor": 3})
    assert st(s)["rest"] == [401, 499]
    assert st(s)["am_zug"] == 1


def test_korrektur_die_leg_frueher_beendet_meldet_ungueltige():
    s = dart(startwert=301, gewinn_legs=2)
    for t in ["T20", "T20", "T20", "0", "0", "0"]:
        wurf(s, t)  # S0 121
    e = wurf(s, "T20")  # 61
    wurf(s, "T7")  # 40
    wurf(s, "0")
    for t in ["0", "0", "0"]:
        wurf(s, t)
    wurf(s, "D20")  # S0 Finish
    # Korrektur: der 0er nach T7 war D20 -> Finish schon in dieser Aufnahme
    null = s.ereignisse[8]
    vorschau = s.bearbeiten_vorschau(null.id, {"feld": 20, "faktor": 2})
    assert len(vorschau) >= 3
    s.bearbeiten(null.id, {"feld": 20, "faktor": 2}, bestaetigt=True)
    assert st(s)["legs"] == [1, 0]
    assert e.id in [x.id for x in s.ereignisse]


def test_speichern_laden():
    s = dart(spieler=3)
    for t in ["T20", "5", "1", "D3", "0"]:
        wurf(s, t)
    kopie = Spiel.aus_dict(s.als_dict(), REG)
    assert kopie.ansicht()["stand"] == s.ansicht()["stand"]


def test_standard_ohne_double_out_single_auf_null_beendet_leg():
    s = dart(startwert=301, gewinn_legs=1)
    assert s.einstellungen["optionen"]["double_out"] is False
    # S0: 180, S1: daneben, S0: T20 T20 1 = 121 -> 0 mit einer Single
    for t in ["T20", "T20", "T20", "0", "0", "0", "T20", "T20", "1"]:
        wurf(s, t)
    assert s.entschieden
    # Rest 1 ist ohne Double Out kein Bust
    s2 = dart(startwert=301)
    for t in ["T20", "T20", "T20", "0", "0", "0", "T20", "T20"]:
        wurf(s2, t)
    assert s2.ansicht()["stand"]["rest"][0] == 1
