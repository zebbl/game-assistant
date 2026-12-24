"""Schnittstelle der Spielmodule und Registry."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..spiel import UngueltigesEreignis


@dataclass
class Option:
    """Eine Einstellung eines Spielmoduls."""

    id: str
    name: str
    typ: str  # "int", "bool", "auswahl"
    standard: Any
    minimum: int | None = None
    maximum: int | None = None
    auswahl: list[Any] = field(default_factory=list)

    def pruefe(self, wert: Any) -> Any:
        if wert is None:
            return self.standard
        if self.typ == "bool":
            if not isinstance(wert, bool):
                raise UngueltigesEreignis(f"{self.name}: Ja/Nein erwartet")
            return wert
        if self.typ in ("int", "auswahl"):
            try:
                zahl = int(wert)
            except (TypeError, ValueError) as err:
                raise UngueltigesEreignis(f"{self.name}: Zahl erwartet") from err
            if self.auswahl and zahl not in self.auswahl:
                raise UngueltigesEreignis(f"{self.name}: nur {self.auswahl} erlaubt")
            if self.minimum is not None and zahl < self.minimum:
                raise UngueltigesEreignis(f"{self.name}: mindestens {self.minimum}")
            if self.maximum is not None and zahl > self.maximum:
                raise UngueltigesEreignis(f"{self.name}: höchstens {self.maximum}")
            return zahl
        return wert


class Spielmodul:
    """Basisklasse. Ein Modul kennt die Regeln eines Spiels.

    Seiten: ein Spiel hat ``min_seiten`` bis ``max_seiten`` Seiten mit je
    ``min_spieler_je_seite`` bis ``max_spieler_je_seite`` Spielern.
    """

    id: str = ""
    name: str = ""
    optionen: list[Option] = []
    min_seiten: int = 2
    max_seiten: int = 2
    min_spieler_je_seite: int = 1
    max_spieler_je_seite: int = 1
    # Fürs Turnier: Name der Einheit (Sätze, Legs) und ob Punkte zählen
    einheit: str = "Sätze"
    mit_punkten: bool = True
    # Taster werden unterstützt
    taster: bool = False
    # Kurzer Name für Sensoren (z. B. "Dart")
    kurzname: str = ""
    # Zusätzliche Werte je Spiel für die Langzeitstatistik: (Schlüssel in kennzahlen, Anzeigename)
    statistik_werte: list[tuple[str, str]] = []
    # Handicap je Seite (z. B. Punktvorgabe), beim Spielstart einstellbar
    handicap_optionen: list[Option] = []

    # -- Beschreibung ---------------------------------------------------

    def info(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "optionen": [asdict(o) for o in self.optionen],
            "min_seiten": self.min_seiten,
            "max_seiten": self.max_seiten,
            "min_spieler_je_seite": self.min_spieler_je_seite,
            "max_spieler_je_seite": self.max_spieler_je_seite,
            "einheit": self.einheit,
            "mit_punkten": self.mit_punkten,
            "taster": self.taster,
            "handicap_optionen": [asdict(o) for o in self.handicap_optionen],
        }

    def pruefe_einstellungen(self, einstellungen: dict[str, Any]) -> dict[str, Any]:
        """Seiten prüfen und Optionen mit Standardwerten auffüllen."""
        seiten = einstellungen.get("seiten") or []
        if not self.min_seiten <= len(seiten) <= self.max_seiten:
            raise UngueltigesEreignis(f"{self.name}: {self.min_seiten} bis {self.max_seiten} Seiten erlaubt")
        anzahl = None
        norm_seiten = []
        for s in seiten:
            spieler = s.get("spieler") or []
            if not self.min_spieler_je_seite <= len(spieler) <= self.max_spieler_je_seite:
                raise UngueltigesEreignis(f"{self.name}: falsche Spielerzahl je Seite")
            if anzahl is not None and len(spieler) != anzahl:
                raise UngueltigesEreignis("Alle Seiten brauchen gleich viele Spieler")
            anzahl = len(spieler)
            norm_spieler = [{"id": sp.get("id"), "name": str(sp.get("name") or "?")} for sp in spieler]
            name = s.get("name") or " / ".join(sp["name"] for sp in norm_spieler)
            seite = {"name": name, "spieler": norm_spieler}
            # Nur abweichende Handicap-Werte speichern
            hc = self.handicap_pruefen(s.get("handicap"))
            if hc:
                seite["handicap"] = hc
            norm_seiten.append(seite)
        roh = einstellungen.get("optionen") or {}
        optionen = {o.id: o.pruefe(roh.get(o.id)) for o in self.optionen}
        # Unbekannte Optionen (z. B. Startwahl) übernehmen, das Modul prüft sie selbst
        for k, v in roh.items():
            optionen.setdefault(k, v)
        return {"seiten": norm_seiten, "optionen": optionen}

    def handicap_pruefen(self, roh: dict[str, Any] | None) -> dict[str, Any]:
        """Handicap-Werte prüfen; nur Abweichungen vom Standard bleiben."""
        roh = roh or {}
        hc = {}
        for o in self.handicap_optionen:
            wert = o.pruefe(roh.get(o.id))
            if wert != o.standard:
                hc[o.id] = wert
        return hc

    def handicap_paarung(self, hcs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Handicaps zweier Turnierspieler für eine Partie zusammenführen."""
        return hcs

    def handicap(self, einst: dict[str, Any], seite: int, hid: str) -> Any:
        """Handicap-Wert einer Seite (Standardwert, wenn nicht gesetzt)."""
        for o in self.handicap_optionen:
            if o.id == hid:
                return einst["seiten"][seite].get("handicap", {}).get(hid, o.standard)
        raise KeyError(hid)

    # -- Regeln -----------------------------------------------------------

    def startzustand(self, einst: dict[str, Any]) -> Any:
        raise NotImplementedError

    def pruefe(self, einst: dict[str, Any], zustand: Any, typ: str, daten: dict[str, Any]) -> dict[str, Any]:
        """Ereignis prüfen; liefert die normalisierten Nutzdaten.

        Wirft UngueltigesEreignis oder OhneWirkung.
        """
        raise NotImplementedError

    def anwenden(self, einst: dict[str, Any], zustand: Any, ereignis) -> Any:
        """Geprüftes Ereignis anwenden, liefert den neuen Zustand."""
        raise NotImplementedError

    def ist_beendet(self, einst: dict[str, Any], zustand: Any) -> bool:
        raise NotImplementedError

    def ergebnis(self, einst: dict[str, Any], zustand: Any) -> dict[str, Any]:
        """Allgemeines Ergebnis.

        ``platzierung``: Platz je Seite (1 = Sieger), ``kennzahlen``: je Seite,
        ``einheiten``/``punkte``: je Seite fürs Turnier, ``text``, ``kampflos``.
        """
        raise NotImplementedError

    def ansicht(self, einst: dict[str, Any], zustand: Any) -> dict[str, Any]:
        raise NotImplementedError

    def kurzstand(self, einst: dict[str, Any], zustand: Any) -> dict[str, Any]:
        """``stand`` (kurzer Text) und ``am_zug`` (Name oder None)."""
        return {"stand": "", "am_zug": None}

    def taster_ereignis(self, einst: dict[str, Any], zustand: Any, tischende: str) -> tuple[str, dict[str, Any]] | None:
        """Ereignis für einen kurzen Tastendruck am Tischende oder None."""
        return None

    def meldungen(self, einst: dict[str, Any], alt: Any, neu: Any, ereignis) -> list[tuple[str, dict[str, Any]]]:
        """Meldungen für die Event-Entität nach einem neuen Ereignis."""
        return []

    def ergebnis_ereignis(self, einst: dict[str, Any], daten: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Ereignis für ein direkt eingetragenes Ergebnis."""
        return ("ergebnis", daten)


class Registry:
    """Verzeichnis der verfügbaren Spielmodule."""

    def __init__(self) -> None:
        self._module: dict[str, Spielmodul] = {}

    def registrieren(self, modul: Spielmodul) -> None:
        if modul.id in self._module:
            raise ValueError(f"Modul {modul.id} doppelt")
        self._module[modul.id] = modul

    def __getitem__(self, modul_id: str) -> Spielmodul:
        try:
            return self._module[modul_id]
        except KeyError as err:
            raise UngueltigesEreignis(f"Unbekanntes Spiel {modul_id}") from err

    def __contains__(self, modul_id: str) -> bool:
        return modul_id in self._module

    def alle(self) -> list[Spielmodul]:
        return list(self._module.values())


def standard_registry() -> Registry:
    """Registry mit allen eingebauten Modulen."""
    from .dart_x01 import DartX01
    from .tischtennis import Tischtennis

    reg = Registry()
    reg.registrieren(Tischtennis())
    reg.registrieren(DartX01())
    return reg
