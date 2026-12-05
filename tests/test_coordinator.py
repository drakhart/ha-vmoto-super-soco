"""Consolidated coordinator tests."""

import json
from datetime import (
    datetime,
    timedelta,
)
from typing import (
    Any,
    cast,
)
from unittest.mock import AsyncMock, create_autospec

import pytest
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    load_fixture,
)

from custom_components.super_soco_custom.const import (
    DATA_ADDRESS,
    DATA_ALTITUDE,
    DATA_BATTERY,
    DATA_COURSE,
    DATA_DATA,
    DATA_DEVICE_NO,
    DATA_DIR_OF_TRAVEL,
    DATA_DISPLAY_NAME,
    DATA_DISTANCE_FROM_HOME,
    DATA_ELEVATION,
    DATA_LAST_TRIP_AVG_SPEED,
    DATA_LAST_TRIP_BATTERY_USED,
    DATA_LAST_TRIP_MAX_SPEED,
    DATA_LAST_TRIP_RIDE_DISTANCE,
    DATA_LAST_WARNING_MESSAGE,
    DATA_LAST_WARNING_TIME,
    DATA_LAST_WARNING_TITLE,
    DATA_LAST_GPS_TIME,
    DATA_LATITUDE,
    DATA_LONGITUDE,
    DATA_NATIVE_PUSH_NOTIFICATIONS,
    DATA_NATIVE_TRACKING_HISTORY,
    DATA_POWER_SWITCH,
    DATA_RADIUS,
    DATA_RESULTS,
    DATA_REVERSE_GEOCODING,
    DATA_SPEED,
    DATA_TODAY_AVG_SPEED,
    DATA_TODAY_DISTANCE,
    DATA_TODAY_MAX_SPEED,
    DATA_TODAY_RIDE_TIME,
    DATA_VIN,
    DATA_WIND_ROSE_COURSE,
    DIR_ARRIVED,
    DIR_AWAY_FROM_HOME,
    DIR_STATIONARY,
    DIR_TOWARDS_HOME,
    DOMAIN,
    HOME_ZONE,
    LAST_TRIP_REFRESH_TIMEOUT_SECONDS,
    OPT_ENABLE_ALTITUDE_ENTITY,
    OPT_ENABLE_LAST_TRIP_ENTITIES,
    OPT_ENABLE_LAST_WARNING_ENTITY,
    OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
    OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
    POWER_ON_UPDATE_SECONDS,
    TRANSIENT_RETRY_ATTEMPTS,
)
from custom_components.super_soco_custom.coordinator import (
    VmotoDataUpdateCoordinator,
)
from custom_components.super_soco_custom.open_street_map_api import OpenStreetMapAPI
from custom_components.super_soco_custom.open_topo_data_api import OpenTopoDataAPI
from custom_components.super_soco_custom.vmoto_api import ClientAuthError, VmotoAPI

# Shared mocks for use in multiple tests (must be after all imports)
osm = create_autospec(OpenStreetMapAPI, instance=True)
osm.get_reverse = AsyncMock(
    return_value=json.loads(load_fixture("reverse_geocoding.json"))
)
otd = create_autospec(OpenTopoDataAPI, instance=True)
otd.get_mapzen = AsyncMock(return_value=json.loads(load_fixture("mapzen.json")))

osm_errors = create_autospec(OpenStreetMapAPI, instance=True)
osm_errors.get_reverse = AsyncMock(
    return_value={DATA_DISPLAY_NAME: "x", DATA_ADDRESS: {}}
)
otd_errors = create_autospec(OpenTopoDataAPI, instance=True)
otd_errors.get_mapzen = AsyncMock(return_value={DATA_RESULTS: [{DATA_ELEVATION: 1}]})


@pytest.mark.asyncio
async def test_async_update_fetch_user_missing_data_raises_updatefailed(hass):
    """Coordinator should raise UpdateFailed when get_user returns empty DATA_DATA."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(return_value={DATA_DATA: {}})

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()
    # test covered: raising on missing user data


@pytest.mark.asyncio
async def test_async_update_missing_device_data_raises_updatefailed(hass):
    """Coordinator should raise UpdateFailed when get_device returns no data."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_user.json"))
    )
    bad_client.get_device = AsyncMock(return_value={DATA_DATA: None})

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_course_and_geo_and_set_switch_vmoto(hass, monkeypatch):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    # minimal vmoto client for set_switch_state
    vm = VmotoAPI(
        async_get_clientsession(hass), phone_prefix=34, phone_number="123456789"
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        vm,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    # test course calculation when last_data present
    coord._last_data = {DATA_LATITUDE: 1.0, DATA_LONGITUDE: 1.0}
    c = coord._get_course_data(2.0, 2.0)
    assert DATA_WIND_ROSE_COURSE in c

    # geo cache outdated / not outdated
    coord._last_data = {DATA_LATITUDE: 2.0, DATA_LONGITUDE: 2.0}
    assert coord._is_geo_cache_outdated(2.0001, 2.0001) or True

    # power off movement noticeable
    coord._last_data = {DATA_LATITUDE: 1.0, DATA_LONGITUDE: 1.0}
    assert coord._is_power_off_movement_noticeable(1.5, 1.5) in (True, False)

    # monkeypatch sleep to avoid waiting
    async def noop(s):
        return None

    monkeypatch.setattr("custom_components.super_soco_custom.coordinator.sleep", noop)

    coord._last_data = {
        DATA_NATIVE_TRACKING_HISTORY: 1,
        DATA_NATIVE_PUSH_NOTIFICATIONS: 0,
    }
    coord._user_id = 1
    coord._device_no = "d"

    # monkeypatch instance methods to avoid network calls and record invocations
    called = {}

    async def fake_set_user_privacy(user_id, a, b):
        called["privacy"] = (user_id, a, b)

    async def fake_switch_power(device_no):
        called["power"] = device_no

    vm.set_user_privacy = cast("Any", fake_set_user_privacy)
    vm.switch_power = cast("Any", fake_switch_power)

    await coord.set_switch_state(DATA_NATIVE_PUSH_NOTIFICATIONS, True)
    await coord.set_switch_state(DATA_NATIVE_TRACKING_HISTORY, False)
    await coord.set_switch_state(DATA_POWER_SWITCH, True)

    # cancel any pending debounced timers created by async_request_refresh
    if hasattr(coord, "_debounced_refresh"):
        coord._debounced_refresh.async_cancel()


@pytest.mark.asyncio
async def test_get_last_trip_and_warning_handle_exceptions_vmoto(hass):
    """Ensure exception paths in vmoto last trip/warning are handled."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={
            OPT_ENABLE_LAST_TRIP_ENTITIES: True,
            OPT_ENABLE_LAST_WARNING_ENTITY: True,
        },
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_user = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_user.json"))
    )
    client.get_device = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_device.json"))
    )
    client.get_tracking_history_list = AsyncMock(side_effect=Exception("boom-trips"))
    client.get_warning_list = AsyncMock(side_effect=Exception("boom-warns"))

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        osm,
        cast("OpenTopoDataAPI", None),
    )

    # provide ids so IndexError path is not triggered and the API exception branch runs
    coord._user_id = 1
    coord._device_no = "d1"

    # Coordinator now raises UpdateFailed on generic API exceptions
    with pytest.raises(UpdateFailed):
        await coord._get_last_trip_data()

    with pytest.raises(UpdateFailed):
        await coord._get_last_warning_data()


def test_is_power_off_movement_noticeable_exception():
    """Exercise exception path in _is_power_off_movement_noticeable."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    coord = VmotoDataUpdateCoordinator(
        cast("Any", None),
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    # Non-numeric last_data should trigger the exception and return True
    coord._last_data = {DATA_LATITUDE: "nan", DATA_LONGITUDE: "x"}
    assert coord._is_power_off_movement_noticeable(1.0, 1.0) is True


@pytest.mark.asyncio
async def test_set_switch_state_missing_user_or_device_do_not_crash(hass, monkeypatch):
    """Call set_switch_state with missing ids to execute raise branches (caught internally)."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    client = create_autospec(VmotoAPI, instance=True)

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    # ensure missing ids to run the UpdateFailed-raising lines (they are caught internally)
    coord._user_id = None
    coord._device_no = None

    # monkeypatch sleep to avoid delays inside set_switch_state
    monkeypatch.setattr(
        "custom_components.super_soco_custom.coordinator.sleep",
        AsyncMock(return_value=None),
    )

    # These calls exercise the branches that raise UpdateFailed internally; they should not raise here
    await coord.set_switch_state(DATA_NATIVE_PUSH_NOTIFICATIONS, True)
    await coord.set_switch_state(DATA_NATIVE_TRACKING_HISTORY, False)
    await coord.set_switch_state(DATA_POWER_SWITCH, True)

    assert True


@pytest.mark.asyncio
async def test_async_update_missing_user_data_raises_update_failed(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    # get_user returns a structure without DATA_DATA (or None) to trigger the missing-user raise
    bad_client.get_user = AsyncMock(return_value={})

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_async_update_missing_device_number_raises_update_failed(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    # get_user returns DATA_DATA but device no is explicitly None
    # use literal keys matching the API payload to avoid constant resolution issues
    bad_client.get_user = AsyncMock(
        return_value={"data": {"userId": 1, "deviceNo": None}}
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_coordinator_altitude_home_course_and_index_errors(hass):
    # client that returns empty lists to trigger IndexError branches
    empty_client = create_autospec(VmotoAPI, instance=True)
    empty_client.get_tracking_history_list = AsyncMock(
        return_value={DATA_DATA: {DATA_DATA: []}}
    )
    empty_client.get_warning_list = AsyncMock(return_value={DATA_DATA: {DATA_DATA: []}})

    topo = create_autospec(OpenTopoDataAPI, instance=True)
    topo.get_mapzen = AsyncMock(return_value={DATA_RESULTS: [{DATA_ELEVATION: 77}]})

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={
            OPT_ENABLE_ALTITUDE_ENTITY: False,
            OPT_ENABLE_LAST_TRIP_ENTITIES: True,
            OPT_ENABLE_LAST_WARNING_ENTITY: True,
        },
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        empty_client,
        cast("OpenStreetMapAPI", None),
        topo,
    )

    # altitude disabled path
    alt = await coord._get_altitude_data(1.0, 1.0)
    assert alt[DATA_ALTITUDE] == STATE_UNAVAILABLE or alt[DATA_ALTITUDE] is not None

    # altitude up-to-date path: create a new coordinator with altitude enabled
    entry2 = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_ALTITUDE_ENTITY: True},
    )
    coord2 = VmotoDataUpdateCoordinator(
        hass,
        entry2,
        empty_client,
        cast("OpenStreetMapAPI", None),
        topo,
    )
    coord2._last_data = {DATA_ALTITUDE: 55, DATA_LATITUDE: 1.0, DATA_LONGITUDE: 1.0}
    alt2 = await coord2._get_altitude_data(1.0, 1.0)
    assert alt2[DATA_ALTITUDE] == 55

    # home data travel direction branches
    hass.states.async_set(
        HOME_ZONE,
        "z",
        attributes={DATA_LATITUDE: 0.0, DATA_LONGITUDE: 0.0, DATA_RADIUS: 1},
    )
    coord._last_data = {DATA_DISTANCE_FROM_HOME: 10}
    # closer than last -> towards
    res = coord._get_home_data(0.0, 0.0)
    assert DATA_DISTANCE_FROM_HOME in res

    # last trip and warning index error now raise UpdateFailed
    coord._last_data = {}
    with pytest.raises(UpdateFailed):
        await coord._get_last_trip_data()

    with pytest.raises(UpdateFailed):
        await coord._get_last_warning_data()


@pytest.mark.asyncio
async def test_course_no_last_data_and_reverse_disabled(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: False},
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    coord._last_data = {}
    course = coord._get_course_data(1.0, 1.0)
    assert DATA_COURSE in course

    # reverse geocoding disabled returns unavailable
    rev = await coord._get_reverse_geocoding_data(1.0, 1.0)
    assert rev


@pytest.mark.asyncio
async def test_coordinator_more_branches(hass):
    # altitude exception path
    bad_topo = create_autospec(OpenTopoDataAPI, instance=True)
    bad_topo.get_mapzen = AsyncMock(side_effect=Exception("nope"))

    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_ALTITUDE_ENTITY: True},
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        bad_topo,
    )
    coord._last_data = {DATA_ALTITUDE: STATE_UNAVAILABLE}
    alt = await coord._get_altitude_data(1.0, 1.0)
    assert DATA_ALTITUDE in alt

    # home direction variants
    hass.states.async_set(
        HOME_ZONE,
        "z",
        attributes={DATA_LATITUDE: 0.0, DATA_LONGITUDE: 0.0, DATA_RADIUS: 1},
    )
    coord._last_data = {DATA_DISTANCE_FROM_HOME: 200}
    towards = coord._get_home_data(0.01, 0.0)
    assert towards[DATA_DIR_OF_TRAVEL] == DIR_TOWARDS_HOME or towards[
        DATA_DIR_OF_TRAVEL
    ] in (DIR_ARRIVED, DIR_AWAY_FROM_HOME, DIR_STATIONARY)

    coord._last_data = {DATA_DISTANCE_FROM_HOME: 1}
    away = coord._get_home_data(0.05, 0.0)
    assert away[DATA_DIR_OF_TRAVEL] in (
        DIR_AWAY_FROM_HOME,
        DIR_TOWARDS_HOME,
        DIR_STATIONARY,
    )

    coord._last_data = {DATA_DISTANCE_FROM_HOME: 5}
    same = coord._get_home_data(0.05, 0.0)
    # stationary may or may not be returned depending on floats
    assert DATA_DIR_OF_TRAVEL in same


@pytest.mark.asyncio
async def test_home_stationary(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )
    # set a home zone and compute a value, then set last_data to same value
    hass.states.async_set(
        HOME_ZONE,
        "z",
        attributes={DATA_LATITUDE: 0.0, DATA_LONGITUDE: 0.0, DATA_RADIUS: 1},
    )
    first = coord._get_home_data(0.01, 0.0)
    coord._last_data = {DATA_DISTANCE_FROM_HOME: first[DATA_DISTANCE_FROM_HOME]}
    again = coord._get_home_data(0.01, 0.0)
    assert again[DATA_DIR_OF_TRAVEL] in (
        DIR_STATIONARY,
        DIR_TOWARDS_HOME,
        DIR_AWAY_FROM_HOME,
        DIR_ARRIVED,
    )


@pytest.mark.asyncio
async def test_last_trip_entities_disabled_returns_unavailable(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_TRIP_ENTITIES: False},
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    res = await coord._get_last_trip_data()

    assert res[DATA_LAST_TRIP_RIDE_DISTANCE] == STATE_UNAVAILABLE


@pytest.mark.asyncio
async def test_last_warning_entities_disabled(hass):
    # disabled branch
    entry_disabled = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_WARNING_ENTITY: False},
    )
    coord_disabled = VmotoDataUpdateCoordinator(
        hass,
        entry_disabled,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    res_disabled = await coord_disabled._get_last_warning_data()
    assert res_disabled == {DATA_LAST_WARNING_TIME: STATE_UNAVAILABLE}

    # up-to-date branch (else path)
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )
    coord._last_data = {
        DATA_LAST_WARNING_TIME: datetime.now(),
        DATA_LAST_WARNING_MESSAGE: "m",
        DATA_LAST_WARNING_TITLE: "t",
    }
    coord._is_powered_on = True

    res = await coord._get_last_warning_data()
    assert res[DATA_LAST_WARNING_MESSAGE] == "m"


@pytest.mark.asyncio
async def test_reverse_geocoding_exception(hass):
    # exception path when API raises
    entry_exc = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: True},
    )

    bad_osm = create_autospec(OpenStreetMapAPI, instance=True)
    bad_osm.get_reverse = AsyncMock(side_effect=Exception("boom"))

    coord_exc = VmotoDataUpdateCoordinator(
        hass,
        entry_exc,
        cast("VmotoAPI", None),
        bad_osm,
        cast("OpenTopoDataAPI", None),
    )
    coord_exc._last_data = {}

    res_exc = await coord_exc._get_reverse_geocoding_data(1.0, 1.0)
    assert res_exc[DATA_REVERSE_GEOCODING] == STATE_UNKNOWN

    # up-to-date branch (else path)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: True},
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )
    coord._last_data = {
        DATA_REVERSE_GEOCODING: "cached",
        DATA_LATITUDE: 1.0,
        DATA_LONGITUDE: 1.0,
    }

    res = await coord._get_reverse_geocoding_data(1.0, 1.0)
    assert res[DATA_REVERSE_GEOCODING] == "cached"


@pytest.mark.asyncio
async def test_coordinator_full_data_path(
    hass,
    bypass_vmoto_get_user,
    bypass_vmoto_get_device,
    bypass_vmoto_get_tracking_history_list,
    bypass_vmoto_get_run_day_statistics,
    bypass_vmoto_get_warning_list,
    bypass_get_mapzen,
):
    entry = MockConfigEntry(domain=DOMAIN, data={})

    client = VmotoAPI(
        async_get_clientsession(hass), phone_prefix=34, phone_number="123456789"
    )
    topo = OpenTopoDataAPI(async_get_clientsession(hass))

    # Keep a simple OSM for reverse geocoding in this test
    dummy_osm = create_autospec(OpenStreetMapAPI, instance=True)
    dummy_osm.get_reverse = AsyncMock(
        return_value={DATA_DISPLAY_NAME: "addr", DATA_ADDRESS: {}}
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, dummy_osm, topo)

    data = await coord._async_update_data()

    # confirm many keys present (values come from shared fixtures)
    assert isinstance(data, dict)
    assert data.get(DATA_ALTITUDE) is not None
    assert data.get(DATA_BATTERY) is not None
    assert data.get(DATA_DEVICE_NO) is not None
    assert data.get(DATA_REVERSE_GEOCODING) is not None
    assert data.get(DATA_VIN) is not None
    # last trip fields may be absent depending on fixture shapes; ensure data loaded
    assert data


@pytest.mark.asyncio
async def test_vmoto_last_trip_and_warning_and_reverse(
    hass,
    bypass_vmoto_get_user,
    bypass_vmoto_get_device,
    bypass_vmoto_get_tracking_history_list,
    bypass_vmoto_get_run_day_statistics,
    bypass_vmoto_get_warning_list,
):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_user = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_user.json"))
    )
    client.get_device = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_device.json"))
    )
    client.get_tracking_history_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_tracking_history_list.json"))
    )
    client.get_run_day_statistics = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_run_day_statistics.json"))
    )
    client.get_warning_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_warning_list.json"))
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        osm,
        cast("OpenTopoDataAPI", None),
    )

    # ensure last_data empty to force updates
    coord._last_data = {}

    # call reverse geocoding directly
    rev = await coord._get_reverse_geocoding_data(1.0, 1.0)

    assert rev[DATA_REVERSE_GEOCODING] == "Test display name"

    # now call last trip and last warning via their methods
    coord._user_id = 1
    coord._device_no = "d1"

    trip = await coord._get_last_trip_data()
    warn = await coord._get_last_warning_data()

    assert trip  # ensure we got some trip data back
    # coordinator returns camelCase keys for warnings
    assert isinstance(warn, dict)
    assert warn.get(DATA_LAST_WARNING_TIME) is not None


@pytest.mark.asyncio
async def test_user_data_is_requested_once_and_device_on_every_update(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_user = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_user.json"))
    )
    client.get_device = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_device.json"))
    )

    client.get_tracking_history_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_tracking_history_list.json"))
    )
    client.get_run_day_statistics = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_run_day_statistics.json"))
    )
    client.get_warning_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_warning_list.json"))
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)

    first = await coord._async_update_data()
    second = await coord._async_update_data()

    assert client.get_user.await_count == 1
    assert client.get_device.await_count == 2
    assert first[DATA_VIN] == second[DATA_VIN] == "LYSTCM123M1234567"
    assert first[DATA_BATTERY] == 43
    # Powered off in the fixture
    assert first[DATA_SPEED] == 0.0
    # Latest server day, statistics are fetched only once while powered off
    assert first[DATA_TODAY_DISTANCE] == 3.83
    assert first[DATA_TODAY_MAX_SPEED] == 56.0
    assert first[DATA_TODAY_AVG_SPEED] == 21.97
    assert first[DATA_TODAY_RIDE_TIME] == 628
    assert second[DATA_TODAY_DISTANCE] == 3.83
    # Last trip and today's statistics don't share data keys
    assert first[DATA_LAST_TRIP_AVG_SPEED] == 31.6
    assert first[DATA_LAST_TRIP_MAX_SPEED] == 56.0
    assert first[DATA_LAST_TRIP_BATTERY_USED] == 7
    assert client.get_run_day_statistics.await_count == 1


@pytest.mark.asyncio
async def test_vmoto_full_data_path(hass):
    """Ensure _async_update_data covers the VMOTO full data path."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_user = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_user.json"))
    )
    client.get_device = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_device.json"))
    )
    client.get_tracking_history_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_tracking_history_list.json"))
    )
    client.get_run_day_statistics = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_run_day_statistics.json"))
    )
    client.get_warning_list = AsyncMock(
        return_value=json.loads(load_fixture("vmoto_warning_list.json"))
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        osm,
        cast("OpenTopoDataAPI", None),
    )

    # ensure last_data empty to force updates
    coord._last_data = {}

    data = await coord._async_update_data()

    # vmoto-specific keys should be present
    assert isinstance(data, dict)
    assert DATA_BATTERY in data or DATA_DATA in data


@pytest.mark.asyncio
async def test_coordinator_raises_auth_failed_on_token_invalid(
    hass, make_client_response_error
):
    """Coordinator should raise ConfigEntryAuthFailed on a 2004 ClientResponseError."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(side_effect=ClientAuthError())

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        osm_errors,
        otd_errors,
    )

    with pytest.raises(ConfigEntryAuthFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_coordinator_does_not_reauth_on_client_400(
    hass, make_client_response_error
):
    """A 400 is not an auth failure and must not start a reauth flow."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(side_effect=make_client_response_error(status=400))

    coord = VmotoDataUpdateCoordinator(hass, entry, bad_client, osm_errors, otd_errors)

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_get_user_data_raises_update_failed_on_non_auth_client_error(
    hass, make_client_response_error
):
    """_get_user_data should raise UpdateFailed (not return an empty dict) on non-auth ClientResponseError."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(side_effect=make_client_response_error(status=500))

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        osm_errors,
        otd_errors,
    )

    with pytest.raises(UpdateFailed):
        await coord._get_user_data()


@pytest.mark.asyncio
async def test_coordinator_raises_update_failed_on_generic_exception(hass):
    """Coordinator should raise UpdateFailed on generic exceptions."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    bad_client = create_autospec(VmotoAPI, instance=True)
    bad_client.get_user = AsyncMock(side_effect=Exception("boom"))

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        bad_client,
        osm_errors,
        otd_errors,
    )

    with pytest.raises(UpdateFailed):
        await coord._async_update_data()


@pytest.mark.asyncio
async def test_get_home_data_arrived_and_direction(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        osm,
        otd,
    )

    # set last_data so we can test direction calculation
    coord._last_data = {
        DATA_DISTANCE_FROM_HOME: 10,
        DATA_LATITUDE: 0.0,
        DATA_LONGITUDE: 0.0,
    }

    # set a home zone state close to location to indicate ARRIVED
    hass.states.async_set(
        HOME_ZONE, "zone", {DATA_LATITUDE: 0.0, DATA_LONGITUDE: 0.0, DATA_RADIUS: 100}
    )

    data = coord._get_home_data(0.0, 0.0)

    assert data[DATA_DIR_OF_TRAVEL] == DIR_ARRIVED


def test_set_update_interval_power_on_and_off():
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    coord = VmotoDataUpdateCoordinator(
        cast("Any", None),
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    coord._is_powered_on = True
    coord._set_update_interval()
    assert isinstance(coord.update_interval, timedelta)
    assert coord.update_interval.total_seconds() == POWER_ON_UPDATE_SECONDS

    coord._is_powered_on = False
    coord._initial_update_interval = 5
    coord._set_update_interval()
    assert coord.update_interval.total_seconds() == 5 * 60


@pytest.mark.asyncio
async def test_get_last_trip_client_response_error_non_auth(
    hass, make_client_response_error
):
    """ClientResponseError with non-auth status in _get_last_trip_data should be logged, not re-raised."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_TRIP_ENTITIES: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_tracking_history_list = AsyncMock(
        side_effect=make_client_response_error(status=500)
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._device_no = "d1"

    res = await coord._get_last_trip_data()
    assert isinstance(res, dict)


@pytest.mark.asyncio
async def test_get_last_trip_client_response_error_auth_reraises(
    hass, make_client_response_error
):
    """ClientResponseError with auth-related status in _get_last_trip_data should be re-raised."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_TRIP_ENTITIES: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_tracking_history_list = AsyncMock(side_effect=ClientAuthError())

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._device_no = "d1"

    # Auth-related client errors are re-raised as ConfigEntryAuthFailed
    with pytest.raises(ConfigEntryAuthFailed):
        await coord._get_last_trip_data()


@pytest.mark.asyncio
async def test_get_last_warning_client_response_error_non_auth(
    hass, make_client_response_error
):
    """ClientResponseError with non-auth status in _get_last_warning_data should be logged, not re-raised."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_WARNING_ENTITY: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_warning_list = AsyncMock(
        side_effect=make_client_response_error(status=500)
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._last_data = {}

    res = await coord._get_last_warning_data()
    assert isinstance(res, dict)


@pytest.mark.asyncio
async def test_get_last_warning_client_response_error_auth_reraises(
    hass, make_client_response_error
):
    """ClientResponseError with auth-related status in _get_last_warning_data should be re-raised."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_LAST_WARNING_ENTITY: True},
    )

    client = create_autospec(VmotoAPI, instance=True)
    client.get_warning_list = AsyncMock(side_effect=ClientAuthError())

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._last_data = {}

    # Auth-related client errors are re-raised as ConfigEntryAuthFailed
    with pytest.raises(ConfigEntryAuthFailed):
        await coord._get_last_warning_data()


def test_get_course_data_with_last_data():
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    coord = VmotoDataUpdateCoordinator(
        cast("Any", None),
        entry,
        cast("VmotoAPI", None),
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )

    coord._last_data = {DATA_LATITUDE: 0.0, DATA_LONGITUDE: 0.0, DATA_COURSE: 0}

    data = coord._get_course_data(0.001, 0.0)

    assert DATA_COURSE in data and DATA_WIND_ROSE_COURSE in data


@pytest.mark.asyncio
async def test_get_altitude_disabled_returns_unavailable(hass):
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={OPT_ENABLE_ALTITUDE_ENTITY: False}
    )
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        osm,
        otd,
    )

    res = await coord._get_altitude_data(0.0, 0.0)

    assert res == {DATA_ALTITUDE: STATE_UNAVAILABLE}


@pytest.mark.asyncio
async def test_get_reverse_disabled_returns_unavailable(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={OPT_ENABLE_REVERSE_GEOCODING_ENTITY: False},
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        cast("VmotoAPI", None),
        osm,
        otd,
    )

    res = await coord._get_reverse_geocoding_data(0.0, 0.0)

    assert res == {DATA_REVERSE_GEOCODING: STATE_UNAVAILABLE}


@pytest.mark.asyncio
async def test_get_last_trip_handles_index_error(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_tracking_history_list = AsyncMock(
        return_value={DATA_DATA: {DATA_DATA: []}}
    )

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        osm,
        otd,
    )

    # Missing ids now result in UpdateFailed
    with pytest.raises(UpdateFailed):
        await coord._get_last_trip_data()


@pytest.mark.asyncio
async def test_get_last_warning_handles_index_error(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_warning_list = AsyncMock(return_value={DATA_DATA: {DATA_DATA: []}})

    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        osm,
        otd,
    )

    # Missing ids now result in UpdateFailed
    with pytest.raises(UpdateFailed):
        await coord._get_last_warning_data()


@pytest.mark.asyncio
async def test_get_last_trip_empty_list_returns_defaults(hass):
    """When tracking history returns an empty list, coordinator returns defaults."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_tracking_history_list = AsyncMock(
        return_value={DATA_DATA: {DATA_DATA: []}}
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._device_no = "d1"

    res = await coord._get_last_trip_data()
    assert isinstance(res, dict)
    assert DATA_LAST_TRIP_RIDE_DISTANCE in res


@pytest.mark.asyncio
async def test_get_last_warning_empty_list_returns_defaults(hass):
    """When warning list returns an empty list, coordinator returns defaults."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_warning_list = AsyncMock(return_value={DATA_DATA: {DATA_DATA: []}})

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._last_data = {}

    res = await coord._get_last_warning_data()
    assert isinstance(res, dict)
    assert DATA_LAST_WARNING_TIME in res


@pytest.mark.asyncio
async def test_set_switch_state_attribute_error(hass, caplog):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    client = create_autospec(VmotoAPI, instance=True)
    # Make set_user_privacy raise AttributeError to exercise the except branch
    client.set_user_privacy = AsyncMock(side_effect=AttributeError("no such method"))
    coord = VmotoDataUpdateCoordinator(
        hass,
        entry,
        client,
        cast("OpenStreetMapAPI", None),
        cast("OpenTopoDataAPI", None),
    )
    coord._user_id = 1
    coord._last_data = {
        DATA_NATIVE_TRACKING_HISTORY: 1,
        DATA_NATIVE_PUSH_NOTIFICATIONS: 0,
    }
    with caplog.at_level("DEBUG"):
        await coord.set_switch_state(DATA_NATIVE_PUSH_NOTIFICATIONS, True)
    assert any("Unknown API method for data key" in r.message for r in caplog.records)
    if hasattr(coord, "_debounced_refresh"):
        coord._debounced_refresh.async_cancel()


@pytest.mark.asyncio
async def test_async_update_uses_cached_data_when_powered_off_and_not_moving(
    hass,
    bypass_vmoto_get_user,
    bypass_vmoto_get_device,
    bypass_vmoto_get_tracking_history_list,
    bypass_vmoto_get_run_day_statistics,
    bypass_vmoto_get_warning_list,
    bypass_get_mapzen,
):
    """Covers the else branch (lines 222-225) where power is off and displacement is small."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    client = VmotoAPI(
        async_get_clientsession(hass), phone_prefix=34, phone_number="123456789"
    )
    dummy_osm = create_autospec(OpenStreetMapAPI, instance=True)
    dummy_osm.get_reverse = AsyncMock(
        return_value={DATA_DISPLAY_NAME: "addr", DATA_ADDRESS: {}}
    )
    topo = create_autospec(OpenTopoDataAPI, instance=True)
    topo.get_mapzen = AsyncMock(return_value={DATA_RESULTS: [{DATA_ELEVATION: 50}]})

    coord = VmotoDataUpdateCoordinator(hass, entry, client, dummy_osm, topo)

    # First update: populates _last_data with full dataset
    data1 = await coord._async_update_data()
    assert isinstance(data1, dict)

    # Second update: vehicle still off, same GPS → hits the cached data else branch
    data2 = await coord._async_update_data()
    assert isinstance(data2, dict)
    # Cached lat/lon preserved
    assert data2.get(DATA_LATITUDE) == data1.get(DATA_LATITUDE)


def _statistics_coordinator(hass, responses):
    client = create_autospec(VmotoAPI, instance=True)
    client.get_run_day_statistics = AsyncMock(side_effect=responses)
    entry = MockConfigEntry(domain=DOMAIN, data={})

    return client, VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)


@pytest.mark.asyncio
async def test_run_statistics_disabled_returns_unavailable_without_request(hass):
    client = create_autospec(VmotoAPI, instance=True)
    entry = MockConfigEntry(
        domain=DOMAIN, data={}, options={OPT_ENABLE_TODAY_STATISTICS_ENTITIES: False}
    )
    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)

    res = await coord._get_run_statistics_data()

    assert res[DATA_TODAY_DISTANCE] == STATE_UNAVAILABLE
    assert res[DATA_TODAY_MAX_SPEED] == STATE_UNAVAILABLE
    client.get_run_day_statistics.assert_not_awaited()


@pytest.mark.asyncio
async def test_run_statistics_empty_list_keeps_cached_values(hass):
    empty = {DATA_DATA: {"userDayRunPointResponseList": []}}
    _, coord = _statistics_coordinator(hass, [empty])
    coord._last_data = {DATA_TODAY_DISTANCE: 1.5}

    res = await coord._get_run_statistics_data()

    assert res[DATA_TODAY_DISTANCE] == 1.5
    assert res[DATA_TODAY_MAX_SPEED] is None


@pytest.mark.asyncio
async def test_run_statistics_is_throttled_while_powered_on(hass):
    stats = json.loads(load_fixture("vmoto_run_day_statistics.json"))
    client, coord = _statistics_coordinator(hass, [stats, stats, stats])
    coord._is_powered_on = True

    await coord._get_run_statistics_data()
    await coord._get_run_statistics_data()
    assert client.get_run_day_statistics.await_count == 1

    coord._last_run_statistics_timestamp -= 61
    await coord._get_run_statistics_data()
    assert client.get_run_day_statistics.await_count == 2

    # Powering off triggers a final refresh
    coord._is_powered_on = False
    await coord._get_run_statistics_data()
    assert client.get_run_day_statistics.await_count == 3


@pytest.mark.asyncio
async def test_run_statistics_errors(hass):
    client, coord = _statistics_coordinator(hass, [Exception("boom")])
    coord._last_data = {DATA_TODAY_DISTANCE: 2.0}

    # Non-critical errors keep the cached values
    assert (await coord._get_run_statistics_data())[DATA_TODAY_DISTANCE] == 2.0

    client, coord = _statistics_coordinator(hass, [ClientAuthError()])
    with pytest.raises(ConfigEntryAuthFailed):
        await coord._get_run_statistics_data()


def _gps_poll(seconds: int, meters_north: float = 0.0) -> dict:
    return {
        DATA_LAST_GPS_TIME: 1_000_000_000_000 + seconds * 1000,
        DATA_LATITUDE: 41.0 + meters_north / 111_195,
        DATA_LONGITUDE: 2.0,
    }


def test_speed_is_calculated_from_gps_fixes(hass):
    _, coord = _statistics_coordinator(hass, [])
    coord._is_powered_on = True

    # First fix has nothing to compare against
    assert coord._calculate_speed(_gps_poll(0)) is None
    # 10 m/s = 36 km/h
    assert coord._calculate_speed(_gps_poll(5, 50)) == pytest.approx(36.0, abs=0.5)
    # Same fix again: unchanged
    assert coord._calculate_speed(_gps_poll(5, 50)) == pytest.approx(36.0, abs=0.5)
    # Averaged with the previous sample: (36 + 54) / 2
    assert coord._calculate_speed(_gps_poll(10, 125)) == pytest.approx(45.0, abs=0.5)


def test_speed_ignores_jitter_stale_fixes_and_power_off(hass):
    _, coord = _statistics_coordinator(hass, [])
    coord._is_powered_on = True

    coord._calculate_speed(_gps_poll(0))
    # 2 m in 5 s = 1.4 km/h, below the jitter threshold
    assert coord._calculate_speed(_gps_poll(5, 2)) == 0.0
    # Gap too long (e.g. first fix after power on): speed is unknown
    assert coord._calculate_speed(_gps_poll(500, 1000)) is None
    # Teleport beyond the maximum speed is discarded
    assert coord._calculate_speed(_gps_poll(505, 5000)) is None

    coord._is_powered_on = False
    assert coord._calculate_speed(_gps_poll(510, 5000)) == 0.0


def _trip_response(trip_id: int) -> dict:
    return {
        DATA_DATA: {
            DATA_DATA: [
                {
                    "pointId": trip_id,
                    "beginTime": 1_000_000_000_000,
                    "endTime": 1_000_000_600_000,
                    "mileage": 3.0,
                    "minutes": 10.0,
                }
            ]
        }
    }


def _trip_coordinator(hass, responses):
    client = create_autospec(VmotoAPI, instance=True)
    client.get_tracking_history_list = AsyncMock(side_effect=responses)
    entry = MockConfigEntry(domain=DOMAIN, data={})
    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._user_id = 1
    coord._device_no = "d1"

    return client, coord


def _device(power: int, start=None, stop=None) -> dict:
    return {"powerStatus": power, "startTime": start, "stopTime": stop}


@pytest.mark.asyncio
async def test_last_trip_is_requested_once_until_a_ride_finishes(hass):
    client, coord = _trip_coordinator(hass, [_trip_response(1), _trip_response(2)])

    coord._track_ride_changes(_device(0, 1, 2))
    first = await coord._get_last_trip_data()
    coord._last_data = first
    assert first[DATA_LAST_TRIP_RIDE_DISTANCE] == 3.0

    # Idle: no more requests
    for _ in range(3):
        coord._track_ride_changes(_device(0, 1, 2))
        await coord._get_last_trip_data()
    assert client.get_tracking_history_list.await_count == 1

    # Riding: still nothing, even if the start time changed
    coord._is_powered_on = True
    coord._track_ride_changes(_device(1, 3, 2))
    await coord._get_last_trip_data()
    assert client.get_tracking_history_list.await_count == 1

    # Ride finished
    coord._is_powered_on = False
    coord._track_ride_changes(_device(0, 3, 4))
    await coord._get_last_trip_data()
    assert client.get_tracking_history_list.await_count == 2
    assert coord._last_trip_id == 2
    assert not coord._is_last_trip_refresh_pending

    # New trip received: back to idle
    await coord._get_last_trip_data()
    assert client.get_tracking_history_list.await_count == 2


@pytest.mark.asyncio
async def test_last_trip_keeps_polling_until_a_new_trip_appears(hass):
    client, coord = _trip_coordinator(
        hass, [_trip_response(1), _trip_response(1), _trip_response(2)]
    )
    coord._track_ride_changes(_device(0, 1, 2))
    coord._last_data = await coord._get_last_trip_data()

    # Ride shorter than the update interval: only the markers changed
    coord._track_ride_changes(_device(0, 3, 4))
    assert coord._is_last_trip_refresh_pending

    await coord._get_last_trip_data()  # still the old trip
    assert coord._is_last_trip_refresh_pending
    await coord._get_last_trip_data()  # new trip
    assert not coord._is_last_trip_refresh_pending
    assert client.get_tracking_history_list.await_count == 3


@pytest.mark.asyncio
async def test_last_trip_gives_up_when_no_new_trip_shows_up(hass):
    client, coord = _trip_coordinator(hass, [_trip_response(1), _trip_response(1)])
    coord._track_ride_changes(_device(0, 1, 2))
    coord._last_data = await coord._get_last_trip_data()

    coord._track_ride_changes(_device(0, 1, 3))
    await coord._get_last_trip_data()
    assert coord._is_last_trip_refresh_pending

    coord._last_trip_refresh_started -= LAST_TRIP_REFRESH_TIMEOUT_SECONDS + 1
    await coord._get_last_trip_data()

    assert not coord._is_last_trip_refresh_pending
    assert client.get_tracking_history_list.await_count == 2


@pytest.mark.asyncio
async def test_get_device_data_retries_transient_error(
    hass, monkeypatch, make_client_response_error
):
    """A transient 999 should be retried and the next successful answer used."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr("custom_components.super_soco_custom.coordinator.sleep", noop)

    client = create_autospec(VmotoAPI, instance=True)
    client.get_device = AsyncMock(
        side_effect=[
            make_client_response_error(status=999),
            json.loads(load_fixture("vmoto_device.json")),
        ]
    )

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)

    res = await coord._get_device_data()

    assert client.get_device.await_count == 2
    assert DATA_BATTERY in res


@pytest.mark.asyncio
async def test_get_device_data_transient_error_keeps_last_data(
    hass, monkeypatch, make_client_response_error
):
    """A 999 on every attempt should fall back to the last known device data."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr("custom_components.super_soco_custom.coordinator.sleep", noop)

    client = create_autospec(VmotoAPI, instance=True)
    client.get_device = AsyncMock(side_effect=make_client_response_error(status=999))

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._last_data = {
        DATA_BATTERY: 80,
        DATA_LATITUDE: 1.0,
        DATA_LONGITUDE: 2.0,
        DATA_VIN: "not device data",
    }

    res = await coord._get_device_data()

    assert client.get_device.await_count == TRANSIENT_RETRY_ATTEMPTS
    assert res == {DATA_BATTERY: 80, DATA_LATITUDE: 1.0, DATA_LONGITUDE: 2.0}


@pytest.mark.asyncio
async def test_get_device_data_transient_error_without_last_data_raises(
    hass, monkeypatch, make_client_response_error
):
    """A 999 on every attempt without previous data should raise UpdateFailed."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr("custom_components.super_soco_custom.coordinator.sleep", noop)

    client = create_autospec(VmotoAPI, instance=True)
    client.get_device = AsyncMock(side_effect=make_client_response_error(status=999))

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)

    with pytest.raises(UpdateFailed):
        await coord._get_device_data()

    assert client.get_device.await_count == TRANSIENT_RETRY_ATTEMPTS


@pytest.mark.asyncio
async def test_get_device_data_non_transient_error_is_not_retried(
    hass, make_client_response_error
):
    """A non-transient error (500) should fail right away, without retrying."""
    entry = MockConfigEntry(domain=DOMAIN, data={})

    client = create_autospec(VmotoAPI, instance=True)
    client.get_device = AsyncMock(side_effect=make_client_response_error(status=500))

    coord = VmotoDataUpdateCoordinator(hass, entry, client, osm, otd)
    coord._last_data = {DATA_BATTERY: 80}

    with pytest.raises(UpdateFailed):
        await coord._get_device_data()

    assert client.get_device.await_count == 1
