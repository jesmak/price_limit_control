"""Reads what electricity costs over the coming period."""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from math import isfinite
from typing import Any

from homeassistant.core import State

SLOT = timedelta(minutes=15)
_HOUR = timedelta(hours=1)
# Pairs of list attributes (today, tomorrow) with the keys of a row's start and price.
_FORMATS = (("prices_today", "prices_tomorrow", "time", "price"), ("raw_today", "raw_tomorrow", "start", "value"))


def average_ahead(state: State | None, now: datetime, period: timedelta) -> float | None:
    """Return the average price from now to the end of the period, as far as it is known. None when the price now isn't.

    A forecast in an unexpected shape raises whatever reading it does.
    """
    if state is None:
        return None
    forecast = _read_forecast(state.attributes)
    if forecast is None:
        # Without a forecast the price now stands for the whole period.
        try:
            price = float(state.state)
        except ValueError:
            return None
        return price if isfinite(price) else None
    # A sensor may keep its last state when its source runs out, so with a forecast only the forecast counts.
    now = now.astimezone(UTC)
    start = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    if start not in forecast:
        return None
    prices = [price for n in range(period // SLOT) if (price := forecast.get(start + SLOT * n)) is not None]
    return sum(prices) / len(prices)


def _read_forecast(attributes: Mapping[str, Any]) -> dict[datetime, float] | None:
    """Return the price of every known quarter by its start in UTC, or None when the sensor has no forecast."""
    for today, tomorrow, time_key, price_key in _FORMATS:
        if not isinstance(attributes.get(today), list):
            continue
        rows: dict[datetime, float | None] = {}
        for row in attributes[today] + (attributes.get(tomorrow) or []):
            start = row[time_key]
            if isinstance(start, str):
                start = datetime.fromisoformat(start)
            price = row[price_key]
            rows[start.astimezone(UTC)] = float(price) if price is not None and isfinite(float(price)) else None
        return _quarters(rows)
    return None


def _quarters(rows: dict[datetime, float | None]) -> dict[datetime, float]:
    starts = sorted(rows)
    # A gap in the list is never filled: no price lasts longer than the shortest one in it.
    length = min(min((b - a for a, b in pairwise(starts)), default=_HOUR), _HOUR)
    return {start + SLOT * n: price for start in starts if (price := rows[start]) is not None for n in range(length // SLOT)}
