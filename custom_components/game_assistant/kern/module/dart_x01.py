"""Spielmodul Dart 301/501."""

from __future__ import annotations

from typing import Any

from ..spiel import OhneWirkung, UngueltigesEreignis
from . import Option, Spielmodul

QUELLEN = ("scheibe", "tastenfeld", "kamera", "aktion", "dashboard", "auto")


def dart_text(feld: int, faktor: int) -> str:
    """Kurzbezeichnung eines Darts, z. B. T20, D16, 25, Bull, 0."""
    if feld == 0 or faktor == 0:
        return "0"
    if feld == 25:
        return "Bull" if faktor == 2 else "25"
    return {1: "", 2: "D", 3: "T"}[faktor] + str(feld)


class DartX01(Spielmodul):
    id = "dart_x01"
    name = "Dart 301/501"
    kurzname = "Dart"
    statistik_werte = [("average", "Average")]
    optionen = [
        Option("startwert", "Startwert", "auswahl", 501, auswahl=[301, 501]),
        Option("double_out", "Double Out", "bool", False),
        Option("gewinn_legs", "Gewinn-Legs", "int", 2, 1, 5),
    ]
    min_seiten = 2
    max_seiten = 8
    min_spieler_je_seite = 1
    max_spieler_je_seite = 1
    # Handicap: einzelne Spieler dürfen trotz Double Out mit jedem Feld auschecken
    handicap_optionen = [Option("ohne_double_out", "Ohne Double Out", "bool", False)]
    einheit = "Legs"
    mit_punkten = False
    taster = False

    def pruefe_einstellungen(self, einstellungen):
        einst = super().pruefe_einstellungen(einstellungen)
        if not einst["optionen"]["double_out"]:
            # Ohne Double Out für alle ist die Ausnahme bedeutungslos
            for s in einst["seiten"]:
                s.pop("handicap", None)
        return einst

    def _double_out(self, einst, seite: int) -> bool:
        return bool(einst["optionen"]["double_out"]) and not self.handicap(einst, seite, "ohne_double_out")

    # -- Zustand ----------------------------------------------------------

    def startzustand(self, einst):
        n = len(einst["seiten"])
        start = einst["optionen"]["startwert"]
        return {
            "n": n,
            "leg": 0,
            "beginner": 0,
            "am_zug": 0,
            "rest": [start] * n,
            "legs": [0] * n,
            "aufnahme": [],
            "aufnahme_start": start,
            "aufnahmen": [],  # aktuelles Leg
            "vorheriges_leg": None,
            "darts": [0] * n,
            "punkte": [0] * n,
            "finish": [0] * n,
            "beendet": False,
            "sieger": None,
            "rest_ende": None,
            "kampflos": False,
            "direkt": False,
        }

    def pruefe(self, einst, zustand, typ, daten):
        z = zustand
        if typ == "aufnahme_beenden":
            if z["beendet"] or not z["aufnahme"]:
                raise OhneWirkung
            return {}
        if z["beendet"]:
            raise UngueltigesEreignis("Das Spiel ist bereits entschieden")
        if typ == "wurf":
            try:
                feld = int(daten.get("feld", 0))
                faktor = int(daten.get("faktor", 1))
            except (TypeError, ValueError) as err:
                raise UngueltigesEreignis("Feld und Faktor müssen Zahlen sein") from err
            if feld == 0 or faktor == 0:
                feld, faktor = 0, 0
            elif feld == 50:
                feld, faktor = 25, 2
            elif 1 <= feld <= 20:
                if faktor not in (1, 2, 3):
                    raise UngueltigesEreignis("Faktor 1, 2 oder 3 erwartet")
            elif feld == 25:
                if faktor not in (1, 2):
                    raise UngueltigesEreignis("25 gibt es nur einfach oder als Bull")
            else:
                raise UngueltigesEreignis("Feld 1 bis 20, 25 oder 0 erwartet")
            seite = daten.get("seite")
            if seite is not None and seite != z["am_zug"]:
                raise UngueltigesEreignis("Wurf gehört zu einem anderen Spieler")
            quelle = daten.get("quelle") or "dashboard"
            if quelle not in QUELLEN:
                raise UngueltigesEreignis(f"Unbekannte Quelle {quelle}")
            norm: dict[str, Any] = {"feld": feld, "faktor": faktor, "seite": z["am_zug"], "leg": z["leg"], "quelle": quelle}
            pos = daten.get("position")
            if pos is not None:
                try:
                    norm["position"] = {"winkel": float(pos["winkel"]), "abstand_mm": float(pos["abstand_mm"])}
                except (KeyError, TypeError, ValueError) as err:
                    raise UngueltigesEreignis("Position braucht winkel und abstand_mm") from err
            if daten.get("sicherheit") is not None:
                s = float(daten["sicherheit"])
                if not 0 <= s <= 1:
                    raise UngueltigesEreignis("Sicherheit zwischen 0 und 1")
                norm["sicherheit"] = s
            leg = daten.get("leg")
            if leg is not None and leg != z["leg"]:
                raise UngueltigesEreignis("Wurf gehört zu einem anderen Leg")
            return norm
        if typ == "ergebnis":
            legs = daten.get("legs")
            ziel = einst["optionen"]["gewinn_legs"]
            if not isinstance(legs, list) or len(legs) != z["n"]:
                raise UngueltigesEreignis("Legs je Spieler fehlen")
            try:
                legs = [int(x) for x in legs]
            except (TypeError, ValueError) as err:
                raise UngueltigesEreignis("Legs müssen Zahlen sein") from err
            if legs.count(ziel) != 1 or any(x < 0 or x > ziel for x in legs):
                raise UngueltigesEreignis(f"Genau ein Spieler braucht {ziel} Legs")
            return {"legs": legs}
        if typ == "kampflos":
            sieger = daten.get("sieger")
            if not isinstance(sieger, int) or not 0 <= sieger < z["n"]:
                raise UngueltigesEreignis("Sieger fehlt")
            return {"sieger": sieger}
        raise UngueltigesEreignis(f"Unbekanntes Ereignis {typ}")

    # -- Anwenden ---------------------------------------------------------

    def _naechster(self, z):
        z["am_zug"] = (z["am_zug"] + 1) % z["n"]
        z["aufnahme"] = []
        z["aufnahme_start"] = z["rest"][z["am_zug"]]

    def _aufnahme_abschliessen(self, z, *, bust=False, checkout=False):
        am = z["am_zug"]
        summe = sum(d["wert"] for d in z["aufnahme"])
        z["darts"][am] += len(z["aufnahme"])
        if not bust:
            z["punkte"][am] += summe
        z["aufnahmen"].append(
            {
                "seite": am,
                "darts": z["aufnahme"],
                "summe": 0 if bust else summe,
                "bust": bust,
                "checkout": checkout,
                "rest": z["rest"][am],
            }
        )

    def _neues_leg(self, z, einst):
        z["vorheriges_leg"] = {"leg": z["leg"], "aufnahmen": z["aufnahmen"]}
        z["leg"] += 1
        z["beginner"] = z["leg"] % z["n"]
        z["am_zug"] = z["beginner"]
        start = einst["optionen"]["startwert"]
        z["rest"] = [start] * z["n"]
        z["aufnahmen"] = []
        z["aufnahme"] = []
        z["aufnahme_start"] = start

    def anwenden(self, einst, zustand, ereignis):
        z = zustand
        typ, d = ereignis.typ, ereignis.daten
        if typ == "wurf":
            am = z["am_zug"]
            wert = d["feld"] * d["faktor"]
            dart = {
                "id": ereignis.id,
                "feld": d["feld"],
                "faktor": d["faktor"],
                "wert": wert,
                "text": dart_text(d["feld"], d["faktor"]),
                "quelle": d.get("quelle", "dashboard"),
            }
            if "sicherheit" in d:
                dart["sicherheit"] = d["sicherheit"]
            z["aufnahme"].append(dart)
            neu = z["rest"][am] - wert
            double_out = self._double_out(einst, am)
            bust = neu < 0 or (double_out and (neu == 1 or (neu == 0 and d["faktor"] != 2)))
            if bust:
                z["rest"][am] = z["aufnahme_start"]
                self._aufnahme_abschliessen(z, bust=True)
                self._naechster(z)
            elif neu == 0:
                z["rest"][am] = 0
                z["finish"][am] = max(z["finish"][am], z["aufnahme_start"])
                self._aufnahme_abschliessen(z, checkout=True)
                z["legs"][am] += 1
                if z["legs"][am] >= einst["optionen"]["gewinn_legs"]:
                    z["beendet"] = True
                    z["sieger"] = am
                    z["rest_ende"] = list(z["rest"])
                    z["aufnahme"] = []
                else:
                    self._neues_leg(z, einst)
            else:
                z["rest"][am] = neu
                if len(z["aufnahme"]) == 3:
                    self._aufnahme_abschliessen(z)
                    self._naechster(z)
        elif typ == "aufnahme_beenden":
            while len(z["aufnahme"]) < 3:
                z["aufnahme"].append({"id": None, "feld": 0, "faktor": 0, "wert": 0, "text": "0", "quelle": "auto"})
            self._aufnahme_abschliessen(z)
            self._naechster(z)
        elif typ == "ergebnis":
            z["legs"] = list(d["legs"])
            z["beendet"] = True
            z["direkt"] = True
            z["sieger"] = z["legs"].index(max(z["legs"]))
            z["rest_ende"] = [0] * z["n"]
            z["aufnahme"] = []
        elif typ == "kampflos":
            z["legs"] = [0] * z["n"]
            z["legs"][d["sieger"]] = einst["optionen"]["gewinn_legs"]
            z["beendet"] = True
            z["kampflos"] = True
            z["sieger"] = d["sieger"]
            z["rest_ende"] = [0] * z["n"]
            z["aufnahme"] = []
        return z

    # -- Auswertung -------------------------------------------------------

    def ist_beendet(self, einst, zustand):
        return zustand["beendet"]

    @staticmethod
    def _average(z, i):
        return round(z["punkte"][i] / z["darts"][i] * 3, 2) if z["darts"][i] else 0.0

    def _platzierung(self, z) -> list[int]:
        rest = z["rest_ende"] or z["rest"]
        schluessel = [(-z["legs"][i], rest[i]) for i in range(z["n"])]
        return [1 + sum(1 for s in schluessel if s < schluessel[i]) for i in range(z["n"])]

    def ergebnis(self, einst, zustand):
        z = zustand
        platz = self._platzierung(z)
        text = ":".join(str(x) for x in z["legs"]) + " Legs" + (" (kampflos)" if z["kampflos"] else "")
        return {
            "platzierung": platz,
            "kennzahlen": [
                {
                    "legs": z["legs"][i],
                    "rest": (z["rest_ende"] or z["rest"])[i],
                    "average": self._average(z, i),
                    "darts": z["darts"][i],
                    "hoechstes_finish": z["finish"][i],
                }
                for i in range(z["n"])
            ],
            "einheiten": list(z["legs"]),
            "punkte": None,
            "text": text,
            "kampflos": z["kampflos"],
        }

    def ansicht(self, einst, zustand):
        z = zustand
        return {
            "art": "dart_x01",
            "startwert": einst["optionen"]["startwert"],
            "double_out": einst["optionen"]["double_out"],
            "ohne_double_out": [self.handicap(einst, i, "ohne_double_out") for i in range(z["n"])],
            "gewinn_legs": einst["optionen"]["gewinn_legs"],
            "leg_nr": z["leg"] + 1,
            "beginner": z["beginner"],
            "am_zug": None if z["beendet"] else z["am_zug"],
            "rest": z["rest"],
            "legs": z["legs"],
            "aufnahme": z["aufnahme"],
            "aufnahme_summe": sum(d["wert"] for d in z["aufnahme"]),
            "aufnahmen": z["aufnahmen"],
            "vorheriges_leg": z["vorheriges_leg"],
            "average": [self._average(z, i) for i in range(z["n"])],
            "darts": z["darts"],
            "hoechstes_finish": z["finish"],
            "beendet": z["beendet"],
            "sieger": z["sieger"],
            "kampflos": z["kampflos"],
            "direkt": z["direkt"],
            "platzierung": self._platzierung(z) if z["beendet"] else None,
        }

    def kurzstand(self, einst, zustand):
        z = zustand
        stand = " | ".join(f"{z['legs'][i]}/{z['rest'][i]}" for i in range(z["n"]))
        am_zug = None if z["beendet"] else einst["seiten"][z["am_zug"]]["name"]
        return {"stand": stand, "am_zug": am_zug}

    def meldungen(self, einst, alt, neu, ereignis):
        m: list[tuple[str, dict[str, Any]]] = []
        if ereignis.typ == "wurf":
            s = ereignis.daten["seite"]
            m.append(
                (
                    "punkt",
                    {
                        "seite": s,
                        "name": einst["seiten"][s]["name"],
                        "wurf": dart_text(ereignis.daten["feld"], ereignis.daten["faktor"]),
                        "rest": neu["rest"][s] if not neu["beendet"] else 0,
                    },
                )
            )
        if sum(neu["legs"]) > sum(alt["legs"]):
            s = next(i for i in range(neu["n"]) if neu["legs"][i] > alt["legs"][i])
            m.append(("leg_beendet", {"leg": alt["leg"] + 1, "sieger": s, "name": einst["seiten"][s]["name"], "finish": alt["rest"][s]}))
        return m
