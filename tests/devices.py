"""bridge/devices and bridge/groups as Zigbee2MQTT 2.x publishes them (shortened to what matters)."""


def light_expose(color=True):
    features = [
        {"type": "binary", "name": "state", "property": "state", "access": 7, "value_on": "ON", "value_off": "OFF"},
        {"type": "numeric", "name": "brightness", "property": "brightness", "access": 7, "value_min": 0, "value_max": 254},
        {"type": "numeric", "name": "color_temp", "property": "color_temp", "access": 7, "unit": "mired",
         "value_min": 250, "value_max": 454},
    ]
    if color:
        features.append({"type": "composite", "name": "color_xy", "property": "color", "access": 7,
                         "features": [{"type": "numeric", "name": "x", "property": "x"},
                                      {"type": "numeric", "name": "y", "property": "y"}]})
    return {"type": "light", "features": features}


def numeric(name, unit=""):
    return {"type": "numeric", "name": name, "property": name, "access": 5, "unit": unit}


DEVICES = [
    {"ieee_address": "0x00124b0000000000", "type": "Coordinator", "friendly_name": "Coordinator"},
    {"ieee_address": "0x000b57fffe000001", "type": "Router", "friendly_name": "Stue/Loftlampe", "supported": True,
     "disabled": False, "definition": {"vendor": "IKEA", "model": "LED2109G6", "description": "TRADFRI bulb E26/E27, color/white spectrum",
                                       "exposes": [light_expose(), numeric("linkquality")]}},
    {"ieee_address": "0x000b57fffe000002", "type": "Router", "friendly_name": "Køkken/kaffemaskine", "supported": True,
     "definition": {"vendor": "IKEA", "model": "E1603", "description": "TRADFRI control outlet",
                    "exposes": [{"type": "switch", "features": [
                        {"type": "binary", "name": "state", "property": "state", "access": 7,
                         "value_on": "ON", "value_off": "OFF"}]}, numeric("power", "W")]}},
    {"ieee_address": "0x00158d0000000003", "type": "EndDevice", "friendly_name": "Køkken/Vindue", "supported": True,
     "definition": {"vendor": "Aqara", "model": "MCCGQ11LM", "description": "Door and window sensor",
                    "exposes": [numeric("battery", "%"),
                                {"type": "binary", "name": "contact", "property": "contact", "access": 1,
                                 "value_on": False, "value_off": True}]}},
    {"ieee_address": "0x000b57fffe000004", "type": "EndDevice", "friendly_name": "remote_stue", "supported": True,
     "definition": {"vendor": "IKEA", "model": "E1810", "description": "TRADFRI remote control",
                    "exposes": [numeric("battery", "%"),
                                {"type": "enum", "name": "action", "property": "action", "access": 1,
                                 "values": ["toggle", "brightness_up_click", "brightness_up_hold", "brightness_up_release"]}]}},
    {"ieee_address": "0xa4c1380000000005", "type": "EndDevice", "friendly_name": "Stue/Radiator", "supported": True,
     "definition": {"vendor": "Tuya", "model": "TS0601_thermostat", "description": "Radiator valve with thermostat",
                    "exposes": [{"type": "climate", "features": [
                        {"type": "numeric", "name": "local_temperature", "property": "local_temperature", "access": 5},
                        {"type": "numeric", "name": "current_heating_setpoint", "property": "current_heating_setpoint",
                         "access": 7, "value_min": 5, "value_max": 35, "value_step": 0.5},
                        {"type": "enum", "name": "system_mode", "property": "system_mode", "access": 7,
                         "values": ["heat", "auto", "off"]}]}, numeric("battery", "%")]}},
    {"ieee_address": "0x0017880000000006", "type": "EndDevice", "friendly_name": "Stue/Rullegardin", "supported": True,
     "definition": {"vendor": "IKEA", "model": "E1757", "description": "FYRTUR roller blind",
                    "exposes": [{"type": "cover", "features": [
                        {"type": "enum", "name": "state", "property": "state", "values": ["OPEN", "CLOSE", "STOP"]},
                        {"type": "numeric", "name": "position", "property": "position", "access": 7,
                         "value_min": 0, "value_max": 100}]}]}},
    {"ieee_address": "0x0000000000000007", "type": "Router", "friendly_name": "Hoveddør", "supported": True,
     "definition": {"vendor": "Yale", "model": "YRD226", "description": "Assure lock",
                    "exposes": [{"type": "lock", "features": [
                        {"type": "binary", "name": "state", "property": "state", "value_on": "LOCK", "value_off": "UNLOCK"}]}]}},
    {"ieee_address": "0x0000000000000008", "type": "Router", "friendly_name": "Garageport", "supported": True,
     "definition": {"vendor": "Tuya", "model": "TS0601_garage", "description": "Garage door opener",
                    "exposes": [{"type": "cover", "features": [
                        {"type": "numeric", "name": "position", "property": "position", "access": 7}]}]}},
]

GROUPS = [{"id": 1, "friendly_name": "Stue", "members": [{"ieee_address": "0x000b57fffe000001", "endpoint": 1}],
           "scenes": [{"id": 3, "name": "Aftenhygge"}]}]
