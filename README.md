# <img src='https://raw.githubusercontent.com/emkay-voice/ovos-home-plugin-zigbee2mqtt/main/icon.png' card_color='#FFC135' width='50' height='50' style='vertical-align:bottom'/> ovos-home-plugin-zigbee2mqtt

[Zigbee2MQTT](https://www.zigbee2mqtt.io) as one brand of the one home for OpenVoiceOS, [ovos-PHAL-plugin-home](https://github.com/emkay-voice/ovos-PHAL-plugin-home): Zigbee lights, plugs, blinds, radiator valves, sensors and remotes – without the vendors' bridges – and the scenes of Zigbee2MQTT's groups.

Made for [Emkay](https://emkay.ai), and works on any OVOS with the home plugin.

**All in the house.** The MQTT broker Zigbee2MQTT already uses, in your house. The brand follows the devices' messages as they come.

## Connecting

On the control panel's page **Home**, in the form **Connect a brand**: choose Zigbee2MQTT and fill in the broker's address (`192.168.1.5`, or `192.168.1.5:1884` for another port), and its user and password if it has one. They are then kept in the house, not in `mycroft.conf`.

If Zigbee2MQTT doesn't use the topic `zigbee2mqtt`, set `base_topic`, below.

## Without the control panel

The settings are in `~/.config/mycroft/mycroft.conf`, under `PHAL` → `ovos-PHAL-plugin-home` → `brands` → `zigbee2mqtt`:

| Setting | Default | What it does |
|---|---|---|
| `host` | not set | The MQTT broker's address |
| `port` | `1883` | The broker's port |
| `username` | not set | If the broker wants one |
| `password` | not set | And its password |
| `base_topic` | `"zigbee2mqtt"` | The topic Zigbee2MQTT uses |
| `wait` | `10` | Seconds to wait for the list of devices when it connects |
| `enabled` | `true` | The brand itself. `false` turns it off |

For example, a broker with a login:

```json
{
  "PHAL": {
    "ovos-PHAL-plugin-home": {
      "brands": {
        "zigbee2mqtt": {
          "host": "192.168.1.5",
          "username": "emkay",
          "password": "YOUR-PASSWORD"
        }
      }
    }
  }
}
```

If `mycroft.conf` already has a `PHAL` part, put this inside it. Restart OpenVoiceOS afterwards.

What is in the file wins over what was filled in on the page.

## Rooms

Zigbee2MQTT's own way to structure names is a slash: a device called `Stue/Loftlampe` is *Loftlampe* in the room *Stue*, merged with other brands' rooms of the same name. Devices without a slash get their room on the page **Home**.

## What comes along

What each device *exposes*:

| Zigbee2MQTT | The home |
|---|---|
| light | on/off, brightness, warmth (mired ↔ Kelvin) and colour |
| switch, plug | on/off (a plug or socket is an outlet) |
| cover | position |
| climate (radiator valves) | temperature, the temperature to heat to, heat/auto/off |
| fan | on/off |
| temperature, humidity, illuminance, CO2, PM2.5, power, energy, battery | readings |
| soil_moisture (a soil sensor) | a plant, with its soil |
| contact, occupancy, water leak, smoke | open/closed, movement, leak, smoke – with events |
| action (remotes, buttons) | button pressed: press, double, long, released – `brightness_up_hold` is the button *brightness_up*, held |
| scenes of groups | scenes |
| availability | when a device goes away and comes back |

For a device with more than one light or switch (a 2-gang switch), the first comes along.

**Never:** locks, and covers whose description says garage door or gate – opening the house by voice is left to Zigbee2MQTT itself.

## Tested

Against a real Mosquitto broker with a stand-in for Zigbee2MQTT that publishes its device list and does what `/set` says: connecting from the page, the home, lights, blinds, changes coming back, and group scenes. The tests run on device lists shaped as Zigbee2MQTT 2.x publishes them. Reports from real Zigbee networks are very welcome in the issues.

## Questions and ideas

Ask, share an idea or show what you made in [Smart home](https://github.com/orgs/emkay-voice/discussions/categories/smart-home) in Emkay's discussions – reading needs no account. Something that doesn't work goes in this repo's [issues](https://github.com/emkay-voice/ovos-home-plugin-zigbee2mqtt/issues).

## License

Apache-2.0. Made by [emkay-voice](https://github.com/emkay-voice), maintained by Andreas Lorensen.

The Zigbee2MQTT logo belongs to the Zigbee2MQTT project. It is shown only to say what this plugin works with, taken from [zigbee2mqtt.io](https://github.com/Koenkk/zigbee2mqtt.io); this plugin is not made or endorsed by them.
