"""Turniere: austauschbare Formate. Version 1 enthält „Gruppen und K.-o.“."""

from __future__ import annotations

import itertools
import random
import time
from typing import Any

from .spiel import SpielFehler, neue_id

KO_NAMEN = {0: "ohne K.-o.", 2: "Finale", 4: "Halbfinale", 8: "Viertelfinale"}


def vorschlag(anzahl: int) -> dict[str, Any]:
    """Vorschlag für Gruppen und K.-o.-Runde je nach Spielerzahl."""
    if anzahl <= 6:
        return {"gruppen": 1, "ko": 2, "platz3": False}
    if anzahl <= 8:
        return {"gruppen": 2, "ko": 4, "platz3": False}
    return {"gruppen": 3, "ko": 4, "platz3": False}


def rundenplan(spieler: list[str]) -> list[list[tuple[str, str]]]:
    """Jeder gegen jeden nach dem Kreisverfahren, Runde für Runde."""
    liste: list[str | None] = list(spieler)
    if len(liste) % 2:
        liste.append(None)
    m = len(liste)
    runden = []
    for _ in range(m - 1):
        paare = []
        for i in range(m // 2):
            a, b = liste[i], liste[m - 1 - i]
            if a is not None and b is not None:
                paare.append((a, b))
        runden.append(paare)
        liste = [liste[0], liste[-1], *liste[1:-1]]
    return runden


def reihenfolge(partien: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Spielreihenfolge für einen Spielort: möglichst lange Pausen je Spieler.

    Zuerst wird mit Rücksprung eine Folge ohne zwei Spiele eines Spielers
    hintereinander gesucht (Kandidaten nach längster Pause sortiert). Gibt es
    keine (z. B. bei 3 oder 4 Spielern), entscheidet die gierige Auswahl.
    """
    ohne_doppel = _reihenfolge_suche(partien)
    if ohne_doppel is not None:
        return ohne_doppel
    return _reihenfolge_gierig(partien)


def _reihenfolge_suche(partien: list[dict[str, Any]], max_schritte: int = 20000) -> list[dict[str, Any]] | None:
    n = len(partien)
    benutzt = [False] * n
    folge: list[int] = []
    zuletzt: dict[str, int] = {}
    schritte = 0

    def suche() -> bool:
        nonlocal schritte
        if len(folge) == n:
            return True
        schritte += 1
        if schritte > max_schritte:
            return False
        t = len(folge)
        vorher = partien[folge[-1]] if folge else None
        kandidaten = []
        for i, p in enumerate(partien):
            if benutzt[i]:
                continue
            if vorher and {p["a"], p["b"]} & {vorher["a"], vorher["b"]}:
                continue
            ga = t - zuletzt.get(p["a"], -100)
            gb = t - zuletzt.get(p["b"], -100)
            kandidaten.append(((-min(ga, gb), -min(ga + gb, 200), p["runde"], i), i))
        kandidaten.sort()
        for _, i in kandidaten:
            p = partien[i]
            alt = (zuletzt.get(p["a"]), zuletzt.get(p["b"]))
            benutzt[i] = True
            folge.append(i)
            zuletzt[p["a"]] = zuletzt[p["b"]] = t
            if suche():
                return True
            folge.pop()
            benutzt[i] = False
            for sid, wert in zip((p["a"], p["b"]), alt):
                if wert is None:
                    zuletzt.pop(sid, None)
                else:
                    zuletzt[sid] = wert
        return False

    return [partien[i] for i in folge] if suche() else None


def _reihenfolge_gierig(partien: list[dict[str, Any]]) -> list[dict[str, Any]]:
    offen = list(partien)
    zuletzt: dict[str, int] = {}
    ergebnis = []
    t = 0
    while offen:
        def wert(p: dict[str, Any]) -> tuple:
            ga = t - zuletzt.get(p["a"], -100)
            gb = t - zuletzt.get(p["b"], -100)
            return (min(ga, gb), min(ga + gb, 200), -p["runde"], -offen.index(p))

        beste = max(offen, key=wert)
        offen.remove(beste)
        zuletzt[beste["a"]] = t
        zuletzt[beste["b"]] = t
        ergebnis.append(beste)
        t += 1
    return ergebnis


class Turnier:
    """Basis eines Turnierformats."""

    format_id = ""
    format_name = ""

    def __init__(self, daten: dict[str, Any]) -> None:
        self.d = daten

    @property
    def id(self) -> str:
        return self.d["id"]

    @property
    def revision(self) -> int:
        return self.d["revision"]

    def als_dict(self) -> dict[str, Any]:
        return self.d

    def partie(self, partie_id: str) -> dict[str, Any]:
        for p in self.d["partien"]:
            if p["id"] == partie_id:
                return p
        raise SpielFehler("unbekannt", "Partie nicht gefunden")

    def name(self, spieler_id: str | None) -> str:
        if spieler_id is None:
            return "?"
        for s in self.d["spieler"]:
            if s["id"] == spieler_id:
                return s["name"]
        return "?"

    def _geaendert(self) -> None:
        self.d["revision"] += 1


class GruppenKo(Turnier):
    """Gruppenphase jeder gegen jeden, danach K.-o.-Runde."""

    format_id = "gruppen_ko"
    format_name = "Gruppen und K.-o."

    # ------------------------------------------------------------------
    # Anlegen

    @classmethod
    def pruefe_optionen(cls, anzahl: int, optionen: dict[str, Any]) -> dict[str, Any]:
        if not 3 <= anzahl <= 12:
            raise SpielFehler("ungueltig", "3 bis 12 Spieler erlaubt")
        g = int(optionen.get("gruppen", 1))
        ko = int(optionen.get("ko", 2))
        platz3 = bool(optionen.get("platz3", False))
        if not 1 <= g <= 4 or anzahl < 3 * g:
            raise SpielFehler("ungueltig", "1 bis 4 Gruppen mit mindestens 3 Spielern je Gruppe")
        if ko not in KO_NAMEN:
            raise SpielFehler("ungueltig", "K.-o. ab Finale, Halbfinale oder Viertelfinale")
        if ko == 0 and g != 1:
            raise SpielFehler("ungueltig", "Ohne K.-o.-Runde nur mit einer Gruppe")
        if ko and (ko > anzahl or ko < g):
            raise SpielFehler("ungueltig", "K.-o.-Größe passt nicht zu Spieler- und Gruppenzahl")
        if ko < 4:
            platz3 = False
        return {"gruppen": g, "ko": ko, "platz3": platz3}

    @classmethod
    def erstellen(
        cls,
        *,
        modul_id: str,
        spiel_optionen: dict[str, Any],
        spieler: list[dict[str, str]],
        optionen: dict[str, Any],
        station: str,
        rng: random.Random | None = None,
        uhr=time.time,
        einheit: str = "Sätze",
        mit_punkten: bool = True,
    ) -> GruppenKo:
        rng = rng or random.Random()
        ids = [s["id"] for s in spieler]
        if len(set(ids)) != len(ids):
            raise SpielFehler("ungueltig", "Spieler doppelt ausgewählt")
        opt = cls.pruefe_optionen(len(spieler), optionen)
        gemischt = list(ids)
        rng.shuffle(gemischt)
        g = opt["gruppen"]
        groessen = [len(ids) // g + (1 if i < len(ids) % g else 0) for i in range(g)]
        gruppen = []
        pos = 0
        for gr in groessen:
            gruppen.append(gemischt[pos : pos + gr])
            pos += gr
        partien = []
        for gi, gruppe in enumerate(gruppen):
            for ri, runde in enumerate(rundenplan(gruppe)):
                for a, b in runde:
                    partien.append({"a": a, "b": b, "gruppe": gi, "runde": ri + 1})
        geordnet = reihenfolge(partien)
        liste = []
        for nr, p in enumerate(geordnet, 1):
            liste.append(
                {
                    "id": neue_id(),
                    "nr": nr,
                    "phase": "gruppe",
                    "gruppe": p["gruppe"],
                    "runde": p["runde"],
                    "name": f"Gruppe {chr(65 + p['gruppe'])}",
                    "a": p["a"],
                    "b": p["b"],
                    "quelle_a": None,
                    "quelle_b": None,
                    "status": "offen",
                    "ergebnis": None,
                    "spiel_id": None,
                }
            )
        daten = {
            "id": neue_id(),
            "format": cls.format_id,
            "modul": modul_id,
            "spiel_optionen": dict(spiel_optionen),
            "spieler": [{"id": s["id"], "name": s["name"]} for s in spieler],
            "los": gemischt,
            "optionen": opt,
            "station": station,
            "gruppen": gruppen,
            "partien": liste,
            "ko_gestartet": False,
            "abgeschlossen": False,
            "erstellt": uhr(),
            "revision": 0,
            "einheit": einheit,
            "mit_punkten": mit_punkten,
        }
        return cls(daten)

    # ------------------------------------------------------------------
    # Tabellen und Setzliste

    def _gruppenpartien(self, gruppe: int | None = None) -> list[dict[str, Any]]:
        return [p for p in self.d["partien"] if p["phase"] == "gruppe" and (gruppe is None or p["gruppe"] == gruppe)]

    def _ko_partien(self) -> list[dict[str, Any]]:
        return [p for p in self.d["partien"] if p["phase"] == "ko"]

    @staticmethod
    def _bilanz(spieler: list[str], partien: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        b = {s: {"spiele": 0, "siege": 0, "niederlagen": 0, "e_plus": 0, "e_minus": 0, "p_plus": 0, "p_minus": 0} for s in spieler}
        for p in partien:
            e = p["ergebnis"]
            if p["status"] != "beendet" or e is None or p["a"] not in b or p["b"] not in b:
                continue
            for seite, sid in ((0, p["a"]), (1, p["b"])):
                r = b[sid]
                r["spiele"] += 1
                sieger = 0 if e["sieger"] == "a" else 1
                if seite == sieger:
                    r["siege"] += 1
                else:
                    r["niederlagen"] += 1
                r["e_plus"] += e["einheiten"][seite]
                r["e_minus"] += e["einheiten"][1 - seite]
                if e.get("punkte"):
                    r["p_plus"] += e["punkte"][seite]
                    r["p_minus"] += e["punkte"][1 - seite]
        return b

    def tabelle(self, gruppe: int) -> list[dict[str, Any]]:
        """Tabelle einer Gruppe, sortiert nach den Turnierregeln."""
        spieler = self.d["gruppen"][gruppe]
        partien = self._gruppenpartien(gruppe)
        gesamt = self._bilanz(spieler, partien)
        mit_punkten = self.d.get("mit_punkten", True)
        los = {sid: i for i, sid in enumerate(self.d["los"])}
        nach_siegen: dict[int, list[str]] = {}
        for sid in spieler:
            nach_siegen.setdefault(gesamt[sid]["siege"], []).append(sid)
        reihen: list[str] = []
        for siege in sorted(nach_siegen, reverse=True):
            gleich = nach_siegen[siege]
            if len(gleich) > 1:
                direkt = self._bilanz(gleich, partien)

                def schluessel(sid: str) -> tuple:
                    dv, ge = direkt[sid], gesamt[sid]
                    k = [-dv["siege"], -(dv["e_plus"] - dv["e_minus"])]
                    if mit_punkten:
                        k.append(-(dv["p_plus"] - dv["p_minus"]))
                    k.append(-(ge["e_plus"] - ge["e_minus"]))
                    if mit_punkten:
                        k.append(-(ge["p_plus"] - ge["p_minus"]))
                    k.append(los[sid])
                    return tuple(k)

                gleich = sorted(gleich, key=schluessel)
            reihen.extend(gleich)
        tabelle = []
        for platz, sid in enumerate(reihen, 1):
            r = gesamt[sid]
            tabelle.append(
                {
                    "platz": platz,
                    "spieler": sid,
                    "name": self.name(sid),
                    **r,
                    "e_diff": r["e_plus"] - r["e_minus"],
                    "p_diff": r["p_plus"] - r["p_minus"],
                }
            )
        return tabelle

    def _setz_schluessel(self, zeile: dict[str, Any], gruppe: int) -> tuple:
        spiele = max(zeile["spiele"], 1)
        k = [zeile["platz"], -zeile["siege"] / spiele, -zeile["e_diff"] / spiele]
        if self.d.get("mit_punkten", True):
            k.append(-zeile["p_diff"] / spiele)
        k.append(self.d["los"].index(zeile["spieler"]))
        return tuple(k)

    def setzliste(self) -> list[dict[str, Any]]:
        """Alle Spieler nach Gruppenplatz, Siegquote und Differenzen je Spiel."""
        alle = []
        for gi in range(len(self.d["gruppen"])):
            for z in self.tabelle(gi):
                alle.append({**z, "gruppe": gi, "schluessel": self._setz_schluessel(z, gi)})
        alle.sort(key=lambda z: z["schluessel"])
        return alle

    # ------------------------------------------------------------------
    # K.-o.-Runde

    @staticmethod
    def _paarungen(setz: list[dict[str, Any]], k: int) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        """Erste K.-o.-Runde; gleiche Gruppe möglichst vermeiden."""
        standard = {2: [(1, 2)], 4: [(1, 4), (2, 3)], 8: [(1, 8), (4, 5), (2, 7), (3, 6)]}[k]
        obere = [a for a, _ in standard]
        untere = [b for _, b in standard]
        beste = None
        for perm in itertools.permutations(untere):
            konflikte = sum(1 for o, u in zip(obere, perm) if setz[o - 1]["gruppe"] == setz[u - 1]["gruppe"])
            abweichung = sum(abs(a - b) for a, b in zip(perm, untere))
            wert = (konflikte, abweichung)
            if beste is None or wert < beste[0]:
                beste = (wert, perm)
        return [(setz[o - 1], setz[u - 1]) for o, u in zip(obere, beste[1])]

    def qualifizierte(self) -> list[dict[str, Any]]:
        """Die K Spieler für die K.-o.-Runde in Setzreihenfolge."""
        k = self.d["optionen"]["ko"]
        setz = self.setzliste()
        auswahl: list[dict[str, Any]] = []
        platz = 1
        while len(auswahl) < k:
            ebene = [z for z in setz if z["platz"] == platz]
            frei = k - len(auswahl)
            auswahl.extend(ebene[:frei])
            platz += 1
        auswahl.sort(key=lambda z: z["schluessel"])
        return auswahl

    def ko_starten(self) -> None:
        if self.d["ko_gestartet"]:
            raise SpielFehler("ungueltig", "K.-o.-Runde läuft bereits")
        k = self.d["optionen"]["ko"]
        if not k:
            raise SpielFehler("ungueltig", "Dieses Turnier hat keine K.-o.-Runde")
        if any(p["status"] != "beendet" for p in self._gruppenpartien()):
            raise SpielFehler("ungueltig", "Erst alle Gruppenspiele beenden")
        setz = self.qualifizierte()
        paare = self._paarungen(setz, k)
        nr = len(self.d["partien"])
        neu: list[dict[str, Any]] = []

        def partie(runde: str, name: str, a=None, b=None, qa=None, qb=None) -> dict[str, Any]:
            nonlocal nr
            nr += 1
            p = {
                "id": neue_id(),
                "nr": nr,
                "phase": "ko",
                "gruppe": None,
                "runde": runde,
                "name": name,
                "a": a,
                "b": b,
                "quelle_a": qa,
                "quelle_b": qb,
                "status": "offen",
                "ergebnis": None,
                "spiel_id": None,
            }
            neu.append(p)
            return p

        def sieger(p):
            return {"typ": "sieger", "partie": p["id"]}

        def verlierer(p):
            return {"typ": "verlierer", "partie": p["id"]}

        if k == 2:
            a, b = paare[0]
            partie("F", "Finale", a["spieler"], b["spieler"])
        elif k == 4:
            h1 = partie("HF", "Halbfinale 1", paare[0][0]["spieler"], paare[0][1]["spieler"])
            h2 = partie("HF", "Halbfinale 2", paare[1][0]["spieler"], paare[1][1]["spieler"])
            if self.d["optionen"]["platz3"]:
                partie("P3", "Spiel um Platz 3", qa=verlierer(h1), qb=verlierer(h2))
            partie("F", "Finale", qa=sieger(h1), qb=sieger(h2))
        else:
            vf = [partie("VF", f"Viertelfinale {i + 1}", a["spieler"], b["spieler"]) for i, (a, b) in enumerate(paare)]
            h1 = partie("HF", "Halbfinale 1", qa=sieger(vf[0]), qb=sieger(vf[1]))
            h2 = partie("HF", "Halbfinale 2", qa=sieger(vf[2]), qb=sieger(vf[3]))
            if self.d["optionen"]["platz3"]:
                partie("P3", "Spiel um Platz 3", qa=verlierer(h1), qb=verlierer(h2))
            partie("F", "Finale", qa=sieger(h1), qb=sieger(h2))
        self.d["partien"].extend(neu)
        self.d["ko_gestartet"] = True
        self._geaendert()

    def zurueck_zur_gruppenphase(self) -> None:
        if not self.d["ko_gestartet"]:
            raise SpielFehler("ungueltig", "Die Gruppenphase läuft noch")
        self.d["partien"] = self._gruppenpartien()
        self.d["ko_gestartet"] = False
        self.d["abgeschlossen"] = False
        self._geaendert()

    def _abhaengige(self, partie_id: str) -> list[dict[str, Any]]:
        return [
            p
            for p in self.d["partien"]
            if (p["quelle_a"] or {}).get("partie") == partie_id or (p["quelle_b"] or {}).get("partie") == partie_id
        ]

    def _weitergeben(self, quelle: dict[str, Any]) -> None:
        """Sieger und Verlierer einer K.-o.-Partie an Folgepartien geben."""
        for p in self._abhaengige(quelle["id"]):
            for feld, q in (("a", p["quelle_a"]), ("b", p["quelle_b"])):
                if not q or q["partie"] != quelle["id"]:
                    continue
                e = quelle["ergebnis"]
                if e is None:
                    p[feld] = None
                    continue
                sieger = quelle["a"] if e["sieger"] == "a" else quelle["b"]
                verlierer = quelle["b"] if e["sieger"] == "a" else quelle["a"]
                p[feld] = sieger if q["typ"] == "sieger" else verlierer

    # ------------------------------------------------------------------
    # Partien

    def ist_gesperrt(self, p: dict[str, Any]) -> bool:
        """Darf das Ergebnis dieser Partie noch geändert werden?"""
        if p["phase"] == "gruppe":
            return self.d["ko_gestartet"]
        return any(f["status"] != "offen" for f in self._abhaengige(p["id"]))

    def spielbar(self, p: dict[str, Any]) -> bool:
        if p["status"] != "offen" or p["a"] is None or p["b"] is None:
            return False
        if p["phase"] == "gruppe":
            return not self.d["ko_gestartet"]
        return True

    def partie_starten(self, partie_id: str, spiel_id: str) -> dict[str, Any]:
        p = self.partie(partie_id)
        if not self.spielbar(p):
            raise SpielFehler("ungueltig", "Diese Partie kann jetzt nicht gestartet werden")
        if any(x["status"] == "laeuft" for x in self.d["partien"]):
            raise SpielFehler("belegt", "Es läuft bereits eine Partie")
        p["status"] = "laeuft"
        p["spiel_id"] = spiel_id
        self._geaendert()
        return p

    def partie_abbrechen(self, partie_id: str) -> None:
        p = self.partie(partie_id)
        if p["status"] == "laeuft":
            p["status"] = "offen" if p["ergebnis"] is None else "beendet"
            p["spiel_id"] = None
            self._geaendert()

    def ergebnis_eintragen(self, partie_id: str, ergebnis: dict[str, Any], spiel_id: str | None = None) -> None:
        """Modul-Ergebnis (Seite 0 = a, Seite 1 = b) übernehmen."""
        p = self.partie(partie_id)
        if p["a"] is None or p["b"] is None:
            raise SpielFehler("ungueltig", "Die Gegner stehen noch nicht fest")
        if self.ist_gesperrt(p):
            raise SpielFehler("gesperrt", "Dieses Ergebnis ist gesperrt")
        if self.d["abgeschlossen"]:
            raise SpielFehler("gesperrt", "Das Turnier ist abgeschlossen")
        p["ergebnis"] = {
            "sieger": "a" if ergebnis["platzierung"][0] < ergebnis["platzierung"][1] else "b",
            "einheiten": list(ergebnis["einheiten"]),
            "punkte": list(ergebnis["punkte"]) if ergebnis.get("punkte") else None,
            "saetze": ergebnis.get("saetze"),
            "text": ergebnis.get("text", ""),
            "kampflos": bool(ergebnis.get("kampflos")),
        }
        p["status"] = "beendet"
        p["spiel_id"] = spiel_id
        if p["phase"] == "ko":
            self._weitergeben(p)
        self._geaendert()

    # ------------------------------------------------------------------
    # Stand

    def fertig(self) -> bool:
        if self.d["optionen"]["ko"] == 0:
            return all(p["status"] == "beendet" for p in self._gruppenpartien())
        return self.d["ko_gestartet"] and all(p["status"] == "beendet" for p in self._ko_partien())

    def phase(self) -> str:
        if self.d["abgeschlossen"]:
            return "abgeschlossen"
        if self.fertig():
            return "fertig"
        return "ko" if self.d["ko_gestartet"] else "gruppen"

    def abschliessen(self) -> list[dict[str, Any]]:
        if not self.fertig():
            raise SpielFehler("ungueltig", "Es sind noch Partien offen")
        self.d["abgeschlossen"] = True
        self._geaendert()
        return self.platzierung()

    def naechste(self) -> dict[str, Any] | None:
        for p in sorted(self.d["partien"], key=lambda x: x["nr"]):
            if p["status"] == "laeuft":
                return p
        for p in sorted(self.d["partien"], key=lambda x: x["nr"]):
            if self.spielbar(p):
                return p
        return None

    def platzierung(self) -> list[dict[str, Any]]:
        """Endplatzierung (gleiche Plätze möglich)."""
        k = self.d["optionen"]["ko"]
        if k == 0:
            return [{"platz": z["platz"], "spieler": z["spieler"], "name": z["name"]} for z in self.tabelle(0)]
        ergebnis: list[tuple[int, str]] = []
        vergeben: set[str] = set()

        def eintragen(platz: int, sid: str | None) -> None:
            if sid and sid not in vergeben:
                ergebnis.append((platz, sid))
                vergeben.add(sid)

        def sv(p):
            e = p["ergebnis"]
            if not e:
                return None, None
            return (p["a"], p["b"]) if e["sieger"] == "a" else (p["b"], p["a"])

        ko = self._ko_partien()
        finale = next((p for p in ko if p["runde"] == "F"), None)
        if finale:
            s, v = sv(finale)
            eintragen(1, s)
            eintragen(2, v)
        p3 = next((p for p in ko if p["runde"] == "P3"), None)
        if p3:
            s, v = sv(p3)
            eintragen(3, s)
            eintragen(4, v)
        for p in ko:
            if p["runde"] == "HF":
                eintragen(3, sv(p)[1])
        for p in ko:
            if p["runde"] == "VF":
                eintragen(5, sv(p)[1])
        platz = len(ergebnis) + 1
        for z in self.setzliste():
            if z["spieler"] not in vergeben:
                eintragen(platz, z["spieler"])
                platz += 1
        ergebnis.sort(key=lambda x: x[0])
        return [{"platz": pl, "spieler": sid, "name": self.name(sid)} for pl, sid in ergebnis]

    def ansicht(self) -> dict[str, Any]:
        naechste = self.naechste()
        partien = []
        for p in sorted(self.d["partien"], key=lambda x: x["nr"]):
            partien.append(
                {
                    **p,
                    "name_a": self.name(p["a"]) if p["a"] else None,
                    "name_b": self.name(p["b"]) if p["b"] else None,
                    "spielbar": self.spielbar(p),
                    "gesperrt": self.ist_gesperrt(p),
                }
            )
        return {
            "id": self.id,
            "format": self.format_id,
            "format_name": self.format_name,
            "modul": self.d["modul"],
            "spiel_optionen": self.d["spiel_optionen"],
            "optionen": self.d["optionen"],
            "ko_name": KO_NAMEN[self.d["optionen"]["ko"]],
            "einheit": self.d.get("einheit", "Sätze"),
            "mit_punkten": self.d.get("mit_punkten", True),
            "station": self.d["station"],
            "spieler": self.d["spieler"],
            "handicap": self.d.get("handicap", {}),
            "gruppen": self.d["gruppen"],
            "tabellen": [self.tabelle(i) for i in range(len(self.d["gruppen"]))],
            "partien": partien,
            "ko_gestartet": self.d["ko_gestartet"],
            "phase": self.phase(),
            "naechste": naechste["id"] if naechste else None,
            "ko_startbar": (
                not self.d["ko_gestartet"]
                and self.d["optionen"]["ko"] > 0
                and all(p["status"] == "beendet" for p in self._gruppenpartien())
            ),
            "platzierung": self.platzierung() if self.fertig() else None,
            "revision": self.d["revision"],
            "erstellt": self.d["erstellt"],
        }


FORMATE: dict[str, type[Turnier]] = {GruppenKo.format_id: GruppenKo}


def turnier_aus_dict(d: dict[str, Any]) -> Turnier:
    return FORMATE[d["format"]](d)
