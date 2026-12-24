"""Sensoren: Zustand je Station und Langzeitstatistik je Spieler (ohne Gäste)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GameAssistantConfigEntry
from .const import CONF_STATIONEN, DOMAIN, NAME, SIGNAL_AENDERUNG
from .kern.zentrale import Aenderung

# Zählwerte je Spieler und Spiel
ZAEHLWERTE = ("spiele", "siege", "turniersiege")
PRAEFIX_SPIELER = "spieler_"


def geraet(station: dict[str, Any]) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, station["id"])}, name=f"{NAME} {station['name']}", manufacturer=NAME, model="Station")


def spieler_geraet(spieler_id: str, name: str) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, f"{PRAEFIX_SPIELER}{spieler_id}")}, name=f"{NAME} {name}", manufacturer=NAME, model="Spieler")


def spieler_schluessel(zentrale) -> dict[str, tuple[str, str, str]]:
    """Soll-Liste der Spieler-Sensoren: unique_id -> (Spieler-ID, Modul, Wert)."""
    soll: dict[str, tuple[str, str, str]] = {}
    for sid in zentrale.statistik_spieler():
        for modul in zentrale.registry.alle():
            for wert in ZAEHLWERTE + tuple(k for k, _ in modul.statistik_werte):
                soll[f"{PRAEFIX_SPIELER}{sid}_{modul.id}_{wert}"] = (sid, modul.id, wert)
    return soll


async def async_setup_entry(hass: HomeAssistant, entry: GameAssistantConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(StationSensor(entry, s) for s in entry.options.get(CONF_STATIONEN, []))

    zentrale = entry.runtime_data.zentrale
    vorhanden: set[str] = set()
    namen: dict[str, str] = {}

    @callback
    def abgleichen(aenderung: Aenderung | None = None) -> None:
        """Spieler-Sensoren an die Spielerliste anpassen (neu, Gast, gelöscht, umbenannt)."""
        if aenderung is not None and aenderung.stationen is not None:
            return
        soll = spieler_schluessel(zentrale)
        stat = zentrale.statistik_spieler()
        neu = [SpielerSensor(entry, uid, *soll[uid]) for uid in soll if uid not in vorhanden]
        vorhanden.update(soll)
        ent_reg = er.async_get(hass)
        dev_reg = dr.async_get(hass)
        # Gelöschte oder zu Gästen gewordene Spieler: Entitäten und Gerät entfernen.
        # Der Verlauf in Recorder und InfluxDB bleibt erhalten.
        for eintrag in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
            if eintrag.unique_id.startswith(PRAEFIX_SPIELER) and eintrag.unique_id not in soll:
                ent_reg.async_remove(eintrag.entity_id)
                vorhanden.discard(eintrag.unique_id)
        for g in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
            for dom, kennung in g.identifiers:
                if dom != DOMAIN or not kennung.startswith(PRAEFIX_SPIELER):
                    continue
                sid = kennung[len(PRAEFIX_SPIELER) :]
                if sid not in stat:
                    dev_reg.async_update_device(g.id, remove_config_entry_id=entry.entry_id)
                elif g.name != f"{NAME} {stat[sid]['name']}" and namen.get(sid) not in (None, stat[sid]["name"]):
                    # Umbenannt: Gerätenamen nachziehen (Entity-IDs bleiben)
                    dev_reg.async_update_device(g.id, name=f"{NAME} {stat[sid]['name']}")
        namen.clear()
        namen.update({sid: d["name"] for sid, d in stat.items()})
        if neu:
            async_add_entities(neu)

    abgleichen()
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_AENDERUNG, abgleichen))


class StationSensor(SensorEntity):
    """Zustand einer Station mit kurzen Attributen."""

    _attr_has_entity_name = True
    _attr_translation_key = "station"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["frei", "laeuft", "beendet"]
    _attr_should_poll = False
    # Veränderliche Attribute nicht aufzeichnen
    _unrecorded_attributes = frozenset({"spiel", "seiten", "stand", "am_zug"})

    def __init__(self, entry: GameAssistantConfigEntry, station: dict[str, Any]) -> None:
        self._entry = entry
        self._station = station["id"]
        self._attr_unique_id = f"{station['id']}_status"
        self._attr_device_info = geraet(station)
        # Fester Präfix, damit InfluxDB die Stationen per Muster ausschließen kann
        self.entity_id = f"sensor.{DOMAIN}_station_{station['id']}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_AENDERUNG, self._geaendert))
        self._aktualisieren()

    @callback
    def _geaendert(self, aenderung: Aenderung) -> None:
        if aenderung.stationen is None or self._station in aenderung.stationen:
            self._aktualisieren()
            self.async_write_ha_state()

    @callback
    def _aktualisieren(self) -> None:
        daten = self._entry.runtime_data.zentrale.sensor_daten(self._station)
        self._attr_native_value = daten["zustand"]
        self._attr_extra_state_attributes = {
            "spiel": daten["spiel"],
            "seiten": daten["seiten"],
            "stand": daten["stand"],
            "am_zug": daten["am_zug"],
        }


class SpielerSensor(SensorEntity):
    """Langzeitwert eines Spielers in einem Spiel.

    Zählwerte (Spiele, Siege, Turniersiege) haben state_class ``total``: Sie
    steigen normalerweise, dürfen aber bei einer Turnierkorrektur sinken.
    Werte je Spiel (z. B. Dart-Average) sind Messwerte und werden bei jedem
    neu archivierten Spiel geschrieben, auch wenn sich die Zahl nicht ändert.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: GameAssistantConfigEntry, unique_id: str, spieler_id: str, modul_id: str, wert: str) -> None:
        self._entry = entry
        self._sid = spieler_id
        self._modul = modul_id
        self._wert = wert
        self._quelle: str | None = None
        zentrale = entry.runtime_data.zentrale
        modul = zentrale.registry[modul_id]
        spiel = modul.kurzname or modul.name
        self._attr_unique_id = unique_id
        self._attr_device_info = spieler_geraet(spieler_id, zentrale.statistik_spieler()[spieler_id]["name"])
        if wert in ZAEHLWERTE:
            self._attr_translation_key = wert
            self._attr_translation_placeholders = {"spiel": spiel}
            self._attr_state_class = SensorStateClass.TOTAL
        else:
            self._attr_translation_key = "spielwert"
            self._attr_translation_placeholders = {"spiel": spiel, "wert": dict(modul.statistik_werte)[wert]}
            self._attr_state_class = SensorStateClass.MEASUREMENT
            self._attr_suggested_display_precision = 2
            self._attr_force_update = True

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_AENDERUNG, self._geaendert))
        self._aktualisieren()

    @callback
    def _geaendert(self, aenderung: Aenderung) -> None:
        # Nur Archiv- und Spieleränderungen betreffen die Statistik, nicht jeder Punkt
        if not (aenderung.archiv or aenderung.stationen is None):
            return
        alt = (self._attr_native_value, self._quelle)
        if not self._aktualisieren():
            return
        if (self._attr_native_value, self._quelle) != alt:
            self.async_write_ha_state()

    @callback
    def _aktualisieren(self) -> bool:
        daten = self._entry.runtime_data.zentrale.statistik_spieler().get(self._sid)
        if daten is None:
            return False  # Spieler wird gerade entfernt
        werte = daten["module"][self._modul]
        if self._wert in ZAEHLWERTE:
            self._attr_native_value = werte[self._wert]
        else:
            letzte = werte["letzte"].get(self._wert)
            self._quelle, self._attr_native_value = (letzte[0], letzte[1]) if letzte else (None, None)
        return True
