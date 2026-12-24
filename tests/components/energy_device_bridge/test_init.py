"""Core setup and lifecycle tests for Energy Device Bridge."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.const import UnitOfEnergy, UnitOfPower
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.energy_device_bridge import (
    async_remove_config_entry_device,
)
from custom_components.energy_device_bridge.const import (
    CONF_CONSUMER_NAME,
    CONF_CONSUMER_UUID,
    CONF_SOURCE_ENERGY_ENTITY_ID,
    CONF_SOURCE_POWER_ENTITY_ID,
    DOMAIN,
    SERVICE_ADOPT_CURRENT_SOURCE_AS_BASELINE,
    SERVICE_RESET_TRACKER,
    SERVICE_SET_VIRTUAL_TOTAL,
)
from custom_components.energy_device_bridge.store import EnergyDeviceBridgeStore


def test_manifest_basics() -> None:
    """Manifest has required standalone custom integration metadata."""
    manifest = json.loads(
        Path("custom_components/energy_device_bridge/manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert manifest["domain"] == DOMAIN
    assert manifest["name"] == "Energy Device Bridge"
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "device"
    assert manifest["iot_class"] == "calculated"
    assert manifest["version"]


@pytest.mark.asyncio
async def test_tracker_services_registered(hass) -> None:
    """Integration-level services are registered on setup."""
    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()
    assert hass.services.has_service(DOMAIN, SERVICE_ADOPT_CURRENT_SOURCE_AS_BASELINE)
    assert hass.services.has_service(DOMAIN, SERVICE_RESET_TRACKER)
    assert hass.services.has_service(DOMAIN, SERVICE_SET_VIRTUAL_TOTAL)


@pytest.mark.asyncio
async def test_setup_unload_and_remove_entry(hass) -> None:
    """Entry sets up entities, unloads cleanly, and removes storage file."""
    hass.states.async_set(
        "sensor.power_source", 100, {"unit_of_measurement": UnitOfPower.WATT}
    )
    hass.states.async_set(
        "sensor.energy_source",
        10,
        {"unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_CONSUMER_UUID: "consumer-init",
            CONF_CONSUMER_NAME: "Init Device",
            CONF_SOURCE_POWER_ENTITY_ID: "sensor.power_source",
            CONF_SOURCE_ENERGY_ENTITY_ID: "sensor.energy_source",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "consumer-init"), entry.entry_id
    )
    assert device is not None

    entity_registry = er.async_get(hass)
    power_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, "consumer-init_power"
    )
    energy_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, "consumer-init_energy"
    )
    assert power_entity_id is not None
    assert energy_entity_id is not None
    assert hass.states.get(power_entity_id) is not None
    assert hass.states.get(energy_entity_id) is not None

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(power_entity_id).state == "unavailable"
    assert hass.states.get(energy_entity_id).state == "unavailable"

    store = EnergyDeviceBridgeStore(hass, entry.entry_id)
    assert await store.async_load() is not None
    purge = AsyncMock()
    hass.services.async_register("recorder", "purge_entities", purge)
    with patch("homeassistant.components.recorder.get_instance") as get_recorder:
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    purge.assert_not_called()
    get_recorder.return_value.async_clear_statistics.assert_not_called()
    assert await EnergyDeviceBridgeStore(hass, entry.entry_id).async_load() is None


@pytest.mark.asyncio
async def test_delete_device_removes_config_entry_and_child_entities(hass) -> None:
    """Removing the bridge device removes the owning config entry and entities."""
    hass.states.async_set(
        "sensor.power_source", 100, {"unit_of_measurement": UnitOfPower.WATT}
    )
    hass.states.async_set(
        "sensor.energy_source",
        10,
        {"unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_CONSUMER_UUID: "consumer-delete",
            CONF_CONSUMER_NAME: "Delete Device",
            CONF_SOURCE_POWER_ENTITY_ID: "sensor.power_source",
            CONF_SOURCE_ENERGY_ENTITY_ID: "sensor.energy_source",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_registry = er.async_get(hass)
    power_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, "consumer-delete_power"
    )
    energy_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, "consumer-delete_energy"
    )
    assert power_entity_id is not None
    assert energy_entity_id is not None

    device_registry = dr.async_get(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, "consumer-delete"), entry.entry_id
    )
    assert device is not None

    assert await async_remove_config_entry_device(hass, entry, device)
    await hass.async_block_till_done()

    assert hass.config_entries.async_get_entry(entry.entry_id) is None
    assert entity_registry.async_get(power_entity_id) is None
    assert entity_registry.async_get(energy_entity_id) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
async def test_set_virtual_total_rejects_nonfinite_values(hass, value) -> None:
    """Nonfinite service inputs cannot corrupt an existing total."""
    hass.states.async_set(
        "sensor.energy_source",
        10,
        {"unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_CONSUMER_UUID: "consumer-total",
            CONF_CONSUMER_NAME: "Total Device",
            CONF_SOURCE_ENERGY_ENTITY_ID: "sensor.energy_source",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, "consumer-total_energy"
    )
    assert entity_id is not None
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_VIRTUAL_TOTAL,
        {"entity_id": entity_id, "value_kwh": 12.5},
        blocking=True,
    )
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_VIRTUAL_TOTAL,
            {"entity_id": entity_id, "value_kwh": value},
            blocking=True,
        )
    assert float(hass.states.get(entity_id).state) == 12.5


@pytest.mark.asyncio
async def test_delete_device_rejects_unrelated_device(hass) -> None:
    """Device removal callback returns False for non-bridge devices."""
    hass.states.async_set(
        "sensor.energy_source",
        10,
        {"unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR},
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_CONSUMER_UUID: "consumer-unrelated",
            CONF_CONSUMER_NAME: "Unrelated Device",
            CONF_SOURCE_POWER_ENTITY_ID: None,
            CONF_SOURCE_ENERGY_ENTITY_ID: "sensor.energy_source",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    device_registry = dr.async_get(hass)
    other_entry = MockConfigEntry(
        domain="test_domain",
        data={},
    )
    other_entry.add_to_hass(hass)
    device = device_registry.async_get_or_create(
        config_entry_id=other_entry.entry_id,
        identifiers={("test_domain", "test-device")},
    )
    assert not await async_remove_config_entry_device(hass, entry, device)
