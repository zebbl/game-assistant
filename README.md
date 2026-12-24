# Game Assistant

Home-Assistant-Integration (`game_assistant`) für Live-Zählung und Turniere zu Hause: **Tischtennis** (Einzel, Doppel, Turnier) und **Dart 301/501**. Die Dashboard-Karte `custom:game-assistant-card` liefert die Integration selbst aus – kein HACS-Frontend, kein Build-Schritt, keine Dateien aus dem Internet.

<p>
  <img src="doku/bilder/33_tab_tischtennis_1200.png" width="49%" alt="Tischtennis live">
  <img src="doku/bilder/34_tab_dart_1200.png" width="49%" alt="Dart live">
</p>

## Funktionen

- **Tischtennis:** Punkte per Antippen oder per Taster an den Tischenden (Homematic, Zigbee, `input_button` …), Aufschlaganzeige mit Doppel-Reihenfolge, Seitenwechsel, Satzverlauf, Sätze nachträglich bearbeiten.
- **Dart 301/501:** Eingabe je Dart über Scheibe oder Tastenfeld, Bust-Erkennung, optional Double Out, Legs, Average und höchstes Finish.
- **Rückgängig, Wiederholen, Bearbeiten** für jedes Spiel – der Stand wird immer aus dem Ereignisprotokoll neu berechnet.
- **Turniere:** Gruppenphase und K.-o.-Runde (Viertel-, Halbfinale, Finale, Spiel um Platz 3), Tabellen, Spielplan, Ablaufdiagramm, Anzeige der nächsten Partie und Siegerpodest.
- **Handicap für Kinder:** Punktvorgabe je Satz (Tischtennis) bzw. „ohne Double Out“ je Spieler (Dart), auch im Turnier.
- **Archiv und Bestenliste**, Gäste werden nicht in die Langzeitstatistik übernommen.
- **Sensoren je Spieler** (Spiele, Siege, Turniersiege, Dart-Average) für Recorder und InfluxDB, Status-Sensor und Ereignisse je Station für eigene Automationen.
- Mehrere Geräte gleichzeitig (Laptop, Tablet, Handy): alle sehen denselben Stand live; doppelte Eingaben werden erkannt.

<p>
  <img src="doku/bilder/46_turnier_ablauf_gruppe_1200.png" width="49%" alt="Turnier-Ablauf">
  <img src="doku/bilder/49_turnier_podest_1200.png" width="49%" alt="Siegerpodest">
</p>

Weitere Bilder: [`doku/bilder/`](doku/bilder/).

## Installation

1. **Marketplace (HACS):** *Benutzerdefinierte Repositories* → `https://github.com/zebbl/game-assistant`, Typ *Integration* → installieren. Updates erscheinen danach unter *Einstellungen → Updates*.
   **Manuell:** Ordner `custom_components/game_assistant` nach `<config>/custom_components/` kopieren (oder `deploy.ps1`, siehe unten).
2. Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Game Assistant.*
4. Unter *Konfigurieren* Stationen anlegen (z. B. „Tischtennisplatte“, „Dartscheibe“) und optional Taster den Tischenden zuordnen. Die *Testanzeige* zeigt den zuletzt erkannten Tastendruck.
5. Karte ins Dashboard einfügen (siehe [Karte](#karte)).

Voraussetzung: Home Assistant 2026.x. Die Integration hat keine zusätzlichen Python-Abhängigkeiten.

**Hinweis Homematic IP:** Taster, die in keinem CCU-Programm verwendet werden, brauchen eine Zentralenverknüpfung (`homematicip_local.create_central_links`), sonst kommen keine Tastendrücke in Home Assistant an.

## Aktionen

| Aktion | Zweck |
|---|---|
| `game_assistant.punkt` | Punkt für eine Seite bzw. ein Tischende |
| `game_assistant.rueckgaengig` | Letztes Ereignis zurücknehmen |
| `game_assistant.dart_wurf` | Dart-Wurf (Feld, Faktor) eintragen, z. B. aus einer Kameraerkennung |
| `game_assistant.aufnahme_beenden` | Dart-Aufnahme abschließen |

## Aufbau

```
custom_components/game_assistant/
  kern/                 reines Python, ohne Home Assistant
    spiel.py            Ereignisprotokoll, Rückgängig/Wiederholen/Bearbeiten
    zentrale.py         Befehle, Stationen, Archiv, Bestenliste, Gast-Regel
    turnier.py          Turnierformate (Gruppen + K.-o.)
    module/             Spielmodule (tischtennis.py, dart_x01.py)
  __init__.py           Einrichtung, Speicher, Karte ausliefern
  websocket.py          Befehle für die Karte (auch ohne Adminrechte)
  aktionen.py           game_assistant.punkt / rueckgaengig / dart_wurf / aufnahme_beenden
  taster.py             Taster-Überwachung (event, input_button, button, binary_sensor)
  sensor.py, event.py   Entitäten je Station und je Spieler
  frontend/             Karte (eine JS-Datei, ohne Build-Schritt)
tests/
  kern/                 pytest unter Windows
  integration/          pytest-homeassistant-custom-component in WSL
  karte/                Testbrücke für die Karte im Browser
deploy.ps1              Installation per SMB-Freigabe nach <config>\custom_components\game_assistant
```

Grundsatz: Der Server ist die einzige Quelle der Wahrheit. Jeder Stand wird aus Einstellungen plus Ereignisliste neu berechnet; deshalb funktionieren Rückgängig, Wiederholen und das Bearbeiten alter Ereignisse für jedes Spiel gleich.

## Karte

```yaml
type: custom:game-assistant-card
station: tischtennisplatte   # ID der Station
modus: bedienung             # bedienung | anzeige (nur ansehen) | statistik
spiele: tischtennis          # optional: nur diese Spiele anbieten (ID oder Liste)
archiv: false                # optional: Archiv-Reiter ausblenden
titel: Tischtennis           # optional: Überschrift statt Stationsname
```

`modus: statistik` zeigt nur Ergebnisse (Spiele, Turniere, Bestenliste) und die Spielerliste. Die Station dient dort nur als Verbindung.

## Gäste und Statistik

- Spieler mit Gast-Kennzeichen zählen nicht in Bestenliste und Langzeitstatistik. Das Kennzeichen wird je Spiel bei Spielende festgehalten.
- Für jeden Nicht-Gast gibt es je Spiel Sensoren `sensor.game_assistant_<name>_<spiel>_<spiele|siege|turniersiege>`, bei Dart zusätzlich `…_average`. Sie landen im Recorder (Langzeitstatistik) und in InfluxDB.
- `sensor.game_assistant_station_*` ist in InfluxDB ausgeschlossen.

## Turnier-Anzeige

- In der Zählansicht steht oben rechts, welche Partie danach kommt (auch „Sieger Halbfinale 1“, „K.-o.-Runde“ oder „Siegerehrung“).
- Reiter „Ablauf“: Diagramm Gruppenphase → K.-o.-Runden → Sieger; grün = fertig, blau = läuft, gestrichelt = offen. Partien sind antippbar.
- Nach der letzten Partie: Siegerpodest und Ablauf in der Übersicht. Abgeschlossene Turniere lassen sich im Archiv unter „Turniere“ mit „Ansehen“ öffnen (Podest und Ablauf werden mitgespeichert).

## Handicap

Beim Start eines freien Spiels je Seite einstellbar, im Turnier beim Anlegen je Spieler:

- Tischtennis: Punktvorgabe 0–9 je Satz. Satzgewinn weiter mit 11 und 2 Punkten Abstand; Aufschlagwechsel nach gespielten Punkten, ab 10:10 nach jedem Punkt.
- Dart: Ist Double Out an, dürfen markierte Spieler mit jedem Feld auschecken.

Im Turnier zählt beim Tischtennis je Partie nur der Unterschied der Vorgaben (6 gegen 3 ergibt 3:0); Module regeln das über `handicap_paarung`. Handicap-Spiele zählen normal in der Statistik und sind im Archiv markiert. Module legen ihre Handicap-Werte in `handicap_optionen` fest.

## Neues Spielmodul

1. Datei in `kern/module/` anlegen, Klasse von `Spielmodul` ableiten.
2. Festlegen: `id`, `name`, `kurzname`, `optionen` (Liste von `Option`), `min_seiten`/`max_seiten`, `min_spieler_je_seite`/`max_spieler_je_seite`, `einheit`, `taster`, optional `statistik_werte`.
3. Methoden umsetzen:
   - `startzustand(einst)` – Anfangszustand als dict
   - `pruefe(einst, zustand, typ, daten)` – Ereignis prüfen und normalisieren, bei Fehler `UngueltigesEreignis`
   - `anwenden(einst, zustand, ereignis)` – Zustand ändern (`ereignis.typ`, `ereignis.daten`)
   - optional `ergebnis_ereignis(einst, daten)` – direkt eingetragenes Ergebnis (Turnier) in ein Ereignis übersetzen
   - `ist_beendet`, `ergebnis` (mit `platzierung` und `kennzahlen` je Seite), `ansicht`, `kurzstand`
   - optional `taster_ereignis`, `meldungen`
4. In `standard_registry()` (`kern/module/__init__.py`) eintragen.
5. Tests in `tests/kern/` schreiben. `tests/kern/testmodul.py` (Rennen mit 2–8 Seiten) zeigt ein Modul, das ohne Änderung am Kern läuft.
6. Die Karte braucht für ein neues Modul eine eigene Live-Ansicht in `frontend/game-assistant-card.js`. Start, Turnier, Archiv und Bestenliste funktionieren ohne Anpassung.

## Tests

```powershell
python -m pytest tests/kern -q                     # Windows
wsl -d Ubuntu -- bash -lc "cd /mnt/c/Tools/game_assistant && ~/ga-venv/bin/python -m pytest tests -q -p no:cacheprovider"
python tests/karte/bruecke.py 8765                 # Karte im Browser: http://localhost:8765/
```

## Installation

```powershell
.\deploy.ps1 -Config \\homeassistant.local\config              # zeigt nur die Änderungen
.\deploy.ps1 -Config \\homeassistant.local\config -Ausfuehren  # sichert den alten Stand nach claude\archive\, kopiert, prüft
```

Statt `-Config` kann der Pfad zur SMB-Freigabe auch in einer Datei `deploy.config` (eine Zeile, nicht im Repo) stehen. Danach Home Assistant neu starten.

## Lizenz

MIT, siehe [LICENSE](LICENSE).

## Wartung

`archiv_turnier_verwerfen` (WebSocket-Befehl `game_assistant/befehl`, ohne Button in der Karte) entfernt die Partien eines abgebrochenen Turniers – z. B. eines Testturniers – aus Archiv und Statistik:

```json
{"type": "game_assistant/befehl", "befehl": "archiv_turnier_verwerfen", "daten": {"turnier": "<id>", "bestaetigt": true}}
```
