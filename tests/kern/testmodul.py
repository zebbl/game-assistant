"""Testmodul mit beliebig vielen Seiten und Platzierung je Rennen.

Belegt, dass der Kern nicht von genau zwei Seiten ausgeht. Liegt nur in tests/.
"""

from kern.module import Option, Spielmodul
from kern.spiel import UngueltigesEreignis

PUNKTE_JE_PLATZ = [15, 12, 10, 9, 8, 7, 6, 5]


class Rennen(Spielmodul):
    id = "test_rennen"
    name = "Testrennen"
    optionen = [Option("rennen", "Anzahl Rennen", "int", 3, 1, 16)]
    min_seiten = 2
    max_seiten = 8
    einheit = "Punkte"
    mit_punkten = False

    def startzustand(self, einst):
        return {"rennen": [], "punkte": [0] * len(einst["seiten"])}

    def pruefe(self, einst, zustand, typ, daten):
        if typ != "rennen":
            raise UngueltigesEreignis("nur Rennen")
        if len(zustand["rennen"]) >= einst["optionen"]["rennen"]:
            raise UngueltigesEreignis("alle Rennen gefahren")
        reihenfolge = daten.get("reihenfolge")
        if sorted(reihenfolge or []) != list(range(len(einst["seiten"]))):
            raise UngueltigesEreignis("Reihenfolge muss jede Seite genau einmal enthalten")
        return {"reihenfolge": list(reihenfolge)}

    def anwenden(self, einst, zustand, ereignis):
        reihenfolge = ereignis.daten["reihenfolge"]
        zustand["rennen"].append(reihenfolge)
        for platz, seite in enumerate(reihenfolge):
            zustand["punkte"][seite] += PUNKTE_JE_PLATZ[platz]
        return zustand

    def ist_beendet(self, einst, zustand):
        return len(zustand["rennen"]) >= einst["optionen"]["rennen"]

    def ergebnis(self, einst, zustand):
        p = zustand["punkte"]
        platz = [1 + sum(1 for x in p if x > p[i]) for i in range(len(p))]
        return {
            "platzierung": platz,
            "kennzahlen": [{"punkte": x} for x in p],
            "einheiten": list(p),
            "punkte": None,
            "text": " / ".join(str(x) for x in p),
            "kampflos": False,
        }

    def ansicht(self, einst, zustand):
        return {"art": "test_rennen", "rennen": zustand["rennen"], "punkte": zustand["punkte"]}
