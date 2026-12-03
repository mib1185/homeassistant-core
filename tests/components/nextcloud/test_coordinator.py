"""Tests for the Nextcloud coordinator."""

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

from homeassistant.components.nextcloud.const import DEFAULT_SCAN_INTERVAL
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant

from . import mock_config_entry
from .const import NC_DATA, VALID_CONFIG

FREE_SPACE_ENTITY_ID = "sensor.my_nc_url_local_free_space"


@pytest.mark.parametrize(
    ("error"),
    [
        (NextcloudMonitorAuthorizationError),
        (NextcloudMonitorConnectionError),
        (NextcloudMonitorRequestError),
    ],
)
async def test_data_update(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    error: type[NextcloudMonitorError],
) -> None:
    """Test a coordinator data updates."""
    entry = mock_config_entry(VALID_CONFIG)
    entry.add_to_hass(hass)

    with (
        patch(
            "homeassistant.components.nextcloud.NextcloudMonitor", spec=NextcloudMonitor
        ) as mock_nextcloud_monitor,
    ):
        # The first update is consumed by the first refresh during setup
        mock_nextcloud_monitor.return_value.update = Mock(
            side_effect=[None, error, None]
        )
        mock_nextcloud_monitor.return_value.data = NC_DATA
        assert await hass.config_entries.async_setup(entry.entry_id)

        # Test successful setup and first data fetch
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(FREE_SPACE_ENTITY_ID).state == "32.769138688"
        assert all(
            state.state != STATE_UNAVAILABLE for state in hass.states.async_all()
        )

        # Test states get unavailable on error
        freezer.tick(DEFAULT_SCAN_INTERVAL)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(FREE_SPACE_ENTITY_ID).state == STATE_UNAVAILABLE
        assert all(
            state.state == STATE_UNAVAILABLE for state in hass.states.async_all()
        )

        # Test successful data fetch
        freezer.tick(DEFAULT_SCAN_INTERVAL)
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(FREE_SPACE_ENTITY_ID).state == "32.769138688"
        assert all(
            state.state != STATE_UNAVAILABLE for state in hass.states.async_all()
        )
        assert mock_nextcloud_monitor.return_value.update.call_count == 3
