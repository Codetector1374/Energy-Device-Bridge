"""Diagnostics without appliance names or source identifiers."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import EnergyDeviceBridgeConfigEntry
from .const import (
    ATTR_LAST_SOURCE_ENTITY_ID,
    CONF_CONSUMER_NAME,
    CONF_CONSUMER_UUID,
    CONF_SOURCE_ENERGY_ENTITY_ID,
    CONF_SOURCE_POWER_ENTITY_ID,
)

TO_REDACT = {
    CONF_CONSUMER_NAME,
    CONF_CONSUMER_UUID,
    CONF_SOURCE_POWER_ENTITY_ID,
    CONF_SOURCE_ENERGY_ENTITY_ID,
    ATTR_LAST_SOURCE_ENTITY_ID,
    'source_entity_id',
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: EnergyDeviceBridgeConfigEntry
) -> dict[str, Any]:
    stored = await entry.runtime_data.store.async_load()
    sensor = entry.runtime_data.energy_sensor
    return async_redact_data(
        {
            'entry': {'data': dict(entry.data), 'options': dict(entry.options)},
            'stored_state': stored.as_dict() if stored else {},
            'runtime': sensor.runtime_diagnostics if sensor else {},
        },
        TO_REDACT,
    )
