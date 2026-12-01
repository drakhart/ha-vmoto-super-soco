"""Tests for how sensors report the coordinator's "unknown" placeholder."""

from types import SimpleNamespace

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import STATE_UNKNOWN

from custom_components.super_soco_custom.sensor import VmotoSensor


def make_sensor(value, device_class=None, state_class=None, unit=None):
    sensor = VmotoSensor.__new__(VmotoSensor)
    sensor.coordinator = SimpleNamespace(data={"key": value})
    sensor._key = "key"
    sensor._device_class = device_class
    sensor._state_class = state_class
    sensor._unit = unit
    return sensor


def test_unknown_numeric_sensor_reports_none():
    sensor = make_sensor(
        STATE_UNKNOWN,
        SensorDeviceClass.SPEED,
        SensorStateClass.MEASUREMENT,
        "km/h",
    )
    assert sensor.native_value is None


def test_unknown_timestamp_sensor_reports_none():
    sensor = make_sensor(STATE_UNKNOWN, SensorDeviceClass.TIMESTAMP)
    assert sensor.native_value is None


def test_text_sensor_keeps_unknown_string():
    assert make_sensor(STATE_UNKNOWN).native_value == STATE_UNKNOWN


def test_regular_values_are_unchanged():
    assert make_sensor(42, unit="%").native_value == 42
    assert make_sensor("Main Street").native_value == "Main Street"
