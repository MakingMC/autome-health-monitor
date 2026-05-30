"""Sensor platform for Autome Health Monitor.

Exposes three summary sensors and attaches the full device health report to the
health percentage sensor for the Autome Admin portal.
"""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import AutomeHealthCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Autome Health summary sensors."""
    coordinator: AutomeHealthCoordinator = hass.data[DOMAIN][entry.entry_id]

    async_add_entities(
        [
            AutomeTotalDevicesSensor(coordinator, entry),
            AutomeHealthyDevicesSensor(coordinator, entry),
            AutomeHealthPercentageSensor(coordinator, entry),
        ]
    )


class _AutomeHealthBaseSensor(CoordinatorEntity[AutomeHealthCoordinator], SensorEntity):
    """Base class for Autome Health summary sensors."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: AutomeHealthCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._entry = entry

    @property
    def device_info(self) -> dict:
        """Group all Autome Health sensors under one HA device."""
        return {
            "identifiers": {(DOMAIN, "autome_health")},
            "name": "Autome Health",
            "manufacturer": "Autome Electronics",
            "model": "Health Monitor",
        }


class AutomeTotalDevicesSensor(_AutomeHealthBaseSensor):
    """Total number of monitored Home Assistant devices."""

    _attr_name = "Total Devices"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:devices"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_total_devices"

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data:
            return self.coordinator.data["summary"]["total_devices"]
        return None


class AutomeHealthyDevicesSensor(_AutomeHealthBaseSensor):
    """Number of healthy Home Assistant devices."""

    _attr_name = "Healthy Devices"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:check-circle"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_healthy_devices"

    @property
    def native_value(self) -> int | None:
        if self.coordinator.data:
            return self.coordinator.data["summary"]["healthy_devices"]
        return None


class AutomeHealthPercentageSensor(_AutomeHealthBaseSensor):
    """Percentage of devices in a healthy state."""

    _attr_name = "Health Percentage"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "%"
    _attr_icon = "mdi:heart-pulse"

    @property
    def unique_id(self) -> str:
        return f"{self._entry.entry_id}_health_percentage"

    @property
    def native_value(self) -> float | None:
        if self.coordinator.data:
            return self.coordinator.data["summary"]["health_percentage"]
        return None

    @property
    def extra_state_attributes(self) -> dict:
        """Expose the full device report as attributes for external consumers."""
        if not self.coordinator.data:
            return {}
        return {
            "schema_version": self.coordinator.data.get("schema_version"),
            "generated_at": self.coordinator.data.get("generated_at"),
            "summary": self.coordinator.data["summary"],
            "devices": self.coordinator.data["devices"],
            "entities": self.coordinator.data.get("entities", []),
            "push": self.coordinator.data.get("push", {}),
        }
