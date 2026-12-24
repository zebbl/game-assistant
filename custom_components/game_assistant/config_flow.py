"""Einrichtung und Options-Dialog: Stationen und Taster."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.util import slugify

from .const import CONF_STATIONEN, CONF_TASTER, DOMAIN, NAME, STANDARD_ENTPRELLUNG_MS, TASTER_DOMAINS, TISCHENDEN
from .kern.spiel import neue_id


def _station_id(name: str, vorhanden: list[dict[str, Any]]) -> str:
    basis = slugify(name) or "station"
    sid, i = basis, 2
    ids = {s["id"] for s in vorhanden}
    while sid in ids:
        sid = f"{basis}_{i}"
        i += 1
    return sid


class GameAssistantConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            stationen = []
            for name in (user_input.get("station_1"), user_input.get("station_2")):
                if name and name.strip():
                    stationen.append({"id": _station_id(name.strip(), stationen), "name": name.strip()})
            return self.async_create_entry(title=NAME, data={}, options={CONF_STATIONEN: stationen, CONF_TASTER: []})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Optional("station_1", default="Tischtennisplatte"): str,
                    vol.Optional("station_2", default="Dartscheibe"): str,
                }
            ),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return GameAssistantOptionsFlow()


class GameAssistantOptionsFlow(OptionsFlowWithReload):
    """Stationen und Taster verwalten. Nach dem Speichern wird der Eintrag neu geladen."""

    def __init__(self) -> None:
        self._taster_entwurf: dict[str, Any] = {}

    @property
    def _stationen(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_STATIONEN, []))

    @property
    def _taster(self) -> list[dict[str, Any]]:
        return list(self.config_entry.options.get(CONF_TASTER, []))

    def _speichern(self, stationen: list[dict[str, Any]], taster: list[dict[str, Any]]) -> ConfigFlowResult:
        return self.async_create_entry(data={CONF_STATIONEN: stationen, CONF_TASTER: taster})

    def _station_auswahl(self) -> selector.SelectSelector:
        return selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=s["id"], label=s["name"]) for s in self._stationen],
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        menue = ["station_hinzufuegen"]
        if self._stationen:
            menue += ["station_entfernen", "taster_hinzufuegen"]
        if self._taster:
            menue += ["taster_entfernen", "testanzeige"]
        return self.async_show_menu(step_id="init", menu_options=menue)

    # -- Stationen ----------------------------------------------------------

    async def async_step_station_hinzufuegen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        fehler: dict[str, str] = {}
        if user_input is not None:
            name = user_input["name"].strip()
            if not name:
                fehler["name"] = "name_fehlt"
            elif any(s["name"].lower() == name.lower() for s in self._stationen):
                fehler["name"] = "name_doppelt"
            else:
                stationen = self._stationen
                stationen.append({"id": _station_id(name, stationen), "name": name})
                return self._speichern(stationen, self._taster)
        return self.async_show_form(
            step_id="station_hinzufuegen", data_schema=vol.Schema({vol.Required("name"): str}), errors=fehler
        )

    async def async_step_station_entfernen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            sid = user_input["station"]
            stationen = [s for s in self._stationen if s["id"] != sid]
            taster = [t for t in self._taster if t["station"] != sid]
            return self._speichern(stationen, taster)
        return self.async_show_form(
            step_id="station_entfernen", data_schema=vol.Schema({vol.Required("station"): self._station_auswahl()})
        )

    # -- Taster -------------------------------------------------------------

    async def async_step_taster_hinzufuegen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._taster_entwurf = dict(user_input)
            return await self.async_step_taster_details()
        return self.async_show_form(
            step_id="taster_hinzufuegen",
            data_schema=vol.Schema(
                {
                    vol.Required("station"): self._station_auswahl(),
                    vol.Required("entity_id"): selector.EntitySelector(selector.EntitySelectorConfig(domain=TASTER_DOMAINS)),
                }
            ),
        )

    async def async_step_taster_details(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entity_id = self._taster_entwurf["entity_id"]
        ist_event = entity_id.startswith("event.")
        if user_input is not None:
            zustand = self.hass.states.get(entity_id)
            taster = self._taster
            taster.append(
                {
                    "id": neue_id(),
                    "station": self._taster_entwurf["station"],
                    "entity_id": entity_id,
                    "name": zustand.name if zustand else entity_id,
                    "ereignistyp": user_input.get("ereignistyp") if ist_event else None,
                    "tischende": user_input["tischende"],
                    "entprellung_ms": int(user_input["entprellung_ms"]),
                }
            )
            return self._speichern(self._stationen, taster)
        schema: dict[Any, Any] = {}
        if ist_event:
            zustand = self.hass.states.get(entity_id)
            typen = list((zustand.attributes.get("event_types") if zustand else None) or ["press_short"])
            standard = "press_short" if "press_short" in typen else typen[0]
            schema[vol.Required("ereignistyp", default=standard)] = selector.SelectSelector(
                selector.SelectSelectorConfig(options=typen, mode=selector.SelectSelectorMode.DROPDOWN)
            )
        schema[vol.Required("tischende", default="links")] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=TISCHENDEN, translation_key="tischende")
        )
        schema[vol.Required("entprellung_ms", default=STANDARD_ENTPRELLUNG_MS)] = selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=3000, step=50, unit_of_measurement="ms", mode=selector.NumberSelectorMode.BOX)
        )
        return self.async_show_form(
            step_id="taster_details", data_schema=vol.Schema(schema), description_placeholders={"entity_id": entity_id}
        )

    async def async_step_taster_entfernen(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            taster = [t for t in self._taster if t["id"] != user_input["taster"]]
            return self._speichern(self._stationen, taster)
        namen = {s["id"]: s["name"] for s in self._stationen}
        auswahl = [
            selector.SelectOptionDict(
                value=t["id"], label=f"{t.get('name', t['entity_id'])} – {namen.get(t['station'], '?')}, {t['tischende']}"
            )
            for t in self._taster
        ]
        return self.async_show_form(
            step_id="taster_entfernen",
            data_schema=vol.Schema({vol.Required("taster"): selector.SelectSelector(selector.SelectSelectorConfig(options=auswahl))}),
        )

    async def async_step_testanzeige(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Zuletzt erkannter Druck. Absenden aktualisiert die Anzeige."""
        if user_input is not None and user_input.get("schliessen"):
            return self.async_abort(reason="testanzeige_beendet")
        lz = getattr(self.config_entry, "runtime_data", None)
        druck = lz.letzter_druck if lz else None
        if druck:
            namen = {s["id"]: s["name"] for s in self._stationen}
            zeit = datetime.fromtimestamp(druck["zeit"]).strftime("%H:%M:%S")
            text = (
                f"**{druck['taster']}** ({druck['entity_id']})\n\n"
                f"Station: {namen.get(druck['station'], druck['station'])}, Tischende: {druck['tischende']}\n\n"
                f"Uhrzeit: {zeit}, Typ: {druck.get('typ') or '–'}\n\nErgebnis: {druck['grund']}"
            )
        else:
            text = "Noch kein Druck erkannt."
        return self.async_show_form(
            step_id="testanzeige",
            data_schema=vol.Schema({vol.Optional("schliessen", default=False): bool}),
            description_placeholders={"druck": text},
        )
