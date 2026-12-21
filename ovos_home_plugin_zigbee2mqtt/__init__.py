"""ovos-home-plugin-zigbee2mqtt: Zigbee2MQTT as one brand of the home.

Zigbee2MQTT's devices become part of the one home (ovos-PHAL-plugin-home),
read from what each device *exposes*: lights, plugs and switches, blinds,
radiator thermostats, sensors and buttons. A friendly name with a slash –
``Stue/Loftlampe`` – puts the device in a room (Zigbee2MQTT's own way of
structuring names), and the scenes of Zigbee2MQTT's groups become scenes.

It talks to the MQTT broker Zigbee2MQTT already uses, in the house, and
follows the devices' messages as they come. The broker's address, user and
password go in the form "Connect a brand" on the control panel's page Home.

Locks and garage doors are never part of the home.
"""
from __future__ import annotations

import asyncio
import colorsys
import json
from typing import Any, AsyncIterator, Callable, Optional

from ovos_phal_plugin_home import BrandError, BrandHome, Device, HomeBrand, Result, Room, Scene
from ovos_utils.log import LOG

#: numeric exposes -> the contract's state field
NUMERIC = {"temperature": "temperature", "humidity": "humidity", "battery": "battery", "power": "power",
           "energy": "energy", "illuminance_lux": "illuminance", "illuminance": "illuminance", "co2": "co2",
           "pm25": "pm25", "voc": "voc", "soil_moisture": "soil_moisture"}
#: binary exposes -> (state field, capability)
BINARY = {"contact": ("open", "contact"), "occupancy": ("motion", "motion"), "presence": ("motion", "motion"),
          "water_leak": ("leak", "leak"), "smoke": ("smoke", "smoke")}
#: state field of a binary sensor -> its events (true, false)
BINARY_EVENTS = {"open": ("contact.opened", "contact.closed"),
                 "motion": ("motion.detected", "motion.cleared"),
                 "leak": ("leak.detected", "leak.cleared"),
                 "smoke": ("smoke.detected", "smoke.cleared")}
#: words in a device's description that make a cover something that opens the house
UNSAFE = ("garage", "gate", "door lock")
HEATING = {"heat": "heat", "off": "off", "auto": "auto"}


def _gamma(c: float) -> float:
    return 1.055 * c ** (1 / 2.4) - 0.055 if c > 0.0031308 else 12.92 * c


def xy_to_hs(x: float, y: float) -> dict:
    if not y:
        return {"h": 0, "s": 0}
    X, Z = x / y, (1 - x - y) / y
    r = X * 3.2406 - 1.5372 - Z * 0.4986
    g = -X * 0.9689 + 1.8758 + Z * 0.0415
    b = X * 0.0557 - 0.2040 + Z * 1.0570
    m = max(r, g, b, 1e-9)
    r, g, b = (_gamma(max(0.0, c / m)) for c in (r, g, b))
    h, s, _ = colorsys.rgb_to_hsv(min(r, 1), min(g, 1), min(b, 1))
    return {"h": round(h * 360), "s": round(s * 100)}


def button_action(action: str) -> tuple[str, str]:
    """Zigbee2MQTT's action ('brightness_up_hold', 'single', 'on') -> (button, action)."""
    for suffix, what in (("_double", "double"), ("double", "double"), ("_hold", "long"), ("hold", "long"),
                         ("_long", "long"), ("long", "long"), ("_release", "release"), ("release", "release"),
                         ("_click", "press"), ("_press", "press"), ("_single", "press"), ("single", "press")):
        if action.endswith(suffix):
            button = action[: -len(suffix)].rstrip("_")
            return button or "1", what
    return action or "1", "press"


# ---- what a device exposes -> the contract (pure, tested on their own) --------

def _features(expose: dict) -> dict[str, dict]:
    return {f.get("name"): f for f in expose.get("features") or []}


def read_device(dev: dict) -> Optional[dict]:
    """How one device of bridge/devices fits the home, or None.

    {"kind", "capabilities", "props": {property: (field, how)}, "set": {field: property}}
    """
    if dev.get("type") == "Coordinator" or dev.get("disabled") or not dev.get("definition"):
        return None
    desc = " ".join(str((dev.get("definition") or {}).get(k) or "") for k in ("description", "model")).lower()
    exposes = dev["definition"].get("exposes") or []
    kind, caps, props, sets = None, {}, {}, {}
    for e in exposes:
        etype = e.get("type")
        if etype == "lock":
            return None
        if etype in ("light", "switch", "fan") and kind is None:
            f = _features(e)
            if "state" in f:
                prop = f["state"].get("property", "state")
                props[prop] = ("on", {"on": f["state"].get("value_on", "ON")})
                sets["on"] = prop
                caps["on_off"] = {}
            if etype == "light":
                if "brightness" in f:
                    props[f["brightness"]["property"]] = ("brightness", {"max": f["brightness"].get("value_max", 254)})
                    sets["brightness"] = f["brightness"]["property"]
                    caps["brightness"] = {}
                if "color_temp" in f:
                    ct = f["color_temp"]
                    caps["color_temp"] = {"min": round(1e6 / (ct.get("value_max") or 500)),
                                          "max": round(1e6 / (ct.get("value_min") or 153))}
                    props[ct["property"]] = ("color_temp", {})
                    sets["color_temp"] = ct["property"]
                if "color_hs" in f or "color_xy" in f:
                    caps["color"] = {}
                    props["color"] = ("color", {})
                    sets["color"] = "color"
            kind = {"light": "light", "fan": "fan"}.get(etype) or (
                "outlet" if any(w in desc for w in ("plug", "socket", "outlet")) else "switch")
        elif etype == "cover" and kind is None:
            if any(w in desc for w in UNSAFE):
                return None
            f = _features(e)
            if "position" in f:
                props[f["position"]["property"]] = ("position", {})
                sets["position"] = f["position"]["property"]
                caps["position"] = {}
                kind = "blind"
        elif etype == "climate" and kind is None:
            f = _features(e)
            if "local_temperature" in f:
                props[f["local_temperature"]["property"]] = ("temperature", {})
                caps["temperature"] = {}
            sp = f.get("occupied_heating_setpoint") or f.get("current_heating_setpoint")
            if sp:
                props[sp["property"]] = ("target_temperature", {})
                sets["target_temperature"] = sp["property"]
                caps["target_temperature"] = {"min": sp.get("value_min", 5), "max": sp.get("value_max", 30),
                                              "step": sp.get("value_step", 0.5)}
            if "system_mode" in f:
                modes = [HEATING[v] for v in f["system_mode"].get("values") or [] if v in HEATING]
                if modes:
                    props[f["system_mode"]["property"]] = ("heating", {})
                    sets["heating"] = f["system_mode"]["property"]
                    caps["heating"] = {"modes": modes}
            kind = "climate"
        elif etype == "numeric" and e.get("name") in NUMERIC and e.get("property") not in props:
            field = NUMERIC[e["name"]]
            props[e["property"]] = (field, {})
            caps[field] = {}
        elif etype == "binary" and e.get("name") in BINARY:
            field, cap = BINARY[e["name"]]
            props[e["property"]] = (field, {"true": e.get("value_on", True)})
            caps[cap] = {}
        elif etype == "enum" and e.get("name") == "action":
            caps["button"] = {}
            props[e.get("property", "action")] = ("button", {})
    if not caps:
        return None
    if kind is None:
        kind = "button" if caps.keys() == {"button"} or caps.keys() == {"button", "battery"} else \
            "plant" if "soil_moisture" in caps else "sensor"           # a soil sensor stands in a pot
    return {"kind": kind, "capabilities": caps, "props": props, "set": sets}


def state_from(props: dict[str, tuple[str, dict]], payload: dict) -> dict:
    """The contract's state fields in one state message of a device."""
    out: dict[str, Any] = {}
    for prop, value in payload.items():
        if prop not in props:
            continue
        field, how = props[prop]
        if field == "button" or value is None:
            continue
        if field == "on":
            out["on"] = value == how["on"]
        elif field == "brightness":
            out["brightness"] = max(0, min(100, round(float(value) / how.get("max", 254) * 100)))
        elif field == "color_temp":
            if value:
                out["color_temp"] = round(1e6 / float(value))
        elif field == "color":
            if isinstance(value, dict):
                if value.get("hue") is not None and value.get("saturation") is not None:
                    out["color"] = {"h": round(value["hue"]), "s": round(value["saturation"])}
                elif value.get("x") is not None and value.get("y") is not None:
                    out["color"] = xy_to_hs(value["x"], value["y"])
        elif field == "heating":
            if value in HEATING:
                out["heating"] = HEATING[value]
        elif "true" in how:
            out[field] = value == how["true"]    # value_on is the alarm side: open, moving, wet, smoke
        elif isinstance(value, (int, float)):
            out[field] = int(round(value)) if field in ("battery", "position") else round(float(value), 2)
    return out


def split_name(friendly: str) -> tuple[Optional[str], str]:
    """'Stue/Loftlampe' -> ('Stue', 'Loftlampe'); 'loft_lamp' -> (None, 'loft lamp')."""
    room, _, name = friendly.rpartition("/")
    room = room.split("/")[-1].strip() if room else None
    return room or None, name.replace("_", " ").strip() or friendly


def payload_for(dev: dict, values: dict, transition_ms: Optional[int]) -> dict:
    """The /set message for the contract's absolute values on one device."""
    sets, props = dev["set"], dev["props"]
    out: dict[str, Any] = {}
    if values.get("on") is False:
        out[sets["on"]] = "OFF"
    else:
        if values.get("on") and "on" in sets:
            out[sets["on"]] = "ON"
        if "brightness" in values and "brightness" in sets:
            prop = sets["brightness"]
            out[prop] = round(values["brightness"] / 100 * props[prop][1].get("max", 254))
        if "color_temp" in values and "color_temp" in sets:
            out[sets["color_temp"]] = round(1e6 / values["color_temp"])
        if "color" in values and "color" in sets:
            out["color"] = {"hue": values["color"]["h"], "saturation": values["color"]["s"]}
        for field in ("position", "target_temperature", "heating"):
            if field in values and field in sets:
                out[sets[field]] = values[field]
    if transition_ms and dev["kind"] == "light":
        out["transition"] = round(transition_ms / 1000, 2)
    return out


def build_home(devices: list[dict], groups: list[dict]):
    """(home, known): the home Zigbee2MQTT's devices make, and ieee address -> read_device()."""
    rooms: dict[str, Room] = {}
    out, known = [], {}
    for d in devices or []:
        got = read_device(d)
        if not got:
            continue
        ieee, friendly = d["ieee_address"], d.get("friendly_name") or d["ieee_address"]
        room, name = split_name(friendly)
        if room:
            rooms.setdefault(room.lower(), Room(room.lower(), room))
        got["friendly"] = friendly
        known[ieee] = got
        out.append(Device(ieee, name, got["kind"], got["capabilities"], {}, room.lower() if room else None))
    scenes = []
    for g in groups or []:
        room, _ = split_name(g.get("friendly_name") or "")
        gname = (g.get("friendly_name") or "").split("/")[-1]
        rid = (room or gname).lower()
        for s in g.get("scenes") or []:
            scenes.append(Scene(f"{g['id']}:{s['id']}", s.get("name") or f"{gname} {s['id']}",
                                rid if rid in rooms else None))
    return BrandHome(list(rooms.values()), out, scenes), known


# ---- talking to the broker ----------------------------------------------------

def broker_address(text: str) -> tuple[str, int]:
    """'192.168.1.5', 'mqtt://broker:1884', 'broker:1883' -> (host, port)."""
    text = (text or "").strip().rstrip("/")
    if "://" in text:
        text = text.split("://", 1)[1]
    host, _, port = text.rpartition(":") if text.count(":") == 1 else (text, "", "")
    try:
        return host, int(port) if port else 1883
    except ValueError:
        return text, 1883


class Broker:
    """The MQTT broker, through aiomqtt."""

    def __init__(self, config: dict):
        self.config = config
        self._client = None

    async def connect(self) -> None:
        import aiomqtt
        host, port = broker_address(self.config.get("host", ""))
        self._client = aiomqtt.Client(host, int(self.config.get("port") or port),
                                      username=self.config.get("username") or None,
                                      password=self.config.get("password") or None)
        await self._client.__aenter__()

    async def subscribe(self, topic: str) -> None:
        await self._client.subscribe(topic)

    async def messages(self) -> AsyncIterator[tuple[str, bytes]]:
        async for m in self._client.messages:
            yield str(m.topic), m.payload

    async def publish(self, topic: str, payload: dict) -> None:
        await self._client.publish(topic, json.dumps(payload))

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.__aexit__(None, None, None)
            except Exception:  # noqa: BLE001 - already gone
                pass
            self._client = None


class Zigbee2MQTTBrand(HomeBrand):
    name = "zigbee2mqtt"
    display_name = "Zigbee2MQTT"
    settings = {"address": "host", "user": "username", "key": "password"}

    def __init__(self, config: Optional[dict] = None, storage=None,
                 broker_factory: Optional[Callable[[dict], Any]] = None):
        super().__init__(config, storage)
        self.base = (self.config.get("base_topic") or "zigbee2mqtt").rstrip("/")
        self._factory = broker_factory or Broker
        self.broker = None
        self.devices_raw: Optional[list] = None
        self.groups_raw: list = []
        self.home = BrandHome()
        self.known: dict[str, dict] = {}          # ieee -> read_device()
        self.by_friendly: dict[str, str] = {}     # friendly name -> ieee
        self.pending: dict[str, dict] = {}        # state that came before the device list
        self._reader: Optional[asyncio.Task] = None
        self._have_devices: Optional[asyncio.Event] = None

    @property
    def paired(self) -> bool:
        return bool(self.setting("host"))

    @property
    def hosts(self) -> list[str]:
        return [broker_address(self.setting("host"))[0]] if self.paired else []

    def broker_config(self) -> dict:
        return {"host": self.setting("host"), "port": self.config.get("port"),
                "username": self.setting("username"), "password": self.setting("password")}

    async def start(self) -> None:
        if not self.paired:
            return
        self._have_devices = asyncio.Event()
        self.broker = self._factory(self.broker_config())
        await self.broker.connect()
        await self.broker.subscribe(f"{self.base}/#")
        self._reader = asyncio.get_running_loop().create_task(self._read())
        try:
            await asyncio.wait_for(self._have_devices.wait(), float(self.config.get("wait", 10)))
        except asyncio.TimeoutError:
            raise BrandError("unavailable", f"no device list on {self.base}/bridge/devices – is Zigbee2MQTT running?")

    async def stop(self) -> None:
        if self._reader:
            self._reader.cancel()
            self._reader = None
        if self.broker is not None:
            await self.broker.close()
            self.broker = None

    async def _read(self) -> None:
        delay = 5
        while True:
            try:
                async for topic, payload in self.broker.messages():
                    delay = 5
                    self.on_message(topic, payload)
            except asyncio.CancelledError:
                return
            except Exception as e:  # noqa: BLE001
                LOG.info(f"zigbee2mqtt brand: lost the broker: {e}")
            for dev in self.home.devices:
                self.update(dev.id, available=False)
            while True:
                await asyncio.sleep(delay)
                try:
                    await self.broker.close()
                    await self.broker.connect()
                    await self.broker.subscribe(f"{self.base}/#")
                    break
                except Exception as e:  # noqa: BLE001
                    LOG.info(f"zigbee2mqtt brand: still no broker: {e}")
                    delay = min(delay * 2, 300)

    # ---- messages ---------------------------------------------------------------

    def on_message(self, topic: str, payload: bytes) -> None:
        if not topic.startswith(self.base + "/"):
            return
        sub = topic[len(self.base) + 1:]
        try:
            data = json.loads(payload) if payload else None
        except ValueError:
            data = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else payload
        if sub == "bridge/devices":
            self.devices_raw = data or []
            if self._have_devices and not self._have_devices.is_set():
                self._have_devices.set()
            else:
                self.home_changed()
            return
        if sub == "bridge/groups":
            self.groups_raw = data or []
            if self._have_devices and self._have_devices.is_set():
                self.home_changed()
            return
        if sub == "bridge/state":
            online = (data.get("state") if isinstance(data, dict) else data) == "online"
            if not online:
                for dev in self.home.devices:
                    self.update(dev.id, available=False)
            return
        if sub.startswith("bridge/"):
            return
        if sub.endswith("/availability"):
            friendly = sub[: -len("/availability")]
            ieee = self.by_friendly.get(friendly)
            if ieee:
                state = data.get("state") if isinstance(data, dict) else data
                self._availability(ieee, state == "online")
            return
        if sub.endswith(("/set", "/get")) or not isinstance(data, dict):
            return
        ieee = self.by_friendly.get(sub)
        if ieee is None:
            self.pending[sub] = {**self.pending.get(sub, {}), **data}
            return
        self._state(ieee, data)

    def _device(self, did: str) -> Optional[Device]:
        return next((d for d in self.home.devices if d.id == did), None)

    def _availability(self, ieee: str, online: bool) -> None:
        dev = self._device(ieee)
        if dev is None or dev.available == online:
            return
        dev.available = online
        self.update(ieee, available=online)
        self.event("device.available" if online else "device.unavailable", ieee)

    def _state(self, ieee: str, data: dict) -> None:
        dev, info = self._device(ieee), self.known.get(ieee)
        if dev is None or info is None:
            return
        new = state_from(info["props"], data)
        changed = {k: v for k, v in new.items() if dev.state.get(k) != v}
        before = dict(dev.state)
        if changed:
            dev.state.update(changed)
            self.update(ieee, changed)
        for field, events in BINARY_EVENTS.items():
            if field in changed and field in before:
                self.event(events[0] if changed[field] else events[1], ieee)
        if "battery" in changed:
            v, was = changed["battery"], before.get("battery")
            if v <= 10 and (was is None or was > 10):
                self.event("battery.low", ieee, {"battery": v})
        action = data.get("action")
        if action and "button" in info["capabilities"]:
            button, what = button_action(str(action))
            self.event("button.pressed", ieee, {"button": button, "action": what})

    # ---- the home -------------------------------------------------------------

    async def get_home(self) -> BrandHome:
        if self.devices_raw is None:
            raise BrandError("unavailable", "no device list from Zigbee2MQTT yet")
        old = {d.id: d for d in self.home.devices}
        self.home, self.known = build_home(self.devices_raw, self.groups_raw)
        self.by_friendly = {info["friendly"]: ieee for ieee, info in self.known.items()}
        for dev in self.home.devices:
            if dev.id in old:                     # keep what we already know across a rebuild
                dev.state, dev.available = old[dev.id].state, old[dev.id].available
            friendly = self.known[dev.id]["friendly"]
            if friendly in self.pending:
                dev.state.update(state_from(self.known[dev.id]["props"], self.pending.pop(friendly)))
        # ask for the state of what can be set; sensors tell when they report
        for ieee, info in self.known.items():
            ask = {prop: "" for prop in info["set"].values() if prop != "color"}
            if ask and ieee not in old:
                try:
                    await self.broker.publish(f"{self.base}/{info['friendly']}/get", ask)
                except Exception:  # noqa: BLE001 - it comes when the device reports
                    pass
        return self.home

    async def set(self, changes, transition_ms=None):
        results = []
        for did, values in changes.items():
            info = self.known.get(did)
            if info is None:
                results.append(Result(did, False, "unknown_device"))
                continue
            msg = payload_for(info, values, transition_ms)
            if not msg or set(msg) == {"transition"}:
                results.append(Result(did, False, "not_supported"))
                continue
            try:
                await self.broker.publish(f"{self.base}/{info['friendly']}/set", msg)
                results.append(Result(did))
            except Exception as e:  # noqa: BLE001
                LOG.error(f"zigbee2mqtt brand: {did}: {e}")
                results.append(Result(did, False, "unavailable"))
        return results

    async def activate_scene(self, scene_id: str) -> Result:
        group_id, _, scene = scene_id.partition(":")
        group = next((g for g in self.groups_raw if str(g.get("id")) == group_id), None)
        if group is None or not scene:
            return Result(scene_id, False, "unknown_scene")
        try:
            await self.broker.publish(f"{self.base}/{group['friendly_name']}/set", {"scene_recall": int(scene)})
            return Result(scene_id)
        except Exception:  # noqa: BLE001
            return Result(scene_id, False, "unavailable")

