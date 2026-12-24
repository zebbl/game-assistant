"""Konstanten für Game Assistant."""

DOMAIN = "game_assistant"
NAME = "Game Assistant"

SIGNAL_AENDERUNG = f"{DOMAIN}_aenderung"

CONF_STATIONEN = "stationen"
CONF_TASTER = "taster"

TISCHENDEN = ["links", "rechts"]
STANDARD_ENTPRELLUNG_MS = 300
# Ein event/button-Zeitstempel zählt nur, wenn er höchstens so alt ist
MAX_ALTER_DRUCK_S = 10

TASTER_DOMAINS = ["event", "input_button", "button", "binary_sensor"]

EVENT_TYPEN = ["punkt", "satz_beendet", "leg_beendet", "spiel_beendet", "turnier_beendet"]

URL_KARTE = "/game_assistant_static/game-assistant-card.js"
