"""Constants for SmartThings Web."""

from datetime import timedelta

DOMAIN = "smartthings_web"

CONF_COOKIES = "cookies"
CONF_DEVICES = "devices"

POLL_INTERVAL = timedelta(seconds=60)
EXTEND_INTERVAL_SECONDS = 30 * 60

CAP_OPERATING_STATE = "samsungce.robotCleanerOperatingState"
ATTR_OPERATING_STATE = "operatingState"
CAP_BATTERY = "battery"
ATTR_BATTERY = "battery"
CAP_CLEANING_MODE = "samsungce.robotCleanerCleaningMode"
CAP_DO_NOT_DISTURB = "custom.doNotDisturbMode"
CAP_DUST_BAG = "station/samsungce.robotCleanerDustBag"
CAP_MAP_LIST = "samsungce.robotCleanerMapList"
CAP_MOTOR_FILTER = "samsungce.robotCleanerMotorFilter"
CAP_TURBO_MODE = "robotCleanerTurboMode"
CAP_VOLUME = "audioVolume"
