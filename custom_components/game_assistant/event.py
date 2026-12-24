"""Event-Entität je Station: Punkt, Satz/Leg beendet, Spiel beendet, Turnier beendet."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GameAssistantConfigEntry
from .const import CONF_STATIONEN, DOMAIN, EVENT_TYPEN, SIGNAL_AENDERUNG
from .kern.zentrale import Aenderung
from .sensor import geraet


async def async_setup_entry(hass: HomeAssistant, entry: GameAssistantConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(StationEreignis(entry, s) for s in entry.options.get(CONF_STATIONEN, []))


class StationEreignis(EventEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "ereignis"
    _attr_event_types = EVENT_TYPEN
    _attr_should_poll = False

    def __init__(self, entry: GameAssistantConfigEntry, station: dict[str, Any]) -> None:
        self._station = station["id"]
        self._attr_unique_id = f"{station['id']}_ereignis"
        self._attr_device_info = geraet(station)
        self.entity_id = f"event.{DOMAIN}_{station['id']}"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_AENDERUNG, self._geaendert))

    @callback
    def _geaendert(self, aenderung: Aenderung) -> None:
        for station, typ, daten in aenderung.meldungen:
            if station == self._station and typ in EVENT_TYPEN:
                self._trigger_event(typ, daten)
                self.async_write_ha_state()
