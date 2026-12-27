"""Zigbee2MQTT as a brand: its MQTT messages, through the real manager."""
import asyncio
import json
import threading
import time

import pytest
from ovos_bus_client.message import Message

from devices import DEVICES, GROUPS
from ovos_home_plugin_zigbee2mqtt import (Zigbee2MQTTBrand, broker_address, build_home, button_action,
                                          payload_for, split_name)
from ovos_phal_plugin_home import BrandStorage, HomePlugin


class FakeBroker:
    """A broker with Zigbee2MQTT's retained device list on it."""

    def __init__(self, config):
        self.config = config
        self.published = []
        self.queue = None

    async def connect(self):
        self.queue = asyncio.Queue()

    async def subscribe(self, topic):
        assert topic == "zigbee2mqtt/#"
        self.queue.put_nowait(("zigbee2mqtt/bridge/groups", json.dumps(GROUPS).encode()))
        self.queue.put_nowait(("zigbee2mqtt/Stue/Loftlampe", b'{"state":"ON","brightness":127,"color_temp":370,'
                                                             b'"color":{"x":0.4596,"y":0.4105},"linkquality":80}'))
        self.queue.put_nowait(("zigbee2mqtt/bridge/devices", json.dumps(DEVICES).encode()))

    async def messages(self):
        while True:
            yield await self.queue.get()

    async def publish(self, topic, payload):
        self.published.append((topic, payload))

    async def close(self):
        pass


class Bus:
    def __init__(self):
        self.handlers, self.emitted, self.lock = {}, [], threading.Lock()

    def on(self, t, h):
        self.handlers.setdefault(t, []).append(h)

    def once(self, t, h):
        self.on(t, h)

    def remove(self, t, h):
        pass

    def emit(self, m):
        json.dumps(m.data)
        with self.lock:
            self.emitted.append(m)
        for h in list(self.handlers.get(m.msg_type, [])):
            h(m)

    def last(self, t):
        with self.lock:
            return next((m for m in reversed(self.emitted) if m.msg_type == t), None)


def ask(bus, t, data=None):
    bus.emit(Message(t, data or {}))
    return bus.last(t + ".response").data


def wait(check, seconds=3):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.02)
    return check()


@pytest.fixture
def home(tmp_path):
    bus = Bus()
    storage = BrandStorage(tmp_path, "zigbee2mqtt")
    storage.set("host", "192.168.1.5")
    brand = Zigbee2MQTTBrand({}, storage, broker_factory=FakeBroker)
    p = HomePlugin(bus=bus, config={"data_dir": str(tmp_path)}, brands={"zigbee2mqtt": brand})
    assert wait(lambda: p.status.get("zigbee2mqtt") == "ok")
    yield bus, brand, p
    p.shutdown()


def send(p, brand, topic, payload):
    p.loop.call_soon_threadsafe(brand.broker.queue.put_nowait, (f"zigbee2mqtt/{topic}", json.dumps(payload).encode()))


def test_names_and_buttons():
    assert split_name("Stue/Loftlampe") == ("Stue", "Loftlampe")
    assert split_name("Hus/Stue/Loftlampe") == ("Stue", "Loftlampe")
    assert split_name("remote_stue") == (None, "remote stue")
    assert button_action("brightness_up_hold") == ("brightness_up", "long")
    assert button_action("single") == ("1", "press") and button_action("toggle") == ("toggle", "press")
    assert button_action("arrow_left_double") == ("arrow_left", "double")


def test_the_broker_as_typed(tmp_path):
    assert broker_address("192.168.1.5") == ("192.168.1.5", 1883)
    assert broker_address("mqtt://broker.local:1884/") == ("broker.local", 1884)
    storage = BrandStorage(tmp_path, "zigbee2mqtt")
    brand = Zigbee2MQTTBrand({}, storage)
    assert not brand.paired
    storage.save({"host": "broker:1884", "username": "z2m", "password": "hemmelig"})
    assert brand.paired and brand.hosts == ["broker"]
    assert brand.broker_config() == {"host": "broker:1884", "port": None, "username": "z2m", "password": "hemmelig"}


def test_what_devices_expose():
    home, known = build_home(DEVICES, GROUPS)
    d = {x.name: x for x in home.devices}
    # the coordinator, the lock and the garage door are left out
    assert set(d) == {"Loftlampe", "kaffemaskine", "Vindue", "remote stue", "Radiator", "Rullegardin"}
    assert d["Loftlampe"].kind == "light" and d["Loftlampe"].room == "stue"
    assert d["Loftlampe"].capabilities["color_temp"] == {"min": 2203, "max": 4000}
    assert set(d["Loftlampe"].capabilities) == {"on_off", "brightness", "color_temp", "color"}
    assert d["kaffemaskine"].kind == "outlet" and set(d["kaffemaskine"].capabilities) == {"on_off", "power"}
    assert set(d["Vindue"].capabilities) == {"battery", "contact"} and d["Vindue"].kind == "sensor"
    assert d["remote stue"].kind == "button" and d["remote stue"].room is None
    assert d["Radiator"].capabilities["heating"] == {"modes": ["heat", "auto", "off"]}
    assert d["Rullegardin"].kind == "blind"
    assert {r.name for r in home.rooms} == {"Stue", "Køkken"}
    assert [(s.id, s.name, s.room) for s in home.scenes] == [("1:3", "Aftenhygge", "stue")]


def test_payloads():
    _, known = build_home(DEVICES, GROUPS)
    lamp = known["0x000b57fffe000001"]
    assert payload_for(lamp, {"on": True, "brightness": 50}, 400) == {"state": "ON", "brightness": 127, "transition": 0.4}
    assert payload_for(lamp, {"on": False}, None) == {"state": "OFF"}
    assert payload_for(lamp, {"color_temp": 2700}, None) == {"color_temp": 370}
    assert payload_for(lamp, {"color": {"h": 0, "s": 100}}, None) == {"color": {"hue": 0, "saturation": 100}}
    rad = known["0xa4c1380000000005"]
    assert payload_for(rad, {"target_temperature": 21.5, "heating": "heat"}, None) == {
        "current_heating_setpoint": 21.5, "system_mode": "heat"}


def test_through_the_manager(home):
    bus, brand, p = home
    got = ask(bus, "ovos.home.get")
    d = {x["name"]: x for x in got["devices"]}
    lamp = d["Loftlampe"]
    # its state came before the device list, and isn't lost
    assert lamp["id"] == "zigbee2mqtt:0x000b57fffe000001" and lamp["room"] == "home:stue"
    assert lamp["state"]["on"] is True and lamp["state"]["brightness"] == 50 and lamp["state"]["color_temp"] == 2703
    assert 25 <= lamp["state"]["color"]["h"] <= 45
    # the state of what can be set is asked for
    assert ("zigbee2mqtt/Stue/Rullegardin/get", {"position": ""}) in brand.broker.published
    r = ask(bus, "ovos.home.set", {"target": {"devices": [lamp["id"]]}, "set": {"brightness": 100}})
    assert r["ok"] and brand.broker.published[-1] == ("zigbee2mqtt/Stue/Loftlampe/set", {"state": "ON", "brightness": 254})
    assert ask(bus, "ovos.home.scene.activate", {"id": "zigbee2mqtt:1:3"})["ok"]
    assert brand.broker.published[-1] == ("zigbee2mqtt/Stue/set", {"scene_recall": 3})


def test_events(home):
    bus, brand, p = home
    ask(bus, "ovos.home.get")
    send(p, brand, "Køkken/Vindue", {"contact": True, "battery": 90})
    assert wait(lambda: ask(bus, "ovos.home.device.get", {"id": "zigbee2mqtt:0x00158d0000000003"})["device"]
                ["state"].get("open") is False)
    send(p, brand, "Køkken/Vindue", {"contact": False, "battery": 9})
    assert wait(lambda: bus.last("ovos.home.event") and bus.last("ovos.home.event").data["type"] == "battery.low")
    types = [m.data["type"] for m in bus.emitted if m.msg_type == "ovos.home.event"]
    assert types == ["contact.opened", "battery.low"]
    send(p, brand, "remote_stue", {"action": "brightness_up_hold", "battery": 80})
    assert wait(lambda: bus.last("ovos.home.event").data["type"] == "button.pressed")
    assert bus.last("ovos.home.event").data["data"] == {"button": "brightness_up", "action": "long"}
    send(p, brand, "Stue/Loftlampe/availability", {"state": "offline"})
    assert wait(lambda: bus.last("ovos.home.event").data["type"] == "device.unavailable")


def test_a_soil_sensor_is_a_plant():
    from devices import numeric
    soil = {"ieee_address": "0xa4c138000000soil", "type": "EndDevice", "friendly_name": "Stue/Monstera", "supported": True,
            "definition": {"vendor": "TuYa", "model": "TS0601_soil", "description": "Soil sensor",
                           "exposes": [numeric("soil_moisture", "%"), numeric("temperature", "°C"), numeric("battery", "%")]}}
    home, _ = build_home(DEVICES + [soil], GROUPS)
    plant = next(x for x in home.devices if x.name == "Monstera")
    assert plant.kind == "plant" and {"soil_moisture", "temperature", "battery"} <= set(plant.capabilities)


def test_the_real_client_takes_what_the_brand_gives_it():
    """Made, but not connected: the other tests have a broker of their own, so a new aiomqtt
    that wants its settings another way (3.0 does) wouldn't be noticed."""
    from ovos_home_plugin_zigbee2mqtt import Broker

    async def go():
        broker = Broker({"host": "127.0.0.1:1", "username": "u", "password": "p"})
        with pytest.raises(Exception) as e:
            await broker.connect()
        return e.value
    import aiomqtt
    assert isinstance(asyncio.run(go()), aiomqtt.MqttError)      # nobody there, and not a TypeError
