"""Aktionen (Services): punkt, rueckgaengig, dart_wurf, aufnahme_beenden."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, TISCHENDEN
from .kern.spiel import SpielFehler

ZIEL = {vol.Required(ATTR_ENTITY_ID): cv.entity_ids}

SCHEMA_PUNKT = vol.Schema(
    {
        **ZIEL,
        vol.Exclusive("tischende", "seite"): vol.In(TISCHENDEN),
        vol.Exclusive("seite", "seite"): vol.All(vol.Coerce(int), vol.Range(min=1, max=8)),
    }
)
SCHEMA_ZIEL = vol.Schema(ZIEL)
SCHEMA_WURF = vol.Schema(
    {
        **ZIEL,
        vol.Required("feld"): vol.All(vol.Coerce(int), vol.Any(vol.Range(min=0, max=20), 25, 50)),
        vol.Optional("faktor", default=1): vol.All(vol.Coerce(int), vol.Range(min=0, max=3)),
        vol.Optional("winkel"): vol.Coerce(float),
        vol.Optional("abstand_mm"): vol.All(vol.Coerce(float), vol.Range(min=0)),
        vol.Optional("sicherheit"): vol.All(vol.Coerce(float), vol.Range(min=0, max=1)),
        vol.Optional("aktion_id"): cv.string,
    }
)


def _zentrale(hass: HomeAssistant):
    from . import laufzeit_holen

    lz = laufzeit_holen(hass)
    if lz is None:
        raise ServiceValidationError("Game Assistant ist nicht eingerichtet")
    return lz.zentrale


def _stationen(hass: HomeAssistant, call: ServiceCall) -> list[str]:
    """Station aus dem Status-Sensor über die Entity Registry bestimmen."""
    zentrale = _zentrale(hass)
    reg = er.async_get(hass)
    stationen = []
    for entity_id in call.data[ATTR_ENTITY_ID]:
        eintrag = reg.async_get(entity_id)
        st = None
        if eintrag is not None and eintrag.platform == DOMAIN and eintrag.unique_id.endswith("_status"):
            st = eintrag.unique_id[: -len("_status")]
        if st is None or st not in zentrale.stationen:
            raise ServiceValidationError(f"{entity_id} ist keine Station von Game Assistant")
        stationen.append(st)
    return stationen


def _ausfuehren(hass: HomeAssistant, befehl: str, daten: dict[str, Any], aktion_id: str | None = None) -> dict[str, Any]:
    try:
        return _zentrale(hass).befehl(befehl, daten, aktion_id=aktion_id, quelle="aktion")
    except SpielFehler as err:
        raise ServiceValidationError(err.text) from err


@callback
def async_aktionen_registrieren(hass: HomeAssistant) -> None:
    async def punkt(call: ServiceCall) -> None:
        stationen = _stationen(hass, call)
        z = _zentrale(hass)
        for st in stationen:
            if "seite" in call.data:
                _ausfuehren(hass, "ereignis", {"station": st, "typ": "punkt", "daten": {"seite": call.data["seite"] - 1}})
            else:
                gezaehlt, grund = z.taster(st, call.data.get("tischende", "links"), quelle="aktion", info={"taster": "Aktion"})
                if not gezaehlt:
                    raise ServiceValidationError(f"Punkt nicht gezählt: {grund}")

    async def rueckgaengig(call: ServiceCall) -> None:
        for st in _stationen(hass, call):
            _ausfuehren(hass, "rueckgaengig", {"station": st})

    async def dart_wurf(call: ServiceCall) -> None:
        d = call.data
        daten: dict[str, Any] = {"feld": d["feld"], "faktor": d["faktor"], "quelle": "aktion"}
        if "winkel" in d and "abstand_mm" in d:
            daten["position"] = {"winkel": d["winkel"], "abstand_mm": d["abstand_mm"]}
            daten["quelle"] = "kamera"
        if "sicherheit" in d:
            daten["sicherheit"] = d["sicherheit"]
            daten["quelle"] = "kamera"
        for st in _stationen(hass, call):
            _ausfuehren(hass, "ereignis", {"station": st, "typ": "wurf", "daten": daten}, d.get("aktion_id"))

    async def aufnahme_beenden(call: ServiceCall) -> None:
        for st in _stationen(hass, call):
            _ausfuehren(hass, "ereignis", {"station": st, "typ": "aufnahme_beenden"})

    hass.services.async_register(DOMAIN, "punkt", punkt, schema=SCHEMA_PUNKT)
    hass.services.async_register(DOMAIN, "rueckgaengig", rueckgaengig, schema=SCHEMA_ZIEL)
    hass.services.async_register(DOMAIN, "dart_wurf", dart_wurf, schema=SCHEMA_WURF)
    hass.services.async_register(DOMAIN, "aufnahme_beenden", aufnahme_beenden, schema=SCHEMA_ZIEL)
