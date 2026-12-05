import logging
import time
from asyncio import gather, sleep
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import NoReturn

from aiohttp import ClientResponseError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    API_GEO_PRECISION,
    DATA_ADDRESS,
    DATA_ALTITUDE,
    DATA_BATTERY,
    DATA_CONTENT,
    DATA_COURSE,
    DATA_CREATE_TIME,
    DATA_DATA,
    DATA_DEVICE_NO,
    DATA_DIR_OF_TRAVEL,
    DATA_DISPLAY_NAME,
    DATA_DISTANCE_FROM_HOME,
    DATA_ECU_BATTERY,
    DATA_ELEVATION,
    DATA_ESTIMATED_RANGE,
    DATA_GPS_ACCURACY,
    DATA_LAST_GPS_TIME,
    DATA_LAST_TRIP_AVG_SPEED,
    DATA_LAST_TRIP_BATTERY_USED,
    DATA_LAST_TRIP_BEGIN_POWER,
    DATA_LAST_TRIP_BEGIN_LATITUDE,
    DATA_LAST_TRIP_BEGIN_LONGITUDE,
    DATA_LAST_TRIP_BEGIN_TIME,
    DATA_LAST_TRIP_END_LATITUDE,
    DATA_LAST_TRIP_END_LONGITUDE,
    DATA_LAST_TRIP_END_POWER,
    DATA_LAST_TRIP_END_TIME,
    DATA_LAST_TRIP_ID,
    DATA_LAST_TRIP_MAX_SPEED,
    DATA_LAST_TRIP_MILEAGE,
    DATA_LAST_TRIP_MINUTES,
    DATA_LAST_TRIP_RIDE_DISTANCE,
    DATA_LAST_TRIP_RIDE_TIME,
    DATA_LAST_WARNING_MESSAGE,
    DATA_LAST_WARNING_TIME,
    DATA_LAST_WARNING_TITLE,
    DATA_LATITUDE,
    DATA_LONGITUDE,
    DATA_MODEL_NAME,
    DATA_NATIVE_PUSH_NOTIFICATIONS,
    DATA_NATIVE_TRACKING_HISTORY,
    DATA_POWER_STATUS,
    DATA_POWER_SWITCH,
    DATA_RADIUS,
    DATA_RESULTS,
    DATA_REVERSE_GEOCODING,
    DATA_REVERSE_GEOCODING_CITY,
    DATA_REVERSE_GEOCODING_COUNTRY,
    DATA_REVERSE_GEOCODING_COUNTRY_CODE,
    DATA_REVERSE_GEOCODING_COUNTY,
    DATA_REVERSE_GEOCODING_HOUSE_NUMBER,
    DATA_REVERSE_GEOCODING_NEIGHBOURHOOD,
    DATA_REVERSE_GEOCODING_POSTCODE,
    DATA_REVERSE_GEOCODING_ROAD,
    DATA_REVERSE_GEOCODING_STATE,
    DATA_REVERSE_GEOCODING_STATE_DISTRICT,
    DATA_REVERSE_GEOCODING_VILLAGE,
    DATA_SIGNAL_STRENGTH,
    DATA_SPEED,
    DATA_START_TIME,
    DATA_STOP_TIME,
    DATA_TITLE,
    DATA_TODAY_RIDE_TIME,
    DATA_USER_ID,
    DATA_VEHICLE_IMAGE_URL,
    DATA_VIN,
    DATA_WIND_ROSE_COURSE,
    DEFAULT_ENABLE_ALTITUDE_ENTITY,
    DEFAULT_ENABLE_LAST_TRIP_ENTITIES,
    DEFAULT_ENABLE_LAST_WARNING_ENTITY,
    DEFAULT_ENABLE_TODAY_STATISTICS_ENTITIES,
    DEFAULT_ENABLE_REVERSE_GEOCODING_ENTITY,
    DEFAULT_FLOAT,
    DEFAULT_INTEGER,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DIR_ARRIVED,
    DIR_AWAY_FROM_HOME,
    DIR_STATIONARY,
    DIR_TOWARDS_HOME,
    DISTANCE_ROUNDING_DECIMALS,
    DOMAIN,
    GPS_MAX_ACCURACY,
    HOME_ZONE,
    KM_IN_A_M,
    LAST_TRIP_REFRESH_TIMEOUT_SECONDS,
    MINUTES_IN_AN_HOUR,
    OPT_ENABLE_ALTITUDE_ENTITY,
    OPT_ENABLE_LAST_TRIP_ENTITIES,
    OPT_ENABLE_LAST_WARNING_ENTITY,
    OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
    OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
    OPT_UPDATE_INTERVAL,
    POWER_OFF_DISTANCE_THRESHOLD_METERS,
    POWER_ON_UPDATE_SECONDS,
    RUN_STATISTICS_CACHE_SECONDS,
    RUN_STATISTICS_SOURCE_KEYS,
    SECONDS_IN_A_MINUTE,
    MILLISECONDS_IN_A_SECOND,
    SIGNAL_MAX_STRENGTH,
    SPEED_AVERAGED_SAMPLES,
    SPEED_MAX_GPS_GAP_SECONDS,
    SPEED_MAX_KMH,
    SPEED_MIN_KMH,
    SWITCH_REFRESH_SLEEP_SECONDS,
    TRANSIENT_HTTP_STATUSES,
    TRANSIENT_RETRY_ATTEMPTS,
    TRANSIENT_RETRY_DELAY_SECONDS,
)
from .helpers import (
    calculate_course,
    calculate_distance,
    calculate_percentage,
    calculate_wind_rose_course,
    parse_timestamp,
)
from .open_street_map_api import OpenStreetMapAPI
from .open_topo_data_api import OpenTopoDataAPI
from .vmoto_api import ClientAuthError, VmotoAPI

_LOGGER: logging.Logger = logging.getLogger(__package__)

# Keys returned by _get_device_data, reused when a transient error hides them
DEVICE_DATA_KEYS = (
    DATA_BATTERY,
    DATA_ECU_BATTERY,
    DATA_ESTIMATED_RANGE,
    DATA_GPS_ACCURACY,
    DATA_LAST_GPS_TIME,
    DATA_LATITUDE,
    DATA_LONGITUDE,
    DATA_NATIVE_PUSH_NOTIFICATIONS,
    DATA_NATIVE_TRACKING_HISTORY,
    DATA_POWER_SWITCH,
    DATA_SIGNAL_STRENGTH,
    DATA_SPEED,
)


class VmotoDataUpdateCoordinator(DataUpdateCoordinator):
    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        client: VmotoAPI,
        open_street_map_api: OpenStreetMapAPI,
        open_topo_data_api: OpenTopoDataAPI,
    ) -> None:
        self._hass = hass
        self._config_entry = config_entry
        self._client = client
        self._open_street_map_api = open_street_map_api
        self._open_topo_data_api = open_topo_data_api
        self._last_data = {}
        self._initial_update_interval = int(
            config_entry.options.get(
                OPT_UPDATE_INTERVAL,
                DEFAULT_UPDATE_INTERVAL_MINUTES,
            )
        )
        self._is_powered_on = False
        self._last_trip_id = None
        self._is_last_trip_loaded = False
        self._is_last_trip_refresh_pending = False
        self._last_trip_refresh_started: float | None = None
        self._ride_markers: tuple | None = None
        self._ride_was_powered_on = False
        self._was_powered_on = False
        self._user_id: int | None = None
        self._device_no: str | None = None
        self._user_data: dict | None = None
        self._last_run_statistics_timestamp: float | None = None
        self._last_gps_fix: tuple[int, float, float] | None = None
        self._speed_samples: deque[float] = deque(maxlen=SPEED_AVERAGED_SAMPLES)
        self._speed: float | None = None

        _LOGGER.debug(
            "Setting initial update interval: %i minute(s)",
            self._initial_update_interval,
        )
        update_interval = timedelta(minutes=self._initial_update_interval)

        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=update_interval)

    async def _async_update_data(self):
        data = {}

        # Inject user data (requested only once) and device data first as they
        # contain critical info for subsequent API calls
        if self._user_data is None:
            self._user_data = await self._get_user_data()

        data |= self._user_data
        data |= await self._get_device_data()

        # Inject additional API data (run in parallel)
        results = await gather(
            self._get_altitude_data(
                float(data.get(DATA_LATITUDE, DEFAULT_INTEGER)),
                float(data.get(DATA_LONGITUDE, DEFAULT_INTEGER)),
            ),
            self._get_last_trip_data(),
            self._get_run_statistics_data(),
            self._get_last_warning_data(),
            self._get_reverse_geocoding_data(
                float(data.get(DATA_LATITUDE, DEFAULT_INTEGER)),
                float(data.get(DATA_LONGITUDE, DEFAULT_INTEGER)),
            ),
        )

        for result in results:
            data |= result

        # Inject home and course data only if vehicle is powered on or moving noticeably
        if self._is_powered_on or self._is_power_off_movement_noticeable(
            float(data.get(DATA_LATITUDE, DEFAULT_FLOAT)),
            float(data.get(DATA_LONGITUDE, DEFAULT_FLOAT)),
        ):
            # Inject home data
            data |= self._get_home_data(
                float(data.get(DATA_LATITUDE, DEFAULT_FLOAT)),
                float(data.get(DATA_LONGITUDE, DEFAULT_FLOAT)),
            )

            # Inject course data
            data |= self._get_course_data(
                float(data.get(DATA_LATITUDE, DEFAULT_FLOAT)),
                float(data.get(DATA_LONGITUDE, DEFAULT_FLOAT)),
            )

        # ... otherwise use last cached data to reduce GPS jitter
        else:
            _LOGGER.debug(
                "Current powered off displacement is too small, using last cached data"
            )
            data |= {
                DATA_COURSE: self._last_data.get(DATA_COURSE, STATE_UNKNOWN),
                DATA_DIR_OF_TRAVEL: self._last_data.get(
                    DATA_DIR_OF_TRAVEL, STATE_UNKNOWN
                ),
                DATA_DISTANCE_FROM_HOME: self._last_data.get(
                    DATA_DISTANCE_FROM_HOME, STATE_UNKNOWN
                ),
                DATA_LATITUDE: self._last_data.get(DATA_LATITUDE, STATE_UNKNOWN),
                DATA_LONGITUDE: self._last_data.get(DATA_LONGITUDE, STATE_UNKNOWN),
                DATA_WIND_ROSE_COURSE: self._last_data.get(
                    DATA_WIND_ROSE_COURSE, STATE_UNKNOWN
                ),
            }

        # Cache data
        self._last_data = data

        # Set next update interval
        self._set_update_interval()

        return data

    async def _get_altitude_data(self, latitude: float, longitude: float) -> dict:
        if not self._config_entry.options.get(
            OPT_ENABLE_ALTITUDE_ENTITY, DEFAULT_ENABLE_ALTITUDE_ENTITY
        ):
            _LOGGER.debug("Altitude entity is disabled")
            return {DATA_ALTITUDE: STATE_UNAVAILABLE}

        data = {DATA_ALTITUDE: self._last_data.get(DATA_ALTITUDE, STATE_UNKNOWN)}

        if (
            not self._last_data
            or self._last_data.get(DATA_ALTITUDE) == STATE_UNAVAILABLE
            or self._last_data.get(DATA_ALTITUDE) == STATE_UNKNOWN
            or self._is_geo_cache_outdated(latitude, longitude)
        ):
            try:
                _LOGGER.debug("Requesting altitude data")
                res = await self._open_topo_data_api.get_mapzen(latitude, longitude)
                result = res.get(DATA_RESULTS, [{}])[0]

                data = {
                    DATA_ALTITUDE: (
                        int(result.get(DATA_ELEVATION))
                        if result.get(DATA_ELEVATION)
                        else STATE_UNKNOWN
                    ),
                }
            except Exception as exception:
                _LOGGER.exception(exception)
        else:
            _LOGGER.debug("Altitude data is up to date")

        return data

    def _get_course_data(self, latitude: float, longitude: float) -> dict:
        data = {
            DATA_COURSE: self._last_data.get(DATA_COURSE, DEFAULT_FLOAT),
        }

        if self._last_data:
            data[DATA_COURSE] = calculate_course(
                float(self._last_data.get(DATA_LATITUDE, DEFAULT_FLOAT)),
                float(self._last_data.get(DATA_LONGITUDE, DEFAULT_FLOAT)),
                latitude,
                longitude,
            )

        data[DATA_WIND_ROSE_COURSE] = calculate_wind_rose_course(
            data.get(DATA_COURSE, DEFAULT_FLOAT)
        )

        return data

    def _get_home_data(self, latitude: float, longitude: float) -> dict:
        data = {
            DATA_DISTANCE_FROM_HOME: self._last_data.get(
                DATA_DISTANCE_FROM_HOME, STATE_UNKNOWN
            ),
            DATA_DIR_OF_TRAVEL: self._last_data.get(DATA_DIR_OF_TRAVEL, STATE_UNKNOWN),
        }

        home = self._hass.states.get(HOME_ZONE)

        if home:
            home_latitude = home.attributes.get(DATA_LATITUDE)
            home_longitude = home.attributes.get(DATA_LONGITUDE)
            home_radius_raw = home.attributes.get(DATA_RADIUS, DEFAULT_FLOAT)
            home_radius = round(
                float(home_radius_raw) * KM_IN_A_M, DISTANCE_ROUNDING_DECIMALS
            )

            if home_latitude is not None and home_longitude is not None:
                data[DATA_DISTANCE_FROM_HOME] = round(
                    calculate_distance(
                        float(home_latitude), float(home_longitude), latitude, longitude
                    )
                    * KM_IN_A_M,
                    DISTANCE_ROUNDING_DECIMALS,
                )

            if data.get(DATA_DISTANCE_FROM_HOME, DEFAULT_FLOAT) <= home_radius:
                data[DATA_DIR_OF_TRAVEL] = DIR_ARRIVED
            elif self._last_data.get(DATA_DISTANCE_FROM_HOME) != STATE_UNKNOWN:
                if self._last_data.get(
                    DATA_DISTANCE_FROM_HOME, DEFAULT_FLOAT
                ) > data.get(DATA_DISTANCE_FROM_HOME, DEFAULT_FLOAT):
                    data[DATA_DIR_OF_TRAVEL] = DIR_TOWARDS_HOME
                elif self._last_data.get(
                    DATA_DISTANCE_FROM_HOME, DEFAULT_FLOAT
                ) < data.get(DATA_DISTANCE_FROM_HOME, DEFAULT_FLOAT):
                    data[DATA_DIR_OF_TRAVEL] = DIR_AWAY_FROM_HOME
                else:
                    data[DATA_DIR_OF_TRAVEL] = DIR_STATIONARY

        return data

    async def _get_last_trip_data(self) -> dict:
        if not self._config_entry.options.get(
            OPT_ENABLE_LAST_TRIP_ENTITIES, DEFAULT_ENABLE_LAST_TRIP_ENTITIES
        ):
            _LOGGER.debug("Last trip entities are disabled")
            self._is_last_trip_loaded = False
            return {
                DATA_LAST_TRIP_RIDE_DISTANCE: STATE_UNAVAILABLE,
                DATA_LAST_TRIP_RIDE_TIME: STATE_UNAVAILABLE,
                DATA_LAST_TRIP_AVG_SPEED: STATE_UNAVAILABLE,
            }

        data = {
            DATA_LAST_TRIP_BATTERY_USED: self._last_data.get(
                DATA_LAST_TRIP_BATTERY_USED, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_MAX_SPEED: self._last_data.get(
                DATA_LAST_TRIP_MAX_SPEED, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_BEGIN_TIME: self._last_data.get(
                DATA_LAST_TRIP_BEGIN_TIME, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_BEGIN_LATITUDE: self._last_data.get(
                DATA_LAST_TRIP_BEGIN_LATITUDE, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_BEGIN_LONGITUDE: self._last_data.get(
                DATA_LAST_TRIP_BEGIN_LONGITUDE, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_END_TIME: self._last_data.get(
                DATA_LAST_TRIP_END_TIME, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_END_LATITUDE: self._last_data.get(
                DATA_LAST_TRIP_END_LATITUDE, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_END_LONGITUDE: self._last_data.get(
                DATA_LAST_TRIP_END_LONGITUDE, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_RIDE_DISTANCE: self._last_data.get(
                DATA_LAST_TRIP_RIDE_DISTANCE, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_RIDE_TIME: self._last_data.get(
                DATA_LAST_TRIP_RIDE_TIME, STATE_UNKNOWN
            ),
            DATA_LAST_TRIP_AVG_SPEED: self._last_data.get(
                DATA_LAST_TRIP_AVG_SPEED, STATE_UNKNOWN
            ),
        }

        # Trips only change after a ride, so after the first load request them
        # only once a ride has finished, until the new one is available
        refresh_pending = (
            self._is_last_trip_refresh_pending
            and not self._is_powered_on
            and self._is_last_trip_loaded
        )

        if refresh_pending:
            now = time.monotonic()

            if self._last_trip_refresh_started is None:
                self._last_trip_refresh_started = now
            elif (
                now - self._last_trip_refresh_started
                > LAST_TRIP_REFRESH_TIMEOUT_SECONDS
            ):
                _LOGGER.debug("Gave up waiting for a new trip")
                self._is_last_trip_refresh_pending = False
                refresh_pending = False

        if not self._is_last_trip_loaded or refresh_pending:
            try:
                _LOGGER.debug("Requesting last trip data")

                client = self._client
                if not self._user_id or not self._device_no:
                    raise IndexError("Missing user id or device number")

                res = await client.get_tracking_history_list(
                    self._user_id, self._device_no, 1, 1
                )
                entries = res.get(DATA_DATA, {}).get(DATA_DATA)

                self._is_last_trip_loaded = True

                if not entries:
                    _LOGGER.debug("No trip data returned")
                elif (
                    entries[0].get(
                        DATA_LAST_TRIP_ID, entries[0].get(DATA_LAST_TRIP_END_TIME)
                    )
                    == self._last_trip_id
                    and self._last_trip_id is not None
                ):
                    _LOGGER.debug("No new trip yet")
                else:
                    trip = entries[0]
                    data = {
                        DATA_LAST_TRIP_AVG_SPEED: (
                            round(
                                trip.get(DATA_LAST_TRIP_MILEAGE)
                                / trip.get(DATA_LAST_TRIP_MINUTES)
                                * MINUTES_IN_AN_HOUR,
                                1,
                            )
                            if trip.get(DATA_LAST_TRIP_MILEAGE)
                            and trip.get(DATA_LAST_TRIP_MINUTES)
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_BATTERY_USED: (
                            trip.get(DATA_LAST_TRIP_BEGIN_POWER)
                            - trip.get(DATA_LAST_TRIP_END_POWER)
                            if trip.get(DATA_LAST_TRIP_BEGIN_POWER) is not None
                            and trip.get(DATA_LAST_TRIP_END_POWER) is not None
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_MAX_SPEED: (
                            trip.get(DATA_LAST_TRIP_MAX_SPEED)
                            if trip.get(DATA_LAST_TRIP_MAX_SPEED) is not None
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_BEGIN_LATITUDE: str(
                            trip.get(DATA_LAST_TRIP_BEGIN_LATITUDE, STATE_UNKNOWN)
                        ),
                        DATA_LAST_TRIP_BEGIN_LONGITUDE: str(
                            trip.get(DATA_LAST_TRIP_BEGIN_LONGITUDE, STATE_UNKNOWN)
                        ),
                        DATA_LAST_TRIP_BEGIN_TIME: (
                            parse_timestamp(
                                trip.get(DATA_LAST_TRIP_BEGIN_TIME),
                            )
                            if trip.get(DATA_LAST_TRIP_BEGIN_TIME)
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_END_LATITUDE: str(
                            trip.get(DATA_LAST_TRIP_END_LATITUDE, STATE_UNKNOWN)
                        ),
                        DATA_LAST_TRIP_END_LONGITUDE: str(
                            trip.get(DATA_LAST_TRIP_END_LONGITUDE, STATE_UNKNOWN)
                        ),
                        DATA_LAST_TRIP_END_TIME: (
                            parse_timestamp(
                                trip.get(DATA_LAST_TRIP_END_TIME),
                            )
                            if trip.get(DATA_LAST_TRIP_END_TIME)
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_RIDE_DISTANCE: (
                            round(
                                trip.get(DATA_LAST_TRIP_MILEAGE),
                                DISTANCE_ROUNDING_DECIMALS,
                            )
                            if trip.get(DATA_LAST_TRIP_MILEAGE)
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_TRIP_RIDE_TIME: (
                            int(
                                float(trip.get(DATA_LAST_TRIP_MINUTES))
                                * SECONDS_IN_A_MINUTE
                            )
                            if trip.get(DATA_LAST_TRIP_MINUTES)
                            else STATE_UNKNOWN
                        ),
                    }

                    self._last_trip_id = trip.get(
                        DATA_LAST_TRIP_ID, trip.get(DATA_LAST_TRIP_END_TIME)
                    )
                    self._is_last_trip_refresh_pending = False
            except ClientAuthError as error:
                _LOGGER.exception(
                    "Authentication expired or revoked, please reauthenticate"
                )
                raise ConfigEntryAuthFailed from error
            except ClientResponseError as error:
                _LOGGER.debug("Request failed: %s", error)
            except Exception as error:
                _LOGGER.exception(error)
                raise UpdateFailed from error
        else:
            _LOGGER.debug("Last trip data is up to date")

        return data

    def _track_ride_changes(self, device_data: dict) -> None:
        powered_on = bool(device_data.get(DATA_POWER_STATUS))
        markers = (device_data.get(DATA_START_TIME), device_data.get(DATA_STOP_TIME))

        # Power off or changed start/stop times (also catches rides shorter than
        # the update interval) mean there may be a new trip
        if (self._ride_was_powered_on and not powered_on) or (
            self._ride_markers is not None and markers != self._ride_markers
        ):
            _LOGGER.debug("A ride has finished, new trip data will be requested")
            self._is_last_trip_refresh_pending = True
            self._last_trip_refresh_started = None

        self._ride_markers = markers
        self._ride_was_powered_on = powered_on

    async def _get_run_statistics_data(self) -> dict:
        keys = tuple(RUN_STATISTICS_SOURCE_KEYS)

        if not self._config_entry.options.get(
            OPT_ENABLE_TODAY_STATISTICS_ENTITIES,
            DEFAULT_ENABLE_TODAY_STATISTICS_ENTITIES,
        ):
            _LOGGER.debug("Today statistics entities are disabled")
            return dict.fromkeys(keys, STATE_UNAVAILABLE)

        data = {key: self._last_data.get(key) for key in keys}

        now = time.monotonic()
        powered_off_now = self._was_powered_on and not self._is_powered_on
        self._was_powered_on = bool(self._is_powered_on)

        # Statistics only change while riding, so poll them sparingly while
        # powered on and once more right after powering off
        if (
            self._last_run_statistics_timestamp is not None
            and not powered_off_now
            and (
                not self._is_powered_on
                or now - self._last_run_statistics_timestamp
                < RUN_STATISTICS_CACHE_SECONDS
            )
        ):
            _LOGGER.debug("Run statistics data is up to date")
            return data

        try:
            _LOGGER.debug("Requesting run statistics data")
            res = await self._client.get_run_day_statistics()
            days = (res.get(DATA_DATA) or {}).get("userDayRunPointResponseList") or []

            # The server's day may differ from the local one, so use its latest
            latest = max(days, key=lambda day: day.get("date") or "", default=None)

            if latest:
                data = {
                    key: (
                        round(float(latest[source]), DISTANCE_ROUNDING_DECIMALS)
                        if latest.get(source) is not None
                        else None
                    )
                    for key, source in RUN_STATISTICS_SOURCE_KEYS.items()
                }

                # The server reports minutes
                if data[DATA_TODAY_RIDE_TIME] is not None:
                    data[DATA_TODAY_RIDE_TIME] = round(
                        float(latest[RUN_STATISTICS_SOURCE_KEYS[DATA_TODAY_RIDE_TIME]])
                        * SECONDS_IN_A_MINUTE
                    )

            self._last_run_statistics_timestamp = now
        except ClientAuthError as error:
            self._raise_request_error(error)
        except Exception as error:
            _LOGGER.exception(error)

        return data

    def _calculate_speed(self, device_data: dict) -> float | None:
        if not self._is_powered_on:
            self._last_gps_fix = None
            self._speed_samples.clear()
            self._speed = 0.0
            return self._speed

        try:
            gps_time = int(device_data.get(DATA_LAST_GPS_TIME))
            latitude = float(device_data.get(DATA_LATITUDE))
            longitude = float(device_data.get(DATA_LONGITUDE))
        except (TypeError, ValueError):
            return self._speed

        previous = self._last_gps_fix

        # Same fix as the last poll, nothing new to calculate
        if previous and previous[0] == gps_time:
            return self._speed

        self._last_gps_fix = (gps_time, latitude, longitude)

        if previous is None:
            self._speed_samples.clear()
            self._speed = None
            return self._speed

        seconds = (gps_time - previous[0]) / MILLISECONDS_IN_A_SECOND

        # Stale or out of order fixes (e.g. the first one after powering on)
        if not 0 < seconds <= SPEED_MAX_GPS_GAP_SECONDS:
            self._speed_samples.clear()
            self._speed = None
            return self._speed

        kmh = (
            calculate_distance(previous[1], previous[2], latitude, longitude)
            / seconds
            * 3.6
        )

        if kmh <= SPEED_MAX_KMH:
            self._speed_samples.append(kmh)

        if self._speed_samples:
            average = sum(self._speed_samples) / len(self._speed_samples)
            self._speed = 0.0 if average < SPEED_MIN_KMH else round(average, 1)

        return self._speed

    async def _get_last_warning_data(self) -> dict:
        if not self._config_entry.options.get(
            OPT_ENABLE_LAST_WARNING_ENTITY, DEFAULT_ENABLE_LAST_WARNING_ENTITY
        ):
            _LOGGER.debug("Last warning entity is disabled")
            return {DATA_LAST_WARNING_TIME: STATE_UNAVAILABLE}

        data = {
            DATA_LAST_WARNING_MESSAGE: self._last_data.get(
                DATA_LAST_WARNING_MESSAGE, STATE_UNKNOWN
            ),
            DATA_LAST_WARNING_TIME: self._last_data.get(
                DATA_LAST_WARNING_TIME, STATE_UNKNOWN
            ),
            DATA_LAST_WARNING_TITLE: self._last_data.get(
                DATA_LAST_WARNING_TITLE, STATE_UNKNOWN
            ),
        }

        # Request data when no cache exists, cache is stale, or vehicle is powered off (powered on vehicles won't generate new warnings)
        if (
            not self._last_data
            or not self._is_powered_on
            or not self._last_data.get(DATA_LAST_WARNING_TIME)
            or self._last_data.get(DATA_LAST_WARNING_TIME) == STATE_UNAVAILABLE
        ):
            try:
                _LOGGER.debug("Requesting last warning data")

                client = self._client
                if not self._user_id:
                    raise IndexError

                res = await client.get_warning_list(self._user_id, 1, 1)
                entries = res.get(DATA_DATA, {}).get(DATA_DATA)

                if not entries:
                    _LOGGER.debug("No warning data returned")
                else:
                    warning = entries[0]
                    data = {
                        DATA_LAST_WARNING_MESSAGE: warning.get(
                            DATA_CONTENT, STATE_UNKNOWN
                        ),
                        DATA_LAST_WARNING_TIME: (
                            parse_timestamp(
                                warning.get(DATA_CREATE_TIME),
                            )
                            if warning.get(DATA_CREATE_TIME)
                            else STATE_UNKNOWN
                        ),
                        DATA_LAST_WARNING_TITLE: warning.get(DATA_TITLE, STATE_UNKNOWN),
                    }
            except ClientAuthError as error:
                _LOGGER.exception(
                    "Authentication expired or revoked, please reauthenticate"
                )
                raise ConfigEntryAuthFailed from error
            except ClientResponseError as error:
                _LOGGER.debug("Request failed: %s", error)
            except Exception as error:
                _LOGGER.exception(error)
                raise UpdateFailed from error
        else:
            _LOGGER.debug("Last warning data is up to date")

        return data

    async def _get_reverse_geocoding_data(
        self, latitude: float, longitude: float
    ) -> dict:
        if not self._config_entry.options.get(
            OPT_ENABLE_REVERSE_GEOCODING_ENTITY, DEFAULT_ENABLE_REVERSE_GEOCODING_ENTITY
        ):
            _LOGGER.debug("Reverse geocoding entity is disabled")
            return {DATA_REVERSE_GEOCODING: STATE_UNAVAILABLE}

        data = {
            DATA_REVERSE_GEOCODING: self._last_data.get(
                DATA_REVERSE_GEOCODING, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_CITY: self._last_data.get(
                DATA_REVERSE_GEOCODING_CITY, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_COUNTRY: self._last_data.get(
                DATA_REVERSE_GEOCODING_COUNTRY, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_COUNTRY_CODE: self._last_data.get(
                DATA_REVERSE_GEOCODING_COUNTRY_CODE, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_COUNTY: self._last_data.get(
                DATA_REVERSE_GEOCODING_COUNTY, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_HOUSE_NUMBER: self._last_data.get(
                DATA_REVERSE_GEOCODING_HOUSE_NUMBER, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_NEIGHBOURHOOD: self._last_data.get(
                DATA_REVERSE_GEOCODING_NEIGHBOURHOOD, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_POSTCODE: self._last_data.get(
                DATA_REVERSE_GEOCODING_POSTCODE, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_ROAD: self._last_data.get(
                DATA_REVERSE_GEOCODING_ROAD, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_STATE: self._last_data.get(
                DATA_REVERSE_GEOCODING_STATE, STATE_UNKNOWN
            ),
            DATA_REVERSE_GEOCODING_STATE_DISTRICT: self._last_data.get(
                DATA_REVERSE_GEOCODING_STATE_DISTRICT, STATE_UNKNOWN
            ),
        }

        if (
            not self._last_data
            or self._last_data.get(DATA_REVERSE_GEOCODING) == STATE_UNAVAILABLE
            or self._last_data.get(DATA_REVERSE_GEOCODING) == STATE_UNKNOWN
            or self._is_geo_cache_outdated(latitude, longitude)
        ):
            try:
                _LOGGER.debug("Requesting reverse geocoding data")
                res = await self._open_street_map_api.get_reverse(latitude, longitude)
                address = res.get(DATA_ADDRESS, {})

                data = {
                    DATA_REVERSE_GEOCODING: res.get(DATA_DISPLAY_NAME, STATE_UNKNOWN),
                    DATA_REVERSE_GEOCODING_CITY: address.get(
                        DATA_REVERSE_GEOCODING_CITY,
                        address.get(DATA_REVERSE_GEOCODING_VILLAGE, STATE_UNKNOWN),
                    ),
                    DATA_REVERSE_GEOCODING_COUNTRY: address.get(
                        DATA_REVERSE_GEOCODING_COUNTRY, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_COUNTRY_CODE: address.get(
                        DATA_REVERSE_GEOCODING_COUNTRY_CODE, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_COUNTY: address.get(
                        DATA_REVERSE_GEOCODING_COUNTY, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_HOUSE_NUMBER: address.get(
                        DATA_REVERSE_GEOCODING_HOUSE_NUMBER, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_NEIGHBOURHOOD: address.get(
                        DATA_REVERSE_GEOCODING_NEIGHBOURHOOD, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_POSTCODE: address.get(
                        DATA_REVERSE_GEOCODING_POSTCODE, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_ROAD: address.get(
                        DATA_REVERSE_GEOCODING_ROAD, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_STATE: address.get(
                        DATA_REVERSE_GEOCODING_STATE, STATE_UNKNOWN
                    ),
                    DATA_REVERSE_GEOCODING_STATE_DISTRICT: address.get(
                        DATA_REVERSE_GEOCODING_STATE_DISTRICT, STATE_UNKNOWN
                    ),
                }
            except Exception as exception:
                _LOGGER.exception(exception)
        else:
            _LOGGER.debug("Reverse geocoding data is up to date")

        return data

    async def _get_user_data(self) -> dict:
        try:
            _LOGGER.debug("Requesting user data")

            user_data = (await self._request_with_retry(self._client.get_user)).get(
                DATA_DATA
            )

            if not user_data:
                raise UpdateFailed("Missing user data")

            user_id = user_data.get(DATA_USER_ID)
            device_no = user_data.get(DATA_DEVICE_NO)

            if not user_id or not device_no:
                raise UpdateFailed("Missing user id or device number")

            self._user_id = user_id
            self._device_no = device_no

            return {
                DATA_DEVICE_NO: device_no,
                DATA_MODEL_NAME: user_data.get(DATA_MODEL_NAME),
                DATA_VEHICLE_IMAGE_URL: user_data.get(DATA_VEHICLE_IMAGE_URL),
                DATA_VIN: user_data.get(DATA_VIN),
            }
        except Exception as error:
            self._raise_request_error(error)

    async def _get_device_data(self) -> dict:
        try:
            _LOGGER.debug("Requesting device data")

            device_data = (
                await self._request_with_retry(self._client.get_device)
            ).get(DATA_DATA)

            if not device_data:
                raise UpdateFailed("Missing device data")

            self._is_powered_on = device_data.get(DATA_POWER_STATUS)
            self._track_ride_changes(device_data)

            return {
                DATA_BATTERY: int(device_data.get(DATA_BATTERY)),
                DATA_ECU_BATTERY: int(device_data.get(DATA_ECU_BATTERY)),
                DATA_ESTIMATED_RANGE: int(device_data.get(DATA_ESTIMATED_RANGE)),
                DATA_GPS_ACCURACY: calculate_percentage(
                    device_data.get(DATA_GPS_ACCURACY), GPS_MAX_ACCURACY
                ),
                DATA_LAST_GPS_TIME: parse_timestamp(
                    device_data.get(DATA_LAST_GPS_TIME),
                ),
                DATA_LATITUDE: float(device_data.get(DATA_LATITUDE)),
                DATA_LONGITUDE: float(device_data.get(DATA_LONGITUDE)),
                DATA_NATIVE_PUSH_NOTIFICATIONS: device_data.get(
                    DATA_NATIVE_PUSH_NOTIFICATIONS
                ),
                DATA_NATIVE_TRACKING_HISTORY: device_data.get(
                    DATA_NATIVE_TRACKING_HISTORY
                ),
                DATA_POWER_SWITCH: device_data.get(DATA_POWER_STATUS),
                DATA_SIGNAL_STRENGTH: calculate_percentage(
                    device_data.get(DATA_SIGNAL_STRENGTH), SIGNAL_MAX_STRENGTH
                ),
                DATA_SPEED: self._calculate_speed(device_data),
            }
        except ClientResponseError as error:
            # Keep the entities available through a transient error, as long
            # as there is device data from a previous update to fall back on
            if error.status in TRANSIENT_HTTP_STATUSES and self._last_data:
                _LOGGER.warning(
                    "Vmoto kept returning status %s, keeping the last known "
                    "device data until the next update",
                    error.status,
                )
                return {
                    key: self._last_data[key]
                    for key in DEVICE_DATA_KEYS
                    if key in self._last_data
                }

            self._raise_request_error(error)
        except Exception as error:
            self._raise_request_error(error)

    async def _request_with_retry(
        self, request: Callable[[], Awaitable[dict]]
    ) -> dict:
        """Run a Vmoto request, retrying the transient errors it sometimes returns."""
        for attempt in range(1, TRANSIENT_RETRY_ATTEMPTS):
            try:
                return await request()
            except ClientResponseError as error:
                if error.status not in TRANSIENT_HTTP_STATUSES:
                    raise

                _LOGGER.debug(
                    "Vmoto returned transient status %s, retrying (attempt %i/%i)",
                    error.status,
                    attempt + 1,
                    TRANSIENT_RETRY_ATTEMPTS,
                )
                await sleep(TRANSIENT_RETRY_DELAY_SECONDS * attempt)

        return await request()

    def _raise_request_error(self, error: Exception) -> NoReturn:
        if isinstance(error, ClientAuthError):
            _LOGGER.exception(
                "Authentication expired or revoked, please reauthenticate"
            )
            raise ConfigEntryAuthFailed from error

        _LOGGER.exception(error)
        raise UpdateFailed from error

    def _is_geo_cache_outdated(self, latitude: float, longitude: float) -> bool:
        return (
            not self._last_data
            or round(latitude, API_GEO_PRECISION)
            != round(float(self._last_data.get(DATA_LATITUDE, 0)), API_GEO_PRECISION)
            or round(longitude, API_GEO_PRECISION)
            != round(float(self._last_data.get(DATA_LONGITUDE, 0)), API_GEO_PRECISION)
        )

    def _is_power_off_movement_noticeable(
        self, latitude: float, longitude: float
    ) -> bool:
        if not self._last_data:
            return True

        try:
            last_lat = float(self._last_data.get(DATA_LATITUDE, DEFAULT_FLOAT))
            last_lon = float(self._last_data.get(DATA_LONGITUDE, DEFAULT_FLOAT))
        except Exception:
            return True

        distance = calculate_distance(
            latitude,
            longitude,
            last_lat,
            last_lon,
        )

        return distance >= POWER_OFF_DISTANCE_THRESHOLD_METERS

    async def set_switch_state(self, data_key: str, state: bool) -> None:
        try:
            client = self._client
            if data_key == DATA_NATIVE_PUSH_NOTIFICATIONS:
                if not self._user_id:
                    raise UpdateFailed("Missing user id")

                await client.set_user_privacy(
                    self._user_id,
                    bool(self._last_data.get(DATA_NATIVE_TRACKING_HISTORY, False)),
                    state,
                )
            elif data_key == DATA_NATIVE_TRACKING_HISTORY:
                if not self._user_id:
                    raise UpdateFailed("Missing user id")

                await client.set_user_privacy(
                    self._user_id,
                    state,
                    bool(self._last_data.get(DATA_NATIVE_PUSH_NOTIFICATIONS, False)),
                )
            elif data_key == DATA_POWER_SWITCH:
                if not self._device_no:
                    raise UpdateFailed("Missing device number")

                await client.switch_power(self._device_no)

            await sleep(SWITCH_REFRESH_SLEEP_SECONDS)
            await self.async_request_refresh()
        except AttributeError:
            _LOGGER.debug("Unknown API method for data key: %s", data_key)
        except Exception as exception:
            _LOGGER.exception(exception)

    def _set_update_interval(self) -> None:
        # Force a faster update if vehicle is powered on (generating data more often)
        if self._is_powered_on:
            _LOGGER.debug(
                "Power is on, next update will be in %i seconds",
                POWER_ON_UPDATE_SECONDS,
            )
            self.update_interval = timedelta(seconds=POWER_ON_UPDATE_SECONDS)
        else:
            _LOGGER.debug(
                "Power is off, next update will be in %i minute(s)",
                self._initial_update_interval,
            )
            self.update_interval = timedelta(minutes=self._initial_update_interval)
