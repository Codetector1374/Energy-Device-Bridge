"""The Energy Device Bridge integration."""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import TYPE_CHECKING

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .const import (
    ATTR_VALUE_KWH,
    DOMAIN,
    PLATFORMS,
    SERVICE_ADOPT_CURRENT_SOURCE_AS_BASELINE,
    SERVICE_RESET_TRACKER,
    SERVICE_SET_VIRTUAL_TOTAL,
)
from .models import ConsumerConfig, resolve_consumer_config
from .store import EnergyDeviceBridgeStore

if TYPE_CHECKING:
    from .sensor import EnergyDeviceBridgeEnergySensor

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass(slots=True)
class EnergyDeviceBridgeRuntimeData:
    """Runtime objects for a config entry."""

    consumer: ConsumerConfig
    store: EnergyDeviceBridgeStore
    device_info: DeviceInfo
    energy_sensor: EnergyDeviceBridgeEnergySensor | None = None
    active_issue_ids: set[str] = field(default_factory=set)

    def _issue_id(self, issue_key: str) -> str:
        return f"{self.consumer.consumer_uuid}_{issue_key}"

    def set_issue(
        self,
        hass: HomeAssistant,
        issue_key: str,
        *,
        is_active: bool,
        translation_placeholders: dict[str, str] | None = None,
    ) -> None:
        """Create or dismiss a runtime repair issue."""
        issue_id = self._issue_id(issue_key)

        if is_active:
            if issue_id in self.active_issue_ids:
                return
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=issue_key,
                translation_placeholders=translation_placeholders,
            )
            self.active_issue_ids.add(issue_id)
            return

        if issue_id not in self.active_issue_ids:
            return
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        self.active_issue_ids.remove(issue_id)

    def dismiss_all_issues(self, hass: HomeAssistant) -> None:
        """Dismiss any active runtime repair issues."""
        if not self.active_issue_ids:
            return
        for issue_id in tuple(self.active_issue_ids):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
        self.active_issue_ids.clear()


if TYPE_CHECKING:
    EnergyDeviceBridgeConfigEntry = ConfigEntry[EnergyDeviceBridgeRuntimeData]
else:
    EnergyDeviceBridgeConfigEntry = ConfigEntry


def _raise_service_validation_error(
    translation_key: str,
    placeholders: dict[str, str] | None = None,
) -> None:
    raise ServiceValidationError(
        "Energy Device Bridge service validation error",
        translation_domain=DOMAIN,
        translation_key=translation_key,
        translation_placeholders=placeholders,
    )


def _resolve_energy_sensors_from_entity_ids(
    hass: HomeAssistant,
    entity_ids: list[str],
) -> list[EnergyDeviceBridgeEnergySensor]:
    entity_registry = er.async_get(hass)
    sensors_by_entry_id: dict[str, EnergyDeviceBridgeEnergySensor] = {}
    for entity_id in entity_ids:
        entity_entry = entity_registry.async_get(entity_id)
        if entity_entry is None:
            _raise_service_validation_error(
                "service_entity_not_found", {"entity_id": entity_id}
            )

        entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
        if entry is None or entry.domain != DOMAIN:
            _raise_service_validation_error(
                "service_entity_wrong_domain", {"entity_id": entity_id}
            )
        if entry.state is not ConfigEntryState.LOADED:
            _raise_service_validation_error("service_entry_not_loaded")

        runtime_data = entry.runtime_data
        if (
            runtime_data.energy_sensor is None
            or runtime_data.energy_sensor.entity_id is None
        ):
            _raise_service_validation_error("service_energy_sensor_unavailable")
        if runtime_data.energy_sensor.entity_id != entity_id:
            _raise_service_validation_error(
                "service_requires_energy_entity", {"entity_id": entity_id}
            )
        sensors_by_entry_id[entry.entry_id] = runtime_data.energy_sensor
    return list(sensors_by_entry_id.values())


async def async_setup_entry(
    hass: HomeAssistant, entry: EnergyDeviceBridgeConfigEntry
) -> bool:
    """Set up Energy Device Bridge from a config entry."""
    consumer = resolve_consumer_config(entry.data)
    entry_updates: dict[str, str] = {}
    if entry.title != consumer.consumer_name:
        entry_updates["title"] = consumer.consumer_name
    if entry.unique_id != consumer.consumer_uuid:
        entry_updates["unique_id"] = consumer.consumer_uuid
    if entry_updates:
        hass.config_entries.async_update_entry(entry, **entry_updates)
    device_info = DeviceInfo(
        identifiers={(DOMAIN, consumer.consumer_uuid)},
        manufacturer="Energy Device Bridge",
        model="Persistent Energy Bridge",
        name=consumer.consumer_name,
    )
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, consumer.consumer_uuid)},
        manufacturer="Energy Device Bridge",
        model="Persistent Energy Bridge",
        name=consumer.consumer_name,
    )
    entry.runtime_data = EnergyDeviceBridgeRuntimeData(
        consumer=consumer,
        store=EnergyDeviceBridgeStore(hass, entry.entry_id),
        device_info=device_info,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Set up integration-level services."""

    async def _handle_adopt_baseline_service(call: ServiceCall) -> None:
        entity_ids = list(call.data[ATTR_ENTITY_ID])
        for sensor in _resolve_energy_sensors_from_entity_ids(hass, entity_ids):
            await sensor.async_adopt_current_source_as_baseline()

    async def _handle_reset_tracker_service(call: ServiceCall) -> None:
        entity_ids = list(call.data[ATTR_ENTITY_ID])
        for sensor in _resolve_energy_sensors_from_entity_ids(hass, entity_ids):
            await sensor.async_reset_tracker()

    async def _handle_set_virtual_total_service(call: ServiceCall) -> None:
        entity_ids = list(call.data[ATTR_ENTITY_ID])
        value_kwh = call.data[ATTR_VALUE_KWH]
        if not math.isfinite(value_kwh) or value_kwh < 0:
            _raise_service_validation_error("virtual_total_negative")
        for sensor in _resolve_energy_sensors_from_entity_ids(hass, entity_ids):
            await sensor.async_set_virtual_total(value_kwh)

    if not hass.services.has_service(DOMAIN, SERVICE_ADOPT_CURRENT_SOURCE_AS_BASELINE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_ADOPT_CURRENT_SOURCE_AS_BASELINE,
            _handle_adopt_baseline_service,
            schema=vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.comp_entity_ids}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_RESET_TRACKER):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RESET_TRACKER,
            _handle_reset_tracker_service,
            schema=vol.Schema({vol.Required(ATTR_ENTITY_ID): cv.comp_entity_ids}),
        )
    if not hass.services.has_service(DOMAIN, SERVICE_SET_VIRTUAL_TOTAL):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_VIRTUAL_TOTAL,
            _handle_set_virtual_total_service,
            schema=vol.Schema(
                {
                    vol.Required(ATTR_ENTITY_ID): cv.comp_entity_ids,
                    vol.Required(ATTR_VALUE_KWH): vol.Coerce(float),
                }
            ),
        )
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: EnergyDeviceBridgeConfigEntry
) -> bool:
    """Unload a config entry."""
    runtime_data = entry.runtime_data
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        runtime_data.dismiss_all_issues(hass)
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: EnergyDeviceBridgeConfigEntry
) -> None:
    """Remove bridge storage without changing recorder history or statistics."""
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data is not None:
        runtime_data.dismiss_all_issues(hass)
    await EnergyDeviceBridgeStore(hass, entry.entry_id).async_remove()


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: EnergyDeviceBridgeConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """Delete one bridge device by removing the owning config entry."""
    if config_entry.entry_id not in device_entry.config_entries:
        return False
    if not any(identifier[0] == DOMAIN for identifier in device_entry.identifiers):
        return False
    await hass.config_entries.async_remove(config_entry.entry_id)
    return True
