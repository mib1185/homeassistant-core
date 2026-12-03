"""Tests for the Synology DSM component."""

from collections import Counter
from typing import Any
from unittest.mock import MagicMock, Mock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from synology_dsm.api.core.external_usb import SynoCoreExternalUSB
from synology_dsm.api.core.hardware import SynoCoreHardware
from synology_dsm.api.core.package import SynoCorePackage
from synology_dsm.api.core.security import SynoCoreSecurity
from synology_dsm.api.core.system import SynoCoreSystem
from synology_dsm.api.core.upgrade import SynoCoreUpgrade
from synology_dsm.api.core.utilization import SynoCoreUtilization
from synology_dsm.api.dsm.information import SynoDSMInformation
from synology_dsm.api.dsm.network import SynoDSMNetwork
from synology_dsm.api.storage.storage import SynoStorage
from synology_dsm.api.surveillance_station import SynoSurveillanceStation
from synology_dsm.const import API_AUTH, API_INFO
from synology_dsm.exceptions import (
    SynologyDSMLogin2SAForcedException,
    SynologyDSMLoginInvalidException,
)

from homeassistant.components.synology_dsm.const import (
    CONF_BACKUP_PATH,
    CONF_BACKUP_SHARE,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
)
from homeassistant.components.synology_dsm.services import SynologyDSMService
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_SSL,
    CONF_USERNAME,
    CONF_VERIFY_SSL,
)
from homeassistant.core import HomeAssistant

from .consts import HOST, MACS, PASSWORD, PORT, SERIAL, USE_SSL, USERNAME

BASE_URL = f"https://{HOST}:{PORT}/webapi"


async def test_services_registered(hass: HomeAssistant, mock_dsm: MagicMock) -> None:
    """Test if all services are registered."""
    with (
        patch(
            "homeassistant.components.synology_dsm.common.SynologyDSM",
            return_value=mock_dsm,
        ),
        patch("homeassistant.components.synology_dsm.PLATFORMS", return_value=[]),
    ):
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_HOST: HOST,
                CONF_PORT: PORT,
                CONF_SSL: USE_SSL,
                CONF_USERNAME: USERNAME,
                CONF_PASSWORD: PASSWORD,
                CONF_MAC: MACS[0],
            },
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        for service in SynologyDSMService:
            assert hass.services.has_service(DOMAIN, service)


@pytest.mark.parametrize(
    "side_effect",
    [
        pytest.param(SynologyDSMLoginInvalidException(USERNAME), id="invalid_auth"),
        pytest.param(SynologyDSMLogin2SAForcedException(USERNAME), id="otp_enforced"),
    ],
)
async def test_reauth_triggered(hass: HomeAssistant, side_effect: Exception) -> None:
    """Test if reauthentication flow is triggered."""
    with patch(
        "homeassistant.components.synology_dsm.SynoApi.async_setup",
        side_effect=side_effect,
    ):
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_HOST: HOST,
                CONF_PORT: PORT,
                CONF_SSL: USE_SSL,
                CONF_USERNAME: USERNAME,
                CONF_PASSWORD: PASSWORD,
                CONF_MAC: MACS[0],
            },
        )
        entry.add_to_hass(hass)
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.SETUP_ERROR
        assert any(entry.async_get_active_flows(hass, {SOURCE_REAUTH}))


async def test_config_entry_migrations(
    hass: HomeAssistant, mock_dsm: MagicMock
) -> None:
    """Test if reauthentication flow is triggered."""
    with (
        patch(
            "homeassistant.components.synology_dsm.common.SynologyDSM",
            return_value=mock_dsm,
        ),
        patch("homeassistant.components.synology_dsm.PLATFORMS", return_value=[]),
    ):
        entry = MockConfigEntry(
            domain=DOMAIN,
            data={
                CONF_HOST: HOST,
                CONF_PORT: PORT,
                CONF_SSL: USE_SSL,
                CONF_USERNAME: USERNAME,
                CONF_PASSWORD: PASSWORD,
                CONF_MAC: MACS[0],
            },
            options={CONF_SCAN_INTERVAL: 30},
        )
        entry.add_to_hass(hass)

        assert CONF_VERIFY_SSL not in entry.data
        assert CONF_BACKUP_SHARE not in entry.options
        assert CONF_BACKUP_PATH not in entry.options

        assert await hass.config_entries.async_setup(entry.entry_id)

        assert entry.data[CONF_VERIFY_SSL] == DEFAULT_VERIFY_SSL
        assert CONF_SCAN_INTERVAL not in entry.options
        assert entry.options[CONF_BACKUP_SHARE] is None
        assert entry.options[CONF_BACKUP_PATH] is None


def _mock_dsm_requests(
    aioclient_mock: AiohttpClientMocker, failing_request: tuple[str, str] | None = None
) -> None:
    """Mock the DSM web API, optionally with one request denied by DSM."""

    def mock(method: str, path: str, params: dict[str, str] | None, json: Any) -> None:
        response = aioclient_mock.request(
            method,
            f"{BASE_URL}/{path}",
            params=params,
            json=json,
            headers={"Content-Type": "application/json"},
        )
        # Read by the library when debug logging is enabled
        response.request_info = Mock(headers={})

    apis = {
        API_AUTH: {"maxVersion": 7, "minVersion": 1, "path": "auth.cgi"},
        **{
            api: {"maxVersion": 1, "minVersion": 1, "path": "entry.cgi"}
            for api in (
                SynoCoreExternalUSB.API_KEY,
                SynoCoreHardware.API_KEY_FANSPEED,
                SynoCorePackage.API_KEY,
                SynoCorePackage.SERVER_API_KEY,
                SynoCoreSecurity.API_KEY,
                SynoCoreSystem.API_KEY,
                SynoCoreUpgrade.API_SERVER_KEY,
                SynoCoreUtilization.API_KEY,
                SynoDSMInformation.API_KEY,
                SynoDSMNetwork.API_KEY,
                SynoStorage.API_KEY,
                SynoSurveillanceStation.CAMERA_API_KEY,
                SynoSurveillanceStation.CAMERA_EVENT_API_KEY,
            )
        },
    }
    information = {
        "model": "DS1821+",
        "ram": 32768,
        "serial": SERIAL,
        "temperature": 58,
        "uptime": 123456,
        "version": "72806",
        "version_string": "DSM 7.2.2-72806 Update 3",
    }
    fan_speed = {"cool_fan": "yes", "dual_fan_speed": "coolfan", "fan_type": 0}
    responses: list[tuple[str, str, str, str, Any]] = [
        ("get", "query.cgi", API_INFO, "query", apis),
        ("post", "auth.cgi", API_AUTH, "login", {"sid": "1"}),
        ("get", "auth.cgi", API_AUTH, "logout", {}),
        ("get", "entry.cgi", SynoDSMInformation.API_KEY, "getinfo", information),
        (
            "get",
            "entry.cgi",
            SynoDSMNetwork.API_KEY,
            "list",
            {"hostname": HOST, "interfaces": []},
        ),
        ("get", "entry.cgi", SynoCoreHardware.API_KEY_FANSPEED, "get", fan_speed),
        (
            "get",
            "entry.cgi",
            SynoCoreUpgrade.API_SERVER_KEY,
            "check",
            {"update": {"available": False}},
        ),
        ("get", "entry.cgi", SynoCorePackage.API_KEY, "list", {"packages": []}),
        ("post", "entry.cgi", SynoCorePackage.SERVER_API_KEY, "list", {"packages": []}),
        ("post", "entry.cgi", SynoCoreExternalUSB.API_KEY, "list", {"devices": []}),
        (
            "get",
            "entry.cgi",
            SynoSurveillanceStation.CAMERA_API_KEY,
            "List",
            {"cameras": [{"id": 1, "name": "Camera 1"}]},
        ),
        (
            "get",
            "entry.cgi",
            SynoSurveillanceStation.CAMERA_EVENT_API_KEY,
            "MotionEnum",
            {"MDParam": {"source": 0}},
        ),
        (
            "get",
            "entry.cgi",
            SynoSurveillanceStation.CAMERA_API_KEY,
            "GetLiveViewPath",
            [{"id": 1, "rtspPath": "rtsp://nas/camera"}],
        ),
    ]
    for method, path, api, api_method, data in responses:
        json = {"success": True, "data": data}
        if (api, api_method) == failing_request:
            json = {"success": False, "error": {"code": 105}}
        mock(method, path, {"api": api, "method": api_method}, json)
    # security, storage, system and utilisation
    mock("get", "entry.cgi", None, {"success": True, "data": {}})


async def _async_setup_counting_requests(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> tuple[MockConfigEntry, Counter[tuple[str, str]]]:
    """Set up a config entry and count the requests per API method."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_HOST: HOST,
            CONF_PORT: PORT,
            CONF_SSL: USE_SSL,
            CONF_VERIFY_SSL: False,
            CONF_USERNAME: USERNAME,
            CONF_PASSWORD: PASSWORD,
            CONF_MAC: MACS[0],
        },
    )
    entry.add_to_hass(hass)

    with patch("homeassistant.components.synology_dsm.PLATFORMS", []):
        assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.LOADED
    return entry, Counter(
        (url.query["api"], url.query["method"])
        for _, url, _, _ in aioclient_mock.mock_calls
    )


async def test_setup_fetches_each_api_once(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Test each API is fetched once during setup."""
    _mock_dsm_requests(aioclient_mock)

    entry, requests = await _async_setup_counting_requests(hass, aioclient_mock)

    assert requests == {
        (API_INFO, "query"): 1,
        (API_AUTH, "login"): 1,
        (SynoDSMInformation.API_KEY, "getinfo"): 1,
        (SynoSurveillanceStation.CAMERA_API_KEY, "List"): 1,
        (SynoSurveillanceStation.CAMERA_EVENT_API_KEY, "MotionEnum"): 1,
        (SynoSurveillanceStation.CAMERA_API_KEY, "GetLiveViewPath"): 1,
        (SynoCoreUpgrade.API_SERVER_KEY, "check"): 1,
        (SynoCorePackage.API_KEY, "list"): 1,
        (SynoCorePackage.SERVER_API_KEY, "list"): 1,
        (SynoCoreHardware.API_KEY_FANSPEED, "get"): 1,
        (SynoDSMNetwork.API_KEY, "list"): 1,
        (SynoCoreExternalUSB.API_KEY, "list"): 1,
        (SynoCoreSecurity.API_KEY, "system_get"): 1,
        (SynoStorage.API_KEY, "load_info"): 1,
        (SynoCoreSystem.API_KEY, "info"): 1,
        (SynoCoreUtilization.API_KEY, "get"): 1,
    }
    api = entry.runtime_data.api
    assert api.information.serial == SERIAL
    assert api.upgrade is not None
    assert api.package is not None
    assert api.hardware is not None
    coordinator_cameras = entry.runtime_data.coordinator_cameras
    assert coordinator_cameras is not None
    assert list(coordinator_cameras.data["cameras"]) == [1]


@pytest.mark.parametrize(
    ("failing_request", "api_attribute", "message"),
    [
        pytest.param(
            (SynoSurveillanceStation.CAMERA_API_KEY, "List"),
            "surveillance_station",
            "Surveillance Station found, but disabled due to missing user permissions",
            id="surveillance_station",
        ),
        pytest.param(
            (SynoCoreUpgrade.API_SERVER_KEY, "check"),
            "upgrade",
            "Disabled fetching upgrade data during setup",
            id="upgrade",
        ),
        pytest.param(
            (SynoCorePackage.API_KEY, "list"),
            "package",
            "Disabled fetching package data during setup",
            id="package",
        ),
        pytest.param(
            (SynoCoreHardware.API_KEY_FANSPEED, "get"),
            "hardware",
            "Disabled fetching hardware data during setup",
            id="hardware",
        ),
    ],
)
async def test_setup_permission_check_fails(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
    failing_request: tuple[str, str],
    api_attribute: str,
    message: str,
) -> None:
    """Test an API is disabled and not fetched again when its check fails."""
    _mock_dsm_requests(aioclient_mock, failing_request)

    entry, requests = await _async_setup_counting_requests(hass, aioclient_mock)

    assert requests[failing_request] == 1
    assert getattr(entry.runtime_data.api, api_attribute) is None
    assert message in caplog.text
