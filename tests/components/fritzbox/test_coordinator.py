"""Tests for the AVM Fritz!Box integration."""

from datetime import timedelta
from unittest.mock import Mock

from pyfritzhome import LoginError
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from requests.exceptions import ConnectionError, HTTPError

from homeassistant.components.fritzbox.const import DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_DEVICES, STATE_OFF, STATE_ON, TargetKey
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.dt import utcnow

from . import (
    FritzDeviceCoverMock,
    FritzDeviceSensorMock,
    FritzDeviceSwitchMock,
    FritzEntityBaseMock,
    FritzTriggerMock,
    async_fire_requested_refresh,
    capture_states,
    set_devices,
    setup_config_entry,
)
from .const import MOCK_CONFIG

SWITCH_ENTITY_IDS = [f"{SWITCH_DOMAIN}.fake_switch_{index}" for index in range(3)]


async def test_coordinator_update_after_reboot(
    hass: HomeAssistant, fritz: Mock
) -> None:
    """Test coordinator after reboot."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG[DOMAIN][CONF_DEVICES][0],
        unique_id="any",
    )
    entry.add_to_hass(hass)
    fritz().update_devices.side_effect = ["", HTTPError()]

    assert await hass.config_entries.async_setup(entry.entry_id)
    assert fritz().update_devices.call_count == 1
    assert fritz().update_templates.call_count == 1
    assert fritz().get_devices.call_count == 1
    assert fritz().get_templates.call_count == 1
    assert fritz().login.call_count == 1

    async_fire_time_changed(hass, utcnow() + timedelta(seconds=35))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_coordinator_update_after_password_change(
    hass: HomeAssistant, fritz: Mock
) -> None:
    """Test coordinator after password change."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG[DOMAIN][CONF_DEVICES][0],
        unique_id="any",
    )
    entry.add_to_hass(hass)
    fritz().login.side_effect = [LoginError("some_user")]

    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR


async def test_coordinator_update_when_unreachable(
    hass: HomeAssistant, fritz: Mock
) -> None:
    """Test coordinator after reboot."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG[DOMAIN][CONF_DEVICES][0],
        unique_id="any",
    )
    entry.add_to_hass(hass)
    fritz().update_devices.side_effect = [ConnectionError()]

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_coordinator_automatic_registry_cleanup(
    hass: HomeAssistant,
    fritz: Mock,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test automatic registry cleanup."""

    # init with 2 devices and 1 template
    fritz().get_devices.return_value = [
        FritzDeviceSwitchMock(
            ain="fake ain switch",
            device_and_unit_id=("fake ain switch", None),
            name="fake_switch",
        ),
        FritzDeviceCoverMock(
            ain="fake ain cover",
            device_and_unit_id=("fake ain cover", None),
            name="fake_cover",
        ),
    ]
    fritz().get_templates.return_value = [
        FritzEntityBaseMock(
            ain="fake ain template",
            device_and_unit_id=("fake ain template", None),
            name="fake_template",
        )
    ]
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG[DOMAIN][CONF_DEVICES][0],
        unique_id="any",
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert len(er.async_entries_for_config_entry(entity_registry, entry.entry_id)) == 20
    assert len(dr.async_entries_for_config_entry(device_registry, entry.entry_id)) == 3

    # remove one device, keep the template
    fritz().get_devices.return_value = [
        FritzDeviceSwitchMock(
            ain="fake ain switch",
            device_and_unit_id=("fake ain switch", None),
            name="fake_switch",
        )
    ]

    async_fire_time_changed(hass, utcnow() + timedelta(seconds=35))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert len(er.async_entries_for_config_entry(entity_registry, entry.entry_id)) == 13
    assert len(dr.async_entries_for_config_entry(device_registry, entry.entry_id)) == 2

    # remove the template, keep the device
    fritz().get_templates.return_value = []

    async_fire_time_changed(hass, utcnow() + timedelta(seconds=35))
    await hass.async_block_till_done(wait_background_tasks=True)

    assert len(er.async_entries_for_config_entry(entity_registry, entry.entry_id)) == 12
    assert len(dr.async_entries_for_config_entry(device_registry, entry.entry_id)) == 1


async def test_coordinator_workaround_sub_units_without_main_device(
    hass: HomeAssistant,
    fritz: Mock,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test the workaround for sub units without main device."""
    fritz().get_devices.return_value = [
        FritzDeviceSensorMock(
            ain="bad_device-1",
            device_and_unit_id=("bad_device", "1"),
            name="bad_sensor_sub",
        ),
        FritzDeviceSensorMock(
            ain="good_device",
            device_and_unit_id=("good_device", None),
            name="good_sensor",
        ),
        FritzDeviceSensorMock(
            ain="good_device-1",
            device_and_unit_id=("good_device", "1"),
            name="good_sensor_sub",
        ),
    ]

    entry = MockConfigEntry(
        domain=DOMAIN,
        data=MOCK_CONFIG[DOMAIN][CONF_DEVICES][0],
        unique_id="any",
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    device_entries = dr.async_entries_for_config_entry(device_registry, entry.entry_id)
    assert len(device_entries) == 2
    assert device_entries[0].identifiers == {(DOMAIN, "good_device")}
    assert device_entries[1].identifiers == {(DOMAIN, "bad_device")}


@pytest.mark.parametrize(
    ("trigger", "side_effect", "switch_entity_count"),
    [
        (None, None, 0),
        (None, HTTPError(), 0),
        (FritzTriggerMock(), None, 1),
    ],
)
async def test_coordinator_has_triggers(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    fritz: Mock,
    trigger: Mock | None,
    side_effect: Exception | None,
    switch_entity_count: int,
) -> None:
    """Test coordinator has_triggers property."""
    fritz().has_triggers.side_effect = side_effect
    assert await setup_config_entry(
        hass, MOCK_CONFIG[DOMAIN][CONF_DEVICES][0], fritz=fritz, trigger=trigger
    )
    assert len(hass.states.async_all(SWITCH_DOMAIN)) == switch_entity_count


async def test_coordinator_one_refresh_for_action_on_several_entities(
    hass: HomeAssistant, fritz: Mock
) -> None:
    """Test an action on several entities causes one refresh with the new states."""
    devices: list[Mock] = []
    for index in range(3):
        device = FritzDeviceSwitchMock()
        device.ain = f"fake ain {index}"
        device.device_and_unit_id = (device.ain, None)
        device.name = f"fake_switch_{index}"
        device.switch_state = False
        devices.append(device)
    set_devices(fritz, devices=devices)

    # Like pyfritzhome, change the devices in place to what the FRITZ!Box reports
    def _update_devices(ignore_removed: bool) -> None:
        for device in devices:
            device.switch_state = device.set_switch_state_on.called

    fritz().update_devices.side_effect = _update_devices

    await setup_config_entry(hass, MOCK_CONFIG[DOMAIN][CONF_DEVICES][0])
    assert fritz().update_devices.call_count == 1
    for entity_id in SWITCH_ENTITY_IDS:
        assert hass.states.get(entity_id).state == STATE_OFF

    entity_states = {
        entity_id: capture_states(hass, entity_id) for entity_id in SWITCH_ENTITY_IDS
    }

    await hass.services.async_call(
        SWITCH_DOMAIN,
        SwitchService.TURN_ON,
        {TargetKey.ENTITY_ID: SWITCH_ENTITY_IDS},
        blocking=True,
    )
    await async_fire_requested_refresh(hass)

    assert fritz().update_devices.call_count == 2
    for device in devices:
        assert device.set_switch_state_on.call_count == 1
    for states in entity_states.values():
        assert [state.state for state in states] == [STATE_ON]

    # No second refresh is pending until the next regular update
    async_fire_time_changed(hass, utcnow() + timedelta(seconds=20))
    await hass.async_block_till_done()
    assert fritz().update_devices.call_count == 2
