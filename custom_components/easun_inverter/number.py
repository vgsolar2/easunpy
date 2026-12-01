"""Support for Easun Inverter number entities."""
from __future__ import annotations

from dataclasses import dataclass
import logging

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    EntityCategory,
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import EasunEntity, setup_configured_entities

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class NumberSpec:
    """Declarative specification for an inverter numeric setting."""

    register_key: str
    name: str
    unit: str
    min_value: float
    max_value: float
    step: float


NUMBER_SPECS: tuple[NumberSpec, ...] = (
    NumberSpec("op2_overload_alarm", "OP2 Overload Alarm", PERCENTAGE, 10, 100, 1),
    NumberSpec("battery_overvoltage_protection", "Battery Overvoltage Protection", UnitOfElectricPotential.VOLT, 48.0, 66.0, 0.1),
    NumberSpec("bulk_charging_voltage", "Maximum Charging Voltage", UnitOfElectricPotential.VOLT, 48.0, 64.0, 0.1),
    NumberSpec("floating_charging_voltage", "Floating Charge Voltage", UnitOfElectricPotential.VOLT, 48.0, 64.0, 0.1),
    NumberSpec("float_waiting_time", "Constant Pressure to Float Waiting Time", UnitOfTime.MINUTES, 0, 900, 1),
    NumberSpec("max_charging_current", "Maximum Charging Current", UnitOfElectricCurrent.AMPERE, 0.0, 200.0, 1.0),
    NumberSpec("max_mains_charging_current", "Maximum Mains Charging Current", UnitOfElectricCurrent.AMPERE, 0.0, 200.0, 1.0),
    NumberSpec("max_discharge_current_protection", "Maximum Discharge Current Protection", UnitOfElectricCurrent.AMPERE, 0, 300, 1),
    NumberSpec("mains_discharge_recovery_voltage", "Mains Mode Battery Discharge Recovery Point", UnitOfElectricPotential.VOLT, 0.0, 60.0, 0.1),
    NumberSpec("mains_low_voltage_protection", "Mains Mode Battery Low Voltage Protection", UnitOfElectricPotential.VOLT, 40.0, 60.0, 0.1),
    NumberSpec("offgrid_op1_low_voltage_protection", "Off-Grid Mode OP1 Low Voltage Protection", UnitOfElectricPotential.VOLT, 40.0, 60.0, 0.1),
    NumberSpec("offgrid_low_voltage_protection", "Off-Grid Mode Battery Low Voltage Protection", UnitOfElectricPotential.VOLT, 38.0, 58.0, 0.1),
    NumberSpec("ac_low_dc_protection_soc", "Low DC Protection SOC in AC Mode", PERCENTAGE, 0, 100, 1),
    NumberSpec("ac_low_dc_recovery_soc", "Low DC Recovery SOC in AC Mode", PERCENTAGE, 0, 100, 1),
    NumberSpec("battery_low_cutoff_soc", "Battery Low Cut Off SOC", PERCENTAGE, 0, 100, 1),
    NumberSpec("offgrid_op1_protection_soc", "Off-Grid Mode OP1 Protection SOC", PERCENTAGE, 0, 100, 1),
    NumberSpec("eq_charging_voltage", "Eq Charging Voltage", UnitOfElectricPotential.VOLT, 48.0, 64.0, 0.1),
    NumberSpec("eq_time", "Eq Time", UnitOfTime.MINUTES, 5, 900, 5),
    NumberSpec("eq_timeout_exit", "Eq Timeout Exit", UnitOfTime.MINUTES, 5, 900, 5),
    NumberSpec("eq_charging_interval", "Eq Charging Interval", UnitOfTime.DAYS, 0, 90, 1),
)


class EasunNumber(EasunEntity, NumberEntity):
    """Representation of an Easun Inverter number entity."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX

    def __init__(self, data_collector, spec: NumberSpec, entry_id: str) -> None:
        self._unit = spec.unit
        self._min_value = spec.min_value
        self._max_value = spec.max_value
        self._step = spec.step
        self._scale = data_collector._isolar.model_config.get_scale_factor(spec.register_key)
        self._value: float | None = None
        super().__init__(data_collector, spec.register_key, spec.name, "config", spec.register_key, entry_id)

    def _apply_collector_value(self, value) -> None:
        if value is None:
            self._value = None
        else:
            self._value = round(value, 2) if self._scale < 1.0 else value

    @property
    def native_value(self) -> float | None:
        return self._value

    @property
    def native_unit_of_measurement(self) -> str:
        return self._unit

    @property
    def native_min_value(self) -> float:
        return self._min_value

    @property
    def native_max_value(self) -> float:
        return self._max_value

    @property
    def native_step(self) -> float:
        return self._step

    async def async_set_native_value(self, value: float) -> None:
        raw_value = int(round(value / self._scale))
        _LOGGER.info(f"Setting {self._name} to {value} (raw={raw_value})")
        if await self._write_and_refresh(raw_value):
            self._value = value
            self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Easun Inverter number entities."""
    setup_configured_entities(hass, config_entry, add_entities, NUMBER_SPECS, EasunNumber)
