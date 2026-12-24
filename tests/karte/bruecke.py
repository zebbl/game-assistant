"""Simulierte Verbindung für Kartentests: echter Kern hinter einem kleinen HTTP-Server.

Aufruf:  python tests/karte/bruecke.py [port]
Seite:   http://localhost:<port>/  (lädt die Karte und eine Schein-HA-Verbindung)
"""

import json
import random
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

WURZEL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WURZEL / "custom_components" / "game_assistant"))

from kern.module import standard_registry  # noqa: E402
from kern.spiel import SpielFehler  # noqa: E402
from kern.zentrale import REVISION_PFLICHT, Zentrale  # noqa: E402

KARTE = WURZEL / "custom_components" / "game_assistant" / "frontend" / "game-assistant-card.js"
SEITE = Path(__file__).resolve().parent / "seite.html"

sperre = Lock()
zentrale = Zentrale(standard_registry(), rng=random.Random(4))
zentrale.stationen_setzen([{"id": "tischtennisplatte", "name": "Tischtennisplatte"}, {"id": "dartscheibe", "name": "Dartscheibe"}])
for name in ["Paul", "Lena", "Jonas", "Ben", "Anna", "Bert", "Clara", "Dora"]:
    zentrale.befehl("spieler_anlegen", {"name": name})
version = {"n": 0}
zentrale.beobachten(lambda a: version.__setitem__("n", version["n"] + 1))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _antwort(self, code, daten, typ="application/json"):
        roh = daten if isinstance(daten, bytes) else json.dumps(daten).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(roh)

    def do_GET(self):
        if self.path.split("?")[0] == "/":
            self._antwort(200, SEITE.read_bytes(), "text/html; charset=utf-8")
        elif self.path.startswith("/karte.js"):
            self._antwort(200, KARTE.read_bytes(), "application/javascript")
        elif self.path.startswith("/stand"):
            station = self.path.split("station=")[1].split("&")[0]
            with sperre:
                try:
                    self._antwort(200, {"version": version["n"], "stand": zentrale.stand(station)})
                except SpielFehler as err:
                    self._antwort(404, {"fehler": err.text})
        else:
            self._antwort(404, {})

    def do_POST(self):
        laenge = int(self.headers.get("Content-Length", 0))
        msg = json.loads(self.rfile.read(laenge) or b"{}")
        typ = msg.get("type", "")
        with sperre:
            try:
                if typ == "game_assistant/befehl":
                    daten = msg.get("daten") or {}
                    if msg["befehl"] in REVISION_PFLICHT and "revision" not in daten:
                        raise SpielFehler("revision_fehlt", "Revision fehlt")
                    r = {"ok": True, **zentrale.befehl(msg["befehl"], daten, aktion_id=msg.get("aktion_id"))}
                elif typ == "game_assistant/archiv":
                    r = zentrale.archiv(modul=msg.get("modul"), art=msg.get("art", "spiele"), anzahl=msg.get("anzahl", 50))
                elif typ == "game_assistant/bestenliste":
                    r = {"liste": zentrale.bestenliste(msg["modul"])}
                elif typ == "game_assistant/stationen":
                    r = {"stationen": list(zentrale.stationen.values())}
                elif typ == "test/taster":
                    ok, grund = zentrale.taster(msg["station"], msg["tischende"], info={"taster": "Testtaster", "entity_id": "input_button.test"})
                    r = {"ok": ok, "grund": grund}
                else:
                    r = {"ok": False, "fehler": "unbekannt", "text": typ}
            except SpielFehler as err:
                r = {"ok": False, "fehler": err.code, "text": err.text, "daten": err.daten}
        self._antwort(200, r)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"Brücke auf http://localhost:{port}/", flush=True)
    ThreadingHTTPServer.request_queue_size = 128  # viele gleichzeitig abfragende Testseiten
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
