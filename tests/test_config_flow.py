"""Tests for Brisbane City Council config, reconfigure, and options flows."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.brisbane.client import BrisbaneApiError
from custom_components.brisbane.const import (
    CONF_ADDRESS,
    CONF_BUSHFIRE_RADIUS_KM,
    CONF_COAST_INTERVAL_MIN,
    CONF_COMMUNITY_INTERVAL_HOURS,
    CONF_EMERGENCY_INTERVAL_MIN,
    CONF_RADIUS_KM,
    CONF_ZONE,
    DEFAULT_ZONE,
    DOMAIN,
)
from custom_components.brisbane.models import WasteProperty

from .conftest import BRISBANE_LAT, BRISBANE_LON, SAMPLE_PROPERTY_ID


async def test_user_flow_with_address_and_confirm(
    hass: HomeAssistant,
    setup_home_zone: None,
    sample_waste_property: WasteProperty,
) -> None:
    with (
        patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=sample_waste_property),
        ),
        patch(
            "custom_components.brisbane.async_setup_entry",
            AsyncMock(return_value=True),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        step2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "10 Example St, South Brisbane",
            },
        )
        assert step2["type"] is FlowResultType.FORM
        assert step2["step_id"] == "confirm"
        placeholders = step2["description_placeholders"]
        assert placeholders is not None
        assert "10 EXAMPLE ST SOUTH BRISBANE" in placeholders["waste_summary"]

        created = await hass.config_entries.flow.async_configure(
            step2["flow_id"],
            {CONF_ADDRESS: SAMPLE_PROPERTY_ID},
        )
        assert created["type"] is FlowResultType.CREATE_ENTRY
        assert created["title"] == "Brisbane City Council (Home)"
        assert created["data"][CONF_ADDRESS] == SAMPLE_PROPERTY_ID


async def test_user_flow_without_address_continues_gracefully(
    hass: HomeAssistant, setup_home_zone: None
) -> None:
    with patch(
        "custom_components.brisbane.async_setup_entry",
        AsyncMock(return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        step2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "",
            },
        )
        assert step2["type"] is FlowResultType.FORM
        assert step2["step_id"] == "confirm"
        created = await hass.config_entries.flow.async_configure(
            step2["flow_id"], {CONF_ADDRESS: ""}
        )
        assert created["type"] is FlowResultType.CREATE_ENTRY
        assert created["data"][CONF_ADDRESS] == ""


async def test_user_flow_validation_errors(
    hass: HomeAssistant, setup_home_zone: None
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    bad_zone = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ZONE: "zone.missing",
            CONF_RADIUS_KM: 5.0,
            CONF_BUSHFIRE_RADIUS_KM: 25.0,
            CONF_ADDRESS: "",
        },
    )
    assert bad_zone["type"] is FlowResultType.FORM
    assert bad_zone["errors"] == {CONF_ZONE: "invalid_zone"}

    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(return_value=None),
    ):
        not_found = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "999 Nowhere St",
            },
        )
        assert not_found["errors"] == {CONF_ADDRESS: "address_not_found"}

    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(side_effect=BrisbaneApiError("timeout")),
    ):
        down = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "900001",
            },
        )
        assert down["errors"] == {"base": "cannot_connect"}


async def test_user_flow_aborts_duplicate(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    sample_waste_property: WasteProperty,
) -> None:
    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(return_value=sample_waste_property),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        dup = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: SAMPLE_PROPERTY_ID,
            },
        )
        assert dup["type"] is FlowResultType.ABORT
        assert dup["reason"] == "already_configured"


async def test_reconfigure_flow_preserves_polling_options(
    hass: HomeAssistant,
    setup_home_zone: None,
    sample_waste_property: WasteProperty,
) -> None:
    hass.states.async_set(
        "zone.office",
        "0",
        {
            "latitude": BRISBANE_LAT,
            "longitude": BRISBANE_LON,
            "friendly_name": "Office",
        },
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Brisbane City Council (Home)",
        unique_id=f"{DEFAULT_ZONE}_{SAMPLE_PROPERTY_ID}",
        data={
            CONF_ZONE: DEFAULT_ZONE,
            CONF_RADIUS_KM: 5.0,
            CONF_BUSHFIRE_RADIUS_KM: 25.0,
            CONF_ADDRESS: SAMPLE_PROPERTY_ID,
        },
        options={
            CONF_RADIUS_KM: 8.0,
            CONF_EMERGENCY_INTERVAL_MIN: 15,
            CONF_COAST_INTERVAL_MIN: 60,
            CONF_COMMUNITY_INTERVAL_HOURS: 12,
        },
    )
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=sample_waste_property),
        ),
        patch(
            "custom_components.brisbane.async_setup_entry",
            AsyncMock(return_value=True),
        ),
    ):
        result = await entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"

        updated = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: "zone.office",
                CONF_RADIUS_KM: 10.0,
                CONF_BUSHFIRE_RADIUS_KM: 40.0,
                CONF_ADDRESS: SAMPLE_PROPERTY_ID,
            },
        )
        assert updated["type"] is FlowResultType.ABORT
        assert updated["reason"] == "reconfigure_successful"
        assert entry.title == "Brisbane City Council (Office)"
        assert entry.data[CONF_ZONE] == "zone.office"
        assert entry.data[CONF_RADIUS_KM] == 10.0
        assert CONF_RADIUS_KM not in entry.options
        assert entry.options[CONF_EMERGENCY_INTERVAL_MIN] == 15
        assert entry.options[CONF_COAST_INTERVAL_MIN] == 60
        assert entry.options[CONF_COMMUNITY_INTERVAL_HOURS] == 12


async def test_options_flow_validates_changed_address(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
    sample_waste_property: WasteProperty,
) -> None:
    with patch(
        "custom_components.brisbane.async_setup_entry",
        AsyncMock(return_value=True),
    ):
        init = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
        assert init["type"] is FlowResultType.FORM

        with patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=None),
        ):
            bad = await hass.config_entries.options.async_configure(
                init["flow_id"],
                {
                    CONF_ZONE: DEFAULT_ZONE,
                    CONF_ADDRESS: "bad-address",
                    CONF_RADIUS_KM: 6.0,
                    CONF_BUSHFIRE_RADIUS_KM: 30.0,
                    CONF_EMERGENCY_INTERVAL_MIN: 10,
                    CONF_COAST_INTERVAL_MIN: 30,
                    CONF_COMMUNITY_INTERVAL_HOURS: 6,
                },
            )
            assert bad["errors"] == {CONF_ADDRESS: "address_not_found"}

        with patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=sample_waste_property),
        ):
            ok = await hass.config_entries.options.async_configure(
                init["flow_id"],
                {
                    CONF_ZONE: DEFAULT_ZONE,
                    CONF_ADDRESS: "10 Example St",
                    CONF_RADIUS_KM: 6.0,
                    CONF_BUSHFIRE_RADIUS_KM: 30.0,
                    CONF_EMERGENCY_INTERVAL_MIN: 15,
                    CONF_COAST_INTERVAL_MIN: 45,
                    CONF_COMMUNITY_INTERVAL_HOURS: 12,
                },
            )
            assert ok["type"] is FlowResultType.CREATE_ENTRY
            assert ok["data"][CONF_ADDRESS] == SAMPLE_PROPERTY_ID
            assert ok["data"][CONF_EMERGENCY_INTERVAL_MIN] == 15


async def test_confirm_step_override_errors_and_clear(
    hass: HomeAssistant,
    setup_home_zone: None,
    sample_waste_property: WasteProperty,
) -> None:
    with patch(
        "custom_components.brisbane.async_setup_entry",
        AsyncMock(return_value=True),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        step2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "",
            },
        )
        with patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=None),
        ):
            bad = await hass.config_entries.flow.async_configure(
                step2["flow_id"], {CONF_ADDRESS: "unknown"}
            )
            assert bad["errors"] == {CONF_ADDRESS: "address_not_found"}

        with patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(side_effect=BrisbaneApiError("down")),
        ):
            down = await hass.config_entries.flow.async_configure(
                step2["flow_id"], {CONF_ADDRESS: "900001"}
            )
            assert down["errors"] == {"base": "cannot_connect"}

        with patch(
            "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
            AsyncMock(return_value=sample_waste_property),
        ):
            created = await hass.config_entries.flow.async_configure(
                step2["flow_id"], {CONF_ADDRESS: "10 Example St"}
            )
            assert created["type"] is FlowResultType.CREATE_ENTRY
            assert created["data"][CONF_ADDRESS] == SAMPLE_PROPERTY_ID


async def test_reconfigure_flow_errors_and_collision(
    hass: HomeAssistant,
    setup_home_zone: None,
    sample_waste_property: WasteProperty,
) -> None:
    hass.states.async_set(
        "zone.other",
        "0",
        {"latitude": BRISBANE_LAT, "longitude": BRISBANE_LON, "friendly_name": "Other"},
    )
    entry_a = MockConfigEntry(
        domain=DOMAIN,
        unique_id=f"{DEFAULT_ZONE}_{SAMPLE_PROPERTY_ID}",
        data={CONF_ZONE: DEFAULT_ZONE, CONF_ADDRESS: SAMPLE_PROPERTY_ID},
    )
    entry_b = MockConfigEntry(
        domain=DOMAIN,
        unique_id="zone.other_auto",
        data={CONF_ZONE: "zone.other", CONF_ADDRESS: ""},
    )
    entry_a.add_to_hass(hass)
    entry_b.add_to_hass(hass)

    result = await entry_a.start_reconfigure_flow(hass)
    bad_zone = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ZONE: "zone.missing",
            CONF_RADIUS_KM: 5.0,
            CONF_BUSHFIRE_RADIUS_KM: 25.0,
            CONF_ADDRESS: "",
        },
    )
    assert bad_zone["errors"] == {CONF_ZONE: "invalid_zone"}

    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(return_value=None),
    ):
        not_found = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "bad",
            },
        )
        assert not_found["errors"] == {CONF_ADDRESS: "address_not_found"}

    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(side_effect=BrisbaneApiError("down")),
    ):
        down = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_ADDRESS: "900001",
            },
        )
        assert down["errors"] == {"base": "cannot_connect"}

    collide = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_ZONE: "zone.other",
            CONF_RADIUS_KM: 5.0,
            CONF_BUSHFIRE_RADIUS_KM: 25.0,
            CONF_ADDRESS: "",
        },
    )
    assert collide["type"] is FlowResultType.ABORT
    assert collide["reason"] == "already_configured"


async def test_options_flow_invalid_zone_and_cannot_connect(
    hass: HomeAssistant,
    setup_home_zone: None,
    mock_config_entry: MockConfigEntry,
) -> None:
    init = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    bad_zone = await hass.config_entries.options.async_configure(
        init["flow_id"],
        {
            CONF_ZONE: "zone.missing",
            CONF_ADDRESS: SAMPLE_PROPERTY_ID,
            CONF_RADIUS_KM: 5.0,
            CONF_BUSHFIRE_RADIUS_KM: 25.0,
            CONF_EMERGENCY_INTERVAL_MIN: 10,
            CONF_COAST_INTERVAL_MIN: 30,
            CONF_COMMUNITY_INTERVAL_HOURS: 6,
        },
    )
    assert bad_zone["errors"] == {CONF_ZONE: "invalid_zone"}

    with patch(
        "custom_components.brisbane.config_flow.BrisbaneClient.fetch_waste_property",
        AsyncMock(side_effect=BrisbaneApiError("down")),
    ):
        down = await hass.config_entries.options.async_configure(
            init["flow_id"],
            {
                CONF_ZONE: DEFAULT_ZONE,
                CONF_ADDRESS: "different-address",
                CONF_RADIUS_KM: 5.0,
                CONF_BUSHFIRE_RADIUS_KM: 25.0,
                CONF_EMERGENCY_INTERVAL_MIN: 10,
                CONF_COAST_INTERVAL_MIN: 30,
                CONF_COMMUNITY_INTERVAL_HOURS: 6,
            },
        )
        assert down["errors"] == {"base": "cannot_connect"}
