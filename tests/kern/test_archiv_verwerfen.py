"""Partien eines abgebrochenen Turniers nachträglich aus Archiv und Statistik entfernen."""

import random

import pytest
from hilfen import REG

from kern.spiel import SpielFehler
from kern.zentrale import Zentrale


def _z():
    z = Zentrale(REG, uhr=lambda: 1000.0, rng=random.Random(3))
    z.stationen_setzen([{"id": "tt", "name": "Platte"}])
    for n in ["Anna", "Bert", "Carl"]:
        z.befehl("spieler_anlegen", {"name": n})
    ids = [sp["id"] for sp in z.spieler]
    r = z.befehl("turnier_anlegen", {"station": "tt", "modul": "tischtennis", "spieler": ids, "optionen": {"gruppen": 1, "ko": 0}, "spiel_optionen": {"gewinnsaetze": 1}})
    return z, z.turniere[r["turnier"]]


def _zwei_partien(z, t):
    for _ in range(2):
        z.befehl("turnier_ergebnis", {"turnier": t.id, "partie": t.ansicht()["naechste"], "revision": t.revision, "daten": {"saetze": [[11, 5]]}})


def _siege(z):
    return sum(m["tischtennis"]["siege"] for m in z.langzeit().values() if "tischtennis" in m)


def test_abgebrochenes_turnier_verwerfen():
    z, t = _z()
    _zwei_partien(z, t)
    # Freies Spiel zählt weiter
    z.archiv_spiele.append({**z.archiv_spiele[0], "id": "frei", "turnier": None, "partie": None})
    z.befehl("turnier_abbrechen", {"turnier": t.id, "revision": t.revision, "bestaetigt": True})
    assert len(z.archiv_spiele) == 3
    assert _siege(z) == 3
    with pytest.raises(SpielFehler) as e:
        z.befehl("archiv_turnier_verwerfen", {"turnier": t.id})
    assert e.value.code == "bestaetigung_noetig"
    assert z.befehl("archiv_turnier_verwerfen", {"turnier": t.id, "bestaetigt": True}) == {"entfernt": 2}
    assert [a["id"] for a in z.archiv_spiele] == ["frei"]
    assert _siege(z) == 1


def test_laufendes_und_abgeschlossenes_turnier_bleiben():
    z, t = _z()
    _zwei_partien(z, t)
    with pytest.raises(SpielFehler):
        z.befehl("archiv_turnier_verwerfen", {"turnier": t.id, "bestaetigt": True})
    z.befehl("turnier_ergebnis", {"turnier": t.id, "partie": t.ansicht()["naechste"], "revision": t.revision, "daten": {"saetze": [[11, 5]]}})
    z.befehl("turnier_abschliessen", {"turnier": t.id, "revision": t.revision})
    with pytest.raises(SpielFehler):
        z.befehl("archiv_turnier_verwerfen", {"turnier": t.id, "bestaetigt": True})
    assert len(z.archiv_spiele) == 3


def test_unbekanntes_turnier():
    z, _ = _z()
    with pytest.raises(SpielFehler):
        z.befehl("archiv_turnier_verwerfen", {"turnier": "gibtsnicht", "bestaetigt": True})
