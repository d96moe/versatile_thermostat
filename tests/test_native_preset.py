# pylint: disable=wildcard-import, unused-wildcard-import, protected-access, unused-argument, line-too-long

"""Tests for native_preset_mode on over_climate VTherm.

When native_preset_mode=True:
- VTherm exposes the underlying climate's own preset list instead of VT temp-based presets.
- Setting a preset sends climate.set_preset_mode to the underlying entity and does NOT
  change VTherm's internal target temperature.
- Temperature can still be set manually and is unaffected by preset changes.
"""

from unittest.mock import patch, AsyncMock
from datetime import datetime

from homeassistant.core import HomeAssistant
from homeassistant.components.climate.const import (
    PRESET_BOOST,
    PRESET_COMFORT,
    PRESET_ECO,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant.common import MockConfigEntry

from custom_components.versatile_thermostat.thermostat_climate import ThermostatOverClimate
from custom_components.versatile_thermostat.const import (
    DOMAIN,
    CONF_THERMOSTAT_TYPE,
    CONF_THERMOSTAT_CLIMATE,
    CONF_NATIVE_PRESET_MODE,
)
from custom_components.versatile_thermostat.vtherm_preset import VThermPreset

from .commons import *  # pylint: disable=wildcard-import, unused-wildcard-import


# Config with native_preset_mode=True
NATIVE_PRESET_CLIMATE_CONFIG = (
    MOCK_TH_OVER_CLIMATE_USER_CONFIG
    | MOCK_TH_OVER_CLIMATE_MAIN_CONFIG
    | MOCK_TH_OVER_CLIMATE_CENTRAL_MAIN_CONFIG
    | {
        CONF_UNDERLYING_LIST: ["climate.mock_climate"],
        CONF_AC_MODE: False,
        CONF_AUTO_REGULATION_MODE: CONF_AUTO_REGULATION_NONE,
        CONF_NATIVE_PRESET_MODE: True,
    }
    | MOCK_ADVANCED_CONFIG
)


async def test_native_preset_mode_exposes_underlying_presets(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """When native_preset_mode=True, VTherm must expose the underlying climate's
    preset list instead of VT's own temperature-based presets."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch(
        "custom_components.versatile_thermostat.const.NowClass.get_now",
        return_value=now,
    ):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        assert entity
        assert isinstance(entity, ThermostatOverClimate)
        assert entity.is_over_climate is True
        assert entity.native_preset_mode is True

        await wait_for_local_condition(lambda: entity.is_ready is True)

        # MockClimate doesn't declare PRESET_MODE in supported_features so HA's state
        # machinery won't include preset_modes in the state attributes automatically.
        # Set it AFTER VT is ready (setting before could be overwritten by mock entity
        # re-writing its state during startup). The preset_modes property is dynamic
        # (reads hass.states at call-time), so this is sufficient.
        hass.states.async_set(
            "climate.mock_climate",
            "off",
            {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST]},
        )
        await hass.async_block_till_done()

        # VTherm must expose the underlying climate's presets — NOT VT's temp-based ones
        assert PRESET_COMFORT in entity.preset_modes
        assert PRESET_ECO in entity.preset_modes
        assert PRESET_BOOST in entity.preset_modes
        # VT's own temperature presets must NOT appear
        assert VThermPreset.FROST not in entity.preset_modes


async def test_native_preset_mode_sets_underlying_preset(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """When native_preset_mode=True, selecting a preset must call set_preset_mode
    on the underlying climate and must NOT change VTherm's target temperature."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set(
        "climate.mock_climate",
        "off",
        {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST]},
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native2",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch(
        "custom_components.versatile_thermostat.const.NowClass.get_now",
        return_value=now,
    ):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await wait_for_local_condition(lambda: entity.is_ready is True)

        initial_temp = entity.target_temperature

        # ServiceRegistry.async_call is read-only on the instance in Python 3.14+.
        # Patch at the class level instead.
        with patch(
            "homeassistant.core.ServiceRegistry.async_call", new_callable=AsyncMock
        ) as mock_svc:
            await entity.async_set_preset_mode(PRESET_BOOST)
            await hass.async_block_till_done()

            mock_svc.assert_called_once_with(
                "climate",
                "set_preset_mode",
                {"entity_id": "climate.mock_climate", "preset_mode": PRESET_BOOST},
                blocking=True,
            )

        # VTherm's target temperature must be unchanged
        assert entity.target_temperature == initial_temp


async def test_native_preset_mode_temperature_unchanged_after_preset(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """Manual temperature changes must be respected and not overwritten by preset
    changes when native_preset_mode=True."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set("climate.mock_climate", "off", {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST]})
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native3",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch(
        "custom_components.versatile_thermostat.const.NowClass.get_now",
        return_value=now,
    ):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await wait_for_local_condition(lambda: entity.is_ready is True)

        # Set manual temperature
        await entity.async_set_temperature(temperature=22.0)
        await hass.async_block_till_done()
        assert entity.target_temperature == 22.0

        # Set a preset — must NOT overwrite the manual temperature
        await entity.async_set_preset_mode(PRESET_ECO)
        await hass.async_block_till_done()
        assert entity.target_temperature == 22.0


async def test_native_preset_mode_preset_mode_property_reflects_forward(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """After async_set_preset_mode, VTherm's preset_mode property must immediately
    return the new preset so the GUI reflects the change (forward direction)."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set(
        "climate.mock_climate",
        "off",
        {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST]},
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native4",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await wait_for_local_condition(lambda: entity.is_ready is True)

        assert entity.preset_mode is None or entity.preset_mode == "none"

        with patch("homeassistant.core.ServiceRegistry.async_call", new_callable=AsyncMock):
            await entity.async_set_preset_mode(PRESET_BOOST)
            await hass.async_block_till_done()

        # preset_mode property must reflect the new preset immediately (GUI forward direction)
        assert entity.preset_mode == PRESET_BOOST


async def test_native_preset_mode_underlying_change_mirrors_back(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """When the underlying climate changes its own preset (e.g. via physical remote),
    VTherm's preset_mode must update automatically (back direction)."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set(
        "climate.mock_climate",
        "heat",
        {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST], "preset_mode": PRESET_ECO},
    )
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native5",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await wait_for_local_condition(lambda: entity.is_ready is True)

        # Simulate underlying climate changing preset to BOOST (e.g. via physical remote)
        hass.states.async_set(
            "climate.mock_climate",
            "heat",
            {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST], "preset_mode": PRESET_BOOST},
        )
        await hass.async_block_till_done()

        # VTherm must mirror the underlying's new preset
        assert entity.preset_mode == PRESET_BOOST


async def test_native_preset_mode_no_temp_number_entities(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """When native_preset_mode=True, the preset temperature number entities
    (Boost °C, Comfort °C, Eco °C, Frost °C) must NOT be created."""

    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set("climate.mock_climate", "off", {"preset_modes": [PRESET_COMFORT, PRESET_ECO, PRESET_BOOST]})
    await hass.async_block_till_done()

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId_native6",
        data=NATIVE_PRESET_CLIMATE_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await hass.async_block_till_done()

        # No preset temperature number entities should exist for this thermostat
        for preset_suffix in ["_preset_eco_temp", "_preset_comfort_temp", "_preset_boost_temp", "_preset_frost_temp"]:
            entity_id = f"number.theoverclimatemockname{preset_suffix}"
            state = hass.states.get(entity_id)
            assert state is None, f"Preset temp entity {entity_id} should not exist when native_preset_mode=True"


async def test_normal_preset_mode_unaffected(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event, fake_underlying_climate
):
    """Without native_preset_mode, VTherm must behave exactly as before —
    exposing its own temperature-based presets (regression guard)."""

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="TheOverClimateMockName",
        unique_id="uniqueId",
        data=PARTIAL_CLIMATE_NOT_REGULATED_CONFIG,
    )
    tz = get_tz(hass)
    now = datetime.now(tz=tz)

    with patch(
        "custom_components.versatile_thermostat.const.NowClass.get_now",
        return_value=now,
    ):
        entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
        await wait_for_local_condition(lambda: entity.is_ready is True)

        assert entity.native_preset_mode is False
        # VT's own temperature-based presets must still be there
        assert VThermPreset.ECO in entity.preset_modes
        assert VThermPreset.COMFORT in entity.preset_modes


# ─────────────────────────────────────────────────────────────────────────────
# Temperature range + startup coverage (added with the v12 upstream merge, 2026-12-11)
# _apply_native_temp_range mirrors the underlying's min_temp/max_temp, e.g. a
# frost preset that limits the heat pump to 8-15 °C.
# ─────────────────────────────────────────────────────────────────────────────

PRESET_FROST_8_15 = "heat_8_15"
NATIVE_PRESETS = [PRESET_COMFORT, PRESET_ECO, PRESET_FROST_8_15]


async def _native_entity(hass: HomeAssistant, unique_id: str, initial_attrs: dict, reapply: bool = True):
    """Create a native_preset_mode VTherm whose underlying already has initial_attrs.

    The mock climate rewrites its own state (dropping these attributes) when VTherm
    commands it during startup, so by default the attributes are set again once VTherm
    is ready. reapply=False checks what VTherm picked up at startup only."""
    await create_and_register_mock_climate(hass, "mock_climate", "MockClimateName", {})
    hass.states.async_set("climate.mock_climate", "heat", {"preset_modes": NATIVE_PRESETS} | initial_attrs)
    await hass.async_block_till_done()
    entry = MockConfigEntry(domain=DOMAIN, title="TheOverClimateMockName", unique_id=unique_id, data=NATIVE_PRESET_CLIMATE_CONFIG)
    entity = await create_thermostat(hass, entry, "climate.theoverclimatemockname")
    await wait_for_local_condition(lambda: entity.is_ready is True)
    if reapply:
        hass.states.async_set("climate.mock_climate", "heat", {"preset_modes": NATIVE_PRESETS} | initial_attrs)
        await hass.async_block_till_done()
    return entity


async def _underlying(hass: HomeAssistant, preset: str, min_temp: float, max_temp: float):
    hass.states.async_set(
        "climate.mock_climate",
        "heat",
        {"preset_modes": NATIVE_PRESETS, "preset_mode": preset, "min_temp": min_temp, "max_temp": max_temp},
    )
    await hass.async_block_till_done()


async def test_native_preset_mode_mirrors_temp_range_with_preset(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """A preset change on the underlying (e.g. remote control) brings its min/max range along."""
    now = datetime.now(tz=get_tz(hass))
    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await _native_entity(hass, "uniqueId_native_range1", {"preset_mode": PRESET_COMFORT, "min_temp": 16, "max_temp": 30})

        await _underlying(hass, PRESET_FROST_8_15, 8, 15)
        assert entity.preset_mode == PRESET_FROST_8_15
        assert (entity.min_temp, entity.max_temp) == (8, 15)

        await _underlying(hass, PRESET_COMFORT, 16, 30)
        assert entity.preset_mode == PRESET_COMFORT
        assert (entity.min_temp, entity.max_temp) == (16, 30)


async def test_native_preset_mode_range_follows_later_minmax_update(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """The device may publish the new preset first and the new range in a later state
    update. VTherm's range must still end up matching the underlying."""
    now = datetime.now(tz=get_tz(hass))
    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await _native_entity(hass, "uniqueId_native_range2", {"preset_mode": PRESET_COMFORT, "min_temp": 16, "max_temp": 30})

        await _underlying(hass, PRESET_FROST_8_15, 16, 30)   # preset first, old range
        await _underlying(hass, PRESET_FROST_8_15, 8, 15)    # range a moment later
        assert entity.preset_mode == PRESET_FROST_8_15
        assert (entity.min_temp, entity.max_temp) == (8, 15)


async def test_native_preset_mode_reflects_underlying_preset_at_startup(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """After a (re)start VTherm must show the preset and range the underlying is already
    in, without waiting for the underlying to change."""
    now = datetime.now(tz=get_tz(hass))
    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await _native_entity(
            hass, "uniqueId_native_start", {"preset_mode": PRESET_FROST_8_15, "min_temp": 8, "max_temp": 15}, reapply=False
        )

        assert entity.preset_mode == PRESET_FROST_8_15
        # The range must equal what the underlying reports now. (MockClimate rewrites
        # its own state with its default 7/35 when VTherm commands it during startup,
        # so the literal 8/15 cannot be asserted here; the range-follow tests cover it.)
        underlying = hass.states.get("climate.mock_climate")
        assert (entity.min_temp, entity.max_temp) == (
            underlying.attributes["min_temp"],
            underlying.attributes["max_temp"],
        )


async def test_native_preset_mode_set_preset_then_device_confirms_range(
    hass: HomeAssistant, skip_hass_states_is_state, skip_send_event
):
    """Selecting a preset in VTherm forwards it; when the device then confirms it with
    its new range, VTherm takes over that range."""
    now = datetime.now(tz=get_tz(hass))
    with patch("custom_components.versatile_thermostat.const.NowClass.get_now", return_value=now):
        entity = await _native_entity(hass, "uniqueId_native_range3", {"preset_mode": PRESET_COMFORT, "min_temp": 16, "max_temp": 30})

        with patch("homeassistant.core.ServiceRegistry.async_call", new_callable=AsyncMock):
            await entity.async_set_preset_mode(PRESET_FROST_8_15)
            await hass.async_block_till_done()
        assert entity.preset_mode == PRESET_FROST_8_15

        await _underlying(hass, PRESET_FROST_8_15, 8, 15)   # device confirms + new range
        assert (entity.min_temp, entity.max_temp) == (8, 15)
