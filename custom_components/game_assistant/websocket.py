"""WebSocket-Befehle für die Karte. Bewusst ohne Adminpflicht (Tablets)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_AENDERUNG
from .kern.spiel import SpielFehler
from .kern.zentrale import REVISION_PFLICHT, Aenderung

_LOGGER = logging.getLogger(__name__)


def _laufzeit(hass: HomeAssistant):
    from . import laufzeit_holen

    lz = laufzeit_holen(hass)
    if lz is None:
        raise SpielFehler("nicht_bereit", "Game Assistant ist nicht eingerichtet")
    return lz


@callback
def async_websocket_registrieren(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_abonnieren)
    websocket_api.async_register_command(hass, ws_befehl)
    websocket_api.async_register_command(hass, ws_archiv)
    websocket_api.async_register_command(hass, ws_bestenliste)
    websocket_api.async_register_command(hass, ws_stationen)


def _fehler(err: SpielFehler) -> dict[str, Any]:
    return {"ok": False, "fehler": err.code, "text": err.text, "daten": err.daten}


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/abonnieren", vol.Required("station"): str})
@callback
def ws_abonnieren(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Stand einer Station abonnieren. Jede Änderung schickt den kompletten Stand."""
    station = msg["station"]
    try:
        stand = _laufzeit(hass).zentrale.stand(station)
    except SpielFehler as err:
        connection.send_error(msg["id"], err.code, err.text)
        return

    @callback
    def geaendert(aenderung: Aenderung) -> None:
        if aenderung.stationen is not None and station not in aenderung.stationen:
            return
        from . import laufzeit_holen

        lz = laufzeit_holen(hass)
        if lz is None or station not in lz.zentrale.stationen:
            return
        connection.send_message(websocket_api.event_message(msg["id"], lz.zentrale.stand(station)))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_AENDERUNG, geaendert)
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], stand))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/befehl",
        vol.Required("befehl"): str,
        vol.Optional("daten", default={}): dict,
        vol.Optional("aktion_id"): vol.All(str, vol.Length(min=1, max=64)),
    }
)
@callback
def ws_befehl(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Befehl ausführen. Antwort immer als Ergebnis mit ok/fehler."""
    befehl, daten = msg["befehl"], msg["daten"]
    try:
        if befehl in REVISION_PFLICHT and "revision" not in daten:
            raise SpielFehler("revision_fehlt", "Revision fehlt")
        ergebnis = _laufzeit(hass).zentrale.befehl(befehl, daten, aktion_id=msg.get("aktion_id"), quelle="dashboard")
    except SpielFehler as err:
        connection.send_result(msg["id"], _fehler(err))
        return
    connection.send_result(msg["id"], {"ok": True, **ergebnis})


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/archiv",
        vol.Optional("art", default="spiele"): vol.In(["spiele", "turniere"]),
        vol.Optional("modul"): str,
        vol.Optional("anzahl", default=50): vol.All(int, vol.Range(min=1, max=500)),
        vol.Optional("start", default=0): vol.All(int, vol.Range(min=0)),
    }
)
@callback
def ws_archiv(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        z = _laufzeit(hass).zentrale
    except SpielFehler as err:
        connection.send_error(msg["id"], err.code, err.text)
        return
    connection.send_result(msg["id"], z.archiv(modul=msg.get("modul"), art=msg["art"], anzahl=msg["anzahl"], start=msg["start"]))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/bestenliste", vol.Required("modul"): str})
@callback
def ws_bestenliste(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    try:
        z = _laufzeit(hass).zentrale
    except SpielFehler as err:
        connection.send_error(msg["id"], err.code, err.text)
        return
    connection.send_result(msg["id"], {"liste": z.bestenliste(msg["modul"])})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/stationen"})
@callback
def ws_stationen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    from . import laufzeit_holen

    lz = laufzeit_holen(hass)
    connection.send_result(msg["id"], {"stationen": list(lz.zentrale.stationen.values()) if lz else []})
