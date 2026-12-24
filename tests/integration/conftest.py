"""Integrationstests mit pytest-homeassistant-custom-component (in WSL ausführen)."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.game_assistant.const import DOMAIN

OPTIONEN = {
    "stationen": [{"id": "tischtennisplatte", "name": "Tischtennisplatte"}, {"id": "dartscheibe", "name": "Dartscheibe"}],
    "taster": [
        {"id": "t1", "station": "tischtennisplatte", "entity_id": "input_button.links", "name": "Links", "ereignistyp": None, "tischende": "links", "entprellung_ms": 300},
        {"id": "t2", "station": "tischtennisplatte", "entity_id": "event.rechts", "name": "Rechts", "ereignistyp": "press_short", "tischende": "rechts", "entprellung_ms": 300},
        {"id": "t3", "station": "tischtennisplatte", "entity_id": "binary_sensor.knopf", "name": "Knopf", "ereignistyp": None, "tischende": "links", "entprellung_ms": 0},
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


async def grundlage(hass):
    """http und websocket_api echt einrichten, frontend nur als geladen markieren."""
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "websocket_api", {})
    hass.config.components.add("frontend")


@pytest.fixture
async def eintrag(hass):
    """Eingerichtete Integration. Frontend und HTTP werden im Test nicht gestartet."""
    await grundlage(hass)
    entry = MockConfigEntry(domain=DOMAIN, title="Game Assistant", data={}, options=OPTIONEN)
    entry.add_to_hass(hass)
    with patch("custom_components.game_assistant.async_karte_registrieren", AsyncMock()):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield entry
