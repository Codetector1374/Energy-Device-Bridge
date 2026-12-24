"""Accumulate energy from a cumulative source counter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

from homeassistant.const import UnitOfEnergy

from .const import DEFAULT_MAX_POWER_W, ZERO_DROP_POLICY_IGNORE_ZERO_UNTIL_NON_ZERO
from .models import EnergyTrackerState

LOWER_VALUE_EPSILON = 1e-9


@dataclass(slots=True)
class ApplySampleResult:
    """An unresolved anomaly or a confirmed non-zero reset to notify about."""

    anomaly: bool = False
    previous_kwh: float | None = None
    reset_kwh: float | None = None


def set_baseline(
    tracker: EnergyTrackerState,
    source_entity_id: str | None = None,
    source_kwh: float | None = None,
    sample_ts_iso: str | None = None,
) -> None:
    """Replace or clear the accepted reading and discard any tentative reset."""
    tracker.last_source_entity_id = source_entity_id
    tracker.last_source_energy_value_kwh = source_kwh
    tracker.last_valid_source_sample_ts = sample_ts_iso
    tracker.current_normalized_source_unit = (
        UnitOfEnergy.KILO_WATT_HOUR if source_kwh is not None else None
    )
    tracker.pending_kwh = None
    tracker.pending_ts = None
    tracker.awaiting_non_zero_after_zero_drop = False


def apply_source_sample(
    tracker: EnergyTrackerState,
    *,
    source_entity_id: str,
    source_kwh: float,
    sample_ts_iso: str,
    zero_drop_policy: str,
    max_power_w: float = DEFAULT_MAX_POWER_W,
) -> ApplySampleResult:
    """Only advance the accepted counter on plausible consumption or confirmed reset."""
    if not isfinite(source_kwh) or source_kwh < 0:
        return ApplySampleResult(anomaly=True)

    previous = tracker.last_source_energy_value_kwh
    if tracker.last_source_entity_id != source_entity_id or previous is None:
        set_baseline(tracker, source_entity_id, source_kwh, sample_ts_iso)
        return ApplySampleResult()

    delta = source_kwh - previous
    start = tracker.last_valid_source_sample_ts
    pending = tracker.pending_kwh
    reset = delta < -LOWER_VALUE_EPSILON
    if reset:
        # A duplicate (including setup after reload) cannot confirm a reset.
        # A rebound to the accepted reading or above bypasses this branch.
        if pending is None or source_kwh < pending - LOWER_VALUE_EPSILON:
            zero = source_kwh <= LOWER_VALUE_EPSILON
            tracker.pending_kwh = source_kwh
            tracker.pending_ts = sample_ts_iso
            tracker.awaiting_non_zero_after_zero_drop = (
                zero and zero_drop_policy == ZERO_DROP_POLICY_IGNORE_ZERO_UNTIL_NON_ZERO
            )
            tracker.ignored_negative_delta_count += 1
            if zero:
                tracker.zero_drop_count += 1
                tracker.last_zero_drop_at = sample_ts_iso
            else:
                tracker.lower_value_count += 1
            tracker.last_lower_value_event = {
                "kind": "zero_drop" if zero else "lower_non_zero",
                "source_entity_id": source_entity_id,
                "previous_kwh": previous,
                "new_kwh": source_kwh,
                "timestamp": sample_ts_iso,
            }
            return ApplySampleResult(anomaly=True)
        delta = source_kwh - pending
        if delta <= LOWER_VALUE_EPSILON:
            return ApplySampleResult(anomaly=True)
        start = tracker.pending_ts

    if delta > LOWER_VALUE_EPSILON and max_power_w > 0 and start:
        elapsed = datetime.fromisoformat(sample_ts_iso) - datetime.fromisoformat(start)
        limit_kwh = max_power_w * elapsed.total_seconds() / 3_600_000
        if delta > limit_kwh + LOWER_VALUE_EPSILON:
            return ApplySampleResult(anomaly=True)

    if reset and tracker.awaiting_non_zero_after_zero_drop:
        delta = 0.0
    if delta > LOWER_VALUE_EPSILON:
        total = tracker.virtual_total_kwh + delta
        if not isfinite(total):
            return ApplySampleResult(anomaly=True)
        tracker.virtual_total_kwh = total
    elif not reset:
        # A repeated value on reload is not a new source observation.
        sample_ts_iso = start or sample_ts_iso

    result = ApplySampleResult()
    if reset:
        tracker.reset_detected_count += 1
        if pending is not None and pending > LOWER_VALUE_EPSILON:
            result.previous_kwh = previous
            result.reset_kwh = pending
    set_baseline(tracker, source_entity_id, source_kwh, sample_ts_iso)
    return result
