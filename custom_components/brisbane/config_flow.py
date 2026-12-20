"""Config flow, reconfigure flow, and options flow for Brisbane City Council."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import BrisbaneApiError, BrisbaneClient, normalise_address
from .const import (
    CONF_ADDRESS,
    CONF_BUSHFIRE_RADIUS_KM,
    CONF_COAST_INTERVAL_MIN,
    CONF_COMMUNITY_INTERVAL_HOURS,
    CONF_EMERGENCY_INTERVAL_MIN,
    CONF_RADIUS_KM,
    CONF_ZONE,
    DEFAULT_BUSHFIRE_RADIUS_KM,
    DEFAULT_COAST_INTERVAL,
    DEFAULT_COMMUNITY_INTERVAL,
    DEFAULT_EMERGENCY_INTERVAL,
    DEFAULT_RADIUS_KM,
    DEFAULT_ZONE,
    DOMAIN,
    MAX_COAST_INTERVAL_MIN,
    MAX_EMERGENCY_INTERVAL_MIN,
    MAX_SCAN_INTERVAL_HOURS,
    MIN_COAST_INTERVAL_MIN,
    MIN_EMERGENCY_INTERVAL_MIN,
    MIN_SCAN_INTERVAL_HOURS,
)
from .coordinator import get_entry_option
from .models import WasteProperty

_LOGGER = logging.getLogger(__name__)

_RECONFIGURE_KEYS = frozenset(
    {
        CONF_ZONE,
        CONF_RADIUS_KM,
        CONF_BUSHFIRE_RADIUS_KM,
        CONF_ADDRESS,
    }
)


def _zone_coordinates(
    hass: HomeAssistant, zone_entity_id: str
) -> tuple[float, float] | None:
    """Return ``(latitude, longitude)`` for *zone_entity_id*, or None if invalid."""
    state = hass.states.get(zone_entity_id)
    if state is None:
        return None
    raw_lat = state.attributes.get("latitude")
    raw_lon = state.attributes.get("longitude")
    if raw_lat is None or raw_lon is None:
        return None
    try:
        return (float(raw_lat), float(raw_lon))
    except (TypeError, ValueError):
        return None


def _build_unique_id(zone: str, address: str | None) -> str:
    """Build a normalised lowercase unique ID from zone and optional address."""
    addr_part = (
        normalise_address(address).lower() if address and address.strip() else "auto"
    )
    return f"{zone.strip().lower()}_{addr_part}"


def _entry_title(hass: HomeAssistant, zone: str) -> str:
    """Build a readable config entry title for *zone*."""
    state = hass.states.get(zone)
    label = (
        str(state.attributes.get("friendly_name") or zone)
        if state is not None
        else zone
    )
    return f"Brisbane City Council ({label})"


def _build_location_schema(
    *,
    zone: str = DEFAULT_ZONE,
    radius_km: float = DEFAULT_RADIUS_KM,
    bushfire_radius_km: float = DEFAULT_BUSHFIRE_RADIUS_KM,
    address: str = "",
) -> vol.Schema:
    """Build the shared location, radii, and waste address form schema."""
    return vol.Schema(
        {
            vol.Required(CONF_ZONE, default=zone): EntitySelector(
                EntitySelectorConfig(domain="zone", multiple=False)
            ),
            vol.Required(CONF_RADIUS_KM, default=radius_km): NumberSelector(
                NumberSelectorConfig(
                    min=1.0,
                    max=50.0,
                    step=0.5,
                    unit_of_measurement="km",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_BUSHFIRE_RADIUS_KM, default=bushfire_radius_km
            ): NumberSelector(
                NumberSelectorConfig(
                    min=5.0,
                    max=100.0,
                    step=5.0,
                    unit_of_measurement="km",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            vol.Optional(CONF_ADDRESS, default=address): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
        }
    )


def _format_waste_summary(waste: WasteProperty | None) -> str:
    """Format a human-readable confirmation summary for a matched property."""
    if waste is None:
        return (
            "No property bin schedule matched. Enter a Brisbane street address "
            "or property ID, or leave blank to use suburb-level kerbside large "
            "item dates only."
        )
    parts = [f"Matched address: {waste.address}"]
    if waste.property_id:
        parts.append(f"Property ID: {waste.property_id}")
    if waste.collection_day:
        parts.append(f"Bin day: {waste.collection_day.title()}")
    if waste.next_red_bin:
        parts.append(f"Next red bin: {waste.next_red_bin.isoformat()}")
    if waste.next_yellow_bin:
        parts.append(f"Next yellow bin: {waste.next_yellow_bin.isoformat()}")
    if waste.next_green_bin:
        parts.append(f"Next green bin: {waste.next_green_bin.isoformat()}")
    return " | ".join(parts)


class BrisbaneConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Brisbane City Council."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise config flow state."""
        self._zone: str = DEFAULT_ZONE
        self._radius_km: float = DEFAULT_RADIUS_KM
        self._bushfire_radius_km: float = DEFAULT_BUSHFIRE_RADIUS_KM
        self._address: str = ""
        self._resolved_waste: WasteProperty | None = None

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> BrisbaneOptionsFlow:
        """Return the options flow handler."""
        return BrisbaneOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial location and optional waste address step."""
        errors: dict[str, str] = {}
        zone = self._zone
        radius_km = self._radius_km
        bushfire_radius_km = self._bushfire_radius_km
        manual_address = self._address

        if user_input is not None:
            zone = str(user_input.get(CONF_ZONE) or DEFAULT_ZONE).strip()
            radius_km = float(user_input.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
            bushfire_radius_km = float(
                user_input.get(CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM)
            )
            manual_address = str(user_input.get(CONF_ADDRESS) or "").strip()

            coords = _zone_coordinates(self.hass, zone)
            if coords is None:
                errors[CONF_ZONE] = "invalid_zone"
            else:
                waste: WasteProperty | None = None
                if manual_address:
                    client = BrisbaneClient(async_get_clientsession(self.hass))
                    try:
                        waste = await client.fetch_waste_property(manual_address)
                    except BrisbaneApiError:
                        _LOGGER.warning(
                            "Failed to query Brisbane bin calendar during setup"
                        )
                        errors["base"] = "cannot_connect"
                    else:
                        if waste is None:
                            errors[CONF_ADDRESS] = "address_not_found"

                if not errors:
                    resolved_address = (
                        waste.property_id
                        if waste is not None and waste.property_id
                        else manual_address
                    )
                    await self.async_set_unique_id(
                        _build_unique_id(zone, resolved_address)
                    )
                    self._abort_if_unique_id_configured()

                    self._zone = zone
                    self._radius_km = radius_km
                    self._bushfire_radius_km = bushfire_radius_km
                    self._address = resolved_address
                    self._resolved_waste = waste
                    return await self.async_step_confirm()

        return self.async_show_form(
            step_id="user",
            data_schema=_build_location_schema(
                zone=zone,
                radius_km=radius_km,
                bushfire_radius_km=bushfire_radius_km,
                address=manual_address,
            ),
            errors=errors,
        )

    async def async_step_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm the matched waste property or continue without one."""
        errors: dict[str, str] = {}
        current_address = self._address

        if user_input is not None:
            entered_address = str(user_input.get(CONF_ADDRESS) or "").strip()
            current_address = entered_address

            if entered_address and normalise_address(
                entered_address
            ) != normalise_address(self._address):
                client = BrisbaneClient(async_get_clientsession(self.hass))
                try:
                    waste = await client.fetch_waste_property(entered_address)
                except BrisbaneApiError:
                    _LOGGER.warning(
                        "Failed to validate Brisbane waste address during confirm"
                    )
                    errors["base"] = "cannot_connect"
                else:
                    if waste is None:
                        errors[CONF_ADDRESS] = "address_not_found"
                    else:
                        self._resolved_waste = waste
                        entered_address = waste.property_id or normalise_address(
                            entered_address
                        )

            if not errors:
                await self.async_set_unique_id(
                    _build_unique_id(self._zone, entered_address)
                )
                self._abort_if_unique_id_configured()
                data: dict[str, Any] = {
                    CONF_ZONE: self._zone,
                    CONF_RADIUS_KM: self._radius_km,
                    CONF_BUSHFIRE_RADIUS_KM: self._bushfire_radius_km,
                    CONF_ADDRESS: entered_address,
                }
                return self.async_create_entry(
                    title=_entry_title(self.hass, self._zone),
                    data=data,
                )

        schema = vol.Schema(
            {
                vol.Optional(CONF_ADDRESS, default=current_address): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                )
            }
        )
        return self.async_show_form(
            step_id="confirm",
            data_schema=schema,
            description_placeholders={
                "waste_summary": _format_waste_summary(self._resolved_waste)
            },
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle reconfiguration of zone, radii, and waste address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        zone = str(get_entry_option(entry, CONF_ZONE, DEFAULT_ZONE) or DEFAULT_ZONE)
        radius_km = float(get_entry_option(entry, CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
        bushfire_radius_km = float(
            get_entry_option(entry, CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM)
        )
        address = str(get_entry_option(entry, CONF_ADDRESS, "") or "")

        if user_input is not None:
            zone = str(user_input.get(CONF_ZONE) or DEFAULT_ZONE).strip()
            radius_km = float(user_input.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
            bushfire_radius_km = float(
                user_input.get(CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM)
            )
            address = str(user_input.get(CONF_ADDRESS) or "").strip()

            coords = _zone_coordinates(self.hass, zone)
            if coords is None:
                errors[CONF_ZONE] = "invalid_zone"
            elif address:
                client = BrisbaneClient(async_get_clientsession(self.hass))
                try:
                    waste = await client.fetch_waste_property(address)
                except BrisbaneApiError:
                    _LOGGER.warning(
                        "Failed to validate waste address during reconfigure"
                    )
                    errors["base"] = "cannot_connect"
                else:
                    if waste is None:
                        errors[CONF_ADDRESS] = "address_not_found"
                    else:
                        address = waste.property_id or normalise_address(address)

            if not errors:
                candidate_uid = _build_unique_id(zone, address)
                for other in self._async_current_entries():
                    if (
                        other.entry_id != entry.entry_id
                        and other.unique_id == candidate_uid
                    ):
                        return self.async_abort(reason="already_configured")

                data_updates: dict[str, Any] = {
                    CONF_ZONE: zone,
                    CONF_RADIUS_KM: radius_km,
                    CONF_BUSHFIRE_RADIUS_KM: bushfire_radius_km,
                    CONF_ADDRESS: address,
                }
                remaining_options = {
                    key: value
                    for key, value in entry.options.items()
                    if key not in _RECONFIGURE_KEYS
                }
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=candidate_uid,
                    title=_entry_title(self.hass, zone),
                    data_updates=data_updates,
                    options=remaining_options,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_location_schema(
                zone=zone,
                radius_km=radius_km,
                bushfire_radius_km=bushfire_radius_km,
                address=address,
            ),
            errors=errors,
        )


class BrisbaneOptionsFlow(OptionsFlow):
    """Handle options flow for Brisbane City Council."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage location, proximity radii, address, and polling intervals."""
        errors: dict[str, str] = {}
        entry = self.config_entry

        default_emergency_min = int(DEFAULT_EMERGENCY_INTERVAL.total_seconds() // 60)
        default_coast_min = int(DEFAULT_COAST_INTERVAL.total_seconds() // 60)
        default_community_hours = int(
            DEFAULT_COMMUNITY_INTERVAL.total_seconds() // 3600
        )

        zone = str(get_entry_option(entry, CONF_ZONE, DEFAULT_ZONE) or DEFAULT_ZONE)
        current_address = str(get_entry_option(entry, CONF_ADDRESS, "") or "")
        address = current_address
        radius_km = float(get_entry_option(entry, CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
        bushfire_radius_km = float(
            get_entry_option(entry, CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM)
        )
        emergency_min = int(
            float(
                get_entry_option(
                    entry, CONF_EMERGENCY_INTERVAL_MIN, default_emergency_min
                )
            )
        )
        coast_min = int(
            float(get_entry_option(entry, CONF_COAST_INTERVAL_MIN, default_coast_min))
        )
        community_hours = int(
            float(
                get_entry_option(
                    entry, CONF_COMMUNITY_INTERVAL_HOURS, default_community_hours
                )
            )
        )

        if user_input is not None:
            zone = str(user_input.get(CONF_ZONE) or DEFAULT_ZONE).strip()
            address = str(user_input.get(CONF_ADDRESS) or "").strip()
            radius_km = float(user_input.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
            bushfire_radius_km = float(
                user_input.get(CONF_BUSHFIRE_RADIUS_KM, DEFAULT_BUSHFIRE_RADIUS_KM)
            )
            emergency_min = int(
                float(
                    user_input.get(CONF_EMERGENCY_INTERVAL_MIN, default_emergency_min)
                )
            )
            coast_min = int(
                float(user_input.get(CONF_COAST_INTERVAL_MIN, default_coast_min))
            )
            community_hours = int(
                float(
                    user_input.get(
                        CONF_COMMUNITY_INTERVAL_HOURS, default_community_hours
                    )
                )
            )

            if _zone_coordinates(self.hass, zone) is None:
                errors[CONF_ZONE] = "invalid_zone"
            elif address and normalise_address(address) != normalise_address(
                current_address
            ):
                client = BrisbaneClient(async_get_clientsession(self.hass))
                try:
                    waste = await client.fetch_waste_property(address)
                except BrisbaneApiError:
                    _LOGGER.warning("Failed to validate waste address in options")
                    errors["base"] = "cannot_connect"
                else:
                    if waste is None:
                        errors[CONF_ADDRESS] = "address_not_found"
                    else:
                        address = waste.property_id or normalise_address(address)

            if not errors:
                return self.async_create_entry(
                    title="",
                    data={
                        CONF_ZONE: zone,
                        CONF_ADDRESS: address,
                        CONF_RADIUS_KM: radius_km,
                        CONF_BUSHFIRE_RADIUS_KM: bushfire_radius_km,
                        CONF_EMERGENCY_INTERVAL_MIN: emergency_min,
                        CONF_COAST_INTERVAL_MIN: coast_min,
                        CONF_COMMUNITY_INTERVAL_HOURS: community_hours,
                    },
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_ZONE, default=zone): EntitySelector(
                    EntitySelectorConfig(domain="zone", multiple=False)
                ),
                vol.Optional(CONF_ADDRESS, default=address): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(CONF_RADIUS_KM, default=radius_km): NumberSelector(
                    NumberSelectorConfig(
                        min=1.0,
                        max=50.0,
                        step=0.5,
                        unit_of_measurement="km",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_BUSHFIRE_RADIUS_KM, default=bushfire_radius_km
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=5.0,
                        max=100.0,
                        step=5.0,
                        unit_of_measurement="km",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_EMERGENCY_INTERVAL_MIN, default=emergency_min
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_EMERGENCY_INTERVAL_MIN,
                        max=MAX_EMERGENCY_INTERVAL_MIN,
                        step=1.0,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_COAST_INTERVAL_MIN, default=coast_min
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_COAST_INTERVAL_MIN,
                        max=MAX_COAST_INTERVAL_MIN,
                        step=1.0,
                        unit_of_measurement="min",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_COMMUNITY_INTERVAL_HOURS, default=community_hours
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL_HOURS,
                        max=MAX_SCAN_INTERVAL_HOURS,
                        step=1.0,
                        unit_of_measurement="hours",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
