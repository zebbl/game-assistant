"""Game Assistant: Live-Zählung und Turniere für Tischtennis, Dart und weitere Spiele."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .aktionen import async_aktionen_registrieren
from .const import CONF_STATIONEN, CONF_TASTER, DOMAIN, SIGNAL_AENDERUNG, URL_KARTE
from .kern.module import standard_registry
from .kern.zentrale import Aenderung, Zentrale
from .speicher import Speicher
from .taster import TasterUeberwachung
from .websocket import async_websocket_registrieren

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.EVENT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class Laufzeit:
    """Laufzeitdaten des Config-Eintrags."""

    zentrale: Zentrale
    speicher: Speicher
    letzter_druck: dict[str, Any] | None = None


type GameAssistantConfigEntry = ConfigEntry[Laufzeit]


def laufzeit_holen(hass: HomeAssistant) -> Laufzeit | None:
    """Laufzeitdaten des geladenen Eintrags (es gibt höchstens einen)."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Karte ausliefern, WebSocket-Befehle und Aktionen registrieren."""
    await async_karte_registrieren(hass)
    async_websocket_registrieren(hass)
    async_aktionen_registrieren(hass)
    return True


async def async_karte_registrieren(hass: HomeAssistant) -> None:
    """JS-Datei selbst ausliefern, mit Version in der Adresse gegen alte Stände im Cache."""
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    pfad = Path(__file__).parent / "frontend" / "game-assistant-card.js"
    inhalt = await hass.async_add_executor_job(pfad.read_bytes)
    version = hashlib.sha1(inhalt, usedforsecurity=False).hexdigest()[:10]
    await hass.http.async_register_static_paths([StaticPathConfig(URL_KARTE, str(pfad), True)])
    add_extra_js_url(hass, f"{URL_KARTE}?v={version}")


async def async_setup_entry(hass: HomeAssistant, entry: GameAssistantConfigEntry) -> bool:
    zentrale = Zentrale(standard_registry())
    speicher = Speicher(hass, zentrale)
    laufend, archiv = await speicher.async_laden()
    for warnung in zentrale.laden(laufend, archiv):
        _LOGGER.warning(warnung)
    if laufend is None and not zentrale.spieler:
        # Erster Start: Personen aus Home Assistant als Spieler übernehmen
        for zustand in sorted(hass.states.async_all("person"), key=lambda s: s.name):
            zentrale.befehl("spieler_anlegen", {"name": zustand.name})
    zentrale.stationen_setzen(entry.options.get(CONF_STATIONEN, []))

    laufzeit = Laufzeit(zentrale, speicher)
    entry.runtime_data = laufzeit

    @callback
    def beobachter(aenderung: Aenderung) -> None:
        speicher.planen(aenderung.archiv, sofort=aenderung.sofort)
        async_dispatcher_send(hass, SIGNAL_AENDERUNG, aenderung)

    entry.async_on_unload(zentrale.beobachten(beobachter))
    if laufend is None:
        speicher.planen(archiv=True, sofort=True)

    ueberwachung = TasterUeberwachung(hass, laufzeit, entry.options.get(CONF_TASTER, []))
    entry.async_on_unload(ueberwachung.starten())

    _verwaiste_entfernen(hass, entry, {s["id"] for s in entry.options.get(CONF_STATIONEN, [])})
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Offene Karten nach einem Neuladen mit frischem Stand versorgen
    async_dispatcher_send(hass, SIGNAL_AENDERUNG, Aenderung())
    return True


def _verwaiste_entfernen(hass: HomeAssistant, entry: ConfigEntry, stationen: set[str]) -> None:
    """Entitäten und Geräte entfernter Stationen löschen (Spieler-Geräte ausgenommen)."""
    ent_reg = er.async_get(hass)
    for eintrag in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if eintrag.unique_id.startswith("spieler_"):
            continue  # Spieler-Sensoren gleicht sensor.py ab
        station = eintrag.unique_id.rsplit("_", 1)[0]
        if station not in stationen:
            ent_reg.async_remove(eintrag.entity_id)
    dev_reg = dr.async_get(hass)
    for geraet in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if any(i[0] == DOMAIN and i[1].startswith("spieler_") for i in geraet.identifiers):
            continue
        if not any(i[0] == DOMAIN and i[1] in stationen for i in geraet.identifiers):
            dev_reg.async_update_device(geraet.id, remove_config_entry_id=entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GameAssistantConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.speicher.async_alles()
    return ok
