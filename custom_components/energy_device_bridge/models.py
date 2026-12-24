"""Configuration and persisted state for one appliance."""

from dataclasses import dataclass, fields
from typing import Any

from .const import (
    CONF_CONSUMER_NAME,
    CONF_CONSUMER_UUID,
    CONF_SOURCE_ENERGY_ENTITY_ID,
    CONF_SOURCE_POWER_ENTITY_ID,
)


@dataclass(slots=True)
class ConsumerConfig:
    consumer_uuid: str
    consumer_name: str
    source_power_entity_id: str | None
    source_energy_entity_id: str | None


@dataclass(slots=True)
class EnergyTrackerState:
    """Field names are also the version 1 storage keys."""

    virtual_total_kwh: float = 0.0
    last_source_entity_id: str | None = None
    last_source_energy_value_kwh: float | None = None
    last_valid_source_sample_ts: str | None = None
    ignored_negative_delta_count: int = 0
    reset_detected_count: int = 0
    current_normalized_source_unit: str | None = None
    awaiting_non_zero_after_zero_drop: bool = False
    last_zero_drop_at: str | None = None
    zero_drop_count: int = 0
    lower_value_count: int = 0
    last_lower_value_event: dict[str, Any] | None = None
    pending_kwh: float | None = None
    pending_ts: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in _STATE_KEYS}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> 'EnergyTrackerState':
        # Ignore replay metadata left by upstream versions.
        if not data:
            return cls()
        return cls(**{key: data[key] for key in _STATE_KEYS if key in data})


_STATE_KEYS = tuple(field.name for field in fields(EnergyTrackerState))


def resolve_consumer_config(data: dict[str, Any]) -> ConsumerConfig:
    return ConsumerConfig(
        consumer_uuid=data[CONF_CONSUMER_UUID],
        consumer_name=data[CONF_CONSUMER_NAME],
        source_power_entity_id=data.get(CONF_SOURCE_POWER_ENTITY_ID),
        source_energy_entity_id=data.get(CONF_SOURCE_ENERGY_ENTITY_ID),
    )
