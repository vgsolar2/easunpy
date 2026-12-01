"""The Easun ISolar Inverter integration."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
import homeassistant.helpers.config_validation as cv
import voluptuous as vol
import logging

_LOGGER = logging.getLogger(__name__)

DOMAIN = "easun_inverter"

# List of platforms to support. There should be a matching .py file for each,
# eg. switch.py and sensor.py
PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.SELECT, Platform.NUMBER, Platform.SWITCH]

# Use config_entry_only_config_schema since we only support config flow
CONFIG_SCHEMA = cv.config_entry_only_config_schema("easun_inverter")

async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", config_entry.version)

    if config_entry.version < 4:
        new_data = {**config_entry.data}
        
        # Add model with default value if it doesn't exist
        if "model" not in new_data:
            new_data["model"] = "ISOLAR_SMG_II_11K"
            
        # Update the entry with new data and version
        hass.config_entries.async_update_entry(
            config_entry,
            data=new_data,
            version=4
        )
        _LOGGER.info("Migration to version %s successful", 4)

    return True

async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Easun ISolar Inverter component."""
    _LOGGER.debug("Setting up Easun ISolar Inverter component")
    return True

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Easun ISolar Inverter from a config entry."""
    if entry.version < 4:
        if not await async_migrate_entry(hass, entry):
            return False

    model = entry.data["model"]  # No default - should be required
    _LOGGER.warning(f"Setting up inverter with model: {model}, config data: {entry.data}")
    
    # Initialize domain data
    hass.data.setdefault(DOMAIN, {})
    
    # Forward sensor first so the coordinator is initialized before control platforms
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SELECT, Platform.NUMBER, Platform.SWITCH])

    if not hass.services.has_service(DOMAIN, "probe_registers"):
        async def handle_probe_registers(call: ServiceCall) -> dict:
            """Read config registers (600-695) and optionally test FC 0x06/0x10 writes."""
            test_write_reg = call.data.get("test_write_reg")
            results = {}
            for eid, edata in hass.data.get(DOMAIN, {}).items():
                coordinator = edata.get("coordinator") if isinstance(edata, dict) else None
                if coordinator is not None:
                    res = await coordinator.async_probe_registers(test_write_reg=test_write_reg)
                    _LOGGER.warning("Easun probe_registers (%s): %s", eid, res)
                    results[eid] = res
            return results

        hass.services.async_register(
            DOMAIN,
            "probe_registers",
            handle_probe_registers,
            schema=vol.Schema({vol.Optional("test_write_reg"): vol.Coerce(int)}),
            supports_response=SupportsResponse.OPTIONAL,
        )
    
    return True

async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading Easun ISolar Inverter config entry")
    
    # Cleanup any update listeners and close open Modbus TCP socket
    if entry.entry_id in hass.data[DOMAIN]:
        entry_data = hass.data[DOMAIN][entry.entry_id]
        for key in ("update_listener", "config_update_listener"):
            unsub = entry_data.pop(key, None)
            if unsub:
                _LOGGER.debug("Cancelling %s", key)
                unsub()
        if "coordinator" in entry_data:
            await entry_data["coordinator"].async_close()
    
    # Unload the sensor platform
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    
    # Clean up domain data
    if unload_ok and entry.entry_id in hass.data[DOMAIN]:
        _LOGGER.debug("Removing entry data")
        hass.data[DOMAIN].pop(entry.entry_id)

    if unload_ok and not hass.data.get(DOMAIN) and hass.services.has_service(DOMAIN, "probe_registers"):
        hass.services.async_remove(DOMAIN, "probe_registers")
    
    return unload_ok 