# Energy Device Bridge

[![Tests](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/validate.yml/badge.svg)](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/validate.yml)
[![Hassfest](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/hassfest.yml/badge.svg)](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/hassfest.yml)
[![HACS validation](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/hacs.yml/badge.svg)](https://github.com/Codetector1374/Energy-Device-Bridge/actions/workflows/hacs.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-blue)](./LICENSE)

Give an appliance a stable Home Assistant energy sensor even when you move, replace, or remove its smart plug. Add the **bridge energy sensor** to the Energy dashboard as an individual device. Don't also count the physical meter for the same appliance.

This fork of [Hellsing's Energy Device Bridge](https://github.com/Hellsing/energy-device-bridge) uses the same `energy_device_bridge` domain. Install only one copy. This fork tracks live readings only. It does not backfill history or purge Recorder data when an entry is removed. Before upgrading, back up Home Assistant and remove any automations that call the former history import or Recorder cleanup actions.

## Installation

Requires Home Assistant Core **2026.10.4 or newer**.

- **HACS:** Add `https://github.com/Codetector1374/Energy-Device-Bridge` under **HACS → Custom repositories**, type **Integration**. Download Energy Device Bridge from this fork.
- **Manual:** Copy the entire `custom_components/energy_device_bridge` folder into `config/custom_components/`, replacing any existing copy rather than merging folders.

Restart Home Assistant. Go to **Settings → Devices & services → Add integration → Energy Device Bridge**. Create one entry per appliance. You can start with just a name and assign a meter later.

## Assigning a meter

Choose a cumulative **energy** sensor in Wh or kWh, ideally with state class `total` or `total_increasing`. Optionally select the same meter's **power** sensor in W or kW. A source can belong to only one appliance. Bridge sensors cannot be sources.

The bridge exposes energy in kWh (`total_increasing`) and optional power in kW (`measurement`). The first valid energy reading establishes a baseline. For example, if a used plug reads 1,350 kWh when attached and 1,350.4 kWh later, the appliance gains **0.4 kWh**.

- **Meter offline:** Leave it assigned. The bridge keeps its total and baseline across outages and restarts so it can count the difference when the meter returns.
- **Moving a plug:** Clear its source assignments in the integration configuration before moving it. The appliance keeps its total, and an existing power sensor becomes unavailable. Assigning another plug, even the same plug later, starts a new baseline without counting usage while detached.
- **Replacing a plug:** Change the source in the existing entry rather than deleting the appliance. Removing an entry discards its tracker state; retaining Recorder statistics does not restore that state.

## Handling odd readings

The bridge adds positive changes to the total. A lower nonzero reading is held for confirmation rather than immediately changing the baseline. A temporary dip followed by a return to the old reading should not count as new consumption.

| Option | Behavior |
|---|---|
| Source zero-drop handling | `accept_zero_as_new_cycle` (default) treats zero as a reset. Choose `ignore_zero_until_non_zero` for meters that briefly report zero; the next nonzero reading establishes a baseline. |
| Notify on lower non-zero | Enable persistent notifications for lower nonzero readings. Off by default. |
| Maximum power (W) | Set a plausible upper bound on average power between energy readings to screen out implausible jumps. Use `0` (default) to disable the limit. Allow headroom for rounding and irregular reporting. |

Check **Settings → Repairs** for source problems. If the meter has a new, known-good reading, adopt it as a baseline to resume tracking without adding the gap.

## Maintenance

Target the **bridge energy sensor** in **Developer Tools → Actions**:

| Action | Effect |
|---|---|
| `energy_device_bridge.adopt_current_source_as_baseline` | Use the current source reading without changing the accumulated total. Also available as a button. |
| `energy_device_bridge.reset_tracker` | Reset the tracker to zero. Also available as a button. |
| `energy_device_bridge.set_virtual_total` | Set the total to `value_kwh` in kWh. This does not populate earlier hours on the Energy dashboard. |

Manual changes can affect how Home Assistant interprets consumption. Don't reset the tracker just to change plugs.

## Development and support

Use Python 3.14.2 or newer in the 3.14 series. Install `requirements_test.txt` and run `python -m pytest tests/components/energy_device_bridge -q` on the fixture package's supported Core (2026.10.4). For the clean installation test, install `homeassistant==2026.12.3` in a separate environment and run `python tests/clean_install.py`. The [test workflow](.github/workflows/validate.yml) checks clean installation on both versions.

To report a problem, download diagnostics from the integration menu and [open an issue in this fork](https://github.com/Codetector1374/Energy-Device-Bridge/issues). Include the Core version and the physical meter readings around the incident.
