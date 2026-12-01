"""Support for Easun Inverter select entities."""
from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import EasunEntity, setup_configured_entities

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SelectSpec:
    """Declarative specification for an inverter select setting."""

    register_key: str
    name: str
    options: dict[int, str]


SELECT_SPECS: tuple[SelectSpec, ...] = (
    SelectSpec("output_mode", "Output Mode", {0: "Single", 1: "Parallel", 2: "3P1", 3: "3P2", 4: "3P3", 5: "2P1", 6: "2P2"}),
    SelectSpec("output_source_priority", "Output Source Priority", {1: "SUB", 2: "SBU", 3: "SUF"}),
    SelectSpec("secondary_output_priority", "Secondary Output Priority", {0: "OFF", 1: "SUB", 2: "SBU", 3: "SUF"}),
    SelectSpec("output_voltage_setting", "Output Voltage Setting", {2200: "220V", 2300: "230V", 2400: "240V"}),
    SelectSpec("output_frequency_setting", "Output Frequency Setting", {5000: "50Hz", 6000: "60Hz"}),
    SelectSpec("battery_type", "Battery Type", {0: "AGM", 1: "FLD", 2: "USER", 4: "Li2", 6: "Li4", 8: "LiB"}),
    SelectSpec("charger_source_priority", "Charger Source Priority", {1: "SOF", 2: "SNU", 3: "OSO", 4: "SOR"}),
    SelectSpec("secondary_charging_priority", "Secondary Charging Priority", {0: "OFF", 1: "SOF", 2: "SNU", 3: "OSO", 4: "SOR"}),
    SelectSpec("input_mode", "Input Mode", {0: "APL", 1: "UPS", 2: "GNT"}),
    SelectSpec("buzzer_mode", "Buzzer Mode", {0: "Beeps OFF", 1: "Beeps ON", 2: "Mute on input change", 3: "Beeps only in fault"}),
    SelectSpec("boot_method", "Boot Method", {0: "Local or remote", 1: "Only local", 2: "Only remote"}),
)


class EasunSelect(EasunEntity, SelectEntity):
    """Representation of an Easun Inverter select entity."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, data_collector, spec: SelectSpec, entry_id: str) -> None:
        self._options_map = spec.options
        self._reverse_options_map = {label: val for val, label in spec.options.items()}
        self._current_option: str | None = None
        super().__init__(data_collector, spec.register_key, spec.name, "config", spec.register_key, entry_id)

    def _apply_collector_value(self, value) -> None:
        self._current_option = self._options_map.get(value) if value is not None else None

    @property
    def options(self) -> list[str]:
        return list(self._options_map.values())

    @property
    def current_option(self) -> str | None:
        return self._current_option

    async def async_select_option(self, option: str) -> None:
        if option not in self._reverse_options_map:
            _LOGGER.error(f"Invalid option selected for {self._name}: {option}")
            return
        value = self._reverse_options_map[option]
        _LOGGER.info(f"Setting {self._name} to {option} (value: {value})")
        if await self._write_and_refresh(value):
            self._current_option = option
            self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Easun Inverter select entities."""
    setup_configured_entities(hass, config_entry, add_entities, SELECT_SPECS, EasunSelect)
