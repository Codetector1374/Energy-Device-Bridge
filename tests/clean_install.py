"""Exercise the real config flow, Recorder and reload in a temporary home."""

import asyncio
from pathlib import Path
import shutil
import tempfile

from homeassistant import bootstrap, loader
from homeassistant.const import __version__
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.recorder import get_instance

DOMAIN = "energy_device_bridge"
SOURCE = "sensor.plug_kwh"


async def run(root: str) -> None:
    hass = HomeAssistant(root)
    loader.async_setup(hass)
    hass.config.skip_pip = True
    assert await bootstrap.async_from_config_dict({"recorder": {}, "sensor": []}, hass)
    await hass.async_start()

    def update(value: float) -> None:
        hass.states.async_set(SOURCE, value, {
            "unit_of_measurement": "kWh",
            "device_class": "energy",
            "state_class": "total_increasing",
        })

    try:
        assert "recorder" in hass.config.components
        update(1350)
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"consumer_name": "Pilot", "source_energy_entity_id": SOURCE}
        )
        assert result["type"] == "create_entry", result
        entry = result["result"]
        await hass.async_block_till_done()
        entity = er.async_get(hass).async_get_entity_id(
            "sensor", DOMAIN, entry.data["consumer_uuid"] + "_energy"
        )
        assert float(hass.states.get(entity).state) == 0
        update(1350.5)
        await hass.async_block_till_done()
        assert float(hass.states.get(entity).state) == 0.5
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert float(hass.states.get(entity).state) == 0.5
        update(1350.75)
        await hass.async_block_till_done()
        await get_instance(hass).async_block_till_done()
        assert float(hass.states.get(entity).state) == 0.75
        print(f"Core {__version__}: {entity} retained its baseline across reload")
    finally:
        await hass.async_stop()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        component = Path("custom_components") / DOMAIN
        shutil.copytree(component, Path(root) / component)
        asyncio.run(run(root))
