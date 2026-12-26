"""Test shutter feature flags and tilt commands."""

from unittest.mock import AsyncMock, MagicMock

from homeassistant.components.cover import CoverEntityFeature
from pyinels.api import Api
from pyinels.device.pyShutter import pyShutter
import pytest

from custom_components.inels_rpc.cover import InelsShutter

BASE = CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP


@pytest.mark.parametrize(
    ("raw", "extra"),
    [
        ('shutters:\nname="Blind" up="U" down="D"', 0),
        (
            'shutters_v2:\nname="Blind" Fully_Up="U" Fully_Down="D" Tilt_Up="TU"',
            CoverEntityFeature.OPEN_TILT,
        ),
        (
            'shutters_v2:\nname="Blind" Fully_Up="U" Fully_Down="D" Tilt_Down="TD"',
            CoverEntityFeature.CLOSE_TILT,
        ),
    ],
)
async def test_tilt_features(raw, extra):
    """Only configured triggers are exposed."""
    api = Api("http://localhost", 8001, "CU3")
    api.getRoomDevicesRaw = MagicMock(return_value=raw)
    api.read = MagicMock(return_value={"U": 0, "D": 0})
    (device,) = api.getRoomDevices("Room")
    coordinator = MagicMock()
    coordinator.async_api_call = AsyncMock()
    cover = InelsShutter(coordinator, pyShutter(device))
    assert cover.supported_features == BASE | extra
    if extra == CoverEntityFeature.OPEN_TILT:
        await cover.async_open_cover_tilt()
        coordinator.async_api_call.assert_awaited_once_with(cover.device.tilt_up)
    elif extra == CoverEntityFeature.CLOSE_TILT:
        await cover.async_close_cover_tilt()
        coordinator.async_api_call.assert_awaited_once_with(cover.device.tilt_down)


async def test_tilt_services(hass, mock_config_entry, mock_api):
    """Route HA services through a single cover to individual trigger writes."""
    api = Api("http://localhost", 8001, "CU3")
    api.getRoomDevicesRaw = MagicMock(
        return_value=(
            'shutters_v2:\nname="Blind" Fully_Up="U" Fully_Down="D" '
            'Tilt_Up="TU" Tilt_Down="TD" Scene="S"'
        )
    )
    api.read = MagicMock(return_value={"U": 0, "D": 0})
    api.write = MagicMock()
    mock_api.getAllDevices.return_value = api.getRoomDevices("Room")
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get("cover.blind")
    assert state.attributes["supported_features"] == (
        BASE | CoverEntityFeature.OPEN_TILT | CoverEntityFeature.CLOSE_TILT
    )
    assert "current_tilt_position" not in state.attributes
    for action, trigger in (("open_cover_tilt", "TU"), ("close_cover_tilt", "TD")):
        api.write.reset_mock()
        await hass.services.async_call(
            "cover", action, {"entity_id": "cover.blind"}, blocking=True
        )
        api.write.assert_called_once_with(
            mock_api.getAllDevices.return_value[0], {trigger: 1}
        )
        assert hass.states.get("cover.blind").state == state.state
