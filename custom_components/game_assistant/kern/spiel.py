"""Ereignisprotokoll eines Spiels mit Rückgängig, Wiederholen und Bearbeiten.

Der Stand wird nie direkt verändert, sondern immer aus Einstellungen und der
geordneten Ereignisliste berechnet. Das Spielmodul liefert Prüfung und
Anwendung eines einzelnen Ereignisses.
"""

from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .module import Spielmodul


class SpielFehler(Exception):
    """Fachlicher Fehler mit Code für die Oberfläche."""

    def __init__(self, code: str, text: str, daten: Any = None) -> None:
        super().__init__(text)
        self.code = code
        self.text = text
        self.daten = daten


class UngueltigesEreignis(SpielFehler):
    """Ein Ereignis passt nicht zum aktuellen Stand."""

    def __init__(self, text: str) -> None:
        super().__init__("ungueltig", text)


class OhneWirkung(Exception):
    """Das Ereignis ist zulässig, ändert aber nichts und wird nicht gespeichert."""


def neue_id() -> str:
    """Kurze, eindeutige ID."""
    return uuid.uuid4().hex[:12]


@dataclass
class Ereignis:
    """Ein Eintrag im Ereignisprotokoll."""

    id: str
    zeit: float
    quelle: str
    typ: str
    daten: dict[str, Any] = field(default_factory=dict)

    def als_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "zeit": self.zeit,
            "quelle": self.quelle,
            "typ": self.typ,
            "daten": self.daten,
        }

    @classmethod
    def aus_dict(cls, d: dict[str, Any]) -> Ereignis:
        return cls(d["id"], d["zeit"], d.get("quelle", "?"), d["typ"], dict(d.get("daten") or {}))


class Spiel:
    """Ein Spiel: Einstellungen plus Ereignisprotokoll."""

    def __init__(
        self,
        modul: Spielmodul,
        einstellungen: dict[str, Any],
        *,
        spiel_id: str | None = None,
        erstellt: float | None = None,
        kontext: dict[str, Any] | None = None,
        uhr=time.time,
    ) -> None:
        self.modul = modul
        self.einstellungen = modul.pruefe_einstellungen(einstellungen)
        self.id = spiel_id or neue_id()
        self.uhr = uhr
        self.erstellt = erstellt if erstellt is not None else uhr()
        self.kontext: dict[str, Any] = dict(kontext or {})
        self.ereignisse: list[Ereignis] = []
        self.wiederholbar: list[Ereignis] = []
        self.revision = 0
        self.letzte_meldungen: list[tuple[str, dict[str, Any]]] = []
        self._zustand = modul.startzustand(self.einstellungen)

    # ------------------------------------------------------------------
    # Berechnung

    def _berechne(self, ereignisse: list[Ereignis]) -> tuple[Any, list[Ereignis], list[tuple[Ereignis, str]]]:
        """Stand aus einer Ereignisliste neu berechnen.

        Liefert Zustand, gültige Ereignisse und ungültige Ereignisse mit Grund.
        """
        zustand = self.modul.startzustand(self.einstellungen)
        gueltig: list[Ereignis] = []
        ungueltig: list[tuple[Ereignis, str]] = []
        for e in ereignisse:
            try:
                daten = self.modul.pruefe(self.einstellungen, zustand, e.typ, e.daten)
            except UngueltigesEreignis as err:
                ungueltig.append((e, err.text))
                continue
            except OhneWirkung:
                ungueltig.append((e, "ohne Wirkung"))
                continue
            neu = Ereignis(e.id, e.zeit, e.quelle, e.typ, daten)
            zustand = self.modul.anwenden(self.einstellungen, zustand, neu)
            gueltig.append(neu)
        return zustand, gueltig, ungueltig

    @property
    def zustand(self) -> Any:
        return self._zustand

    @property
    def entschieden(self) -> bool:
        """Spielende nach den Regeln erreicht (Ergebnis noch nicht übernommen)."""
        return self.modul.ist_beendet(self.einstellungen, self._zustand)

    # ------------------------------------------------------------------
    # Änderungen

    def hinzufuegen(
        self, typ: str, daten: dict[str, Any] | None = None, quelle: str = "dashboard", zeit: float | None = None
    ) -> Ereignis | None:
        """Neues Ereignis anhängen. None, wenn es ohne Wirkung bleibt."""
        try:
            geprueft = self.modul.pruefe(self.einstellungen, self._zustand, typ, dict(daten or {}))
        except OhneWirkung:
            return None
        e = Ereignis(neue_id(), zeit if zeit is not None else self.uhr(), quelle, typ, geprueft)
        alt = copy.deepcopy(self._zustand)
        self._zustand = self.modul.anwenden(self.einstellungen, self._zustand, e)
        self.letzte_meldungen = self.modul.meldungen(self.einstellungen, alt, self._zustand, e)
        self.ereignisse.append(e)
        self.wiederholbar.clear()
        self.revision += 1
        return e

    def rueckgaengig(self) -> Ereignis:
        """Letztes Ereignis entfernen."""
        if not self.ereignisse:
            raise SpielFehler("leer", "Nichts zum Rückgängigmachen")
        e = self.ereignisse.pop()
        self.wiederholbar.append(e)
        self._zustand, self.ereignisse, _ = self._berechne(self.ereignisse)
        self.revision += 1
        return e

    def wiederholen(self) -> Ereignis:
        """Zuletzt rückgängig gemachtes Ereignis wieder anhängen."""
        if not self.wiederholbar:
            raise SpielFehler("leer", "Nichts zum Wiederholen")
        e = self.wiederholbar[-1]
        try:
            daten = self.modul.pruefe(self.einstellungen, self._zustand, e.typ, e.daten)
        except (UngueltigesEreignis, OhneWirkung) as err:
            self.wiederholbar.clear()
            raise SpielFehler("ungueltig", "Wiederholen nicht mehr möglich") from err
        self.wiederholbar.pop()
        e = Ereignis(e.id, e.zeit, e.quelle, e.typ, daten)
        self._zustand = self.modul.anwenden(self.einstellungen, self._zustand, e)
        self.ereignisse.append(e)
        self.revision += 1
        return e

    def _bearbeitete_liste(self, ereignis_id: str, neue_daten: dict[str, Any] | None) -> list[Ereignis]:
        liste: list[Ereignis] = []
        gefunden = False
        for e in self.ereignisse:
            if e.id == ereignis_id:
                gefunden = True
                if neue_daten is None:
                    continue
                # Neue Nutzdaten ergänzen die alten (z. B. bleibt die Seite eines Wurfs erhalten)
                daten = {**e.daten, **neue_daten}
                daten = {k: v for k, v in daten.items() if v is not None}
                liste.append(Ereignis(e.id, e.zeit, e.quelle, e.typ, daten))
            else:
                liste.append(e)
        if not gefunden:
            raise SpielFehler("unbekannt", "Ereignis nicht gefunden")
        return liste

    def bearbeiten_vorschau(self, ereignis_id: str, neue_daten: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Welche späteren Ereignisse würden durch die Änderung ungültig?"""
        liste = self._bearbeitete_liste(ereignis_id, neue_daten)
        _, _, ungueltig = self._berechne(liste)
        return [{"id": e.id, "typ": e.typ, "daten": e.daten, "grund": grund} for e, grund in ungueltig]

    def bearbeiten(
        self, ereignis_id: str, neue_daten: dict[str, Any] | None, *, bestaetigt: bool = False
    ) -> list[dict[str, Any]]:
        """Früheres Ereignis ändern (neue_daten) oder löschen (None).

        Werden dadurch Ereignisse ungültig, ist eine Bestätigung nötig. Die
        ungültigen Ereignisse werden dann entfernt.
        """
        liste = self._bearbeitete_liste(ereignis_id, neue_daten)
        zustand, gueltig, ungueltig = self._berechne(liste)
        if neue_daten is not None and any(e.id == ereignis_id for e, _ in ungueltig):
            raise SpielFehler("ungueltig", "Die Änderung ist an dieser Stelle nicht zulässig")
        entfernt = [{"id": e.id, "typ": e.typ, "daten": e.daten, "grund": grund} for e, grund in ungueltig]
        if entfernt and not bestaetigt:
            raise SpielFehler("bestaetigung_noetig", "Spätere Ereignisse werden ungültig", entfernt)
        self._zustand = zustand
        self.ereignisse = gueltig
        self.wiederholbar.clear()
        self.revision += 1
        return entfernt

    # ------------------------------------------------------------------
    # Ausgabe und Speicherung

    def ergebnis(self) -> dict[str, Any] | None:
        if not self.entschieden:
            return None
        return self.modul.ergebnis(self.einstellungen, self._zustand)

    def ansicht(self) -> dict[str, Any]:
        """Stand für die Karte."""
        return {
            "id": self.id,
            "modul": self.modul.id,
            "modul_name": self.modul.name,
            "einstellungen": self.einstellungen,
            "kontext": self.kontext,
            "revision": self.revision,
            "erstellt": self.erstellt,
            "anzahl_ereignisse": len(self.ereignisse),
            "kann_rueckgaengig": bool(self.ereignisse),
            "kann_wiederholen": bool(self.wiederholbar),
            "entschieden": self.entschieden,
            "ergebnis": self.ergebnis(),
            "stand": self.modul.ansicht(self.einstellungen, self._zustand),
        }

    def kurz(self) -> dict[str, Any]:
        """Kurze Zusammenfassung für Sensor-Attribute."""
        return self.modul.kurzstand(self.einstellungen, self._zustand)

    def als_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "modul": self.modul.id,
            "einstellungen": self.einstellungen,
            "erstellt": self.erstellt,
            "kontext": self.kontext,
            "revision": self.revision,
            "ereignisse": [e.als_dict() for e in self.ereignisse],
            "wiederholbar": [e.als_dict() for e in self.wiederholbar],
        }

    @classmethod
    def aus_dict(cls, d: dict[str, Any], module: dict[str, Spielmodul], uhr=time.time) -> Spiel:
        modul = module[d["modul"]]
        spiel = cls(modul, d["einstellungen"], spiel_id=d["id"], erstellt=d.get("erstellt"), kontext=d.get("kontext"), uhr=uhr)
        ereignisse = [Ereignis.aus_dict(e) for e in d.get("ereignisse", [])]
        spiel._zustand, spiel.ereignisse, _ = spiel._berechne(ereignisse)
        spiel.wiederholbar = [Ereignis.aus_dict(e) for e in d.get("wiederholbar", [])]
        spiel.revision = int(d.get("revision", len(spiel.ereignisse)))
        return spiel
