"""Hilfsfunktionen für die Kern-Tests."""

from kern.module import standard_registry
from kern.spiel import Spiel

REG = standard_registry()


def tt(*, doppel=False, **optionen) -> Spiel:
    if doppel:
        seiten = [
            {"spieler": [{"id": "a1", "name": "A1"}, {"id": "a2", "name": "A2"}]},
            {"spieler": [{"id": "b1", "name": "B1"}, {"id": "b2", "name": "B2"}]},
        ]
    else:
        seiten = [{"spieler": [{"id": "a", "name": "Anna"}]}, {"spieler": [{"id": "b", "name": "Bert"}]}]
    return Spiel(REG["tischtennis"], {"seiten": seiten, "optionen": optionen})


def punkte(spiel: Spiel, folge: str) -> None:
    """Punkte als Zeichenkette: 'a' = Seite 0, 'b' = Seite 1."""
    for c in folge:
        spiel.hinzufuegen("punkt", {"seite": 0 if c == "a" else 1})


def satz(spiel: Spiel, a: int, b: int) -> None:
    """Satz mit Endstand a:b spielen (abwechselnd bis zum Ende)."""
    sieger, verlierer = ("a", "b") if a > b else ("b", "a")
    hoch, tief = max(a, b), min(a, b)
    folge = []
    if hoch == 11:
        x = y = 0
        while x < 10 or y < tief:
            if x < 10:
                folge.append(sieger)
                x += 1
            if y < tief:
                folge.append(verlierer)
                y += 1
        folge.append(sieger)
    else:
        folge = [sieger, verlierer] * tief + [sieger, sieger]
    punkte(spiel, "".join(folge))


def dart(spieler=2, **optionen) -> Spiel:
    seiten = [{"spieler": [{"id": f"s{i}", "name": f"S{i}"}]} for i in range(spieler)]
    return Spiel(REG["dart_x01"], {"seiten": seiten, "optionen": optionen})


def wurf(spiel: Spiel, text: str, quelle="tastenfeld", **extra):
    """Wurf als Text: T20, D16, 5, 25, Bull, 0."""
    if text == "0":
        feld, faktor = 0, 0
    elif text == "Bull":
        feld, faktor = 25, 2
    elif text[0] in "DT":
        feld, faktor = int(text[1:]), 2 if text[0] == "D" else 3
    else:
        feld, faktor = int(text), 1
    return spiel.hinzufuegen("wurf", {"feld": feld, "faktor": faktor, "quelle": quelle, **extra})
