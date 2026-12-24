"""Integrationstests: Neustart, Taster, Aktions-ID, Befehle ohne Adminrechte, Aktionen."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.util import dt as dt_util

from custom_components.game_assistant.const import DOMAIN

SENSOR = "sensor.game_assistant_station_tischtennisplatte"
EVENT = "event.game_assistant_tischtennisplatte"


def z(entry):
    return entry.runtime_data.zentrale


def spieler_ids(entry, n=2):
    zentrale = z(entry)
    while len(zentrale.spieler) < n:
        zentrale.befehl("spieler_anlegen", {"name": f"Test{len(zentrale.spieler)}"})
    return [s["id"] for s in zentrale.spieler[:n]]


def tt_starten(entry, **opt):
    a, b = spieler_ids(entry)
    z(entry).befehl("spiel_starten", {"station": "tischtennisplatte", "modul": "tischtennis", "seiten": [{"spieler": [a]}, {"spieler": [b]}], "optionen": opt})


def punkte(entry):
    return z(entry).spiele["tischtennisplatte"].ansicht()["stand"]["punkte"]


async def test_einrichtung_entitaeten(hass, eintrag):
    zustand = hass.states.get(SENSOR)
    assert zustand.state == "frei"
    assert hass.states.get(EVENT) is not None
    assert hass.states.get("sensor.game_assistant_station_dartscheibe").state == "frei"
    tt_starten(eintrag)
    await hass.async_block_till_done()
    zustand = hass.states.get(SENSOR)
    assert zustand.state == "laeuft"
    assert zustand.attributes["stand"] == "0:0 | 0:0"


async def test_neustart_mit_laufendem_spiel(hass, eintrag, hass_storage):
    tt_starten(eintrag, gewinnsaetze=3)
    for i in range(7):
        z(eintrag).befehl("ereignis", {"station": "tischtennisplatte", "typ": "punkt", "daten": {"seite": i % 2}})
    vorher = z(eintrag).spiele["tischtennisplatte"].ansicht()
    # verzögertes Schreiben spätestens nach 2 s
    # echte Wartezeit: Store vergleicht mit der Loop-Uhr
    await asyncio.sleep(2.3)
    await hass.async_block_till_done()
    gespeichert = hass_storage[f"{DOMAIN}.laufend"]["data"]
    assert len(gespeichert["spiele"]["tischtennisplatte"]["ereignisse"]) == 7
    # Neustart simulieren: Eintrag entladen und neu laden (liest aus dem Speicher)
    with patch("custom_components.game_assistant.async_karte_registrieren", AsyncMock()):
        assert await hass.config_entries.async_reload(eintrag.entry_id)
        await hass.async_block_till_done()
    nachher = z(eintrag).spiele["tischtennisplatte"].ansicht()
    assert nachher["stand"] == vorher["stand"]
    assert nachher["revision"] == vorher["revision"]
    assert hass.states.get(SENSOR).state == "laeuft"


async def test_taster_input_button_und_alter_zeitstempel(hass, eintrag):
    tt_starten(eintrag)
    hass.states.async_set("input_button.links", "unknown")
    await hass.async_block_till_done()
    hass.states.async_set("input_button.links", dt_util.utcnow().isoformat())
    await hass.async_block_till_done()
    assert punkte(eintrag) == [1, 0]
    # Entprellung: zweiter Druck innerhalb 300 ms zählt nicht
    hass.states.async_set("input_button.links", (dt_util.utcnow() + timedelta(milliseconds=1)).isoformat())
    await hass.async_block_till_done()
    assert punkte(eintrag) == [1, 0]


async def test_event_taster_alter_zeitstempel_nach_unavailable_zaehlt_nicht(hass, eintrag):
    tt_starten(eintrag)
    alt = (dt_util.utcnow() - timedelta(hours=2)).isoformat()
    # Neustart: Entität erscheint mit altem Zeitstempel
    hass.states.async_set("event.rechts", alt, {"event_type": "press_short", "event_types": ["press_short", "press_long"]})
    await hass.async_block_till_done()
    hass.states.async_set("event.rechts", STATE_UNAVAILABLE)
    await hass.async_block_till_done()
    hass.states.async_set("event.rechts", alt, {"event_type": "press_short", "event_types": ["press_short", "press_long"]})
    await hass.async_block_till_done()
    assert punkte(eintrag) == [0, 0]
    # Langer Druck wird ignoriert
    hass.states.async_set("event.rechts", dt_util.utcnow().isoformat(), {"event_type": "press_long", "event_types": ["press_short", "press_long"]})
    await hass.async_block_till_done()
    assert punkte(eintrag) == [0, 0]
    assert z(eintrag).letzter_taster["tischtennisplatte"]["grund"].startswith("anderer Typ")
    # Echter kurzer Druck zählt für die Seite am rechten Tischende
    hass.states.async_set("event.rechts", (dt_util.utcnow() + timedelta(seconds=1)).isoformat(), {"event_type": "press_short", "event_types": ["press_short", "press_long"]})
    await hass.async_block_till_done()
    assert punkte(eintrag) == [0, 1]


async def test_binary_sensor_taster(hass, eintrag):
    tt_starten(eintrag)
    hass.states.async_set("binary_sensor.knopf", "off")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.knopf", "on")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.knopf", "unavailable")
    await hass.async_block_till_done()
    hass.states.async_set("binary_sensor.knopf", "on")
    await hass.async_block_till_done()
    assert punkte(eintrag) == [1, 0]


async def test_befehle_ohne_adminrechte_und_doppelte_aktions_id(hass, eintrag, hass_ws_client, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    a, b = spieler_ids(eintrag)
    await client.send_json_auto_id({"type": f"{DOMAIN}/abonnieren", "station": "tischtennisplatte"})
    antwort = await client.receive_json()
    assert antwort["success"]
    stand = await client.receive_json()
    assert stand["event"]["station"]["id"] == "tischtennisplatte"
    await client.send_json_auto_id(
        {"type": f"{DOMAIN}/befehl", "befehl": "spiel_starten", "daten": {"station": "tischtennisplatte", "modul": "tischtennis", "seiten": [{"spieler": [a]}, {"spieler": [b]}]}}
    )
    # Ergebnis und Stand-Ereignis können in beliebiger Reihenfolge kommen
    ergebnisse = []
    for _ in range(2):
        m = await client.receive_json()
        if m["type"] == "result":
            ergebnisse.append(m)
    assert ergebnisse[0]["result"]["ok"]
    for _ in range(2):
        await client.send_json_auto_id(
            {"type": f"{DOMAIN}/befehl", "befehl": "ereignis", "aktion_id": "doppelt-1", "daten": {"station": "tischtennisplatte", "typ": "punkt", "daten": {"seite": 0}}}
        )
    antworten = []
    while len(antworten) < 2:
        m = await client.receive_json()
        if m["type"] == "result":
            antworten.append(m["result"])
    assert antworten[1]["doppelt"]
    assert punkte(eintrag) == [1, 0]
    # Rückgängig ohne Revision wird abgelehnt
    await client.send_json_auto_id({"type": f"{DOMAIN}/befehl", "befehl": "rueckgaengig", "daten": {"station": "tischtennisplatte"}})
    while True:
        m = await client.receive_json()
        if m["type"] == "result" and m["result"].get("fehler"):
            assert m["result"]["fehler"] == "revision_fehlt"
            break
    await client.send_json_auto_id({"type": f"{DOMAIN}/bestenliste", "modul": "tischtennis"})
    while True:
        m = await client.receive_json()
        if m["type"] == "result":
            assert m["success"]
            break


async def test_aktionen(hass, eintrag):
    tt_starten(eintrag)
    await hass.services.async_call(DOMAIN, "punkt", {"entity_id": SENSOR, "tischende": "rechts"}, blocking=True)
    await hass.services.async_call(DOMAIN, "punkt", {"entity_id": SENSOR, "seite": 2}, blocking=True)
    assert punkte(eintrag) == [0, 2]
    await hass.services.async_call(DOMAIN, "rueckgaengig", {"entity_id": SENSOR}, blocking=True)
    assert punkte(eintrag) == [0, 1]

    # Dart über die Aktionen (wie ein Kamerasystem)
    a, b = spieler_ids(eintrag)
    z(eintrag).befehl("spiel_starten", {"station": "dartscheibe", "modul": "dart_x01", "seiten": [{"spieler": [a]}, {"spieler": [b]}], "optionen": {"startwert": 301, "gewinn_legs": 1}})
    ziel = {"entity_id": "sensor.game_assistant_station_dartscheibe"}
    for i in range(3):
        await hass.services.async_call(DOMAIN, "dart_wurf", {**ziel, "feld": 20, "faktor": 3, "winkel": 1.5, "abstand_mm": 103, "sicherheit": 0.9, "aktion_id": f"w{i}"}, blocking=True)
    await hass.services.async_call(DOMAIN, "dart_wurf", {**ziel, "feld": 20, "faktor": 3, "aktion_id": "w2"}, blocking=True)  # doppelt
    await hass.services.async_call(DOMAIN, "aufnahme_beenden", ziel, blocking=True)  # leer: keine Wirkung
    await hass.services.async_call(DOMAIN, "dart_wurf", {**ziel, "feld": 0}, blocking=True)
    await hass.services.async_call(DOMAIN, "aufnahme_beenden", ziel, blocking=True)
    for feld, faktor in ((20, 3), (19, 3), (2, 2)):
        await hass.services.async_call(DOMAIN, "dart_wurf", {**ziel, "feld": feld, "faktor": faktor}, blocking=True)
    spiel = z(eintrag).spiele["dartscheibe"]
    assert spiel.entschieden
    assert spiel.ansicht()["stand"]["legs"] == [1, 0]
    from homeassistant.exceptions import ServiceValidationError

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "dart_wurf", {**ziel, "feld": 5}, blocking=True)


async def test_event_entitaet_meldet(hass, eintrag):
    tt_starten(eintrag, gewinnsaetze=1, seitenwechsel=False)
    for _ in range(11):
        z(eintrag).befehl("ereignis", {"station": "tischtennisplatte", "typ": "punkt", "daten": {"seite": 0}})
    await hass.async_block_till_done()
    assert hass.states.get(EVENT).attributes["event_type"] == "satz_beendet"
    spiel = z(eintrag).spiele["tischtennisplatte"]
    z(eintrag).befehl("abschliessen", {"station": "tischtennisplatte", "revision": spiel.revision})
    await hass.async_block_till_done()
    zustand = hass.states.get(EVENT)
    assert zustand.attributes["event_type"] == "spiel_beendet"
    assert zustand.attributes["ergebnis"].startswith("1:0")
    assert hass.states.get(SENSOR).state == "frei"


async def test_options_flow_station_hinzufuegen(hass, eintrag):
    with patch("custom_components.game_assistant.async_karte_registrieren", AsyncMock()):
        flow = await hass.config_entries.options.async_init(eintrag.entry_id)
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "station_hinzufuegen"})
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"name": "Fernseher"})
        assert flow["type"] == "create_entry"
        await hass.async_block_till_done()
    assert hass.states.get("sensor.game_assistant_station_fernseher").state == "frei"
    assert "fernseher" in z(eintrag).stationen


async def test_config_flow(hass):
    from .conftest import grundlage

    await grundlage(hass)
    with patch("custom_components.game_assistant.async_karte_registrieren", AsyncMock()):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert flow["type"] == "form"
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"station_1": "Tischtennisplatte", "station_2": ""})
        assert flow["type"] == "create_entry"
        await hass.async_block_till_done()
    assert hass.states.get("sensor.game_assistant_station_tischtennisplatte").state == "frei"


async def test_spieler_sensoren_und_gast(hass, eintrag):
    from homeassistant.helpers import entity_registry as er

    zentrale = z(eintrag)
    zentrale.befehl("spieler_anlegen", {"name": "Jonas"})
    zentrale.befehl("spieler_anlegen", {"name": "Gustav", "gast": True})
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    jonas_id, gast_id = (next(s["id"] for s in zentrale.spieler if s["name"] == n) for n in ("Jonas", "Gustav"))
    siege = ent_reg.async_get_entity_id("sensor", DOMAIN, f"spieler_{jonas_id}_tischtennis_siege")
    assert siege == "sensor.game_assistant_jonas_tischtennis_siege"
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, f"spieler_{gast_id}_tischtennis_siege") is None
    assert hass.states.get(siege).state == "0"
    assert hass.states.get(siege).attributes["state_class"] == "total"
    average = ent_reg.async_get_entity_id("sensor", DOMAIN, f"spieler_{jonas_id}_dart_x01_average")
    assert hass.states.get(average).state == "unknown"

    # Spiel gegen den Gast: nur Jonas zählt
    zentrale.befehl("spiel_starten", {"station": "tischtennisplatte", "modul": "tischtennis", "seiten": [{"spieler": [jonas_id]}, {"spieler": [gast_id]}], "optionen": {"gewinnsaetze": 1}})
    for _ in range(11):
        zentrale.befehl("ereignis", {"station": "tischtennisplatte", "typ": "punkt", "daten": {"seite": 0}})
    await hass.async_block_till_done()
    assert hass.states.get(siege).state == "0"  # erst nach „Ergebnis übernehmen“
    zentrale.befehl("abschliessen", {"station": "tischtennisplatte", "revision": zentrale.spiele["tischtennisplatte"].revision})
    await hass.async_block_till_done()
    assert hass.states.get(siege).state == "1"
    assert hass.states.get("sensor.game_assistant_jonas_tischtennis_spiele").state == "1"

    # Jonas wird Gast: Sensoren und Gerät verschwinden
    zentrale.befehl("spieler_umbenennen", {"id": jonas_id, "name": "Jonas", "gast": True})
    await hass.async_block_till_done()
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, f"spieler_{jonas_id}_tischtennis_siege") is None
    assert hass.states.get(siege) is None
    # ... und kommen als Nicht-Gast mit derselben Entity-ID zurück
    zentrale.befehl("spieler_umbenennen", {"id": jonas_id, "name": "Jonas", "gast": False})
    await hass.async_block_till_done()
    assert ent_reg.async_get_entity_id("sensor", DOMAIN, f"spieler_{jonas_id}_tischtennis_siege") == siege
    assert hass.states.get(siege).state == "1"
