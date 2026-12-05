from homeassistant.components.device_tracker.const import SourceType
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    DEGREE,
    PERCENTAGE,
    Platform,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTime,
)

# Component
DOMAIN = "super_soco_custom"
NAME = "Vmoto / Super Soco"
MANUFACTURER = "Vmoto"
PLATFORMS = [
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
    Platform.SWITCH,
]

# General
API_GEO_PRECISION = 4  # 4 decimals = 11.1 meters
CONFIG_FLOW_VERSION = 4
COURSE_ROUNDING_DECIMALS = 2
DISTANCE_ROUNDING_DECIMALS = 2
GPS_MAX_ACCURACY = 15  # It goes from 0 to 15
HOME_ZONE = "zone.home"
KM_IN_A_M = 0.001
LAST_TRIP_REFRESH_TIMEOUT_SECONDS = 600
METERS_IN_EARTH_RADIUS = 6378160
MILLISECONDS_IN_A_SECOND = 1000
MINUTES_IN_AN_HOUR = 60
POWER_OFF_DISTANCE_THRESHOLD_METERS = 16
RUN_STATISTICS_CACHE_SECONDS = 60
SPEED_AVERAGED_SAMPLES = 2
SPEED_MAX_GPS_GAP_SECONDS = 15
SPEED_MAX_KMH = 120
SPEED_MIN_KMH = 6  # Anything slower is GPS jitter
POWER_ON_UPDATE_SECONDS = 5
SECONDS_IN_A_MINUTE = 60
SIGNAL_MAX_STRENGTH = 4  # It goes from 0 to 4
SWITCH_REFRESH_SLEEP_SECONDS = 10

# Vmoto sometimes answers a single request with 999 "System Error" (or a
# gateway error) and works again right after, so these statuses are retried
TRANSIENT_HTTP_STATUSES = (502, 503, 504, 999)
TRANSIENT_RETRY_ATTEMPTS = 3
TRANSIENT_RETRY_DELAY_SECONDS = 2  # Multiplied by the attempt number

# Directions of travel
DIR_ARRIVED = "arrived"
DIR_AWAY_FROM_HOME = "away_from_home"
DIR_STATIONARY = "stationary"
DIR_TOWARDS_HOME = "towards_home"

# Default coalescing values
DEFAULT_FLOAT = 0.0
DEFAULT_INTEGER = 0
DEFAULT_STRING = ""

# Configuration keys
CONF_ACTION = "action"
CONF_ACTION_CONFIGURE = "configure"
CONF_ACTION_UNBIND = "unbind_vehicle"
CONF_EMAIL = "email"
CONF_IMEI = "imei"
CONF_LOGIN_CODE = "login_code"
CONF_LOGIN_METHOD = "login_method"
CONF_PHONE_NUMBER = "phone_number"
CONF_PHONE_PREFIX = "phone_prefix"
CONF_TOKEN = "token"

# Login methods
LOGIN_METHOD_PHONE = "phone"
LOGIN_METHOD_EMAIL = "email"

# Option keys
OPT_EMAIL = "email"
OPT_ENABLE_ALTITUDE_ENTITY = "enable_altitude_entity"
OPT_ENABLE_LAST_TRIP_ENTITIES = "enable_last_trip_entities"
OPT_ENABLE_LAST_WARNING_ENTITY = "enable_last_warning_entity"
OPT_ENABLE_TODAY_STATISTICS_ENTITIES = "enable_today_statistics_entities"
OPT_ENABLE_REVERSE_GEOCODING_ENTITY = "enable_reverse_geocoding_entity"
OPT_UPDATE_INTERVAL = "update_interval"

# Option values
DEFAULT_ENABLE_ALTITUDE_ENTITY = True
DEFAULT_ENABLE_LAST_TRIP_ENTITIES = True
DEFAULT_ENABLE_LAST_WARNING_ENTITY = True
DEFAULT_ENABLE_TODAY_STATISTICS_ENTITIES = True
DEFAULT_ENABLE_REVERSE_GEOCODING_ENTITY = False
DEFAULT_UPDATE_INTERVAL_MINUTES = 1
MAX_UPDATE_INTERVAL_MINUTES = 60
MIN_UPDATE_INTERVAL_MINUTES = 1

# Data keys
DATA_ADDRESS = "address"
DATA_ALTITUDE = "altitude"
DATA_BATTERY = "nowElec"
DATA_CONTENT = "content"
DATA_COURSE = "course"
DATA_CREATE_TIME = "createTime"
DATA_DATA = "data"
DATA_DEVICE_NO = "deviceNo"
DATA_DIR_OF_TRAVEL = "dir_of_travel"
DATA_DISPLAY_NAME = "display_name"
DATA_DISTANCE_FROM_HOME = "distance_from_home"
DATA_ECU_BATTERY = "ecuElec"
DATA_ELEVATION = "elevation"
DATA_ESTIMATED_RANGE = "endurance"
DATA_GPS_ACCURACY = "gps"
DATA_LAST_GPS_TIME = "lastGpsTime"
DATA_LAST_TRIP_AVG_SPEED = "avgSpeed"
DATA_LAST_TRIP_BEGIN_LATITUDE = "beginLatitude"
DATA_LAST_TRIP_BEGIN_LONGITUDE = "beginLongitude"
DATA_LAST_TRIP_BEGIN_TIME = "beginTime"
DATA_LAST_TRIP_END_LATITUDE = "endLatitude"
DATA_LAST_TRIP_END_LONGITUDE = "endLongitude"
DATA_LAST_TRIP_END_TIME = "endTime"
DATA_LAST_TRIP_BATTERY_USED = "batteryUsed"
DATA_LAST_TRIP_BEGIN_POWER = "beginPower"
DATA_LAST_TRIP_END_POWER = "endPower"
DATA_LAST_TRIP_ID = "pointId"
DATA_LAST_TRIP_MAX_SPEED = "maxSpeed"
DATA_LAST_TRIP_MILEAGE = "mileage"
DATA_LAST_TRIP_MINUTES = "minutes"
DATA_LAST_TRIP_RIDE_DISTANCE = "rideDistance"
DATA_LAST_TRIP_RIDE_TIME = "rideTime"
DATA_LAST_WARNING_MESSAGE = "lastWarningMessage"
DATA_LAST_WARNING_TIME = "lastWarningTime"
DATA_LAST_WARNING_TITLE = "lastWarningTitle"
DATA_LATITUDE = "latitude"
DATA_LONGITUDE = "longitude"
DATA_MODEL_NAME = "carName"
DATA_NATIVE_PUSH_NOTIFICATIONS = "isWarnPush"
DATA_NATIVE_TRACKING_HISTORY = "historyLocusSwitch"
DATA_POWER_STATUS = "powerStatus"
DATA_POWER_SWITCH = "powerSwitch"
DATA_RADIUS = "radius"
DATA_RESULTS = "results"
DATA_REVERSE_GEOCODING = "reverse_geocoding"
DATA_REVERSE_GEOCODING_CITY = "city"
DATA_REVERSE_GEOCODING_COUNTRY = "country"
DATA_REVERSE_GEOCODING_COUNTRY_CODE = "country_code"
DATA_REVERSE_GEOCODING_COUNTY = "county"
DATA_REVERSE_GEOCODING_HOUSE_NUMBER = "house_number"
DATA_REVERSE_GEOCODING_NEIGHBOURHOOD = "neighbourhood"
DATA_REVERSE_GEOCODING_POSTCODE = "postcode"
DATA_REVERSE_GEOCODING_ROAD = "road"
DATA_REVERSE_GEOCODING_STATE = "state"
DATA_REVERSE_GEOCODING_STATE_DISTRICT = "state_district"
DATA_REVERSE_GEOCODING_VILLAGE = "village"
DATA_SIGNAL_STRENGTH = "gsm"
DATA_SPEED = "speed"
DATA_START_TIME = "startTime"
DATA_STOP_TIME = "stopTime"
DATA_TITLE = "title"
DATA_TODAY_AVG_SPEED = "todayAvgSpeed"
DATA_TODAY_DISTANCE = "todayDistance"
DATA_TODAY_MAX_SPEED = "todayMaxSpeed"
DATA_TODAY_RIDE_TIME = "todayRideTime"
DATA_USER_ID = "userId"
DATA_VEHICLE_IMAGE_URL = "vehicleImg"
DATA_VIN = "carFrameNumber"
DATA_WIND_ROSE_COURSE = "wind_rose_course"

# Error keys
ERROR_BIND_FAILED = "bind_failed"
ERROR_CANNOT_CONNECT = "cannot_connect"
ERROR_LOGIN_CODE_FAILED = "login_code_failed"
ERROR_UNKNOWN = "unknown"

# Today statistics response keys, by data key
RUN_STATISTICS_SOURCE_KEYS = {
    DATA_TODAY_AVG_SPEED: "avgSpeed",
    DATA_TODAY_DISTANCE: "allMileage",
    DATA_TODAY_MAX_SPEED: "maxSpeed",
    DATA_TODAY_RIDE_TIME: "allMinutes",
}

# Entities
DEVICE_TRACKERS = [
    (
        "location",  # Id
        SourceType.GPS,  # Source type
        DATA_LATITUDE,  # Latitude data key
        DATA_LONGITUDE,  # Longitude data key
        DATA_GPS_ACCURACY,  # GPS accuracy data key
        "mdi:map-marker",  # Icon
        {  # Extra attributes
            "altitude": DATA_ALTITUDE,
            "course": DATA_COURSE,
            "speed": DATA_SPEED,
        },
    ),
]

SENSORS = [
    (
        "altitude",
        DATA_ALTITUDE,
        UnitOfLength.METERS,
        "mdi:elevation-rise",
        SensorDeviceClass.DISTANCE,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "battery",
        DATA_BATTERY,
        PERCENTAGE,
        "mdi:battery",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "course",
        DATA_COURSE,
        DEGREE,
        "mdi:compass",
        None,
        None,
        None,
    ),
    (
        "distance_from_home",
        DATA_DISTANCE_FROM_HOME,
        UnitOfLength.KILOMETERS,
        "mdi:home",
        SensorDeviceClass.DISTANCE,
        SensorStateClass.MEASUREMENT,
        {
            "dir_of_travel": DATA_DIR_OF_TRAVEL,
        },
    ),
    (
        "ecu_battery",
        DATA_ECU_BATTERY,
        PERCENTAGE,
        "mdi:battery-charging-wireless",
        SensorDeviceClass.BATTERY,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "estimated_range",
        DATA_ESTIMATED_RANGE,
        UnitOfLength.KILOMETERS,
        "mdi:map-marker-path",
        SensorDeviceClass.DISTANCE,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "gps_accuracy",
        DATA_GPS_ACCURACY,
        PERCENTAGE,
        "mdi:crosshairs-gps",
        None,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "image",
        DATA_VEHICLE_IMAGE_URL,
        None,
        "mdi:image",
        None,
        None,
        None,
    ),
    (
        "imei",
        DATA_DEVICE_NO,
        None,
        "mdi:sim",
        None,
        None,
        None,
    ),
    (
        "last_gps_time",
        DATA_LAST_GPS_TIME,
        None,
        "mdi:web-clock",
        SensorDeviceClass.TIMESTAMP,
        None,
        None,
    ),
    (
        "last_trip_average_speed",
        DATA_LAST_TRIP_AVG_SPEED,
        UnitOfSpeed.KILOMETERS_PER_HOUR,
        "mdi:speedometer",
        SensorDeviceClass.SPEED,
        SensorStateClass.MEASUREMENT,
        {
            "max_speed": DATA_LAST_TRIP_MAX_SPEED,
        },
    ),
    (
        "last_trip_distance",
        DATA_LAST_TRIP_RIDE_DISTANCE,
        UnitOfLength.KILOMETERS,
        "mdi:map-marker-distance",
        SensorDeviceClass.DISTANCE,
        SensorStateClass.MEASUREMENT,
        {
            "battery_used": DATA_LAST_TRIP_BATTERY_USED,
            "begin_latitude": DATA_LAST_TRIP_BEGIN_LATITUDE,
            "begin_longitude": DATA_LAST_TRIP_BEGIN_LONGITUDE,
            "end_latitude": DATA_LAST_TRIP_END_LATITUDE,
            "end_longitude": DATA_LAST_TRIP_END_LONGITUDE,
        },
    ),
    (
        "last_trip_ride_time",
        DATA_LAST_TRIP_RIDE_TIME,
        UnitOfTime.SECONDS,
        "mdi:timer",
        SensorDeviceClass.DURATION,
        SensorStateClass.MEASUREMENT,
        {
            "battery_used": DATA_LAST_TRIP_BATTERY_USED,
            "begin_time": DATA_LAST_TRIP_BEGIN_TIME,
            "end_time": DATA_LAST_TRIP_END_TIME,
        },
    ),
    (
        "last_warning",
        DATA_LAST_WARNING_TIME,
        None,
        "mdi:alert-circle",
        SensorDeviceClass.TIMESTAMP,
        None,
        {
            "message": DATA_LAST_WARNING_MESSAGE,
            "title": DATA_LAST_WARNING_TITLE,
        },
    ),
    (
        "reverse_geocoding",
        DATA_REVERSE_GEOCODING,
        None,
        "mdi:map",
        None,
        None,
        {
            "city": DATA_REVERSE_GEOCODING_CITY,
            "country": DATA_REVERSE_GEOCODING_COUNTRY,
            "country_code": DATA_REVERSE_GEOCODING_COUNTRY_CODE,
            "county": DATA_REVERSE_GEOCODING_COUNTY,
            "house_number": DATA_REVERSE_GEOCODING_HOUSE_NUMBER,
            "neighborhood": DATA_REVERSE_GEOCODING_NEIGHBOURHOOD,
            "postcode": DATA_REVERSE_GEOCODING_POSTCODE,
            "road": DATA_REVERSE_GEOCODING_ROAD,
            "state": DATA_REVERSE_GEOCODING_STATE,
            "state_district": DATA_REVERSE_GEOCODING_STATE_DISTRICT,
        },
    ),
    (
        "signal_strength",
        DATA_SIGNAL_STRENGTH,
        PERCENTAGE,
        "mdi:signal",
        None,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "speed",
        DATA_SPEED,
        UnitOfSpeed.KILOMETERS_PER_HOUR,
        "mdi:speedometer",
        SensorDeviceClass.SPEED,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "today_average_speed",
        DATA_TODAY_AVG_SPEED,
        UnitOfSpeed.KILOMETERS_PER_HOUR,
        "mdi:speedometer",
        SensorDeviceClass.SPEED,
        SensorStateClass.MEASUREMENT,
        {
            "max_speed": DATA_TODAY_MAX_SPEED,
        },
    ),
    (
        "today_distance",
        DATA_TODAY_DISTANCE,
        UnitOfLength.KILOMETERS,
        "mdi:map-marker-distance",
        SensorDeviceClass.DISTANCE,
        SensorStateClass.TOTAL_INCREASING,
        None,
    ),
    (
        "today_ride_time",
        DATA_TODAY_RIDE_TIME,
        UnitOfTime.SECONDS,
        "mdi:timer",
        SensorDeviceClass.DURATION,
        SensorStateClass.MEASUREMENT,
        None,
    ),
    (
        "vin",
        DATA_VIN,
        None,
        "mdi:car-info",
        None,
        None,
        None,
    ),
    (
        "wind_rose_course",
        DATA_WIND_ROSE_COURSE,
        None,
        "mdi:compass-rose",
        None,
        None,
        None,
    ),
]

# Default decimals shown in the UI (users can override them per entity)
SENSOR_DISPLAY_PRECISIONS = {
    "altitude": 0,
    "battery": 0,
    "course": 0,
    "distance_from_home": 2,
    "ecu_battery": 0,
    "estimated_range": 0,
    "gps_accuracy": 0,
    "last_trip_average_speed": 1,
    "last_trip_distance": 1,
    "last_trip_ride_time": 0,
    "signal_strength": 0,
    "speed": 1,
    "today_average_speed": 1,
    "today_distance": 1,
    "today_ride_time": 0,
}

SWITCHES = [
    (
        "native_push_notifications",  # Id
        DATA_NATIVE_PUSH_NOTIFICATIONS,  # Data key
        1,  # Comparison condition
        "mdi:bell-ring",  # Icon
        None,  # Extra attributes
    ),
    (
        "native_tracking_history",
        DATA_NATIVE_TRACKING_HISTORY,
        1,
        "mdi:database-marker",
        None,
    ),
    (
        "power",
        DATA_POWER_SWITCH,
        1,
        "mdi:power-standby",
        None,
    ),
]

# Phone prefixes
PHONE_PREFIXES = [
    ["Afghanistan", "93"],
    ["Albania", "355"],
    ["Algeria", "213"],
    ["American Samoa", "1684"],
    ["Andorra", "376"],
    ["Angola", "244"],
    ["Anguilla", "1264"],
    ["Antigua and Barbuda", "1268"],
    ["Argentina", "54"],
    ["Armenia", "374"],
    ["Aruba", "297"],
    ["Australia", "61"],
    ["Austria", "43"],
    ["Azerbaijan", "994"],
    ["Bahamas", "1242"],
    ["Bahrain", "973"],
    ["Bangladesh", "880"],
    ["Barbados", "1246"],
    ["Belarus", "375"],
    ["Belgium", "32"],
    ["Belize", "501"],
    ["Benin", "229"],
    ["Bermuda", "1441"],
    ["Bhutan", "975"],
    ["Bolivia", "591"],
    ["Bosnia and Herzegovina", "387"],
    ["Botswana", "267"],
    ["Brazil", "55"],
    ["Brunei", "673"],
    ["Bulgaria", "359"],
    ["Burkina Faso", "226"],
    ["Burundi", "257"],
    ["Cambodia", "855"],
    ["Cameroon", "237"],
    ["Canada", "1"],
    ["Cape Verde", "238"],
    ["Cayman Islands", "1345"],
    ["Central African Republic", "236"],
    ["Chad", "235"],
    ["Chile", "56"],
    ["China", "86"],
    ["Colombia", "57"],
    ["Comoros", "269"],
    ["Cook Islands", "682"],
    ["Costa Rica", "506"],
    ["Croatia", "385"],
    ["Cuba", "53"],
    ["Curacao", "599"],
    ["Cyprus", "357"],
    ["Czech", "420"],
    ["Democratic Republic of the Congo", "243"],
    ["Denmark", "45"],
    ["Djibouti", "253"],
    ["Dominica", "1767"],
    ["Dominican Republic", "1809"],
    ["East Timor", "670"],
    ["Ecuador", "593"],
    ["Egypt", "20"],
    ["El Salvador", "503"],
    ["Equatorial Guinea", "240"],
    ["Eritrea", "291"],
    ["Estonia", "372"],
    ["Ethiopia", "251"],
    ["Faroe Islands", "298"],
    ["Fiji", "679"],
    ["Finland", "358"],
    ["France", "33"],
    ["French Guiana", "594"],
    ["French Polynesia", "689"],
    ["Gabon", "241"],
    ["Gambia", "220"],
    ["Georgia", "995"],
    ["Germany", "49"],
    ["Ghana", "233"],
    ["Gibraltar", "350"],
    ["Greece", "30"],
    ["Greenland", "299"],
    ["Grenada", "1473"],
    ["Guadeloupe", "590"],
    ["Guam", "1671"],
    ["Guatemala", "502"],
    ["Guinea", "224"],
    ["Guinea-Bissau", "245"],
    ["Guyana", "592"],
    ["Haiti", "509"],
    ["Honduras", "504"],
    ["Hong Kong", "852"],
    ["Hungary", "36"],
    ["Iceland", "354"],
    ["India", "91"],
    ["Indonesia", "62"],
    ["Iran", "98"],
    ["Iraq", "964"],
    ["Ireland", "353"],
    ["Israel", "972"],
    ["Italy", "39"],
    ["Ivory Coast", "225"],
    ["Jamaica", "1876"],
    ["Japan", "81"],
    ["Jordan", "962"],
    ["Kazakhstan", "7"],
    ["Kenya", "254"],
    ["Kiribati", "686"],
    ["Kuwait", "965"],
    ["Kyrgyzstan", "996"],
    ["Laos", "856"],
    ["Latvia", "371"],
    ["Lebanon", "961"],
    ["Lesotho", "266"],
    ["Liberia", "231"],
    ["Libya", "218"],
    ["Liechtenstein", "423"],
    ["Lithuania", "370"],
    ["Luxembourg", "352"],
    ["Macau", "853"],
    ["Macedonia", "389"],
    ["Madagascar", "261"],
    ["Malawi", "265"],
    ["Malaysia", "60"],
    ["Maldives", "960"],
    ["Mali", "223"],
    ["Malta", "356"],
    ["Martinique", "596"],
    ["Mauritania", "222"],
    ["Mauritius", "230"],
    ["Mayotte", "269"],
    ["Mexico", "52"],
    ["Moldova", "373"],
    ["Monaco", "377"],
    ["Mongolia", "976"],
    ["Montenegro", "382"],
    ["Montserrat", "1664"],
    ["Morocco", "212"],
    ["Mozambique", "258"],
    ["Myanmar", "95"],
    ["Namibia", "264"],
    ["Nepal", "977"],
    ["Netherlands", "31"],
    ["New Caledonia", "687"],
    ["New Zealand", "64"],
    ["Nicaragua", "505"],
    ["Niger", "227"],
    ["Nigeria", "234"],
    ["Norway", "47"],
    ["Oman", "968"],
    ["Pakistan", "92"],
    ["Palau", "680"],
    ["Palestine", "970"],
    ["Panama", "507"],
    ["Papua New Guinea", "675"],
    ["Paraguay", "595"],
    ["Peru", "51"],
    ["Philippines", "63"],
    ["Poland", "48"],
    ["Portugal", "351"],
    ["Puerto Rico", "1787"],
    ["Qatar", "974"],
    ["Republic Of The Congo", "242"],
    ["Réunion Island", "262"],
    ["Romania", "40"],
    ["Russia", "7"],
    ["Rwanda", "250"],
    ["Saint Kitts and Nevis", "1869"],
    ["Saint Lucia", "1758"],
    ["Saint Pierre and Miquelon", "508"],
    ["Saint Vincent and The Grenadines", "1784"],
    ["Samoa", "685"],
    ["San Marino", "378"],
    ["Sao Tome and Principe", "239"],
    ["Saudi Arabia", "966"],
    ["Senegal", "221"],
    ["Serbia", "381"],
    ["Seychelles", "248"],
    ["Sierra Leone", "232"],
    ["Singapore", "65"],
    ["Sint Maarten(Dutch Part)", "1721"],
    ["Slovakia", "421"],
    ["Slovenia", "386"],
    ["Solomon Islands", "677"],
    ["Somalia", "252"],
    ["South Africa", "27"],
    ["South Korea", "82"],
    ["Spain", "34"],
    ["Sri Lanka", "94"],
    ["Sudan", "249"],
    ["Suriname", "597"],
    ["Swaziland", "268"],
    ["Sweden", "46"],
    ["Switzerland", "41"],
    ["Syria", "963"],
    ["Taiwan", "886"],
    ["Tajikistan", "992"],
    ["Tanzania", "255"],
    ["Thailand", "66"],
    ["Togo", "228"],
    ["Tonga", "676"],
    ["Trinidad and Tobago", "1868"],
    ["Tunisia", "216"],
    ["Turkey", "90"],
    ["Turkmenistan", "993"],
    ["Turks and Caicos Islands", "1649"],
    ["Uganda", "256"],
    ["Ukraine", "380"],
    ["United Arab Emirates", "971"],
    ["United Kingdom", "44"],
    ["United States", "1"],
    ["Uruguay", "598"],
    ["Uzbekistan", "998"],
    ["Vanuatu", "678"],
    ["Venezuela", "58"],
    ["Vietnam", "84"],
    ["Virgin Islands (British)", "1340"],
    ["Virgin Islands (US)", "1284"],
    ["Yemen", "967"],
    ["Zambia", "260"],
    ["Zimbabwe", "263"],
]
