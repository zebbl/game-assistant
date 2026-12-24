"""Zentrale: Stationen, laufende Spiele, Turniere, Spieler und Archiv.

Reines Python. Die Home-Assistant-Schicht reicht Befehle durch, speichert
und verteilt Änderungen.
"""

from __future__ import annotations

import random
from copy import deepcopy
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable

from .module import Registry, Spielmodul
from .spiel import Spiel, SpielFehler, neue_id
from .turnier import FORMATE, GruppenKo, Turnier, turnier_aus_dict, vorschlag

# Befehle, die die bekannte Revision mitschicken müssen
REVISION_PFLICHT = {
    "rueckgaengig",
    "wiederholen",
    "bearbeiten",
    "abschliessen",
    "spiel_abbrechen",
    "turnier_partie_starten",
    "turnier_ergebnis",
    "turnier_ko_starten",
    "turnier_zurueck",
    "turnier_abschliessen",
    "turnier_abbrechen",
}

MAX_AKTIONEN = 1000
MAX_ARCHIV_SPIELE = 5000


@dataclass
class Aenderung:
    """Mitteilung an die Home-Assistant-Schicht."""

    stationen: set[str] | None = None  # None = alle
    sofort: bool = False  # sofort speichern
    meldungen: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)  # (Station, Typ, Daten)
    archiv: bool = False


class Zentrale:
    def __init__(self, registry: Registry, *, uhr: Callable[[], float] = time.time, rng: random.Random | None = None) -> None:
        self.registry = registry
        self.uhr = uhr
        self.rng = rng or random.Random()
        self.stationen: dict[str, dict[str, Any]] = {}
        self.spiele: dict[str, Spiel] = {}
        self.turniere: dict[str, Turnier] = {}
        self.spieler: list[dict[str, Any]] = []
        self.letztes_ergebnis: dict[str, dict[str, Any]] = {}
        self.archiv_spiele: list[dict[str, Any]] = []
        self.archiv_turniere: list[dict[str, Any]] = []
        # Langzeitstatistik aus dem Archiv herausgefallener Spiele: {spieler_id: {modul: werte}}
        self.statistik_basis: dict[str, dict[str, dict[str, Any]]] = {}
        self._langzeit_cache: dict[str, dict[str, Any]] | None = None
        self.letzter_taster: dict[str, dict[str, Any]] = {}
        self._aktionen: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._beobachter: list[Callable[[Aenderung], None]] = []

    # ------------------------------------------------------------------
    # Beobachter

    def beobachten(self, fn: Callable[[Aenderung], None]) -> Callable[[], None]:
        self._beobachter.append(fn)
        return lambda: self._beobachter.remove(fn)

    def _melden(self, aenderung: Aenderung) -> None:
        if aenderung.archiv or aenderung.stationen is None:
            self._langzeit_cache = None
        for fn in list(self._beobachter):
            fn(aenderung)

    # ------------------------------------------------------------------
    # Laden und Speichern

    def stationen_setzen(self, stationen: list[dict[str, Any]]) -> None:
        self.stationen = {s["id"]: {"id": s["id"], "name": s["name"]} for s in stationen}

    def laden(self, laufend: dict[str, Any] | None, archiv: dict[str, Any] | None) -> list[str]:
        """Gespeicherten Stand laden. Liefert Warnungen."""
        warnungen: list[str] = []
        laufend = laufend or {}
        archiv = archiv or {}
        self.spieler = [{**s, "gast": bool(s.get("gast", False))} for s in laufend.get("spieler", [])]
        self.letztes_ergebnis = dict(laufend.get("letztes_ergebnis", {}))
        for st, d in (laufend.get("spiele") or {}).items():
            try:
                self.spiele[st] = Spiel.aus_dict(d, self.registry, uhr=self.uhr)
            except Exception as err:  # noqa: BLE001 - beschädigter Eintrag darf den Start nicht verhindern
                warnungen.append(f"Spiel an Station {st} nicht ladbar: {err}")
        for d in laufend.get("turniere", []):
            if d.get("format") in FORMATE:
                self.turniere[d["id"]] = turnier_aus_dict(d)
            else:
                warnungen.append(f"Unbekanntes Turnierformat {d.get('format')}")
        self.archiv_spiele = list(archiv.get("spiele", []))
        self.archiv_turniere = list(archiv.get("turniere", []))
        self.statistik_basis = dict(archiv.get("statistik_basis", {}))
        self._langzeit_cache = None
        return warnungen

    def export_laufend(self) -> dict[str, Any]:
        return {
            "spieler": self.spieler,
            "spiele": {st: s.als_dict() for st, s in self.spiele.items()},
            "turniere": [t.als_dict() for t in self.turniere.values()],
            "letztes_ergebnis": self.letztes_ergebnis,
        }

    def export_archiv(self) -> dict[str, Any]:
        return {"spiele": self.archiv_spiele, "turniere": self.archiv_turniere, "statistik_basis": self.statistik_basis}

    # ------------------------------------------------------------------
    # Hilfen

    def _station(self, d: dict[str, Any]) -> str:
        st = d.get("station")
        if st not in self.stationen:
            raise SpielFehler("unbekannt", "Unbekannte Station")
        return st

    def _spiel(self, st: str) -> Spiel:
        spiel = self.spiele.get(st)
        if spiel is None:
            raise SpielFehler("kein_spiel", "An dieser Station läuft kein Spiel")
        return spiel

    def _turnier(self, d: dict[str, Any]) -> Turnier:
        t = self.turniere.get(d.get("turnier"))
        if t is None:
            raise SpielFehler("unbekannt", "Turnier nicht gefunden")
        return t

    def turnier_der_station(self, st: str) -> Turnier | None:
        for t in self.turniere.values():
            if t.d["station"] == st:
                return t
        return None

    @staticmethod
    def _revision(d: dict[str, Any], aktuell: int) -> None:
        if "revision" in d and d["revision"] != aktuell:
            raise SpielFehler("veraltet", "Der Stand hat sich inzwischen geändert. Bitte erneut versuchen.")

    def _ist_gast_id(self, sid: str | None) -> bool:
        if not sid:
            return True
        for s in self.spieler:
            if s["id"] == sid:
                return bool(s.get("gast"))
        return True

    @staticmethod
    def _ist_gast(sp: dict[str, Any]) -> bool:
        """Gast laut Archiveintrag; Spieler ohne ID (frei eingetippt) sind immer Gäste."""
        return bool(sp.get("gast", not sp.get("id")))

    def _spieler_name(self, sid: str) -> str:
        for s in self.spieler:
            if s["id"] == sid:
                return s["name"]
        raise SpielFehler("unbekannt", "Unbekannter Spieler")

    def _seiten(self, seiten: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ergebnis = []
        gesehen: set[str] = set()
        for s in seiten:
            spieler = []
            for sp in s.get("spieler", []):
                if isinstance(sp, str):
                    sp = {"id": sp}
                if sp.get("id"):
                    if sp["id"] in gesehen:
                        raise SpielFehler("ungueltig", "Ein Spieler ist doppelt eingeteilt")
                    gesehen.add(sp["id"])
                    spieler.append({"id": sp["id"], "name": self._spieler_name(sp["id"])})
                else:
                    name = str(sp.get("name") or "").strip()
                    if not name:
                        raise SpielFehler("ungueltig", "Spielername fehlt")
                    spieler.append({"id": None, "name": name[:40]})
            ergebnis.append(
                {
                    "spieler": spieler,
                    **({"name": s["name"]} if s.get("name") else {}),
                    **({"handicap": s["handicap"]} if isinstance(s.get("handicap"), dict) else {}),
                }
            )
        return ergebnis

    # ------------------------------------------------------------------
    # Befehle

    def befehl(self, name: str, daten: dict[str, Any] | None = None, *, aktion_id: str | None = None, quelle: str = "dashboard") -> dict[str, Any]:
        """Befehl ausführen. Doppelte Aktions-IDs zählen nur einmal."""
        if aktion_id and aktion_id in self._aktionen:
            return {**self._aktionen[aktion_id], "doppelt": True}
        fn = getattr(self, f"_b_{name}", None)
        if fn is None:
            raise SpielFehler("unbekannt", f"Unbekannter Befehl {name}")
        ergebnis = fn(dict(daten or {}), quelle) or {}
        if aktion_id:
            self._aktionen[aktion_id] = ergebnis
            while len(self._aktionen) > MAX_AKTIONEN:
                self._aktionen.popitem(last=False)
        return ergebnis

    # -- Spieler --------------------------------------------------------

    def _b_spieler_anlegen(self, d, quelle):
        name = str(d.get("name") or "").strip()[:40]
        if not name:
            raise SpielFehler("ungueltig", "Name fehlt")
        if any(s["name"].lower() == name.lower() for s in self.spieler):
            raise SpielFehler("ungueltig", "Den Namen gibt es schon")
        sp = {"id": neue_id(), "name": name, "gast": bool(d.get("gast", False))}
        self.spieler.append(sp)
        self._melden(Aenderung(sofort=True))
        return {"spieler": sp}

    def _b_spieler_umbenennen(self, d, quelle):
        """Name und optional Gast-Kennzeichen ändern.

        Das Gast-Kennzeichen wirkt ab dem nächsten beendeten Spiel; bereits
        archivierte Spiele behalten den Stand von damals.
        """
        name = str(d.get("name") or "").strip()[:40]
        if not name:
            raise SpielFehler("ungueltig", "Name fehlt")
        if any(s["name"].lower() == name.lower() and s["id"] != d.get("id") for s in self.spieler):
            raise SpielFehler("ungueltig", "Den Namen gibt es schon")
        for s in self.spieler:
            if s["id"] == d.get("id"):
                s["name"] = name
                if "gast" in d:
                    s["gast"] = bool(d["gast"])
                self._melden(Aenderung(sofort=True))
                return {}
        raise SpielFehler("unbekannt", "Unbekannter Spieler")

    def _b_spieler_loeschen(self, d, quelle):
        vorher = len(self.spieler)
        self.spieler = [s for s in self.spieler if s["id"] != d.get("id")]
        if len(self.spieler) == vorher:
            raise SpielFehler("unbekannt", "Unbekannter Spieler")
        self._melden(Aenderung(sofort=True))
        return {}

    # -- Freies Spiel -----------------------------------------------------

    def _b_spiel_starten(self, d, quelle):
        st = self._station(d)
        if st in self.spiele:
            raise SpielFehler("belegt", "An dieser Station läuft bereits ein Spiel")
        if self.turnier_der_station(st):
            raise SpielFehler("belegt", "An dieser Station läuft ein Turnier")
        modul = self.registry[d.get("modul")]
        spiel = Spiel(
            modul,
            {"seiten": self._seiten(d.get("seiten") or []), "optionen": d.get("optionen") or {}},
            kontext={"station": st},
            uhr=self.uhr,
        )
        self.spiele[st] = spiel
        self.letztes_ergebnis.pop(st, None)
        self._melden(Aenderung({st}, sofort=True))
        return {"spiel": spiel.id, "revision": spiel.revision}

    def _b_ereignis(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        typ = d.get("typ")
        if typ in ("ergebnis", "kampflos"):
            self._revision(d, spiel.revision)
        e = spiel.hinzufuegen(typ, d.get("daten") or {}, quelle)
        if e is None:
            return {"ereignis": None, "revision": spiel.revision}
        meldungen = [(st, t, m) for t, m in spiel.letzte_meldungen]
        self._melden(Aenderung({st}, sofort=spiel.entschieden, meldungen=meldungen))
        return {"ereignis": e.id, "revision": spiel.revision}

    def _b_rueckgaengig(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        self._revision(d, spiel.revision)
        e = spiel.rueckgaengig()
        self._melden(Aenderung({st}))
        return {"ereignis": e.id, "revision": spiel.revision}

    def _b_wiederholen(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        self._revision(d, spiel.revision)
        e = spiel.wiederholen()
        self._melden(Aenderung({st}, sofort=spiel.entschieden))
        return {"ereignis": e.id, "revision": spiel.revision}

    def _b_bearbeiten_vorschau(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        neue = None if d.get("loeschen") else (d.get("daten") or {})
        return {"ungueltig": spiel.bearbeiten_vorschau(d.get("ereignis"), neue)}

    def _b_bearbeiten(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        self._revision(d, spiel.revision)
        neue = None if d.get("loeschen") else (d.get("daten") or {})
        entfernt = spiel.bearbeiten(d.get("ereignis"), neue, bestaetigt=bool(d.get("bestaetigt")))
        self._melden(Aenderung({st}, sofort=True))
        return {"entfernt": entfernt, "revision": spiel.revision}

    def _archiv_eintrag(self, st: str, spiel: Spiel, ergebnis: dict[str, Any]) -> dict[str, Any]:
        eintrag = {
            "id": spiel.id,
            "modul": spiel.modul.id,
            "modul_name": spiel.modul.name,
            "station": st,
            "station_name": self.stationen.get(st, {}).get("name", st),
            "start": spiel.erstellt,
            "ende": self.uhr(),
            # Gast-Kennzeichen zum Spielende festhalten
            "seiten": [
                {**s, "spieler": [{**sp, "gast": self._ist_gast_id(sp.get("id"))} for sp in s["spieler"]]}
                for s in spiel.einstellungen["seiten"]
            ],
            "optionen": {k: v for k, v in spiel.einstellungen["optionen"].items() if not isinstance(v, (dict, list))},
            "ergebnis": ergebnis,
            "handicap": any(s.get("handicap") for s in spiel.einstellungen["seiten"]),
            "turnier": spiel.kontext.get("turnier"),
            "partie": spiel.kontext.get("partie"),
            "partie_name": spiel.kontext.get("partie_name"),
        }
        if eintrag["turnier"]:
            # Korrigiertes Turnierergebnis ersetzt den alten Archiveintrag
            self.archiv_spiele = [
                a for a in self.archiv_spiele if not (a.get("turnier") == eintrag["turnier"] and a.get("partie") == eintrag["partie"])
            ]
        self.archiv_spiele.append(eintrag)
        if len(self.archiv_spiele) > MAX_ARCHIV_SPIELE:
            # Herausfallende Spiele bleiben in der Langzeitstatistik
            for alt in self.archiv_spiele[: len(self.archiv_spiele) - MAX_ARCHIV_SPIELE]:
                self._spiel_zaehlen(self.statistik_basis, alt)
            del self.archiv_spiele[: len(self.archiv_spiele) - MAX_ARCHIV_SPIELE]
        return eintrag

    def _b_abschliessen(self, d, quelle):
        """Ergebnis übernehmen: erst danach zählt es für Turnier und Archiv."""
        st = self._station(d)
        spiel = self._spiel(st)
        self._revision(d, spiel.revision)
        if not spiel.entschieden:
            raise SpielFehler("ungueltig", "Das Spiel ist noch nicht entschieden")
        ergebnis = spiel.ergebnis()
        meldungen = []
        t_id = spiel.kontext.get("turnier")
        if t_id and t_id in self.turniere:
            t = self.turniere[t_id]
            t.ergebnis_eintragen(spiel.kontext["partie"], ergebnis, spiel.id)
        eintrag = self._archiv_eintrag(st, spiel, ergebnis)
        del self.spiele[st]
        self.letztes_ergebnis[st] = eintrag
        meldungen.append((st, "spiel_beendet", self._meldung_ergebnis(eintrag)))
        self._melden(Aenderung({st}, sofort=True, meldungen=meldungen, archiv=True))
        return {"archiv": eintrag["id"]}

    @staticmethod
    def _meldung_ergebnis(eintrag: dict[str, Any]) -> dict[str, Any]:
        erg = eintrag["ergebnis"]
        sieger = [s["name"] for s, p in zip(eintrag["seiten"], erg["platzierung"]) if p == 1]
        return {
            "spiel": eintrag["modul_name"],
            "sieger": " / ".join(sieger),
            "ergebnis": erg.get("text", ""),
            "seiten": [s["name"] for s in eintrag["seiten"]],
            "turnier": eintrag.get("turnier"),
            "partie": eintrag.get("partie_name"),
        }

    def _b_spiel_abbrechen(self, d, quelle):
        st = self._station(d)
        spiel = self._spiel(st)
        self._revision(d, spiel.revision)
        t_id = spiel.kontext.get("turnier")
        if t_id and t_id in self.turniere:
            self.turniere[t_id].partie_abbrechen(spiel.kontext["partie"])
        del self.spiele[st]
        self._melden(Aenderung({st}, sofort=True))
        return {}

    def _b_letztes_ergebnis_ausblenden(self, d, quelle):
        st = self._station(d)
        self.letztes_ergebnis.pop(st, None)
        self._melden(Aenderung({st}, sofort=True))
        return {}

    # -- Turnier ------------------------------------------------------------

    def _b_turnier_vorschlag(self, d, quelle):
        return vorschlag(int(d.get("anzahl", 0)))

    def _b_turnier_anlegen(self, d, quelle):
        st = self._station(d)
        if self.turnier_der_station(st):
            raise SpielFehler("belegt", "An dieser Station läuft bereits ein Turnier")
        if st in self.spiele:
            raise SpielFehler("belegt", "An dieser Station läuft ein Spiel")
        modul: Spielmodul = self.registry[d.get("modul")]
        if not modul.min_seiten <= 2 <= modul.max_seiten or modul.min_spieler_je_seite > 1:
            raise SpielFehler("ungueltig", f"{modul.name} passt nicht zum Format Gruppen und K.-o.")
        ids = list(d.get("spieler") or [])
        spieler = [{"id": sid, "name": self._spieler_name(sid)} for sid in ids]
        roh_hc = d.get("handicap") or {}
        handicap = {sid: hc for sid in ids if (hc := modul.handicap_pruefen(roh_hc.get(sid)))}
        probe = modul.pruefe_einstellungen(
            {"seiten": [{"spieler": [{"name": "A"}]}, {"spieler": [{"name": "B"}]}], "optionen": d.get("spiel_optionen") or {}}
        )
        fmt = d.get("format", GruppenKo.format_id)
        if fmt != GruppenKo.format_id:
            raise SpielFehler("ungueltig", "Unbekanntes Turnierformat")
        t = GruppenKo.erstellen(
            modul_id=modul.id,
            spiel_optionen=probe["optionen"],
            spieler=spieler,
            optionen=d.get("optionen") or {},
            station=st,
            rng=self.rng,
            uhr=self.uhr,
            einheit=modul.einheit,
            mit_punkten=modul.mit_punkten,
        )
        if handicap:
            t.d["handicap"] = handicap
        self.turniere[t.id] = t
        self.letztes_ergebnis.pop(st, None)
        self._melden(Aenderung({st}, sofort=True))
        return {"turnier": t.id}

    @staticmethod
    def _turnier_seiten(t, modul: Spielmodul, p: dict[str, Any]) -> list[dict[str, Any]]:
        """Seiten einer Turnierpartie, mit dem Handicap der beiden Spieler."""
        hc = t.d.get("handicap") or {}
        paar = modul.handicap_paarung([hc.get(p["a"], {}), hc.get(p["b"], {})])
        return [
            {"spieler": [{"id": sid, "name": t.name(sid)}], **({"handicap": h} if h else {})}
            for sid, h in zip((p["a"], p["b"]), paar)
        ]

    def _b_turnier_partie_starten(self, d, quelle):
        t = self._turnier(d)
        self._revision(d, t.revision)
        st = t.d["station"]
        if st in self.spiele:
            raise SpielFehler("belegt", "An dieser Station läuft bereits ein Spiel")
        p = t.partie(d.get("partie"))
        if not t.spielbar(p):
            raise SpielFehler("ungueltig", "Diese Partie kann jetzt nicht gestartet werden")
        modul = self.registry[t.d["modul"]]
        optionen = {**t.d["spiel_optionen"], **(d.get("optionen") or {})}
        spiel = Spiel(
            modul,
            {
                "seiten": self._turnier_seiten(t, modul, p),
                "optionen": optionen,
            },
            kontext={"station": st, "turnier": t.id, "partie": p["id"], "partie_name": p["name"]},
            uhr=self.uhr,
        )
        t.partie_starten(p["id"], spiel.id)
        self.spiele[st] = spiel
        self.letztes_ergebnis.pop(st, None)
        self._melden(Aenderung({st}, sofort=True))
        return {"spiel": spiel.id, "revision": t.revision}

    def _b_turnier_ergebnis(self, d, quelle):
        """Ergebnis einer Partie direkt eintragen oder korrigieren (auch kampflos)."""
        t = self._turnier(d)
        self._revision(d, t.revision)
        st = t.d["station"]
        p = t.partie(d.get("partie"))
        if p["status"] == "laeuft":
            raise SpielFehler("belegt", "Die Partie läuft gerade. Dort das Ergebnis eintragen.")
        if t.ist_gesperrt(p):
            raise SpielFehler("gesperrt", "Dieses Ergebnis ist gesperrt")
        if p["a"] is None or p["b"] is None:
            raise SpielFehler("ungueltig", "Die Gegner stehen noch nicht fest")
        modul = self.registry[t.d["modul"]]
        spiel = Spiel(
            modul,
            {
                "seiten": self._turnier_seiten(t, modul, p),
                "optionen": t.d["spiel_optionen"],
            },
            kontext={"station": st, "turnier": t.id, "partie": p["id"], "partie_name": p["name"]},
            uhr=self.uhr,
        )
        typ = d.get("typ", "ergebnis")
        if typ not in ("ergebnis", "kampflos"):
            raise SpielFehler("ungueltig", "Nur Ergebnis oder kampflos")
        spiel.hinzufuegen(typ, d.get("daten") or {}, quelle)
        if not spiel.entschieden:
            raise SpielFehler("ungueltig", "Das Ergebnis entscheidet die Partie nicht")
        ergebnis = spiel.ergebnis()
        t.ergebnis_eintragen(p["id"], ergebnis, spiel.id)
        eintrag = self._archiv_eintrag(st, spiel, ergebnis)
        self._melden(
            Aenderung({st}, sofort=True, archiv=True, meldungen=[(st, "spiel_beendet", self._meldung_ergebnis(eintrag))])
        )
        return {"revision": t.revision}

    def _b_turnier_ko_starten(self, d, quelle):
        t = self._turnier(d)
        self._revision(d, t.revision)
        t.ko_starten()
        self._melden(Aenderung({t.d["station"]}, sofort=True))
        return {"revision": t.revision}

    def _b_turnier_zurueck(self, d, quelle):
        """Zurück zur Gruppenphase: verwirft die K.-o.-Runde."""
        t = self._turnier(d)
        self._revision(d, t.revision)
        if not d.get("bestaetigt"):
            raise SpielFehler("bestaetigung_noetig", "Die K.-o.-Runde wird verworfen")
        st = t.d["station"]
        spiel = self.spiele.get(st)
        if spiel and spiel.kontext.get("turnier") == t.id:
            del self.spiele[st]
        t.zurueck_zur_gruppenphase()
        # Archivierte K.-o.-Spiele dieses Turniers verwerfen
        gruppen_ids = {p["id"] for p in t.d["partien"]}
        self.archiv_spiele = [
            a for a in self.archiv_spiele if not (a.get("turnier") == t.id and a.get("partie") not in gruppen_ids)
        ]
        self._melden(Aenderung({st}, sofort=True, archiv=True))
        return {"revision": t.revision}

    def _b_turnier_abschliessen(self, d, quelle):
        t = self._turnier(d)
        self._revision(d, t.revision)
        platz = t.abschliessen()
        st = t.d["station"]
        ans = t.ansicht()
        # Ablauf für Diagramm und Siegerpodest im Archiv
        ablauf = {
            "optionen": ans["optionen"],
            "tabellen": ans["tabellen"],
            "handicap": ans.get("handicap", {}),
            "partien": [
                {
                    **{k: p.get(k) for k in ("id", "nr", "phase", "gruppe", "runde", "name", "a", "b", "name_a", "name_b", "status", "quelle_a", "quelle_b")},
                    "ergebnis": {"sieger": p["ergebnis"]["sieger"], "text": p["ergebnis"]["text"]} if p.get("ergebnis") else None,
                }
                for p in ans["partien"]
            ],
        }
        eintrag = {
            "id": t.id,
            "modul": t.d["modul"],
            "modul_name": self.registry[t.d["modul"]].name,
            "station": st,
            "start": t.d["erstellt"],
            "ende": self.uhr(),
            "spieler": t.d["spieler"],
            "optionen": t.d["optionen"],
            "platzierung": [{**p, "gast": self._ist_gast_id(p.get("spieler"))} for p in platz],
            "partien": [
                {"name": p["name"], "a": t.name(p["a"]), "b": t.name(p["b"]), "ergebnis": (p["ergebnis"] or {}).get("text")}
                for p in sorted(t.d["partien"], key=lambda x: x["nr"])
            ],
            "ablauf": ablauf,
        }
        self.archiv_turniere.append(eintrag)
        del self.turniere[t.id]
        sieger = ", ".join(p["name"] for p in platz if p["platz"] == 1)
        self._melden(
            Aenderung(
                {st},
                sofort=True,
                archiv=True,
                meldungen=[(st, "turnier_beendet", {"sieger": sieger, "platzierung": [f"{p['platz']}. {p['name']}" for p in platz]})],
            )
        )
        return {"archiv": t.id}

    def _b_turnier_abbrechen(self, d, quelle):
        t = self._turnier(d)
        self._revision(d, t.revision)
        if not d.get("bestaetigt"):
            raise SpielFehler("bestaetigung_noetig", "Das Turnier wird verworfen")
        st = t.d["station"]
        spiel = self.spiele.get(st)
        if spiel and spiel.kontext.get("turnier") == t.id:
            del self.spiele[st]
        del self.turniere[t.id]
        self._melden(Aenderung({st}, sofort=True))
        return {}

    def _b_archiv_turnier_verwerfen(self, d, quelle):
        """Partien eines abgebrochenen Turniers aus Archiv und Statistik entfernen.

        Ohne Button in der Karte, nur für Ausnahmefälle (z. B. Testturnier).
        Laufende und abgeschlossene Turniere sind ausgenommen.
        """
        t_id = d.get("turnier")
        if not t_id:
            raise SpielFehler("ungueltig", "Turnier fehlt")
        if t_id in self.turniere:
            raise SpielFehler("ungueltig", "Das Turnier läuft noch")
        if any(a.get("id") == t_id for a in self.archiv_turniere):
            raise SpielFehler("ungueltig", "Abgeschlossene Turniere bleiben im Archiv")
        bleiben = [a for a in self.archiv_spiele if a.get("turnier") != t_id]
        anzahl = len(self.archiv_spiele) - len(bleiben)
        if not anzahl:
            raise SpielFehler("unbekannt", "Keine Partien zu diesem Turnier im Archiv")
        if not d.get("bestaetigt"):
            raise SpielFehler("bestaetigung_noetig", f"{anzahl} Partien werden aus Archiv und Statistik entfernt")
        self.archiv_spiele = bleiben
        for st, e in list(self.letztes_ergebnis.items()):
            if e.get("turnier") == t_id:
                del self.letztes_ergebnis[st]
        self._melden(Aenderung(sofort=True, archiv=True))
        return {"entfernt": anzahl}

    # ------------------------------------------------------------------
    # Taster und Aktionen

    def taster(self, st: str, tischende: str, *, quelle: str = "taster", info: dict[str, Any] | None = None) -> tuple[bool, str]:
        """Kurzer Druck am Tischende. Liefert (gezählt, Grund)."""
        ergebnis = self._taster(st, tischende, quelle)
        self.letzter_taster[st] = {
            **(info or {}),
            "tischende": tischende,
            "zeit": self.uhr(),
            "gezaehlt": ergebnis[0],
            "grund": ergebnis[1],
        }
        if not ergebnis[0]:
            self._melden(Aenderung({st}))
        return ergebnis

    def taster_ignoriert(self, st: str, tischende: str, grund: str, info: dict[str, Any] | None = None) -> None:
        """Erkannten, aber nicht gezählten Druck für die Testanzeige festhalten."""
        if st not in self.stationen:
            return
        self.letzter_taster[st] = {**(info or {}), "tischende": tischende, "zeit": self.uhr(), "gezaehlt": False, "grund": grund}
        self._melden(Aenderung({st}))

    def _taster(self, st: str, tischende: str, quelle: str) -> tuple[bool, str]:
        if st not in self.stationen:
            return False, "unbekannte Station"
        spiel = self.spiele.get(st)
        if spiel is None:
            return False, "kein laufendes Spiel"
        if not spiel.modul.taster:
            return False, f"{spiel.modul.name} nutzt keine Taster"
        if spiel.entschieden:
            return False, "Spielende erreicht"
        vorlage = spiel.modul.taster_ereignis(spiel.einstellungen, spiel.zustand, tischende)
        if vorlage is None:
            return False, "ignoriert"
        typ, daten = vorlage
        self.befehl("ereignis", {"station": st, "typ": typ, "daten": daten}, quelle=quelle)
        return True, "gezählt"

    # ------------------------------------------------------------------
    # Ausgabe

    def sensor_daten(self, st: str) -> dict[str, Any]:
        spiel = self.spiele.get(st)
        if spiel is None:
            return {"zustand": "frei", "spiel": None, "seiten": None, "stand": None, "am_zug": None}
        kurz = spiel.kurz()
        return {
            "zustand": "beendet" if spiel.entschieden else "laeuft",
            "spiel": spiel.modul.name,
            "seiten": [s["name"] for s in spiel.einstellungen["seiten"]],
            "stand": kurz.get("stand"),
            "am_zug": kurz.get("am_zug"),
        }

    def module_info(self) -> list[dict[str, Any]]:
        return [m.info() for m in self.registry.alle()]

    def stand(self, st: str) -> dict[str, Any]:
        """Kompletter Stand einer Station für die Karte."""
        if st not in self.stationen:
            raise SpielFehler("unbekannt", "Unbekannte Station")
        spiel = self.spiele.get(st)
        turnier = self.turnier_der_station(st)
        return {
            "station": self.stationen[st],
            "stationen": list(self.stationen.values()),
            "spiel": spiel.ansicht() if spiel else None,
            "turnier": turnier.ansicht() if turnier else None,
            "letztes_ergebnis": self.letztes_ergebnis.get(st),
            "spieler": self.spieler,
            "module": self.module_info(),
            "taster": self.letzter_taster.get(st),
            "zeit": self.uhr(),
        }

    def archiv(self, *, modul: str | None = None, art: str = "spiele", anzahl: int = 50, start: int = 0) -> dict[str, Any]:
        quelle = self.archiv_spiele if art == "spiele" else self.archiv_turniere
        liste = [a for a in reversed(quelle) if modul is None or a.get("modul") == modul]
        return {"eintraege": liste[start : start + anzahl], "gesamt": len(liste)}

    # -- Langzeitstatistik (ohne Gäste) ----------------------------------

    @staticmethod
    def _leere_werte(name: str) -> dict[str, Any]:
        return {
            "name": name,
            "spiele": 0,
            "siege": 0,
            "turniersiege": 0,
            "darts": 0,
            "punkte": 0.0,
            "bester_average": 0.0,
            "hoechstes_finish": 0,
            "letzte": {},
        }

    def _spiel_zaehlen(self, werte: dict[str, dict[str, dict[str, Any]]], a: dict[str, Any]) -> None:
        """Ein archiviertes Spiel in die Statistik einrechnen. Gäste zählen nicht."""
        erg = a["ergebnis"]
        modul = self.registry[a["modul"]] if a["modul"] in self.registry else None
        extra = [k for k, _ in modul.statistik_werte] if modul else []
        for seite, platz, kz in zip(a["seiten"], erg["platzierung"], erg["kennzahlen"]):
            for sp in seite["spieler"]:
                if self._ist_gast(sp):
                    continue
                z = werte.setdefault(sp["id"], {}).setdefault(a["modul"], self._leere_werte(sp["name"]))
                z["name"] = sp["name"]
                z["spiele"] += 1
                if platz == 1:
                    z["siege"] += 1
                if "average" in kz and kz.get("darts"):
                    z["darts"] += kz["darts"]
                    z["punkte"] += kz["average"] * kz["darts"] / 3
                    z["bester_average"] = max(z["bester_average"], kz["average"])
                    z["hoechstes_finish"] = max(z["hoechstes_finish"], kz.get("hoechstes_finish", 0))
                for k in extra:
                    if kz.get(k) is not None and not erg.get("kampflos"):
                        z["letzte"][k] = [a["id"], kz[k]]

    def langzeit(self) -> dict[str, dict[str, dict[str, Any]]]:
        """Statistik je Spieler-ID und Modul aus Basis und Archiv (zwischengespeichert)."""
        if self._langzeit_cache is not None:
            return self._langzeit_cache
        werte = deepcopy(self.statistik_basis)
        for a in self.archiv_spiele:
            self._spiel_zaehlen(werte, a)
        for t in self.archiv_turniere:
            for p in t["platzierung"]:
                if p["platz"] == 1 and not p.get("gast", not p.get("spieler")):
                    z = werte.setdefault(p["spieler"], {}).setdefault(t["modul"], self._leere_werte(p["name"]))
                    z["turniersiege"] += 1
        # Aktuelle Namen bevorzugen
        for sp in self.spieler:
            for z in werte.get(sp["id"], {}).values():
                z["name"] = sp["name"]
        self._langzeit_cache = werte
        return werte

    def statistik_spieler(self) -> dict[str, dict[str, Any]]:
        """Werte für die Spieler-Sensoren: aktuelle Spieler ohne Gast-Kennzeichen, je Modul."""
        lz = self.langzeit()
        ergebnis: dict[str, dict[str, Any]] = {}
        for sp in self.spieler:
            if sp.get("gast"):
                continue
            module = {}
            for m in self.registry.alle():
                z = lz.get(sp["id"], {}).get(m.id) or self._leere_werte(sp["name"])
                module[m.id] = {
                    "spiele": z["spiele"],
                    "siege": z["siege"],
                    "turniersiege": z["turniersiege"],
                    "letzte": dict(z["letzte"]),
                }
            ergebnis[sp["id"]] = {"name": sp["name"], "module": module}
        return ergebnis

    def bestenliste(self, modul: str) -> list[dict[str, Any]]:
        """Bestenliste je Spiel aus der Langzeitstatistik, ohne Gäste."""
        liste = []
        for module in self.langzeit().values():
            z = module.get(modul)
            if not z or not (z["spiele"] or z["turniersiege"]):
                continue
            zeile = {k: v for k, v in z.items() if k not in ("punkte", "letzte")}
            zeile["quote"] = round(z["siege"] / z["spiele"] * 100) if z["spiele"] else 0
            zeile["average"] = round(z["punkte"] / z["darts"] * 3, 2) if z["darts"] else None
            liste.append(zeile)
        liste.sort(key=lambda z: (-z["turniersiege"], -z["siege"], -z["quote"], z["name"].lower()))
        return liste
