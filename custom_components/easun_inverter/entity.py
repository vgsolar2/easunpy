"""Shared entity base class and helpers for Easun Inverter."""
from __future__ import annotations

import logging
from typing import Any, Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DOMAIN

_LOGGER = logging.getLogger(__name__)


class EasunEntity:
    """Base mixin for entities backed by DataCollector."""

    def __init__(
        self,
        data_collector,
        entity_id_suffix: str,
        name: str,
        data_type: str,
        data_attr: str,
        entry_id: str | None = None,
    ) -> None:
        self._data_collector = data_collector
        self._id = entity_id_suffix
        self._name = name
        self._data_type = data_type
        self._data_attr = data_attr
        self._available = True
        self._entry_id = entry_id
        self._data_collector.register_sensor(self)

    def _read_collector_value(self) -> tuple[bool, Any]:
        """Read current value from DataCollector; returns (has_container, value)."""
        data = self._data_collector.get_data(self._data_type)
        if not data:
            return False, None
        if isinstance(data, dict):
            return True, data.get(self._data_attr)
        return True, getattr(data, self._data_attr, None)

    def _apply_collector_value(self, value: Any) -> None:
        """Apply a newly fetched value to entity state."""
        raise NotImplementedError

    def update_from_collector(self) -> None:
        """Update entity state from data collector."""
        try:
            has_data, value = self._read_collector_value()
            if has_data:
                self._apply_collector_value(value)
                self._available = True
            else:
                _LOGGER.warning(f"No {self._data_type} data available for {self._name}")
                self._available = False
        except Exception as err:
            _LOGGER.error(f"Error updating {self._name}: {err}")
            self._available = False

        self.async_write_ha_state()

    async def _write_and_refresh(self, raw_value: int) -> bool:
        """Write a raw integer register value under lock and refresh collector."""
        return await self._data_collector.async_write_register(self._data_attr, raw_value)

    @property
    def name(self) -> str:
        """Return the display name of the entity."""
        return f"Easun {self._name}"

    @property
    def unique_id(self) -> str:
        """Return a unique ID."""
        return f"easun_inverter_{self._id}"

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return self._available

    @property
    def should_poll(self) -> bool:
        """Return False as entity is updated by DataCollector."""
        return False


def setup_configured_entities(
    hass,
    config_entry: ConfigEntry,
    add_entities: AddEntitiesCallback,
    specs: Iterable[Any],
    factory: Callable[[Any, Any, str], Any],
) -> None:
    """Create entities for specs whose registers exist on the configured model."""
    data_collector = hass.data[DOMAIN][config_entry.entry_id]["coordinator"]
    model_config = data_collector._isolar.model_config
    entities = [
        factory(data_collector, spec, config_entry.entry_id)
        for spec in specs
        if (model_config.get_address(spec.register_key) or 0) > 0
    ]
    if entities:
        add_entities(entities, False)
