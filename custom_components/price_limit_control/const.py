"""Names the integration's parts share."""

from enum import StrEnum

DOMAIN = "price_limit_control"
SUBENTRY_DEVICE = "device"

CONF_PRICE_ENTITY = "price_entity"
CONF_LIMIT = "limit"
CONF_PERIOD = "period"
CONF_ENTITY = "entity"
CONF_POWER_ENTITY = "power_entity"
CONF_OFF_BELOW = "off_below"
CONF_ON_ABOVE = "on_above"
CONF_FORCE_OFF = "force_off"
CONF_FORCE_ON = "force_on"
CONF_FORCE_DELAY = "force_delay"


class Reason(StrEnum):
    """Why the device is off or on."""

    ALLOWED = "allowed"
    USER = "user"
    PRICE = "price"
    FORCED_OFF = "forced_off"
    FORCED_ON = "forced_on"
