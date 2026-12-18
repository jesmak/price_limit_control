"""Names the integration's parts share."""

from enum import StrEnum

DOMAIN = "price_limit_control"
SUBENTRY_DEVICE = "device"

CONF_PRICE_ENTITY = "price_entity"
CONF_LIMIT = "limit"
CONF_PERIOD = "period"
CONF_ENTITY = "entity"
CONF_BLOCKERS = "blockers"
CONF_BLOCKER_DELAY = "blocker_delay"


class Reason(StrEnum):
    """Why the device is off, or that it may run."""

    ALLOWED = "allowed"
    USER = "user"
    PRICE = "price"
    BLOCKED = "blocked"
