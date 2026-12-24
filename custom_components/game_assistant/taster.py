"""Taster an den Tischenden: event.*, input_button.*, button.*, binary_sensor.*."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import MAX_ALTER_DRUCK_S, STANDARD_ENTPRELLUNG_MS

if TYPE_CHECKING:
    from . import Laufzeit

_LOGGER = logging.getLogger(__name__)


def druck_pruefen(
    entity_id: str,
    alt: Any,
    neu: Any,
    ereignistyp: str | None,
    jetzt: float,
) -> tuple[bool, str]:
    """Ist dieser Zustandswechsel ein neuer, gültiger Druck?

    ``alt``/``neu`` sind State-Objekte (oder None). Liefert (gültig, Grund).
    """
    domain = entity_id.split(".", 1)[0]
    if neu is None:
        return False, "entfernt"
    if domain == "binary_sensor":
        if alt is not None and alt.state == STATE_OFF and neu.state == STATE_ON:
            return True, "an"
        return False, "kein Wechsel von aus auf an"
    # event, button, input_button: Zustand ist der Zeitstempel des letzten Drucks
    if neu.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return False, "nicht verfügbar"
    if alt is None or alt.state == STATE_UNAVAILABLE:
        # Nach Neustart oder unavailable erscheint der alte Zeitstempel erneut
        return False, "alter Zeitstempel nach Neustart oder Ausfall"
    if alt.state == neu.state:
        return False, "nur Attribute geändert"
    zeit = dt_util.parse_datetime(neu.state)
    if zeit is None:
        return False, "kein Zeitstempel"
    alter = jetzt - zeit.timestamp()
    if alter > MAX_ALTER_DRUCK_S or alter < -MAX_ALTER_DRUCK_S:
        return False, "Zeitstempel zu alt"
    if domain == "event":
        typ = neu.attributes.get("event_type")
        if ereignistyp and typ != ereignistyp:
            return False, f"anderer Typ ({typ})"
    return True, "gedrückt"


class TasterUeberwachung:
    """Überwacht die zugeordneten Taster und zählt kurze Drücke."""

    def __init__(self, hass: HomeAssistant, laufzeit: Laufzeit, taster: list[dict[str, Any]]) -> None:
        self.hass = hass
        self.laufzeit = laufzeit
        self.taster = taster
        self._letzter: dict[str, float] = {}

    def starten(self):
        entitaeten = sorted({t["entity_id"] for t in self.taster})
        if not entitaeten:
            return lambda: None
        return async_track_state_change_event(self.hass, entitaeten, self._geaendert)

    @callback
    def _geaendert(self, event: Event[EventStateChangedData]) -> None:
        entity_id = event.data["entity_id"]
        alt, neu = event.data["old_state"], event.data["new_state"]
        zentrale = self.laufzeit.zentrale
        for t in self.taster:
            if t["entity_id"] != entity_id:
                continue
            gueltig, grund = druck_pruefen(entity_id, alt, neu, t.get("ereignistyp"), time.time())
            info = {
                "taster": t.get("name") or entity_id,
                "entity_id": entity_id,
                "typ": neu.attributes.get("event_type") if neu is not None else None,
            }
            self.laufzeit.letzter_druck = {**info, "station": t["station"], "tischende": t["tischende"], "zeit": time.time(), "grund": grund}
            if not gueltig:
                # Neustart und Attributänderungen nicht anzeigen, echte andere Drücke schon
                if grund.startswith("anderer Typ"):
                    zentrale.taster_ignoriert(t["station"], t["tischende"], grund, info)
                continue
            jetzt = time.monotonic()
            sperre = (t.get("entprellung_ms") or STANDARD_ENTPRELLUNG_MS) / 1000
            if jetzt - self._letzter.get(t["id"], -1e9) < sperre:
                zentrale.taster_ignoriert(t["station"], t["tischende"], "Entprellung", info)
                continue
            self._letzter[t["id"]] = jetzt
            gezaehlt, grund = zentrale.taster(t["station"], t["tischende"], info=info)
            self.laufzeit.letzter_druck["grund"] = grund
            _LOGGER.debug("Taster %s (%s): %s", entity_id, t["tischende"], grund)
