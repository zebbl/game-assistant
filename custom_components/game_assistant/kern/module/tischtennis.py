"""Spielmodul Tischtennis (Einzel und Doppel)."""

from __future__ import annotations

from typing import Any

from ..spiel import UngueltigesEreignis
from . import Option, Spielmodul

SATZ_PUNKTE = 11


def satz_gueltig(a: int, b: int) -> bool:
    """Ist a:b ein regulär beendeter Satz?"""
    if a < 0 or b < 0:
        return False
    hoch, tief = max(a, b), min(a, b)
    if hoch < SATZ_PUNKTE:
        return False
    if hoch == SATZ_PUNKTE:
        return tief <= SATZ_PUNKTE - 2
    return hoch - tief == 2


def satz_vorbei(a: int, b: int) -> bool:
    return max(a, b) >= SATZ_PUNKTE and abs(a - b) >= 2


class Tischtennis(Spielmodul):
    id = "tischtennis"
    name = "Tischtennis"
    kurzname = "Tischtennis"
    optionen = [
        Option("gewinnsaetze", "Gewinnsätze", "int", 2, 1, 4),
        Option("seitenwechsel", "Seitenwechsel", "bool", True),
        Option("erster_aufschlag", "Erster Aufschlag (Seite)", "auswahl", 0, auswahl=[0, 1]),
        Option("erster_aufschlaeger", "Erster Aufschläger (Doppel)", "auswahl", 0, auswahl=[0, 1]),
        Option("erster_rueckschlaeger", "Erster Rückschläger (Doppel)", "auswahl", 0, auswahl=[0, 1]),
        Option("links", "Seite am linken Tischende", "auswahl", 0, auswahl=[0, 1]),
    ]
    min_seiten = 2
    max_seiten = 2
    min_spieler_je_seite = 1
    max_spieler_je_seite = 2
    handicap_optionen = [Option("vorgabe", "Punktvorgabe je Satz", "int", 0, 0, 9)]
    einheit = "Sätze"
    mit_punkten = True
    taster = True

    # -- Hilfen -----------------------------------------------------------

    @staticmethod
    def _doppel(einst: dict[str, Any]) -> bool:
        return len(einst["seiten"][0]["spieler"]) == 2

    @staticmethod
    def _partner(einst: dict[str, Any], sp: list[int]) -> list[int]:
        if len(einst["seiten"][sp[0]]["spieler"]) == 2:
            return [sp[0], 1 - sp[1]]
        return list(sp)

    @staticmethod
    def _gewinne(z: dict[str, Any]) -> list[int]:
        g = [0, 0]
        for a, b in z["saetze"]:
            g[0 if a > b else 1] += 1
        return g

    def handicap_paarung(self, hcs):
        """Im Turnier zählt nur der Unterschied: 6 gegen 3 wird 3:0."""
        v = [h.get("vorgabe", 0) for h in hcs]
        k = min(v)
        return [{"vorgabe": x - k} if x - k else {} for x in v]

    def _vorgabe(self, einst: dict[str, Any]) -> list[int]:
        return [self.handicap(einst, 0, "vorgabe"), self.handicap(einst, 1, "vorgabe")]

    def _gespielt(self, einst: dict[str, Any], z: dict[str, Any]) -> int:
        """Im aktuellen Satz tatsächlich gespielte Punkte (ohne Vorgabe)."""
        return sum(z["punkte"]) - sum(self._vorgabe(einst))

    def _entscheidungssatz(self, einst: dict[str, Any], z: dict[str, Any]) -> bool:
        g = self._gewinne(z)
        n = einst["optionen"]["gewinnsaetze"] - 1
        return g[0] == n and g[1] == n

    def _satz_start(self, einst: dict[str, Any], z: dict[str, Any], aufschlaeger: int | None = None) -> None:
        """Aufschlag und Rückschlag für den Beginn des aktuellen Satzes setzen."""
        k = len(z["saetze"])
        opt = einst["optionen"]
        s0 = (opt["erster_aufschlag"] + k) % 2
        if k == 0:
            auf = [s0, opt["erster_aufschlaeger"] if self._doppel(einst) else 0]
            rueck = [1 - s0, opt["erster_rueckschlaeger"] if self._doppel(einst) else 0]
            if z["start0"] is not None:
                auf, rueck = list(z["start0"][0]), list(z["start0"][1])
        else:
            p = aufschlaeger if aufschlaeger is not None else 0
            if not self._doppel(einst):
                p = 0
            auf = [s0, p]
            # Rückschläger ist, wer ihm im Satz davor aufgeschlagen hat
            s_alt, r_alt = z["starts"][k - 1]
            zyklus = [
                (s_alt, r_alt),
                (r_alt, self._partner(einst, s_alt)),
                (self._partner(einst, s_alt), self._partner(einst, r_alt)),
                (self._partner(einst, r_alt), s_alt),
            ]
            rueck = next(list(s) for s, r in zyklus if list(r) == auf)
        z["auf"], z["rueck"] = auf, rueck
        if len(z["starts"]) > k:
            z["starts"][k] = (list(auf), list(rueck))
        else:
            z["starts"].append((list(auf), list(rueck)))

    # -- Schnittstelle ----------------------------------------------------

    def pruefe_einstellungen(self, einstellungen: dict[str, Any]) -> dict[str, Any]:
        einst = super().pruefe_einstellungen(einstellungen)
        return einst

    def startzustand(self, einst: dict[str, Any]) -> dict[str, Any]:
        z = {
            "saetze": [],
            "punkte": self._vorgabe(einst),
            "verlauf": [[]],
            "links": einst["optionen"]["links"],
            "auf": [0, 0],
            "rueck": [1, 0],
            "starts": [],
            "start0": None,
            "gewechselt5": False,
            "beendet": False,
            "sieger": None,
            "kampflos": False,
            "direkt": False,
        }
        self._satz_start(einst, z)
        return z

    def pruefe(self, einst, zustand, typ, daten):
        z = zustand
        if typ == "seiten_tauschen":
            return {}
        if z["beendet"]:
            raise UngueltigesEreignis("Das Spiel ist bereits entschieden")
        if typ == "punkt":
            seite = daten.get("seite")
            if seite not in (0, 1):
                raise UngueltigesEreignis("Seite 0 oder 1 erwartet")
            return {"seite": seite}
        if typ == "aufschlag_waehlen":
            if self._gespielt(einst, z) != 0:
                raise UngueltigesEreignis("Aufschlag nur vor dem ersten Punkt eines Satzes wählbar")
            if len(z["saetze"]) == 0:
                seite = daten.get("seite", z["auf"][0])
                if seite not in (0, 1):
                    raise UngueltigesEreignis("Seite 0 oder 1 erwartet")
                p = daten.get("aufschlaeger", 0)
                q = daten.get("rueckschlaeger", 0)
                if not self._doppel(einst):
                    p = q = 0
                if p not in (0, 1) or q not in (0, 1):
                    raise UngueltigesEreignis("Spieler 0 oder 1 erwartet")
                return {"seite": seite, "aufschlaeger": p, "rueckschlaeger": q}
            p = daten.get("aufschlaeger", 0)
            if p not in (0, 1):
                raise UngueltigesEreignis("Spieler 0 oder 1 erwartet")
            return {"aufschlaeger": p if self._doppel(einst) else 0}
        if typ == "ergebnis":
            saetze = daten.get("saetze")
            if not isinstance(saetze, list) or not saetze:
                raise UngueltigesEreignis("Satzergebnisse fehlen")
            norm = []
            g = [0, 0]
            ziel = einst["optionen"]["gewinnsaetze"]
            for i, s in enumerate(saetze):
                try:
                    a, b = int(s[0]), int(s[1])
                except (TypeError, ValueError, IndexError) as err:
                    raise UngueltigesEreignis(f"Satz {i + 1} unlesbar") from err
                if not satz_gueltig(a, b):
                    raise UngueltigesEreignis(f"Satz {i + 1}: {a}:{b} ist kein gültiges Satzergebnis")
                if max(g) >= ziel:
                    raise UngueltigesEreignis("Zu viele Sätze")
                g[0 if a > b else 1] += 1
                norm.append([a, b])
            if max(g) != ziel:
                raise UngueltigesEreignis(f"Ein Spieler braucht {ziel} Gewinnsätze")
            return {"saetze": norm}
        if typ == "kampflos":
            sieger = daten.get("sieger")
            if sieger not in (0, 1):
                raise UngueltigesEreignis("Sieger 0 oder 1 erwartet")
            return {"sieger": sieger}
        raise UngueltigesEreignis(f"Unbekanntes Ereignis {typ}")

    def anwenden(self, einst, zustand, ereignis):
        z = zustand
        typ, d = ereignis.typ, ereignis.daten
        if typ == "seiten_tauschen":
            z["links"] = 1 - z["links"]
        elif typ == "aufschlag_waehlen":
            if len(z["saetze"]) == 0:
                s = d["seite"]
                z["start0"] = ([s, d["aufschlaeger"]], [1 - s, d["rueckschlaeger"]])
                self._satz_start(einst, z)
            else:
                self._satz_start(einst, z, d["aufschlaeger"])
        elif typ == "ergebnis":
            z["saetze"] = [list(s) for s in d["saetze"]]
            z["punkte"] = [0, 0]
            z["beendet"] = True
            z["direkt"] = True
            g = self._gewinne(z)
            z["sieger"] = 0 if g[0] > g[1] else 1
        elif typ == "kampflos":
            ziel = einst["optionen"]["gewinnsaetze"]
            z["saetze"] = [[SATZ_PUNKTE, 0] if d["sieger"] == 0 else [0, SATZ_PUNKTE] for _ in range(ziel)]
            z["punkte"] = [0, 0]
            z["beendet"] = True
            z["kampflos"] = True
            z["sieger"] = d["sieger"]
        elif typ == "punkt":
            self._punkt(einst, z, d["seite"], ereignis.id)
        return z

    def _punkt(self, einst, z, seite, eid):
        z["punkte"][seite] += 1
        z["verlauf"][-1].append([eid, seite])
        a, b = z["punkte"]
        if satz_vorbei(a, b):
            z["saetze"].append([a, b])
            g = self._gewinne(z)
            if max(g) >= einst["optionen"]["gewinnsaetze"]:
                z["beendet"] = True
                z["sieger"] = 0 if g[0] > g[1] else 1
                return
            z["punkte"] = self._vorgabe(einst)
            z["verlauf"].append([])
            z["gewechselt5"] = False
            if einst["optionen"]["seitenwechsel"]:
                z["links"] = 1 - z["links"]
            self._satz_start(einst, z)
            return
        # Aufschlagwechsel alle 2 gespielten Punkte, ab 10:10 nach jedem Punkt
        if (a >= SATZ_PUNKTE - 1 and b >= SATZ_PUNKTE - 1) or self._gespielt(einst, z) % 2 == 0:
            alt_auf, alt_rueck = z["auf"], z["rueck"]
            z["auf"] = list(alt_rueck)
            z["rueck"] = self._partner(einst, alt_auf)
        if self._entscheidungssatz(einst, z) and not z["gewechselt5"] and max(a, b) >= 5:
            z["gewechselt5"] = True
            if einst["optionen"]["seitenwechsel"]:
                z["links"] = 1 - z["links"]
            if self._doppel(einst):
                z["rueck"] = self._partner(einst, z["rueck"])

    def ist_beendet(self, einst, zustand):
        return zustand["beendet"]

    def ergebnis(self, einst, zustand):
        z = zustand
        g = self._gewinne(z)
        punkte = [sum(s[0] for s in z["saetze"]), sum(s[1] for s in z["saetze"])]
        sieger = z["sieger"]
        saetze_text = ", ".join(f"{a}:{b}" for a, b in z["saetze"])
        text = f"{g[0]}:{g[1]}" + (" (kampflos)" if z["kampflos"] else f" ({saetze_text})")
        return {
            "platzierung": [1, 2] if sieger == 0 else [2, 1],
            "kennzahlen": [
                {"saetze": g[0], "punkte": punkte[0]},
                {"saetze": g[1], "punkte": punkte[1]},
            ],
            "einheiten": g,
            "punkte": punkte,
            "saetze": [list(s) for s in z["saetze"]],
            "text": text,
            "kampflos": z["kampflos"],
        }

    def ansicht(self, einst, zustand):
        z = zustand
        n = self._gespielt(einst, z)
        a, b = z["punkte"]
        if z["beendet"]:
            uebrig = 0
        elif a >= SATZ_PUNKTE - 1 and b >= SATZ_PUNKTE - 1:
            uebrig = 1
        else:
            uebrig = 2 - n % 2
        return {
            "art": "tischtennis",
            "saetze": z["saetze"],
            "punkte": z["punkte"],
            "satz_nr": len(z["saetze"]) + (0 if z["beendet"] else 1),
            "satzgewinne": self._gewinne(z),
            "gewinnsaetze": einst["optionen"]["gewinnsaetze"],
            "links": z["links"],
            "aufschlag": {"seite": z["auf"][0], "spieler": z["auf"][1]},
            "rueckschlag": {"seite": z["rueck"][0], "spieler": z["rueck"][1]},
            "aufschlaege_uebrig": uebrig,
            "doppel": self._doppel(einst),
            "entscheidungssatz": (not z["beendet"]) and self._entscheidungssatz(einst, z),
            "aufschlag_waehlbar": (not z["beendet"]) and n == 0,
            "beendet": z["beendet"],
            "sieger": z["sieger"],
            "kampflos": z["kampflos"],
            "direkt": z["direkt"],
            "verlauf": z["verlauf"],
            "vorgabe": self._vorgabe(einst),
        }

    def kurzstand(self, einst, zustand):
        z = zustand
        g = self._gewinne(z)
        stand = f"{g[0]}:{g[1]}"
        if not z["beendet"]:
            stand += f" | {z['punkte'][0]}:{z['punkte'][1]}"
        am_zug = None
        if not z["beendet"]:
            s, p = z["auf"]
            am_zug = einst["seiten"][s]["spieler"][p]["name"]
        return {"stand": stand, "am_zug": am_zug}

    def taster_ereignis(self, einst, zustand, tischende):
        if zustand["beendet"]:
            return None
        links = zustand["links"]
        seite = links if tischende == "links" else 1 - links
        return ("punkt", {"seite": seite})

    def meldungen(self, einst, alt, neu, ereignis):
        m: list[tuple[str, dict[str, Any]]] = []
        if ereignis.typ == "punkt":
            s = ereignis.daten["seite"]
            m.append(("punkt", {"seite": s, "name": einst["seiten"][s]["name"], "stand": self.kurzstand(einst, neu)["stand"]}))
        if len(neu["saetze"]) > len(alt["saetze"]):
            a, b = neu["saetze"][-1]
            m.append(("satz_beendet", {"satz": len(neu["saetze"]), "ergebnis": f"{a}:{b}", "sieger": 0 if a > b else 1}))
        return m
