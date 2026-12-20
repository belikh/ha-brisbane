"""Shared base entity and service DeviceInfo helpers for Brisbane City Council."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)

from .const import DOMAIN, MANUFACTURER, MODEL


def device_info_for(entry_id: str, group_key: str, name: str) -> DeviceInfo:
    """Build a service :class:`DeviceInfo` scoped to *entry_id* and *group_key*."""
    return DeviceInfo(
        entry_type=DeviceEntryType.SERVICE,
        identifiers={(DOMAIN, f"{entry_id}_{group_key}")},
        manufacturer=MANUFACTURER,
        model=MODEL,
        name=name,
    )


class BrisbaneEntity[CoordinatorT: DataUpdateCoordinator[Any]](
    CoordinatorEntity[CoordinatorT]
):
    """Base entity for Brisbane City Council coordinator-backed entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: CoordinatorT,
        entry_id: str,
        group_key: str,
        device_name: str,
        unique_suffix: str,
    ) -> None:
        """Initialise shared unique ID and service DeviceInfo."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_{unique_suffix}"
        self._attr_device_info = device_info_for(entry_id, group_key, device_name)
