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
