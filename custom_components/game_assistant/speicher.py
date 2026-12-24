"""Speicherung über homeassistant.helpers.storage.Store."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .kern.zentrale import Zentrale

SCHEMA_VERSION = 1
VERZOEGERUNG_S = 2


class Speicher:
    """Laufende Spiele und Archiv getrennt speichern.

    Alle Schreibvorgänge laufen über async_delay_save mit einer Funktion, die
    den Stand erst beim Schreiben liest. Ein direktes async_save würde ein
    bereits eingeplantes verzögertes Schreiben verwerfen.
    """

    def __init__(self, hass: HomeAssistant, zentrale: Zentrale) -> None:
        self.zentrale = zentrale
        self._laufend: Store[dict[str, Any]] = Store(hass, SCHEMA_VERSION, f"{DOMAIN}.laufend")
        self._archiv: Store[dict[str, Any]] = Store(hass, SCHEMA_VERSION, f"{DOMAIN}.archiv")

    async def async_laden(self) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        return await self._laufend.async_load(), await self._archiv.async_load()

    def planen(self, archiv: bool = False, *, sofort: bool = False) -> None:
        """Nach einem Ereignis höchstens 2 s verzögert, bei Spielende sofort speichern."""
        verzoegerung = 0 if sofort else VERZOEGERUNG_S
        self._laufend.async_delay_save(self.zentrale.export_laufend, verzoegerung)
        if archiv:
            self._archiv.async_delay_save(self.zentrale.export_archiv, verzoegerung)

    async def async_alles(self) -> None:
        """Beim Entladen: alles jetzt schreiben."""
        await self._laufend.async_save(self.zentrale.export_laufend())
        await self._archiv.async_save(self.zentrale.export_archiv())
