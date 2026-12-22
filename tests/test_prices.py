"""The average price of the coming period."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from homeassistant.core import State

from custom_components.price_limit_control.prices import average_ahead

HOUR = timedelta(hours=1)


def _at(clock: str) -> datetime:
    return datetime.fromisoformat(f"2026-01-15T{clock}+02:00")


def _quarters(*prices: float | None) -> list[dict[str, Any]]:
    return [{"time": (_at("12:00") + timedelta(minutes=15 * n)).isoformat(), "price": price} for n, price in enumerate(prices)]


def test_the_average_starts_from_the_quarter_under_way() -> None:
    state = State("sensor.price", "1", {"prices_today": _quarters(1, 2, 3, 4, 5, 6), "prices_tomorrow": []})
    assert average_ahead(state, _at("12:20"), HOUR) == 3.5


def test_the_average_goes_on_to_tomorrow_and_ends_with_the_known_prices() -> None:
    rows = _quarters(1, 2, 3, 4)
    state = State("sensor.price", "1", {"prices_today": rows[:2], "prices_tomorrow": rows[2:]})
    assert average_ahead(state, _at("12:15"), HOUR) == 3


def test_hourly_prices() -> None:
    rows = [{"start": _at("12:00"), "end": _at("13:00"), "value": 4}, {"start": _at("13:00"), "end": _at("14:00"), "value": 8}]
    state = State("sensor.price", "4", {"raw_today": rows, "raw_tomorrow": []})
    assert average_ahead(state, _at("12:30"), HOUR) == 6


@pytest.mark.parametrize(("rows", "clock"), [([], "12:00"), (_quarters(None, 2), "12:00"), (_quarters(1), "13:00")])
def test_a_forecast_without_the_price_now_is_not_replaced_by_the_state(rows: list[dict[str, Any]], clock: str) -> None:
    assert average_ahead(State("sensor.price", "7", {"prices_today": rows}), _at(clock), HOUR) is None


def test_without_a_forecast_the_price_now_counts() -> None:
    assert average_ahead(State("sensor.price", "7.5"), _at("12:00"), HOUR) == 7.5
    assert average_ahead(State("sensor.price", "unavailable"), _at("12:00"), HOUR) is None
    assert average_ahead(None, _at("12:00"), HOUR) is None


def test_a_gap_is_not_filled() -> None:
    rows = _quarters(1, 2, 3, 4, 5)
    state = State("sensor.price", "1", {"prices_today": [*rows[:2], rows[4]]})
    assert average_ahead(state, _at("12:30"), HOUR) is None
    assert average_ahead(state, _at("12:15"), HOUR) == 3.5


@pytest.mark.parametrize("price", ["nan", "inf"])
def test_a_price_that_is_not_a_number_is_unknown(price: str) -> None:
    assert average_ahead(State("sensor.price", price), _at("12:00"), HOUR) is None
    assert average_ahead(State("sensor.price", "7", {"prices_today": _quarters(float(price), 2)}), _at("12:00"), HOUR) is None
