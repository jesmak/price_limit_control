# Price limit control

Home Assistant integration that turns devices off while electricity is expensive, and back on afterwards. Sensors of your
choice can force a device off or on at any price, such as off while a door is open.

[![GitHub Release][releases-shield]][releases] [![GitHub Release Date][release-date-shield]][releases] [![Downloads][downloads-shield]][releases] [![Marketplace][marketplace-shield]][marketplace] [![License][license-shield]](LICENSE)

<img src="https://raw.githubusercontent.com/jesmak/price_limit_control/main/docs/images/dashboard-light.png#gh-light-mode-only" width="1000" alt="A dashboard with a heat pump that is off, tagged as stopped by the price, beside a chart of the day's electricity prices with the morning's peak over the price limit, and a towel dryer that the price has stopped too">
<img src="https://raw.githubusercontent.com/jesmak/price_limit_control/main/docs/images/dashboard-dark.png#gh-dark-mode-only" width="1000" alt="A dashboard with a heat pump that is off, tagged as stopped by the price, beside a chart of the day's electricity prices with the morning's peak over the price limit, and a towel dryer that the price has stopped too">

The data in the pictures is made up. The cards are
[thermostat-control-card](https://github.com/jesmak/thermostat-control-card) and
[sensor-chart-card](https://github.com/jesmak/sensor-chart-card).

## What is it?

A heat pump, an electric heater or a towel dryer can often be off for the few hours when electricity is at its most
expensive. The automation for that is simple until the price crosses the limit back and forth every quarter of an hour,
somebody turns the device off by hand and it starts again by itself, or a second device needs the same.

With this integration you give a price limit once and add the devices that follow it.

- **The price is judged over a period, not by the moment.** When the price sensor knows the coming prices, the average
  of the coming hour decides, or of any other period you choose. A short peak is then averaged away, and a device that
  was turned off or on by the price stays so for at least the period.
- **A device that its user turned off stays off.** The price starts only what it stopped itself.
- **Sensors can force a device off or on at any price.** An open door keeps a heat pump off, and a frost guard keeps a
  heater on.
- **A power sensor can tell whether a device is on,** when the device itself doesn't, such as a heat pump that is also
  used with its infrared remote.
- **You see why a device is off or on,** as each has a sensor that tells the reason.

It doesn't move consumption to the cheapest hours. It only keeps devices off when the price is at the limit or over it.

## Installation

### With the Marketplace

1. Open Settings › Marketplace, choose Add from link and paste `https://github.com/jesmak/price_limit_control`
2. Open Price limit control in the Marketplace and choose Install
3. Restart Home Assistant
4. Add the integration in Settings › Devices & services, and choose the price and the limit
5. Choose **Add device** on the integration's page for each device

### Manual

1. Download the source code from the latest release
2. Copy the `custom_components/price_limit_control` folder to your Home Assistant installation's
   `config/custom_components` folder
3. Restart Home Assistant
4. Add the integration in Settings › Devices & services, and choose the price and the limit
5. Choose **Add device** on the integration's page for each device

## Settings

### The price limit

These are common to all of its devices, and behind **Configure** afterwards.

| Name            | Type   | Description                                                                                          | Default    |
| --------------- | ------ | ---------------------------------------------------------------------------------------------------- | ---------- |
| Price           | entity | The sensor of the price                                                                              | required   |
| Price limit     | number | The devices are off when the average price is this or more, in the price sensor's own unit           | required   |
| Shortest period | number | How far ahead the average is counted, and how long a device stays off or on at least, 15–480 minutes | 60 minutes |

### A device

| Name             | Type     | Description                                                                            | Default          |
| ---------------- | -------- | -------------------------------------------------------------------------------------- | ---------------- |
| Name             | string   | Names the device and its entities                                                      | required         |
| Device           | entity   | A climate entity, a switch or a toggle helper                                          | required         |
| Own price limit  | number   | Used in place of the common limit                                                      | the common limit |
| Force off        | entities | Binary sensors and toggle helpers that keep the device off while any of them is on     |                  |
| Force on         | entities | Binary sensors and toggle helpers that keep the device on while any of them is on      |                  |
| Delay of forcing | number   | How long one of them must have been on, or off again, before it counts, 0–3600 seconds | 60 seconds       |
| Power sensor     | entity   | [Tells whether the device is on](#a-device-with-a-power-sensor) by what it draws       |                  |
| Off under        | number   | The device is off when it draws less than this, in the power sensor's own unit         |                  |
| On over          | number   | The device is on when it draws more than this                                          |                  |

The last two are required with a power sensor.

Anything that is neither a climate entity nor a switch, such as a water heater, can follow a toggle helper with an
automation of your own.

## How it works

- **The price is checked every minute,** ten seconds past.
- **A climate entity starts in the mode it was last on in.** One that hasn't been on yet starts in the mode Home Assistant
  picks for it, if it can be turned on without choosing one. One that only runs its fan is left alone.
- **Turning a device on by hand works at any price.** It then runs for at least the shortest period before the price can
  stop it.
- **Switching the price control on or off never starts a device.** When it is switched off while the price keeps the
  device off, the device is left for you to start. A device that is on stays on.
- **When the price isn't known,** nothing changes until it is.
- **A changed limit or period applies at once,** without waiting for the period under way to end.
- **A device that doesn't obey** is told again after 15 minutes. If it goes off or on as told within that time,
  even by hand, that counts as obeying.
- **A device that is removed from the integration** while it is off stays off.

### Forcing a device off or on

Forcing passes over the price, the shortest period and what the user has chosen.

- **Force off wins** when both are on.
- **Force on starts a device that its user turned off,** and turns it off again when it ends. Turning the device off by
  hand in the meantime doesn't last either, but the device stays off afterwards.
- **When forcing ends, the price decides at once.** The shortest period doesn't hold the device on or off then.
- **A sensor that is unavailable or unknown** is taken to be as it last was.
- **With the price control switched off,** forcing still works.

A limit of temperature or humidity becomes a sensor with Home Assistant's threshold helper, and a combination of several
conditions with its template helper.

### A device with a power sensor

Some devices never tell Home Assistant what they do. A heat pump behind an infrared transmitter is one, as its entity
shows only what was last sent, and nothing of what is done with the remote. With a power sensor, such as a smart plug's,
the power tells whether the device is on.

- **Turning the device on or off past Home Assistant** counts the same as doing it in Home Assistant. It is noticed once
  the power has been over or under its limit for five minutes without a break.
- **A command that didn't reach the device** shows in the power too, as it then never went past the limit. The command is
  given again, your own after about five minutes and the integration's after 15. A device that has only idled since it was
  started, and is then turned off with its remote, looks the same and is started once more.
- **Between the two limits** the device is taken to be as it last was, so that neither standby nor idling is mistaken for
  the other. Look at the history of the power for what the device draws when it is off, idle and running.
- **A device that draws as little when it is on as when it is off,** such as a heater whose own thermostat has cut it off,
  can't be told apart. Leave the power sensor out for it.
- **The device's own entity isn't changed.** It shows what it showed, though the device has been turned on or off past it.
- **The mode chosen with a remote isn't known.** When the price has stopped the device, it starts in the mode it was last
  on in from Home Assistant.
- **When the power can't be read,** the device is taken to be as it last was, or as its entity then changes.

## Entities

Each device has these.

| Entity           | Description                                                       |
| ---------------- | ----------------------------------------------------------------- |
| State of control | A sensor of why the device is off or on                           |
| Price control    | A switch that, when off, keeps the price from stopping the device |

The states of the sensor are these.

| State        | Meaning                                                      |
| ------------ | ------------------------------------------------------------ |
| `allowed`    | The device may run                                           |
| `user`       | The user turned the device off, and the price won't start it |
| `price`      | The price keeps the device off                               |
| `forced_off` | A sensor of Force off keeps the device off                   |
| `forced_on`  | A sensor of Force on keeps the device on                     |

Its attributes are `average_price`, the average price of the coming period, and `limit`, the limit it is compared with.

## Data

The price comes from a sensor you already have. The coming prices are read from its attributes when it has them in one
of these forms.

| Attributes                        | A row's fields      | For example                                                            |
| --------------------------------- | ------------------- | ---------------------------------------------------------------------- |
| `prices_today`, `prices_tomorrow` | `time` and `price`  | [Utility cost tracker](https://github.com/jesmak/utility_cost_tracker) |
| `raw_today`, `raw_tomorrow`       | `start` and `value` | The Nord Pool integration of the Marketplace                           |

With any other sensor the price now is used for the whole period. Home Assistant's own Nord Pool sensors are such, and a
template sensor can give their prices in the first form.

## Translating

The texts are in `custom_components/price_limit_control/translations/`, a file per language. To add a language, copy
`en.json`, name it by the language's code and translate the values. A translation needs every key that `en.json` has.

| Language | State      |
| -------- | ---------- |
| English  | Up to date |
| Finnish  | Up to date |

## Development

Requires Python 3.14.

```
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
.venv/bin/ruff check .
```

| Path                           | What it contains                                            |
| ------------------------------ | ----------------------------------------------------------- |
| `__init__.py`                  | Setup, and storing what is known of the devices             |
| `config_flow.py`               | Adding a price limit and its devices                        |
| `prices.py`                    | The average price of the coming period                      |
| `controller.py`                | When a device is stopped and started, and the reason for it |
| `force.py`                     | The sensors that force a device off or on                   |
| `device.py`                    | Commanding a climate entity or a switch, and its power      |
| `sensor.py`, `switch.py`       | The entities                                                |
| `translations/<language>.json` | Home Assistant UI texts                                     |

## Contributing

Pull requests are welcome. Open them against the `dev` branch, where the work for the next release is collected.
`main` holds the latest release and moves only when a new one is made, so this README always describes the released
version.

## Support

Hey dude! Help me out for a couple of :beers: or a :coffee:!

<a href="https://www.buymeacoffee.com/jesmak"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-black.png" height="40" alt="Buy me a coffee"></a>

## License

[MIT](LICENSE)

[releases-shield]: https://img.shields.io/github/release/jesmak/price_limit_control.svg?style=for-the-badge
[releases]: https://github.com/jesmak/price_limit_control/releases
[release-date-shield]: https://img.shields.io/github/release-date/jesmak/price_limit_control?style=for-the-badge
[downloads-shield]: https://img.shields.io/github/downloads/jesmak/price_limit_control/total.svg?style=for-the-badge
[marketplace-shield]: https://img.shields.io/badge/Marketplace-Custom-orange.svg?style=for-the-badge
[marketplace]: https://my.home-assistant.io/redirect/marketplace_repository/?owner=jesmak&repository=price_limit_control&category=integration
[license-shield]: https://img.shields.io/github/license/jesmak/price_limit_control.svg?style=for-the-badge
