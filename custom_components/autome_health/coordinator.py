"""Coordinator for Autome Health Monitor - builds device-level health reports."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import (
    DEFAULT_INCLUDE_DOMAINS,
    DOMAIN,
    HEALTH_STATUS_DEGRADED,
    HEALTH_STATUS_HEALTHY,
    HEALTH_STATUS_UNKNOWN,
    UNHEALTHY_STATES,
)

_LOGGER = logging.getLogger(__name__)

_FILTERED_ATTRIBUTE_KEYS = {
    "icon",
    "entity_picture",
    "supported_color_modes",
    "supported_features",
}

_PRIMARY_DEVICE_DOMAINS = {"climate", "light"}
_LIGHT_SWITCH_KEYWORDS = (
    "cabinet",
    "christmas",
    "dimmer",
    "lamp",
    "light",
    "lighting",
)
_SAFETY_SENSOR_DOMAINS = {"binary_sensor", "sensor"}
_SAFETY_DEVICE_CLASSES = {
    "carbon_monoxide",
    "gas",
    "heat",
    "smoke",
}
_SAFETY_KEYWORDS = (
    "carbon monoxide",
    "co alarm",
    "co detector",
    "fire alarm",
    "heat detector",
    "smoke",
)
_SUPPORTED_SIBLING_DOMAINS = {
    "binary_sensor",
    "climate",
    "light",
    "sensor",
    "switch",
}
_HEALTH_SIGNAL_DEVICE_CLASSES = {
    "battery",
    "connectivity",
    "power",
    "problem",
    "signal_strength",
    "timestamp",
    "voltage",
}
_BINARY_PROBLEM_DEVICE_CLASSES = {
    "battery",
    "connectivity",
    "problem",
}
_HEALTH_SIGNAL_KEYWORDS = (
    "battery",
    "battery level",
    "connectivity",
    "end of life",
    "end-of-life",
    "end_of_life",
    "failure",
    "fault",
    "hardware",
    "last seen",
    "last_seen",
    "linkquality",
    "low battery",
    "malfunction",
    "node status",
    "node_status",
    "offline",
    "problem",
    "replace",
    "replacement",
    "rssi",
    "signal",
    "tamper",
    "trouble",
    "voltage",
)
_IGNORED_ACTIVITY_KEYWORDS = (
    "alarm silenced",
    "carbon monoxide detected",
    "co detected",
    "idle",
    "low battery level",
    "alarm test",
    "smoke detected",
    "smoke alarm test",
    "smoke_alarm_test",
)


class AutomeHealthCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll HA state and aggregate it into device-level health."""

    def __init__(
        self,
        hass: HomeAssistant,
        polling_interval: int,
        heartbeat_interval: int,
        full_sync_interval: int,
        include_domains: list[str],
        portal_url: str,
        sync_token: str,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=polling_interval),
        )
        self._include_domains = include_domains or DEFAULT_INCLUDE_DOMAINS
        self._heartbeat_interval = timedelta(seconds=heartbeat_interval)
        self._full_sync_interval = timedelta(seconds=full_sync_interval)
        self._portal_url = portal_url.rstrip("/") if portal_url else ""
        self._sync_token = sync_token.strip()
        self._last_push_error: str | None = None
        self._last_push_success_at: str | None = None
        self._last_push_type: str | None = None
        self._last_payload_hash: str | None = None
        self._last_cloud_push_at: datetime | None = None
        self._last_full_sync_at: datetime | None = None
        self._force_full_sync = False

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch fresh state for all monitored entities and group by device."""
        entity_registry = er.async_get(self.hass)
        device_registry = dr.async_get(self.hass)
        area_registry = ar.async_get(self.hass)

        all_states = self.hass.states.async_all(self._include_domains)
        entity_records: list[tuple[Any, Any, Any, dict[str, Any]]] = []
        supported_device_ids: set[str] = set()
        standalone_supported_entities: set[str] = set()
        groups: dict[str, dict[str, Any]] = {}
        group_entities: dict[str, list[dict[str, Any]]] = defaultdict(list)

        for state in all_states:
            entity_entry = entity_registry.async_get(state.entity_id)
            device_id = getattr(entity_entry, "device_id", None)
            device_entry = device_registry.async_get(device_id) if device_id else None
            entity_record = self._entity_record(state, entity_entry, area_registry)

            entity_records.append((state, entity_entry, device_entry, entity_record))

            if self._is_primary_monitored_entity(
                entity_record,
                state,
                entity_entry,
                device_entry,
            ):
                if device_id:
                    supported_device_ids.add(device_id)
                else:
                    standalone_supported_entities.add(state.entity_id)

        for state, entity_entry, device_entry, entity_record in entity_records:
            device_id = getattr(entity_entry, "device_id", None)
            if device_id:
                if (
                    device_id not in supported_device_ids
                    or entity_record["domain"] not in _SUPPORTED_SIBLING_DOMAINS
                ):
                    continue
            elif state.entity_id not in standalone_supported_entities:
                continue

            if device_id:
                group_key = device_id
                if group_key not in groups:
                    groups[group_key] = self._device_record(
                        device_id,
                        device_registry.async_get(device_id),
                        entity_record,
                        area_registry,
                    )
            else:
                group_key = f"entity:{state.entity_id}"
                if group_key not in groups:
                    groups[group_key] = self._standalone_entity_record(entity_record)

            group_entities[group_key].append(entity_record)

        devices = [
            self._finalize_device_record(device_record, group_entities[group_key])
            for group_key, device_record in groups.items()
        ]
        devices.sort(key=lambda item: (item.get("area") or "", item["name"].lower()))
        flat_entities = sorted(
            [
                entity
                for device in devices
                for entity in device.get("entities", [])
            ],
            key=lambda item: item["entity_id"],
        )

        total_devices = len(devices)
        healthy_devices = sum(
            1 for device in devices if device["health"] == HEALTH_STATUS_HEALTHY
        )
        degraded_devices = sum(
            1 for device in devices if device["health"] == HEALTH_STATUS_DEGRADED
        )
        unknown_devices = sum(
            1 for device in devices if device["health"] == HEALTH_STATUS_UNKNOWN
        )
        total_entities = len(flat_entities)
        healthy_entities = sum(
            1 for entity in flat_entities if entity["health"] == HEALTH_STATUS_HEALTHY
        )
        degraded_entities = sum(
            1 for entity in flat_entities if entity["health"] == HEALTH_STATUS_DEGRADED
        )
        unknown_entities = sum(
            1 for entity in flat_entities if entity["health"] == HEALTH_STATUS_UNKNOWN
        )

        data = {
            "schema_version": 2,
            "generated_at": datetime.now(UTC).isoformat(),
            "devices": devices,
            "entities": flat_entities,
            "summary": {
                "total": total_devices,
                "total_devices": total_devices,
                "total_entities": total_entities,
                "healthy": healthy_devices,
                "healthy_devices": healthy_devices,
                "degraded": degraded_devices,
                "degraded_devices": degraded_devices,
                "unknown": unknown_devices,
                "unknown_devices": unknown_devices,
                "healthy_entities": healthy_entities,
                "degraded_entities": degraded_entities,
                "unknown_entities": unknown_entities,
                "health_percentage": round(
                    (healthy_devices / total_devices * 100)
                    if total_devices > 0
                    else 100,
                    1,
                ),
            },
            "push": self._push_status(),
        }
        push_payload = self._push_payload(data)
        payload_hash = self._payload_hash(push_payload)
        await self._async_maybe_push_to_portal(data, push_payload, payload_hash)
        data["push"] = self._push_status()
        return data

    def _is_primary_monitored_entity(
        self,
        entity_record: dict[str, Any],
        state,
        entity_entry,
        device_entry,
    ) -> bool:
        """Return True for customer-facing device types Autome should monitor."""
        domain = entity_record["domain"]
        if domain in _PRIMARY_DEVICE_DOMAINS:
            return True

        if domain == "switch":
            return any(
                keyword in self._searchable_entity_text(entity_record, entity_entry, device_entry)
                for keyword in _LIGHT_SWITCH_KEYWORDS
            )

        if domain not in _SAFETY_SENSOR_DOMAINS:
            return False

        device_class = entity_record.get("device_class")
        if device_class in _SAFETY_DEVICE_CLASSES:
            return True

        # Some smoke/CO integrations expose generic sensors, so use names as a
        # fallback only for safety-related domains.
        searchable_text = self._searchable_entity_text(
            entity_record,
            entity_entry,
            device_entry,
        )
        return any(keyword in searchable_text for keyword in _SAFETY_KEYWORDS)

    def _searchable_entity_text(
        self,
        entity_record: dict[str, Any],
        entity_entry,
        device_entry,
    ) -> str:
        """Collect common entity and device names for category matching."""
        return " ".join(
            str(value or "").lower()
            for value in (
                entity_record.get("name"),
                getattr(entity_entry, "original_name", None),
                getattr(device_entry, "name", None),
                getattr(device_entry, "name_by_user", None),
                getattr(device_entry, "model", None),
                getattr(device_entry, "manufacturer", None),
            )
        )

    async def async_force_full_sync(self) -> None:
        """Force the next refresh to push a full snapshot."""
        self._force_full_sync = True
        await self.async_request_refresh()

    async def _async_maybe_push_to_portal(
        self,
        data: dict[str, Any],
        push_payload: dict[str, Any],
        payload_hash: str,
    ) -> None:
        """Push a full report, delta report, or heartbeat only when needed."""
        if not self._portal_url or not self._sync_token:
            return

        now = datetime.now(UTC)
        full_sync_due = (
            self._last_full_sync_at is None
            or now - self._last_full_sync_at >= self._full_sync_interval
        )
        heartbeat_due = (
            self._last_cloud_push_at is None
            or now - self._last_cloud_push_at >= self._heartbeat_interval
        )
        changed = payload_hash != self._last_payload_hash

        if self._force_full_sync or full_sync_due:
            sync_type = "full"
            outbound_payload = {
                **push_payload,
                "payload_hash": payload_hash,
                "sync_type": sync_type,
            }
        elif changed:
            sync_type = "delta"
            outbound_payload = {
                **push_payload,
                "payload_hash": payload_hash,
                "sync_type": sync_type,
            }
        elif heartbeat_due:
            sync_type = "heartbeat"
            outbound_payload = self._heartbeat_payload(data, payload_hash)
        else:
            return

        if await self._async_push_to_portal(outbound_payload, sync_type):
            self._last_cloud_push_at = now
            self._last_payload_hash = payload_hash
            self._last_push_type = sync_type
            if sync_type == "full":
                self._last_full_sync_at = now
                self._force_full_sync = False

    def _push_payload(self, data: dict[str, Any]) -> dict[str, Any]:
        """Return a compact report for the admin portal ingest endpoint."""
        devices = [
            self._compact_device_record(device)
            for device in data.get("devices", [])
        ]

        return {
            "schema_version": data.get("schema_version"),
            "generated_at": data.get("generated_at"),
            "summary": data.get("summary", {}),
            "devices": devices,
        }

    def _heartbeat_payload(
        self,
        data: dict[str, Any],
        payload_hash: str,
    ) -> dict[str, Any]:
        """Return a minimal report that proves the integration is still alive."""
        return {
            "schema_version": data.get("schema_version"),
            "generated_at": data.get("generated_at"),
            "summary": data.get("summary", {}),
            "payload_hash": payload_hash,
            "sync_type": "heartbeat",
        }

    def _payload_hash(self, payload: dict[str, Any]) -> str:
        """Hash only stable health content, excluding generated_at timestamps."""
        stable_payload = {
            "summary": payload.get("summary", {}),
            "devices": payload.get("devices", []),
        }
        encoded = json.dumps(
            stable_payload,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        ).encode()
        return hashlib.sha256(encoded).hexdigest()

    def _compact_device_record(self, device: dict[str, Any]) -> dict[str, Any]:
        """Remove large registry details and entity attributes before pushing."""
        entities = [
            self._compact_entity_record(entity)
            for entity in device.get("entities", [])
        ]
        unhealthy_entities = [
            entity
            for entity in entities
            if entity.get("health") != HEALTH_STATUS_HEALTHY
        ]

        return {
            "device_id": device.get("device_id"),
            "entity_id": device.get("entity_id"),
            "name": device.get("name"),
            "area": device.get("area"),
            "manufacturer": device.get("manufacturer"),
            "model": device.get("model"),
            "sw_version": device.get("sw_version"),
            "hw_version": device.get("hw_version"),
            "source": device.get("source"),
            "state": device.get("state"),
            "health": device.get("health"),
            "domains": device.get("domains", []),
            "entity_count": device.get("entity_count", len(entities)),
            "healthy_entities": device.get("healthy_entities", 0),
            "degraded_entities": device.get("degraded_entities", 0),
            "unknown_entities": device.get("unknown_entities", 0),
            "entities": entities,
            "unhealthy_entities": unhealthy_entities,
            "last_changed": device.get("last_changed"),
            "last_updated": device.get("last_updated"),
        }

    def _compact_entity_record(self, entity: dict[str, Any]) -> dict[str, Any]:
        """Keep only the fields the admin portal displays."""
        return {
            "entity_id": entity.get("entity_id"),
            "name": entity.get("name"),
            "domain": entity.get("domain"),
            "device_class": entity.get("device_class"),
            "state": entity.get("state"),
            "health": entity.get("health"),
            "area": entity.get("area"),
            "attributes": {},
            "last_changed": entity.get("last_changed"),
            "last_updated": entity.get("last_updated"),
        }

    def _is_reportable_health_entity(self, entity: dict[str, Any]) -> bool:
        """Return True for health/diagnostic signals worth showing to staff."""
        if self._is_ignored_activity_entity(entity):
            return False

        device_class = entity.get("device_class")
        if device_class in _HEALTH_SIGNAL_DEVICE_CLASSES:
            return True

        searchable_text = self._searchable_health_entity_text(entity)
        return any(keyword in searchable_text for keyword in _HEALTH_SIGNAL_KEYWORDS)

    def _is_ignored_activity_entity(self, entity: dict[str, Any]) -> bool:
        searchable_text = self._searchable_health_entity_text(entity)
        return any(keyword in searchable_text for keyword in _IGNORED_ACTIVITY_KEYWORDS)

    def _searchable_health_entity_text(self, entity: dict[str, Any]) -> str:
        return " ".join(
            str(value or "").lower()
            for value in (
                entity.get("entity_id"),
                entity.get("name"),
                entity.get("device_class"),
            )
        )

    async def _async_push_to_portal(
        self,
        data: dict[str, Any],
        sync_type: str,
    ) -> bool:
        """Push the latest health snapshot to the Autome Admin portal."""
        if not self._portal_url or not self._sync_token:
            return False

        session = async_get_clientsession(self.hass)
        ingest_url = f"{self._portal_url}/api/ha/ingest"
        headers = {
            "Authorization": f"Bearer {self._sync_token}",
            "Content-Type": "application/json",
            "User-Agent": "AutomeHealthMonitor/1.3",
        }

        try:
            async with asyncio.timeout(20):
                async with session.post(
                    ingest_url,
                    json=data,
                    headers=headers,
                ) as response:
                    response_text = await response.text()

            if response.status >= 300:
                self._last_push_error = (
                    f"Admin portal returned HTTP {response.status}: "
                    f"{response_text[:250]}"
                )
                _LOGGER.warning("Autome Health push failed: %s", self._last_push_error)
                return False

            self._last_push_success_at = datetime.now(UTC).isoformat()
            self._last_push_error = None
            return True
        except Exception as err:  # noqa: BLE001 - keep HA updates alive on push errors
            self._last_push_error = str(err)
            _LOGGER.warning("Autome Health push failed: %s", err)
            return False

    def _push_status(self) -> dict[str, Any]:
        """Expose outbound sync status without exposing the token."""
        return {
            "enabled": bool(self._portal_url and self._sync_token),
            "portal_url": self._portal_url,
            "last_success_at": self._last_push_success_at,
            "last_push_type": self._last_push_type,
            "last_payload_hash": self._last_payload_hash,
            "last_full_sync_at": (
                self._last_full_sync_at.isoformat()
                if self._last_full_sync_at
                else None
            ),
            "last_error": self._last_push_error,
        }

    def _entity_record(
        self,
        state,
        entity_entry,
        area_registry,
    ) -> dict[str, Any]:
        """Build a compact health record for one Home Assistant entity."""
        raw_state = state.state
        area_id = getattr(entity_entry, "area_id", None)
        name = state.attributes.get("friendly_name") or state.entity_id
        device_class = state.attributes.get("device_class")

        return {
            "entity_id": state.entity_id,
            "name": name,
            "domain": state.entity_id.split(".", maxsplit=1)[0],
            "device_class": device_class,
            "state": raw_state,
            "health": self._health_for_state(
                raw_state,
                state.entity_id,
                name,
                device_class,
            ),
            "area": self._area_name(area_registry, area_id),
            "attributes": {
                key: value
                for key, value in state.attributes.items()
                if key not in _FILTERED_ATTRIBUTE_KEYS
            },
            "last_changed": state.last_changed.isoformat(),
            "last_updated": state.last_updated.isoformat(),
        }

    def _device_record(
        self,
        device_id: str,
        device_entry,
        first_entity: dict[str, Any],
        area_registry,
    ) -> dict[str, Any]:
        """Build a base device record from Home Assistant's device registry."""
        area_id = getattr(device_entry, "area_id", None)
        name = (
            getattr(device_entry, "name_by_user", None)
            or getattr(device_entry, "name", None)
            or first_entity["name"]
        )

        return {
            "device_id": device_id,
            "entity_id": first_entity["entity_id"],
            "name": name,
            "area": self._area_name(area_registry, area_id) or first_entity.get("area"),
            "manufacturer": getattr(device_entry, "manufacturer", None),
            "model": getattr(device_entry, "model", None),
            "sw_version": getattr(device_entry, "sw_version", None),
            "hw_version": getattr(device_entry, "hw_version", None),
            "entry_type": self._safe_string(getattr(device_entry, "entry_type", None)),
            "disabled_by": self._safe_string(getattr(device_entry, "disabled_by", None)),
            "configuration_url": getattr(device_entry, "configuration_url", None),
            "via_device_id": getattr(device_entry, "via_device_id", None),
            "identifiers": self._pair_list(getattr(device_entry, "identifiers", [])),
            "connections": self._pair_list(getattr(device_entry, "connections", [])),
            "source": "device_registry",
        }

    def _standalone_entity_record(self, entity_record: dict[str, Any]) -> dict[str, Any]:
        """Represent an entity that does not belong to a device registry device."""
        return {
            "device_id": None,
            "entity_id": entity_record["entity_id"],
            "name": entity_record["name"],
            "area": entity_record.get("area"),
            "manufacturer": None,
            "model": None,
            "sw_version": None,
            "hw_version": None,
            "entry_type": None,
            "disabled_by": None,
            "configuration_url": None,
            "via_device_id": None,
            "identifiers": [],
            "connections": [],
            "source": "standalone_entity",
        }

    def _finalize_device_record(
        self,
        device_record: dict[str, Any],
        entities: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Attach aggregate health and entity details to a device record."""
        sorted_entities = sorted(entities, key=lambda item: item["entity_id"])
        reportable_entities = [
            entity
            for entity in sorted_entities
            if self._is_reportable_health_entity(entity)
        ]
        health = self._aggregate_health(reportable_entities)
        degraded_count = sum(
            1 for entity in reportable_entities if entity["health"] == HEALTH_STATUS_DEGRADED
        )
        unknown_count = sum(
            1 for entity in reportable_entities if entity["health"] == HEALTH_STATUS_UNKNOWN
        )
        healthy_count = len(reportable_entities) - degraded_count - unknown_count
        domains = sorted({entity["domain"] for entity in sorted_entities})
        unhealthy_entities = [
            entity
            for entity in reportable_entities
            if entity["health"] != HEALTH_STATUS_HEALTHY
        ]

        return {
            **device_record,
            "state": health,
            "health": health,
            "domains": domains,
            "entity_count": len(reportable_entities),
            "healthy_entities": healthy_count,
            "degraded_entities": degraded_count,
            "unknown_entities": unknown_count,
            "entities": reportable_entities,
            "unhealthy_entities": unhealthy_entities,
            "last_changed": max(entity["last_changed"] for entity in sorted_entities),
            "last_updated": max(entity["last_updated"] for entity in sorted_entities),
        }

    def _aggregate_health(self, entities: list[dict[str, Any]]) -> str:
        """Return device health based on the worst child entity health."""
        if any(entity["health"] == HEALTH_STATUS_DEGRADED for entity in entities):
            return HEALTH_STATUS_DEGRADED
        if any(entity["health"] == HEALTH_STATUS_UNKNOWN for entity in entities):
            return HEALTH_STATUS_UNKNOWN
        return HEALTH_STATUS_HEALTHY

    def _health_for_state(
        self,
        raw_state: str,
        entity_id: str = "",
        name: str = "",
        device_class: str | None = None,
    ) -> str:
        """Classify one entity state into the health model used by the admin portal."""
        if raw_state == STATE_UNAVAILABLE:
            return HEALTH_STATUS_DEGRADED
        if raw_state == STATE_UNKNOWN or raw_state in UNHEALTHY_STATES:
            return HEALTH_STATUS_UNKNOWN
        if raw_state == "on" and self._is_binary_problem_signal(
            entity_id,
            name,
            device_class,
        ):
            return HEALTH_STATUS_DEGRADED
        searchable_text = f"{entity_id} {name} {device_class or ''}".lower()
        if "battery" in searchable_text and self._is_low_battery(raw_state):
            return HEALTH_STATUS_DEGRADED
        return HEALTH_STATUS_HEALTHY

    def _is_binary_problem_signal(
        self,
        entity_id: str,
        name: str,
        device_class: str | None,
    ) -> bool:
        if device_class in _BINARY_PROBLEM_DEVICE_CLASSES:
            return True

        searchable_text = f"{entity_id} {name} {device_class or ''}".lower()
        return any(
            keyword in searchable_text
            for keyword in (
                "end of life",
                "end-of-life",
                "end_of_life",
                "failure",
                "fault",
                "hardware",
                "low battery",
                "malfunction",
                "problem",
                "replace",
                "replacement",
                "tamper",
                "trouble",
            )
        )

    def _is_low_battery(self, raw_state: str) -> bool:
        try:
            return float(raw_state) <= 20
        except (TypeError, ValueError):
            return False

    def _area_name(self, area_registry, area_id: str | None) -> str | None:
        """Resolve a Home Assistant area id into a readable area name."""
        if not area_id:
            return None
        area = area_registry.async_get_area(area_id)
        return area.name if area else None

    def _pair_list(self, pairs: Iterable[tuple[str, str]]) -> list[dict[str, str]]:
        """Convert registry identifier or connection pairs into JSON-safe objects."""
        return [
            {"type": pair_type, "value": pair_value}
            for pair_type, pair_value in sorted(pairs)
        ]

    def _safe_string(self, value: Any) -> str | None:
        """Return a JSON-safe string for enum-like Home Assistant registry values."""
        if value is None:
            return None
        return str(value)
