"""Turnier „Gruppen und K.-o.“ für alle Größen von 3 bis 12 Spielern."""

import random

import pytest

from kern.spiel import SpielFehler
from kern.turnier import GruppenKo, rundenplan, vorschlag


def spieler(n):
    return [{"id": f"p{i}", "name": f"P{i}"} for i in range(n)]


def tt_ergebnis(sieger_a: bool, rng: random.Random):
    """Zufälliges Tischtennis-Ergebnis 2:x im Format des Moduls."""
    verlierer_saetze = rng.randint(0, 1)
    saetze = []
    for _ in range(verlierer_saetze):
        saetze.append([rng.randint(0, 9), 11] if sieger_a else [11, rng.randint(0, 9)])
    for _ in range(2):
        saetze.append([11, rng.randint(0, 9)] if sieger_a else [rng.randint(0, 9), 11])
    g = [2, verlierer_saetze] if sieger_a else [verlierer_saetze, 2]
    punkte = [sum(s[0] for s in saetze), sum(s[1] for s in saetze)]
    return {"platzierung": [1, 2] if sieger_a else [2, 1], "einheiten": g, "punkte": punkte, "text": ""}


def alle_konfigurationen(n):
    for g in range(1, 5):
        if n < 3 * g:
            continue
        for ko in (0, 2, 4, 8):
            if ko == 0 and g != 1:
                continue
            if ko and (ko > n or ko < g):
                continue
            for platz3 in ([False, True] if ko >= 4 else [False]):
                yield {"gruppen": g, "ko": ko, "platz3": platz3}


def durchspielen(t: GruppenKo, rng: random.Random):
    while True:
        p = t.naechste()
        if p is None:
            break
        t.partie_starten(p["id"], "spiel")
        t.ergebnis_eintragen(p["id"], tt_ergebnis(rng.random() < 0.5, rng))
        if t.d["optionen"]["ko"] and not t.d["ko_gestartet"] and all(
            x["status"] == "beendet" for x in t.d["partien"] if x["phase"] == "gruppe"
        ):
            t.ko_starten()


@pytest.mark.parametrize("n", range(3, 13))
def test_alle_turniergroessen_mit_zufallsergebnissen(n):
    for opt in alle_konfigurationen(n):
        for seed in range(5):
            rng = random.Random(seed * 100 + n)
            t = GruppenKo.erstellen(modul_id="tischtennis", spiel_optionen={}, spieler=spieler(n), optionen=opt, station="s", rng=rng)
            # Gruppen: alle Spieler genau einmal, mindestens 3 je Gruppe
            alle = [s for g in t.d["gruppen"] for s in g]
            assert sorted(alle) == sorted(s["id"] for s in spieler(n))
            assert all(len(g) >= 3 for g in t.d["gruppen"])
            assert max(len(g) for g in t.d["gruppen"]) - min(len(g) for g in t.d["gruppen"]) <= 1
            # jeder gegen jeden in der Gruppe
            for g in t.d["gruppen"]:
                paare = {frozenset((p["a"], p["b"])) for p in t.d["partien"] if p["a"] in g}
                assert len(paare) == len(g) * (len(g) - 1) // 2
            durchspielen(t, rng)
            assert t.fertig(), opt
            platz = t.platzierung()
            assert sorted(p["spieler"] for p in platz) == sorted(alle)
            assert platz[0]["platz"] == 1
            assert sum(1 for p in platz if p["platz"] == 1) == 1
            if opt["ko"]:
                assert sum(1 for p in platz if p["platz"] == 2) == 1
                anzahl_ko = {2: 1, 4: 3, 8: 7}[opt["ko"]] + (1 if opt["platz3"] else 0)
                assert len([p for p in t.d["partien"] if p["phase"] == "ko"]) == anzahl_ko
            t.abschliessen()
            assert t.phase() == "abgeschlossen"


def test_rundenplan():
    for n in range(3, 7):
        runden = rundenplan([str(i) for i in range(n)])
        paare = [frozenset(p) for r in runden for p in r]
        assert len(paare) == len(set(paare)) == n * (n - 1) // 2


@pytest.mark.parametrize("n", range(5, 13))
def test_spielreihenfolge_keine_zwei_spiele_hintereinander(n):
    # Bei 3 und 4 Spielern in einer Gruppe ist das mathematisch nicht möglich
    opt = vorschlag(n)
    t = GruppenKo.erstellen(modul_id="tischtennis", spiel_optionen={}, spieler=spieler(n), optionen=opt, station="s", rng=random.Random(n))
    partien = sorted(t.d["partien"], key=lambda p: p["nr"])
    for vor, nach in zip(partien, partien[1:]):
        assert not {vor["a"], vor["b"]} & {nach["a"], nach["b"]}, (n, vor, nach)


def test_vorschlag():
    assert vorschlag(5) == {"gruppen": 1, "ko": 2, "platz3": False}
    assert vorschlag(8)["gruppen"] == 2 and vorschlag(8)["ko"] == 4
    assert vorschlag(12)["gruppen"] == 3 and vorschlag(12)["ko"] == 4


def test_ungueltige_optionen():
    with pytest.raises(SpielFehler):
        GruppenKo.pruefe_optionen(2, {"gruppen": 1, "ko": 2})
    with pytest.raises(SpielFehler):
        GruppenKo.pruefe_optionen(7, {"gruppen": 3, "ko": 4})  # 3 Gruppen brauchen 9 Spieler
    with pytest.raises(SpielFehler):
        GruppenKo.pruefe_optionen(8, {"gruppen": 2, "ko": 0})
    with pytest.raises(SpielFehler):
        GruppenKo.pruefe_optionen(6, {"gruppen": 2, "ko": 8})
    with pytest.raises(SpielFehler):
        GruppenKo.pruefe_optionen(12, {"gruppen": 4, "ko": 2})


def _turnier_mit(ergebnisse, n=4, opt=None):
    """Gruppenturnier mit festen Ergebnissen: dict frozenset(a,b) -> (sieger, einheiten a/b je Sieger, punkte)."""
    t = GruppenKo.erstellen(
        modul_id="tischtennis", spiel_optionen={}, spieler=spieler(n), optionen=opt or {"gruppen": 1, "ko": 0}, station="s", rng=random.Random(1)
    )
    for p in t.d["partien"]:
        sieger, e, pk = ergebnisse[frozenset((p["a"], p["b"]))]
        a_gewinnt = sieger == p["a"]
        einheiten = e if a_gewinnt else e[::-1]
        punkte = pk if a_gewinnt else pk[::-1]
        t.ergebnis_eintragen(p["id"], {"platzierung": [1, 2] if a_gewinnt else [2, 1], "einheiten": einheiten, "punkte": punkte})
    return t


def test_tabelle_direkter_vergleich():
    # p0, p1, p2 je 2 Siege (Ringschluss), p3 ohne Sieg
    erg = {
        frozenset(("p0", "p1")): ("p0", [2, 0], [22, 10]),
        frozenset(("p1", "p2")): ("p1", [2, 0], [22, 10]),
        frozenset(("p2", "p0")): ("p2", [2, 1], [30, 28]),
        frozenset(("p0", "p3")): ("p0", [2, 0], [22, 0]),
        frozenset(("p1", "p3")): ("p1", [2, 0], [22, 0]),
        frozenset(("p2", "p3")): ("p2", [2, 0], [22, 0]),
    }
    t = _turnier_mit(erg)
    tab = t.tabelle(0)
    # Direkter Vergleich unter p0,p1,p2: je 1 Sieg; Satzdifferenz p0: +2-1=+1, p1: 0, p2: -2+1=-1
    assert [z["spieler"] for z in tab] == ["p0", "p1", "p2", "p3"]


def test_tabelle_punktdifferenz_entscheidet():
    erg = {
        frozenset(("p0", "p1")): ("p0", [2, 0], [22, 20]),
        frozenset(("p1", "p2")): ("p1", [2, 0], [22, 2]),
        frozenset(("p2", "p0")): ("p2", [2, 0], [22, 20]),
        frozenset(("p0", "p3")): ("p0", [2, 0], [22, 0]),
        frozenset(("p1", "p3")): ("p1", [2, 0], [22, 0]),
        frozenset(("p2", "p3")): ("p2", [2, 0], [22, 0]),
    }
    t = _turnier_mit(erg)
    # Direkter Vergleich Sätze je +0, Punkte: p0 +2-2=0, p1 -2+20=+18, p2 +2-20=-18
    assert [z["spieler"] for z in t.tabelle(0)][:3] == ["p1", "p0", "p2"]


def test_ko_sperren_und_zurueck():
    rng = random.Random(3)
    t = GruppenKo.erstellen(modul_id="tischtennis", spiel_optionen={}, spieler=spieler(8), optionen={"gruppen": 2, "ko": 4, "platz3": True}, station="s", rng=rng)
    with pytest.raises(SpielFehler):
        t.ko_starten()
    gruppenpartie = t.d["partien"][0]
    for p in list(t.d["partien"]):
        t.ergebnis_eintragen(p["id"], tt_ergebnis(True, rng))
    # Gruppenergebnis vor K.-o. noch änderbar
    t.ergebnis_eintragen(gruppenpartie["id"], tt_ergebnis(False, rng))
    t.ko_starten()
    with pytest.raises(SpielFehler):
        t.ergebnis_eintragen(gruppenpartie["id"], tt_ergebnis(True, rng))
    hf = [p for p in t.d["partien"] if p["runde"] == "HF"]
    # Gleiche Gruppe in der ersten Runde vermieden
    for p in hf:
        ga = next(i for i, g in enumerate(t.d["gruppen"]) if p["a"] in g)
        gb = next(i for i, g in enumerate(t.d["gruppen"]) if p["b"] in g)
        assert ga != gb
    finale = next(p for p in t.d["partien"] if p["runde"] == "F")
    assert finale["a"] is None
    t.ergebnis_eintragen(hf[0]["id"], tt_ergebnis(True, rng))
    t.ergebnis_eintragen(hf[1]["id"], tt_ergebnis(True, rng))
    assert finale["a"] == hf[0]["a"] and finale["b"] == hf[1]["a"]
    # Korrektur Halbfinale vor Finalbeginn: Finalist wechselt
    t.ergebnis_eintragen(hf[0]["id"], tt_ergebnis(False, rng))
    assert finale["a"] == hf[0]["b"]
    t.partie_starten(finale["id"], "x")
    with pytest.raises(SpielFehler):
        t.ergebnis_eintragen(hf[0]["id"], tt_ergebnis(True, rng))
    t.partie_abbrechen(finale["id"])
    # Platz 3 ist eigenständig, jede offene Partie startbar
    p3 = next(p for p in t.d["partien"] if p["runde"] == "P3")
    assert t.spielbar(p3) and t.spielbar(finale)
    t.zurueck_zur_gruppenphase()
    assert not any(p["phase"] == "ko" for p in t.d["partien"])
    t.ergebnis_eintragen(gruppenpartie["id"], tt_ergebnis(True, rng))


def test_qualifikation_drei_gruppen_halbfinale():
    rng = random.Random(9)
    t = GruppenKo.erstellen(modul_id="tischtennis", spiel_optionen={}, spieler=spieler(9), optionen={"gruppen": 3, "ko": 4}, station="s", rng=rng)
    for p in list(t.d["partien"]):
        t.ergebnis_eintragen(p["id"], tt_ergebnis(rng.random() < 0.5, rng))
    q = t.qualifizierte()
    assert [z["platz"] for z in q] == [1, 1, 1, 2]
    t.ko_starten()
    hf = [p for p in t.d["partien"] if p["runde"] == "HF"]
    for p in hf:
        ga = next(i for i, g in enumerate(t.d["gruppen"]) if p["a"] in g)
        gb = next(i for i, g in enumerate(t.d["gruppen"]) if p["b"] in g)
        assert ga != gb
