"""Tests for the Nextcloud init."""

from copy import deepcopy
from unittest.mock import Mock, patch

from freezegun.api import FrozenDateTimeFactory
from nextcloudmonitor import (
    NextcloudMonitor,
    NextcloudMonitorAuthorizationError,
    NextcloudMonitorConnectionError,
    NextcloudMonitorError,
    NextcloudMonitorRequestError,
)
import pytest
from pytest_homeassistant.common import async_fire_time_changed

from homeassistant.components.nextcloud.const import DEFAULT_SCAN_INTERVAL, DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import init_integration, mock_config_entry
from .const import MOCKED_ENTRY_ID, NC_DATA, VALID_CONFIG

FREE_SPACE_ENTITY_ID = "sensor.my_nc_url_local_free_space"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_async_setup_entry(
    hass: HomeAssistant,
) -> None:
    """Test a successful setup entry."""
    assert await init_integration(hass, VALID_CONFIG, NC_DATA)


async def test_setup_fetches_data_once(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """Test setup reuses the data fetched on connect and polling still updates it."""
    entry = mock_config_entry(VALID_CONFIG)
    entry.add_to_hass(hass)

    updated_data = deepcopy(NC_DATA)
    updated_data["nextcloud"]["system"]["freespace"] = 16384000000

    with patch(
        "homeassistant.components.nextcloud.NextcloudMonitor", spec=NextcloudMonitor
    ) as mock_nextcloud_monitor:
        ncm = mock_nextcloud_monitor.return_value
        ncm.data = NC_DATA

        def _update() -> None:
            ncm.data = updated_data

        ncm.update.side_effect = _update

        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        # Creating NextcloudMonitor fetches the data, so setup must not fetch again
        mock_nextcloud_monitor.assert_called_once()
        ncm.update.assert_not_called()
        assert hass.states.get(FREE_SPACE_ENTITY_ID).state == "32.769138688"

        freezer.tick(DEFAULT_SCAN_INTERVAL)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)

        ncm.update.assert_called_once()
        assert hass.states.get(FREE_SPACE_ENTITY_ID).state == "16.384"


async def test_unique_id_migration(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test migration of unique ids to stable ones."""

    object_id = "my_nc_url_local_system_version"
    entity_id = f"{Platform.SENSOR}.{object_id}"

    entry = mock_config_entry(VALID_CONFIG)
    entry.add_to_hass(hass)

    entity = entity_registry.async_get_or_create(
        Platform.SENSOR,
        DOMAIN,
        f"{VALID_CONFIG[CONF_URL]}#nextcloud_system_version",
        suggested_object_id=object_id,
        config_entry=entry,
    )

    # test old unique id
    assert entity.entity_id == entity_id
    assert entity.unique_id == f"{VALID_CONFIG[CONF_URL]}#nextcloud_system_version"

    with (
        patch(
            "homeassistant.components.nextcloud.NextcloudMonitor"
        ) as mock_nextcloud_monitor,
    ):
        mock_nextcloud_monitor.update = Mock(return_value=True)
        mock_nextcloud_monitor.return_value.data = NC_DATA
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    # test migrated unique id
    reg_entry = entity_registry.async_get(entity_id)
    assert reg_entry.unique_id == f"{MOCKED_ENTRY_ID}#system_version"


@pytest.mark.parametrize(
    ("exception", "expcted_entry_state"),
    [
        (NextcloudMonitorAuthorizationError, ConfigEntryState.SETUP_ERROR),
        (NextcloudMonitorConnectionError, ConfigEntryState.SETUP_RETRY),
        (NextcloudMonitorRequestError, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_entry_errors(
    hass: HomeAssistant,
    exception: NextcloudMonitorError,
    expcted_entry_state: ConfigEntryState,
) -> None:
    """Test a successful setup entry."""

    entry = mock_config_entry(VALID_CONFIG)
    entry.add_to_hass(hass)

    with (
        patch(
            "homeassistant.components.nextcloud.NextcloudMonitor", side_effect=exception
        ),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is expcted_entry_state
