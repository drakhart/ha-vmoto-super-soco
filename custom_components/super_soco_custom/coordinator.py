import logging
from asyncio import gather, sleep
from datetime import datetime, timedelta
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
    DATA_LAST_TRIP_BEGIN_LATITUDE,
    DATA_LAST_TRIP_BEGIN_LONGITUDE,
    DATA_LAST_TRIP_BEGIN_TIME,
    DATA_LAST_TRIP_END_LATITUDE,
    DATA_LAST_TRIP_END_LONGITUDE,
    DATA_LAST_TRIP_END_TIME,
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
    DATA_TITLE,
    DATA_TODAY_DISTANCE,
    DATA_USER_ID,
    DATA_VEHICLE_IMAGE_URL,
    DATA_VIN,
    DATA_WIND_ROSE_COURSE,
    DEFAULT_ENABLE_ALTITUDE_ENTITY,
    DEFAULT_ENABLE_LAST_TRIP_ENTITIES,
    DEFAULT_ENABLE_LAST_WARNING_ENTITY,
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
    LAST_TRIP_CACHE_SECONDS,
    MINUTES_IN_AN_HOUR,
    OPT_ENABLE_ALTITUDE_ENTITY,
    OPT_ENABLE_LAST_TRIP_ENTITIES,
    OPT_ENABLE_LAST_WARNING_ENTITY,
    OPT_ENABLE_REVERSE_GEOCODING_ENTITY,
    OPT_UPDATE_INTERVAL,
    POWER_OFF_DISTANCE_THRESHOLD_METERS,
    POWER_ON_UPDATE_SECONDS,
    SECONDS_IN_A_MINUTE,
    SIGNAL_MAX_STRENGTH,
    SWITCH_REFRESH_SLEEP_SECONDS,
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
        self._last_trip_timestamp = None
        self._user_id: int | None = None
        self._device_no: str | None = None
        self._user_data: dict | None = None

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
            return {
                DATA_LAST_TRIP_RIDE_DISTANCE: STATE_UNAVAILABLE,
                DATA_LAST_TRIP_RIDE_TIME: STATE_UNAVAILABLE,
                DATA_LAST_TRIP_AVG_SPEED: STATE_UNAVAILABLE,
            }

        timestamp = datetime.now().timestamp()
        data = {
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

        # Request data when no cache exists, cache is stale, or vehicle is powered off
        if (
            not self._last_data
            or self._last_data.get(DATA_LAST_TRIP_RIDE_DISTANCE) == STATE_UNAVAILABLE
            or self._last_data.get(DATA_LAST_TRIP_RIDE_DISTANCE) == STATE_UNKNOWN
            or (
                not self._is_powered_on
                and self._last_trip_timestamp
                and timestamp - self._last_trip_timestamp > LAST_TRIP_CACHE_SECONDS
            )
        ):
            try:
                _LOGGER.debug("Requesting last trip data")

                client = self._client
                if not self._user_id or not self._device_no:
                    raise IndexError("Missing user id or device number")

                res = await client.get_tracking_history_list(
                    self._user_id, self._device_no, 1, 1
                )
                entries = res.get(DATA_DATA, {}).get(DATA_DATA)

                if not entries:
                    _LOGGER.debug("No trip data returned")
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

                    self._last_trip_timestamp = timestamp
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

            user_data = (await self._client.get_user()).get(DATA_DATA)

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

            device_data = (await self._client.get_device()).get(DATA_DATA)

            if not device_data:
                raise UpdateFailed("Missing device data")

            self._is_powered_on = device_data.get(DATA_POWER_STATUS)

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
                # Placeholder until the speed is calculated via GPS
                DATA_SPEED: None,
                DATA_TODAY_DISTANCE: (
                    round(
                        float(device_data.get(DATA_TODAY_DISTANCE)),
                        DISTANCE_ROUNDING_DECIMALS,
                    )
                    if device_data.get(DATA_TODAY_DISTANCE) is not None
                    else None
                ),
            }
        except Exception as error:
            self._raise_request_error(error)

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
