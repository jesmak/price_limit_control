"""Decides when a device may run, and turns it off and back on."""

import logging
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_change
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import CONF_ENTITY, CONF_FORCE_DELAY, CONF_FORCE_OFF, CONF_FORCE_ON, CONF_LIMIT, CONF_PERIOD, CONF_PRICE_ENTITY, Reason
from .device import Device
from .force import Force
from .prices import average_ahead

_LOGGER = logging.getLogger(__name__)

# How soon a command the device didn't obey is given again, and until when it may still be obeyed.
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
        # Kept apart from the reason, as a force hides it for a while.
        self._user_off: bool = stored.get("user_off", False)
        self._mode: str | None = stored.get("mode")
        self._price_blocks: bool = stored.get("price_blocks", False)
        # When the price last stopped or started the device, or its user started it.
        since = stored.get("since")
        # Changed settings are judged at once.
        self._since = datetime.fromisoformat(since) if since and stored.get("judged_by") == self._judged_by else None

        delay = subentry.data.get(CONF_FORCE_DELAY, 60)
        self._force_off = Force(hass, subentry.data.get(CONF_FORCE_OFF, []), delay, stored.get("force_off", []), self._evaluate)
        self._force_on = Force(hass, subentry.data.get(CONF_FORCE_ON, []), delay, stored.get("force_on", []), self._evaluate)
        self._price_readable = True
        self._was_on: bool | None = None
        self._commanded: tuple[bool, datetime] | None = None
        self._listeners: list[Callable[[], None]] = []
        self._unsubscribe: list[CALLBACK_TYPE] = []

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
            "user_off": self._user_off,
            "force_off": self._force_off.on,
            "force_on": self._force_on.on,
            "mode": self._mode,
            "price_blocks": self._price_blocks,
            "since": self._since.isoformat() if self._since else None,
            "judged_by": self._judged_by,
        }

    def renamed(self, old: str, new: str) -> None:
        """Keep what is stored when an entity's ID changes."""
        if self._device.entity_id == old:
            self._device.entity_id = new
        if self._price_entity == old:
            self._price_entity = new
        self._force_off.renamed(old, new)
        self._force_on.renamed(old, new)

    @callback
    def start(self) -> None:
        """Begin once Home Assistant has started, as the price and the forcing sensors may not be there before."""
        self._unsubscribe.append(async_at_started(self._hass, self._async_started))

    @callback
    def _async_started(self, _: HomeAssistant) -> None:
        self._force_off.start()
        self._force_on.start()
        self._unsubscribe += [
            async_track_state_change_event(self._hass, [self._device.entity_id], self._async_device_changed),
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
        self._force_off.stop()
        self._force_on.stop()

    @callback
    def add_listener(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call the listener after every change."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    @callback
    def set_enabled(self, enabled: bool) -> None:
        """Turn the price control on or off, which never starts the device."""
        if enabled == self.enabled:
            return
        if not enabled and self._price_blocks and not self._was_on:
            self._user_off = True
        self.enabled = enabled
        self._since = None
        self._price_blocks = False
        self._evaluate()

    @callback
    def _async_tick(self, _: datetime) -> None:
        self._evaluate()

    @callback
    def _async_device_changed(self, _: Event[EventStateChangedData]) -> None:
        # The device's own change is only taken note of, so its user can start it at any price.
        self._follow_device(dt_util.utcnow())
        self._changed()

    def _follow_device(self, now: datetime) -> bool | None:
        """Notice the device going on or off. The reason is set before our own command, so any other off is the user's."""
        on = self._device.on
        if on is None:
            return None
        if on != self._was_on:
            ours = self._pending(on, now)
            self._commanded = None
            # The price's off may be obeyed only after the price control was switched off, and is left to the user then too.
            if not on and (self.reason in (Reason.ALLOWED, Reason.FORCED_ON) or (self.reason is Reason.PRICE and not self.enabled)):
                self._user_off = True
                self.reason = Reason.USER
            elif on and self.reason not in (Reason.ALLOWED, Reason.FORCED_ON):
                if not ours:
                    # Its user started it, and it runs for at least a period.
                    self._user_off = False
                    self._price_blocks = False
                    self._since = now
                self.reason = Reason.FORCED_ON if self._force_on.active else Reason.ALLOWED
        self._was_on = on
        self._mode = self._device.mode or self._mode
        return on

    def _follow_price(self, now: datetime) -> None:
        try:
            self.average = average_ahead(self._hass.states.get(self._price_entity), now, self._period)
            self._price_readable = True
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError) as err:
            self.average = None
            if self._price_readable:
                _LOGGER.warning("The prices of %s can't be read: %r", self._price_entity, err)
            self._price_readable = False
        if self._force_off.active or self._force_on.active:
            # The price decides at once when the force ends.
            self._since = None
        if self.average is None or not self.enabled:
            return
        over = self.average >= self.limit
        if over != self._price_blocks and (self._since is None or now - self._since >= self._period):
            self._price_blocks = over
            self._since = now

    def _decide(self) -> tuple[bool, Reason]:
        """Return whether the device is to be on, and why."""
        if self._force_off.active:
            return False, Reason.FORCED_OFF
        if self._force_on.active:
            return True, Reason.FORCED_ON
        if self._user_off:
            return False, Reason.USER
        if self._price_blocks:
            return False, Reason.PRICE
        return True, Reason.ALLOWED

    @callback
    def _evaluate(self) -> None:
        now = dt_util.utcnow()
        on = self._follow_device(now)
        self._follow_price(now)
        run, reason = self._decide()
        if on and not run and self._device.left_alone:
            self._user_off = False
            self.reason = Reason.ALLOWED
        elif on is not None and not run:
            self.reason = reason
            if on:
                self._command(False, now)
        elif on and not self._pending(False, now):
            # While our own off may still be obeyed, the reason for it stays, so that it isn't taken for the user's.
            self.reason = reason
        elif on is False:
            self._command(True, now)
        self._changed()

    def _pending(self, on: bool, now: datetime) -> bool:
        """Return whether the device was lately told to go on or off, and hasn't yet."""
        return self._commanded is not None and self._commanded[0] == on and now - self._commanded[1] < REPEAT

    def _command(self, on: bool, now: datetime) -> None:
        if self._pending(on, now):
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
