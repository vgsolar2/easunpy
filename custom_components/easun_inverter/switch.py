"""Support for Easun Inverter switch entities."""
from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import EasunEntity, setup_configured_entities

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SwitchSpec:
    """Declarative specification for an inverter boolean setting."""

    register_key: str
    name: str


SWITCH_SPECS: tuple[SwitchSpec, ...] = (
    SwitchSpec("op2_output_allowed", "OP2 Output Allowed"),
    SwitchSpec("battery_eq_enable", "Battery Eq Mode Enable"),
    SwitchSpec("lcd_backlight", "LCD Backlight Always On"),
    SwitchSpec("lcd_auto_return", "LCD Auto Return"),
    SwitchSpec("energy_saving_mode", "Energy Saving Mode"),
    SwitchSpec("overload_auto_restart", "Overload Auto Restart"),
    SwitchSpec("overtemp_auto_restart", "Over-Temperature Auto Restart"),
    SwitchSpec("overload_transfer_bypass", "Overload Transfer to Bypass"),
    SwitchSpec("dry_contact_mode", "Dry Contact Ground Box Mode"),
    SwitchSpec("auto_mains_output", "Automatic Mains Output"),
    SwitchSpec("remote_switch", "Remote Power Switch"),
)


class EasunSwitch(EasunEntity, SwitchEntity):
    """Representation of an Easun Inverter switch entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, data_collector, spec: SwitchSpec, entry_id: str) -> None:
        self._is_on: bool | None = None
        super().__init__(data_collector, spec.register_key, spec.name, "config", spec.register_key, entry_id)

    def _apply_collector_value(self, value) -> None:
        self._is_on = bool(value) if value is not None else None

    @property
    def is_on(self) -> bool | None:
        return self._is_on

    async def async_turn_on(self, **kwargs) -> None:
        if await self._write_and_refresh(1):
            self._is_on = True
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs) -> None:
        if await self._write_and_refresh(0):
            self._is_on = False
            self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Easun Inverter switch entities."""
    setup_configured_entities(hass, config_entry, add_entities, SWITCH_SPECS, EasunSwitch)
