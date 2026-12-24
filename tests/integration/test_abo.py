"""Abo über eine echte WebSocket-Verbindung: Änderungen müssen ohne Neuladen ankommen."""

from custom_components.game_assistant.const import DOMAIN  # noqa: F401


async def test_abo_liefert_aenderung_nach_befehl(hass, eintrag, hass_ws_client):
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "game_assistant/abonnieren", "station": "tischtennisplatte"})
    erste = await ws.receive_json()
    assert erste["type"] == "result" and erste["success"]
    start = await ws.receive_json()
    assert start["type"] == "event" and start["event"]["spiel"] is None

    zentrale = eintrag.runtime_data.zentrale
    for n in ("A", "B"):
        zentrale.befehl("spieler_anlegen", {"name": n})
    ids = [s["id"] for s in zentrale.spieler[-2:]]
    # dabei kommen schon Ereignisse (Spielerliste geändert)
    await ws.send_json({"id": 2, "type": "game_assistant/befehl", "befehl": "spiel_starten",
                        "daten": {"station": "tischtennisplatte", "modul": "tischtennis", "seiten": [{"spieler": [ids[0]]}, {"spieler": [ids[1]]}]},
                        "aktion_id": "x1"})
    gesehen = []
    for _ in range(10):
        gesehen.append(await ws.receive_json())
        hat_ergebnis = any(m["type"] == "result" and m["id"] == 2 for m in gesehen)
        hat_spiel = any(m["type"] == "event" and m["event"]["spiel"] for m in gesehen)
        if hat_ergebnis and hat_spiel:
            break
    assert any(m["type"] == "result" and m["id"] == 2 and m["result"]["ok"] for m in gesehen), gesehen
    assert any(m["type"] == "event" and m["event"]["spiel"] for m in gesehen), gesehen
    # So liefert HA es aus: das Ereignis kommt vor der Antwort (die Karte muss das abkönnen)
    reihenfolge = [m["type"] for m in gesehen if m["type"] == "result" or m["event"]["spiel"]]
    assert reihenfolge[0] == "event"
