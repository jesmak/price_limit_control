"""Sensors that force a device off or on, whatever the price is."""

from collections.abc import Callable, Iterable
from datetime import datetime

from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event


class Force:
    """In force while any of its sensors is on, once that has lasted for the delay."""

    def __init__(self, hass: HomeAssistant, entity_ids: list[str], delay: float, on: Iterable[str], changed: Callable[[], None]) -> None:
        """Take the sensors, and those that were on when Home Assistant last ran."""
        self._hass, self._entity_ids, self._delay, self._changed = hass, entity_ids, delay, changed
        self._on = set(on) & set(entity_ids)
        self.active = bool(self._on)
        self._unsubscribe: CALLBACK_TYPE | None = None
        self._cancel_timer: CALLBACK_TYPE | None = None

    @property
    def on(self) -> list[str]:
        """Return the sensors that are on, or were when they were last read."""
        return sorted(self._on)

    def renamed(self, old: str, new: str) -> None:
        """Remember a sensor that is on by its new ID."""
        if old in self._on:
            self._on = self._on - {old} | {new}

    @callback
    def start(self) -> None:
        """Read the sensors, without the delay, and follow them."""
        self.active = self._read()
        self._unsubscribe = async_track_state_change_event(self._hass, self._entity_ids, self._async_sensor_changed)

    @callback
    def stop(self) -> None:
        """Stop following the sensors."""
        if self._unsubscribe:
            self._unsubscribe()
        self._unsubscribe = None
        self._stop_timer()

    def _read(self) -> bool:
        for entity_id in self._entity_ids:
            state = self._hass.states.get(entity_id)
            # A sensor that can't be read is as it last was.
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            if state.state == STATE_ON:
                self._on.add(entity_id)
            else:
                self._on.discard(entity_id)
        return bool(self._on)

    @callback
    def _async_sensor_changed(self, _: Event[EventStateChangedData]) -> None:
        if self._read() == self.active:
            self._stop_timer()
        elif self._cancel_timer is None:
            self._cancel_timer = async_call_later(self._hass, self._delay, self._async_settled)

    @callback
    def _async_settled(self, _: datetime) -> None:
        self._cancel_timer = None
        self.active = self._read()
        self._changed()

    def _stop_timer(self) -> None:
        if self._cancel_timer:
            self._cancel_timer()
        self._cancel_timer = None
