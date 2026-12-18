"""Decides when a device may run, and turns it off and back on."""

import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later, async_track_state_change_event, async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import CONF_BLOCKER_DELAY, CONF_BLOCKERS, CONF_ENTITY, CONF_LIMIT, CONF_PERIOD, CONF_PRICE_ENTITY, Reason
from .device import Device
from .prices import average_ahead

_LOGGER = logging.getLogger(__name__)

# How soon a command the device didn't obey is given again.
REPEAT = timedelta(minutes=15)


class Controller:
    """Keeps one device within the price limit."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, subentry: ConfigSubentry, stored: Mapping[str, Any], save: Callable[[], None]
    ) -> None:
        """Take the settings, and what was stored of the device."""
        self._hass, self._entry, self._save = hass, entry, save
        self.subentry = subentry
        self._device = Device(hass, subentry.data[CONF_ENTITY])
        self._price_entity: str = entry.options[CONF_PRICE_ENTITY]
        self._period = timedelta(minutes=entry.options[CONF_PERIOD])
        self._blockers: list[str] = subentry.data.get(CONF_BLOCKERS, [])
        self._blocker_delay: float = subentry.data[CONF_BLOCKER_DELAY]
        own_limit = subentry.data.get(CONF_LIMIT)
        self.limit: float = entry.options[CONF_LIMIT] if own_limit is None else own_limit
        self.average: float | None = None

        # What is stored of another entity says nothing of the one it was changed to.
        if stored.get("entity") != self._device.entity_id:
            stored = {}
        self._saved = stored
        self.enabled: bool = stored.get("enabled", True)
        # A device added while it is off was turned off by its user.
        self.reason = Reason(stored.get("reason", Reason.ALLOWED))
        self._mode: str | None = stored.get("mode")
        self._price_blocks: bool = stored.get("price_blocks", False)
        # When the price last stopped or started the device, or the device was started by anyone.
        since = stored.get("since")
        # Changed settings are judged at once.
        self._since = datetime.fromisoformat(since) if since and stored.get("judged_by") == self._judged_by else None

        self._blocked = False
        self._was_on: bool | None = None
        self._commanded: tuple[bool, datetime] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubscribe: list[CALLBACK_TYPE] = []
        self._cancel_blocker_timer: CALLBACK_TYPE | None = None

    @property
    def _judged_by(self) -> list[Any]:
        return [self._price_entity, self.limit, self._period.total_seconds()]

    @property
    def data(self) -> dict[str, Any]:
        """Return what is stored over a restart."""
        return {
            "entity": self._device.entity_id,
            "enabled": self.enabled,
            "reason": self.reason,
            "mode": self._mode,
            "price_blocks": self._price_blocks,
            "since": self._since.isoformat() if self._since else None,
            "judged_by": self._judged_by,
        }

    @callback
    def start(self) -> None:
        """Begin once Home Assistant has started, as the price and the blocking sensors may not be there before."""
        self._unsubscribe.append(async_at_started(self._hass, self._async_started))

    @callback
    def _async_started(self, _: HomeAssistant) -> None:
        self._blocked = self._read_blockers()
        self._unsubscribe += [
            async_track_state_change_event(self._hass, [self._device.entity_id], self._async_device_changed),
            async_track_state_change_event(self._hass, self._blockers, self._async_blocker_changed),
            # Ten seconds past, as a price made of several parts can be wrong for a moment when they change.
            async_track_time_change(self._hass, self._async_tick, second=10),
        ]
        self._evaluate()

    @callback
    def stop(self) -> None:
        """Stop following the device."""
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        self._stop_blocker_timer()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call the listener after every change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def set_enabled(self, enabled: bool) -> None:
        """Turn the price control on or off, which never starts the device."""
        self.enabled = enabled
        self._since = None
        self._price_blocks = False
        if not enabled and self.reason is Reason.PRICE:
            self.reason = Reason.USER
        self._evaluate()

    @callback
    def _async_tick(self, _: datetime) -> None:
        self._evaluate()

    @callback
    def _async_device_changed(self, _: Event[EventStateChangedData]) -> None:
        # The device's own change is only taken note of, so its user can start it at any price.
        self._follow_device(dt_util.utcnow())
        self._changed()

    def _read_blockers(self) -> bool:
        return any(self._hass.states.is_state(entity_id, STATE_ON) for entity_id in self._blockers)

    @callback
    def _async_blocker_changed(self, _: Event[EventStateChangedData]) -> None:
        if self._read_blockers() == self._blocked:
            self._stop_blocker_timer()
        elif self._cancel_blocker_timer is None:
            self._cancel_blocker_timer = async_call_later(self._hass, self._blocker_delay, self._async_blocker_settled)

    @callback
    def _async_blocker_settled(self, _: datetime) -> None:
        self._cancel_blocker_timer = None
        self._blocked = self._read_blockers()
        self._evaluate()

    def _stop_blocker_timer(self) -> None:
        if self._cancel_blocker_timer:
            self._cancel_blocker_timer()
        self._cancel_blocker_timer = None

    def _follow_device(self, now: datetime) -> bool | None:
        """Notice the device going on or off. The reason is set before our own command, so any other off is the user's."""
        on = self._device.on
        if on is None:
            return None
        if on != self._was_on:
            self._commanded = None
            if not on and self.reason is Reason.ALLOWED:
                self.reason = Reason.USER
            elif on and self.reason is not Reason.ALLOWED:
                # It runs for at least a period, whoever started it.
                self.reason = Reason.ALLOWED
                self._price_blocks = False
                self._since = now
        self._was_on = on
        return on

    def _follow_price(self, now: datetime) -> None:
        self.average = average_ahead(self._hass.states.get(self._price_entity), now, self._period)
        if self.average is None or not self.enabled:
            return
        over = self.average >= self.limit
        if over != self._price_blocks and (self._since is None or now - self._since >= self._period):
            self._price_blocks = over
            self._since = now

    @callback
    def _evaluate(self) -> None:
        now = dt_util.utcnow()
        on = self._follow_device(now)
        self._follow_price(now)
        block = Reason.BLOCKED if self._blocked else Reason.PRICE if self._price_blocks else None
        if on:
            if block and not self._device.left_alone:
                self.reason = block
                self._mode = self._device.mode
                self._command(False, now)
            else:
                self.reason = Reason.ALLOWED
        elif on is False and self.reason is not Reason.USER:
            if block:
                self.reason = block
            else:
                self._command(True, now)
        self._changed()

    def _command(self, on: bool, now: datetime) -> None:
        if self._commanded and self._commanded[0] == on and now - self._commanded[1] < REPEAT:
            return
        self._commanded = (on, now)
        self._entry.async_create_task(self._hass, self._async_command(on), f"{self._device.entity_id} {'on' if on else 'off'}")

    async def _async_command(self, on: bool) -> None:
        try:
            await (self._device.async_turn_on(self._mode) if on else self._device.async_turn_off())
        except HomeAssistantError as err:
            _LOGGER.warning("Turning %s %s failed: %s", self._device.entity_id, "on" if on else "off", err)

    @callback
    def _changed(self) -> None:
        if (data := self.data) != self._saved:
            self._saved = data
            self._save()
        for listener in self._listeners:
            listener()
