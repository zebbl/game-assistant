"""Regeln Tischtennis: Satz, Aufschlag, Seitenwechsel, Doppel, Korrektur."""

import pytest
from hilfen import punkte, satz, tt

from kern.spiel import SpielFehler, UngueltigesEreignis


def stand(spiel):
    return spiel.ansicht()["stand"]


def aufschlag(spiel):
    s = stand(spiel)
    return (s["aufschlag"]["seite"], s["aufschlag"]["spieler"]), (s["rueckschlag"]["seite"], s["rueckschlag"]["spieler"])


def test_satz_bis_11_mit_zwei_punkten_vorsprung():
    s = tt(gewinnsaetze=3)
    punkte(s, "ab" * 10)  # 10:10
    assert stand(s)["punkte"] == [10, 10]
    punkte(s, "a")
    assert stand(s)["saetze"] == []
    punkte(s, "a")
    assert stand(s)["saetze"] == [[12, 10]]
    assert stand(s)["punkte"] == [0, 0]


@pytest.mark.parametrize("gewinnsaetze", [1, 2, 3, 4])
def test_gewinnsaetze(gewinnsaetze):
    s = tt(gewinnsaetze=gewinnsaetze)
    for _ in range(gewinnsaetze - 1):
        satz(s, 11, 5)
        satz(s, 7, 11)
    assert not s.entschieden
    satz(s, 11, 9)
    assert s.entschieden
    erg = s.ergebnis()
    assert erg["platzierung"] == [1, 2]
    assert erg["einheiten"] == [gewinnsaetze, gewinnsaetze - 1]
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("punkt", {"seite": 0})


def test_aufschlag_einzel_alle_zwei_punkte_und_ab_10_10_jeder_punkt():
    s = tt(gewinnsaetze=2, erster_aufschlag=1)
    folge = []
    for i in range(20):
        folge.append(stand(s)["aufschlag"]["seite"])
        punkte(s, "a" if i % 2 == 0 else "b")
    assert folge == [1, 1, 0, 0] * 5
    assert stand(s)["punkte"] == [10, 10]
    folge = []
    for c in "abab":
        folge.append(stand(s)["aufschlag"]["seite"])
        punkte(s, c)
    assert folge == [1, 0, 1, 0]
    assert stand(s)["aufschlaege_uebrig"] == 1


def test_erster_aufschlag_wechselt_je_satz():
    s = tt(gewinnsaetze=3, erster_aufschlag=0)
    assert stand(s)["aufschlag"]["seite"] == 0
    satz(s, 11, 3)
    assert stand(s)["aufschlag"]["seite"] == 1
    satz(s, 11, 3)
    assert stand(s)["aufschlag"]["seite"] == 0


def test_doppel_aufschlagfolge():
    s = tt(doppel=True, gewinnsaetze=2, erster_aufschlag=0, erster_aufschlaeger=0, erster_rueckschlaeger=0)
    erwartet = [
        ((0, 0), (1, 0)),  # A1 -> B1
        ((1, 0), (0, 1)),  # B1 -> A2
        ((0, 1), (1, 1)),  # A2 -> B2
        ((1, 1), (0, 0)),  # B2 -> A1
        ((0, 0), (1, 0)),  # A1 -> B1
    ]
    for e in erwartet:
        assert aufschlag(s) == e
        punkte(s, "ab")


def test_doppel_folgesatz_rueckschlaeger_ist_wer_ihm_aufgeschlagen_hat():
    s = tt(doppel=True, gewinnsaetze=2, erster_aufschlag=0, erster_aufschlaeger=0, erster_rueckschlaeger=0)
    satz(s, 11, 4)
    # Satz 2: Paar B schlägt auf, Standard ist B1; ihm hat in Satz 1 A1 aufgeschlagen
    assert aufschlag(s) == ((1, 0), (0, 0))
    assert stand(s)["aufschlag_waehlbar"]
    s.hinzufuegen("aufschlag_waehlen", {"aufschlaeger": 1})
    # B2 schlägt auf; B2 bekam in Satz 1 von A2 den Aufschlag
    assert aufschlag(s) == ((1, 1), (0, 1))
    punkte(s, "ab")
    assert aufschlag(s) == ((0, 1), (1, 0))  # bisheriger Rückschläger A2 -> Partner des Aufschlägers B1
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("aufschlag_waehlen", {"aufschlaeger": 0})


def test_entscheidungssatz_bei_5_seitenwechsel_und_rueckschlag_wechsel():
    s = tt(doppel=True, gewinnsaetze=2, erster_aufschlag=0)
    satz(s, 11, 4)
    satz(s, 4, 11)
    st = stand(s)
    assert st["entscheidungssatz"]
    links_vorher = st["links"]
    punkte(s, "aaaa")  # 4:0, Wechsel nach 2 und 4 Punkten
    auf_vorher, rueck_vorher = aufschlag(s)
    punkte(s, "a")  # 5:0
    auf, rueck = aufschlag(s)
    assert stand(s)["links"] == 1 - links_vorher
    assert auf == auf_vorher  # nach 5 Punkten noch kein Aufschlagwechsel
    assert rueck == (rueck_vorher[0], 1 - rueck_vorher[1])
    punkte(s, "b")  # 5:1, nur einmal wechseln
    assert stand(s)["links"] == 1 - links_vorher


def test_seitenwechsel_nach_satz_und_abschaltbar():
    s = tt(gewinnsaetze=2)
    assert stand(s)["links"] == 0
    satz(s, 11, 2)
    assert stand(s)["links"] == 1
    s2 = tt(gewinnsaetze=2, seitenwechsel=False)
    satz(s2, 11, 2)
    satz(s2, 2, 11)
    punkte(s2, "aaaaa")
    assert stand(s2)["links"] == 0


def test_seiten_tauschen_und_taster_folgt_tischende():
    s = tt()
    assert s.modul.taster_ereignis(s.einstellungen, s.zustand, "links") == ("punkt", {"seite": 0})
    s.hinzufuegen("seiten_tauschen")
    assert s.modul.taster_ereignis(s.einstellungen, s.zustand, "links") == ("punkt", {"seite": 1})
    assert s.modul.taster_ereignis(s.einstellungen, s.zustand, "rechts") == ("punkt", {"seite": 0})


def test_rueckgaengig_ueber_satz_und_spielende():
    s = tt(gewinnsaetze=1)
    satz(s, 11, 5)
    assert s.entschieden
    s.rueckgaengig()
    assert not s.entschieden
    assert stand(s)["punkte"] == [10, 5]
    s.hinzufuegen("punkt", {"seite": 1})
    assert stand(s)["punkte"] == [10, 6]

    s = tt(gewinnsaetze=2)
    satz(s, 11, 5)
    assert stand(s)["links"] == 1
    s.rueckgaengig()
    st = stand(s)
    assert st["saetze"] == [] and st["punkte"] == [10, 5] and st["links"] == 0
    s.wiederholen()
    assert stand(s)["saetze"] == [[11, 5]]
    # Wiederholen endet mit dem nächsten neuen Ereignis
    s.rueckgaengig()
    s.hinzufuegen("punkt", {"seite": 1})
    with pytest.raises(SpielFehler):
        s.wiederholen()


def test_rueckgaengig_beliebig_oft():
    s = tt()
    punkte(s, "abab")
    for _ in range(4):
        s.rueckgaengig()
    assert stand(s)["punkte"] == [0, 0]
    with pytest.raises(SpielFehler):
        s.rueckgaengig()


def test_bearbeiten_punkt_umdrehen_macht_spaetere_ungueltig():
    s = tt(gewinnsaetze=1)
    punkte(s, "b" + "a" * 9 + "b" * 8 + "aa")  # 11:9
    assert s.entschieden
    erster = s.ereignisse[0]
    vorschau = s.bearbeiten_vorschau(erster.id, {"seite": 0})
    # Mit 'a' statt 'b' steht es nach 10 Punkten 10:0 ... 10:8, dann 11:8 -> letzter Punkt ungültig
    assert len(vorschau) == 1
    with pytest.raises(SpielFehler) as fehler:
        s.bearbeiten(erster.id, {"seite": 0})
    assert fehler.value.code == "bestaetigung_noetig"
    s.bearbeiten(erster.id, {"seite": 0}, bestaetigt=True)
    assert s.entschieden
    assert stand(s)["saetze"] == [[11, 8]]


def test_bearbeiten_loeschen_ohne_folgen():
    s = tt()
    punkte(s, "aab")
    s.bearbeiten(s.ereignisse[1].id, None)
    assert stand(s)["punkte"] == [1, 1]
    assert s.revision == 4


def test_satzergebnisse_direkt_eintragen():
    s = tt(gewinnsaetze=3)
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("ergebnis", {"saetze": [[11, 10], [11, 5], [11, 5]]})
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("ergebnis", {"saetze": [[11, 5], [11, 5]]})
    with pytest.raises(UngueltigesEreignis):
        s.hinzufuegen("ergebnis", {"saetze": [[11, 5], [11, 5], [11, 5], [5, 11]]})
    s.hinzufuegen("ergebnis", {"saetze": [[11, 5], [9, 11], [14, 12], [11, 3]]})
    erg = s.ergebnis()
    assert erg["einheiten"] == [3, 1]
    assert erg["punkte"] == [45, 31]
    assert erg["text"] == "3:1 (11:5, 9:11, 14:12, 11:3)"


def test_kampflos():
    s = tt(gewinnsaetze=2)
    s.hinzufuegen("kampflos", {"sieger": 1})
    erg = s.ergebnis()
    assert erg["platzierung"] == [2, 1]
    assert erg["kampflos"]
    assert erg["einheiten"] == [0, 2]


def test_speichern_und_laden_ergibt_gleichen_stand():
    from hilfen import REG

    from kern.spiel import Spiel

    s = tt(doppel=True, gewinnsaetze=3)
    satz(s, 11, 7)
    s.hinzufuegen("aufschlag_waehlen", {"aufschlaeger": 1})
    punkte(s, "abba")
    s.rueckgaengig()
    kopie = Spiel.aus_dict(s.als_dict(), REG)
    assert kopie.ansicht()["stand"] == s.ansicht()["stand"]
    assert kopie.revision == s.revision
    kopie.wiederholen()
    assert kopie.ansicht()["stand"]["punkte"] == [2, 2]
