#!/usr/bin/env python3
"""OmasteelRGB bridge: line-delimited JSON over stdin/stdout.

QML never touches HID. Service.qml spawns this process and exchanges one JSON
object per line, which keeps the shell responsive and the hardware access in a
process that can be killed independently.

Protocol - one request per line, one response per line:

    {"cmd": "detect"}
    {"cmd": "apply",     "profile": {...}}
    {"cmd": "set_base",  "color": "#4a5cff"}
    {"cmd": "set_group", "group": "arrows", "color": "#ff2a2a"}
    {"cmd": "set_key",   "key": "Esc", "color": "#ff2a2a"}       or "Zone 3" on a zone keyboard
    {"cmd": "off"}
    {"cmd": "restore"}
    {"cmd": "store"}                           Apex 3: keep the look after an unplug
    {"cmd": "state"}
    {"cmd": "keymap",    "model": "GS75"}
    {"cmd": "models"}
    {"cmd": "set_model", "model": "GS66"}      or "auto" to detect again
    {"cmd": "set_device", "device": "apex3"}   with two keyboards; or an id, or "auto"

Every response carries "ok". Failures carry "error" and never raise.

Three kinds of keyboard are driven: the MSI laptop deck (kind "klc", per key),
the Apex 3 (kind "apex3", ten zones) and the Apex 3 TKL (kind "apex3tkl",
eight zones, untested, keeps no look by itself). Commands act on the active
one: the keyboard chosen with set_device if it is connected, else the first
one found, the laptop deck before an external keyboard.

Validation lives here, not only in QML: the bridge is the last line of defence
before a report reaches a firmware controller.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bridge import apex3_hid, detect, keymap as keymap_mod, klc_hid, model, snapshot  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The table used when DMI names a model no keymap knows. The GE63 family is
# the largest and the one every other map extends.
DEFAULT_MODEL = "GS75"
PRESET_DIR = os.path.join(ROOT, "presets")
# Layouts of keyboards recognised by their USB id, not by the machine's DMI
# name. Kept apart from keymaps/ so the MSI model picker never lists them.
LAYOUT_DIR = os.path.join(ROOT, "layouts")
# The layer stack. Everything else in a preset document is metadata.
PROFILE_FIELDS = ("base", "groups", "keys")
# Base fill for a first edit when no preset is flagged "default".
DEFAULT_BASE = "#4a5cff"
# The kinds detect.scan() reports that this bridge can write to: the laptop
# deck and the zone keyboards bridge/apex3_hid.py knows.
DRIVABLE = ("klc",) + tuple(apex3_hid.KEYBOARDS)
BLACK = (0, 0, 0)


class Bridge:
    def __init__(self):
        self._keymap = None
        self._selection = None
        self._layouts = {}

    # -- helpers ----------------------------------------------------------

    def selection(self):
        """Which keymap this machine gets, and why. Cached until set_model."""
        if self._selection is None:
            override = snapshot.load_settings().get("model")
            try:
                km, info = keymap_mod.select(detect.machine(), override=override, default=DEFAULT_MODEL)
            except keymap_mod.KeymapError:
                # A stale override naming a keymap that no longer exists must
                # not lock the panel out; fall back to detection.
                km, info = keymap_mod.select(detect.machine(), override=None, default=DEFAULT_MODEL)
                info["staleOverride"] = override
            self._keymap, self._selection = km, info
        return self._selection

    def keymap(self, name=None):
        """The selected keymap, or a specific one by model/id for inspection."""
        if name:
            return keymap_mod.load(name)
        self.selection()
        return self._keymap

    def active(self, devices=None):
        """The keyboard commands act on, as detect.scan() describes it, or
        None when no drivable keyboard is connected. Never raises."""
        devices = detect.scan() if devices is None else devices
        drivable = [d for d in devices if d.get("kind") in DRIVABLE]
        if not drivable:
            return None
        wanted = snapshot.load_settings().get("device")
        if wanted:
            for device in drivable:
                if wanted in (device.get("id"), device.get("kind")):
                    return device
        return drivable[0]

    @staticmethod
    def kind(device):
        """The kind of a device, "klc" when there is none: with nothing
        connected the bridge still answers questions about the laptop deck."""
        return (device or {}).get("kind") or "klc"

    def klc_device(self):
        """The first accessible KLC, or a helpful error."""
        devices = [d for d in detect.scan() if d["kind"] == "klc"]
        if not devices:
            raise RuntimeError("no supported SteelSeries keyboard found")
        device = devices[0]
        if not device["accessible"]:
            raise PermissionError(device["hint"])
        return device

    def ready(self, active):
        """The active keyboard, checked for writing, or a helpful error."""
        if self.kind(active) == "klc":
            return self.klc_device()
        if not active.get("accessible"):
            raise PermissionError(active.get("hint") or "the keyboard is not open to you")
        return active

    def layout(self, device=None):
        """Key or zone names, groups and addresses for a keyboard."""
        kind = self.kind(device)
        if kind == "klc":
            return self.keymap()
        if kind not in self._layouts:
            self._layouts[kind] = keymap_mod.load(kind, LAYOUT_DIR)
        return self._layouts[kind]

    @staticmethod
    def zone_keyboard(device):
        """What apex3_hid knows about a zone keyboard, or None for the laptop deck."""
        return apex3_hid.KEYBOARDS.get((device or {}).get("kind"))

    @staticmethod
    def zone_colors(colors, layout, count=apex3_hid.ZONES):
        """{zone name: rgb} -> one rgb per zone in packet order. A zone
        nothing sets is black."""
        zones = [BLACK] * count
        for name, rgb in colors.items():
            index = layout.hid_for(name)
            if isinstance(index, int) and not isinstance(index, bool) and 0 <= index < count:
                zones[index] = tuple(rgb)
        return zones

    def resolved_zones(self, profile, layout, count=apex3_hid.ZONES):
        """The colours a stored profile resolves to, one hex per zone, or None."""
        if not profile:
            return None
        try:
            colors = model.resolve(profile, layout)
        except (model.ProfileError, keymap_mod.KeymapError):
            return None
        return [model.format_color(rgb) for rgb in self.zone_colors(colors, layout, count)]

    def current_profile(self, kind=None):
        """The stored layer stack, dropping fields this version no longer
        knows (a snapshot from before brightness was removed still carries
        one; it must not ride along into the next write)."""
        stored = snapshot.load(kind)
        if not stored:
            return None
        return {k: v for k, v in stored["profile"].items() if k in PROFILE_FIELDS}

    def write(self, profile, device=None):
        """Resolve, translate, and push a profile to the hardware."""
        device = device or self.ready(self.active())
        km = self.layout(device)
        colors = model.resolve(profile, km)
        zoned = self.zone_keyboard(device)
        if zoned is not None:
            with apex3_hid.Apex3Device(device.get("control_node"), keyboard=zoned) as dev:
                reports = dev.apply(self.zone_colors(colors, km, zoned.zones))
            return {"keys": len(colors), "reports": reports}
        hid_colors = model.to_hid_map(colors, km)
        if not hid_colors:
            raise ValueError("profile resolved to no addressable keys")
        with klc_hid.KLCDevice(product_id=device["product_id"]) as dev:
            reports = dev.apply(hid_colors)
        return {"keys": len(hid_colors), "reports": reports}

    def presets(self, kind):
        """The colour maps shipped in presets/*.json for one kind of keyboard."""
        out = []
        if os.path.isdir(PRESET_DIR):
            for name in sorted(os.listdir(PRESET_DIR)):
                if not name.endswith(".json"):
                    continue
                try:
                    with open(os.path.join(PRESET_DIR, name), "r", encoding="utf-8") as fh:
                        doc = json.load(fh)
                except (OSError, ValueError):
                    continue
                if not isinstance(doc, dict):
                    continue
                # A preset names the keys or zones of one layout. No "device"
                # field means the laptop deck, as every preset did before 0.2.0.
                if (doc.get("device") or "klc") != kind:
                    continue
                profile = {k: doc[k] for k in PROFILE_FIELDS if k in doc}
                if not any(k in profile for k in ("base", "groups", "keys")):
                    continue
                out.append({
                    "id": doc.get("id") or name[:-5],
                    "name": doc.get("name") or name[:-5],
                    "description": doc.get("description") or "",
                    "model": (doc.get("hardware") or {}).get("model"),
                    "device": kind,
                    "default": doc.get("default") is True,
                    "profile": profile,
                })
        return out

    def default_preset(self, kind=None):
        """The preset flagged "default": true for this kind of keyboard, or None."""
        for preset in self.presets(kind or "klc"):
            if preset["default"]:
                return preset
        return None

    def starting_profile(self, kind=None):
        """What a partial edit builds on when this plugin has never written.

        The controller cannot be read, so the rest of the board has to come
        from somewhere. The default preset is the plugin's known-good look;
        without one, a plain base fill. Never black: "I changed one key and
        the whole board went dark" is the wrong first experience.
        """
        preset = self.default_preset(kind)
        if preset is not None:
            return json.loads(json.dumps(preset["profile"]))
        return {"base": DEFAULT_BASE}

    def mutate(self, change, fresh=None, kind=None):
        """Apply a partial edit on top of the stored profile.

        Editing a group or a single key still writes the whole resolved map,
        because the controller has no notion of our layer stack - but the
        stored profile keeps the layers so later edits compose correctly.

        With no stored profile the edit lands on `fresh` if given, else on
        `starting_profile()`.
        """
        profile = self.current_profile(kind)
        if profile is None:
            profile = dict(fresh) if fresh is not None else self.starting_profile(kind)
        profile.setdefault("base", DEFAULT_BASE)
        profile.setdefault("groups", {})
        profile.setdefault("keys", {})
        change(profile)
        return profile

    def commit(self, profile, active):
        """Write a profile to the active keyboard and remember it."""
        device = self.ready(active)
        result = self.write(profile, device)
        snapshot.save(profile, device_id=device["id"], kind=self.kind(device))
        return result

    # -- commands ---------------------------------------------------------

    def cmd_detect(self, _req):
        return {"devices": detect.scan()}

    def cmd_keymap(self, req):
        name = req.get("model")
        if name is not None and not isinstance(name, str):
            raise ValueError("'model' must be a string")
        km = self.keymap(name) if name else self.layout(self.active())
        return {
            "keymap": km.id,
            "name": km.name,
            "tested": km.tested,
            "models": km.models,
            "keys": sorted(km.keys),
            "groups": {g: km.group_members(g) for g in km.groups},
            "aliases": km.aliases,
            "notes": km.notes,
        }

    def model_message(self, info, machine):
        if info.get("staleOverride"):
            return ("The saved model override %r matches no keymap and was ignored."
                    % info["staleOverride"])
        if not info["known"]:
            what = ("%s (%s)" % (machine["product"], info["detected"]) if info["detected"]
                    else (machine["product"] or "this machine"))
            return ("No keymap for %s. Using the %s table, so some keys may light in the wrong place. "
                    "Pick a model below if yours is listed." % (what, info["selected"]))
        return None

    def cmd_models(self, _req):
        return {"models": keymap_mod.catalog(), "machine": detect.machine(), "model": self.selection()}

    def cmd_set_model(self, req):
        if req.get("model") is not None and not isinstance(req.get("model"), str):
            raise ValueError("'model' must be a string")
        wanted = str(req.get("model") or "").strip()
        settings = snapshot.load_settings()
        if wanted.lower() in ("", "auto", "detect"):
            settings.pop("model", None)
        else:
            km = keymap_mod.load(wanted)  # raises KeymapError with the known list
            token = wanted.upper()
            if token not in [m.upper() for m in km.models]:
                token = km.models[0]  # an id such as "gs66" was given
            settings["model"] = token
        snapshot.save_settings(settings)
        self._selection = None
        self._keymap = None
        return {"model": self.selection(), "machine": detect.machine()}

    def cmd_set_device(self, req):
        """Choose which keyboard commands act on, when two are connected:
        by kind ("klc", "apex3"), by id ("1038:161a"), or "auto"."""
        if req.get("device") is not None and not isinstance(req.get("device"), str):
            raise ValueError("'device' must be a string")
        wanted = str(req.get("device") or "").strip().lower()
        settings = snapshot.load_settings()
        if wanted in ("", "auto"):
            settings.pop("device", None)
        else:
            drivable = [d for d in detect.scan() if d.get("kind") in DRIVABLE]
            match = next((d for d in drivable if wanted in (d.get("id"), d.get("kind"))), None)
            if match is None:
                raise ValueError(
                    "no connected keyboard matches %r. Connected: %s" % (
                        req.get("device"),
                        ", ".join("%s (%s)" % (d["kind"], d["id"]) for d in drivable) or "none"))
            settings["device"] = match["id"]
        snapshot.save_settings(settings)
        active = self.active()
        return {"active": active["id"] if active else None,
                "kind": active["kind"] if active else None}

    def cmd_state(self, _req):
        devices = detect.scan()
        active = self.active(devices)
        kind = self.kind(active)
        stored = snapshot.load(kind)
        start = self.default_preset(kind)
        machine = detect.machine()
        # The model is a property of the laptop deck: its product id is shared
        # across MSI designs. A USB keyboard's layout follows from its id.
        info = self.selection() if kind == "klc" else None
        zoned = self.zone_keyboard(active)
        resolved = None
        if zoned is not None and stored:
            resolved = self.resolved_zones(stored["profile"], self.layout(active), zoned.zones)
        return {
            "devices": devices,
            "active": active["id"] if active else None,
            "kind": kind if active else None,
            "machine": machine,
            "model": info,
            "modelMessage": self.model_message(info, machine) if info else None,
            "hasSnapshot": stored is not None,
            "profile": stored["profile"] if stored else None,
            # The colours the stored profile resolves to, one per zone, on a zone keyboard.
            "resolved": resolved,
            "snapshotPath": snapshot.path(kind),
            "canRestore": stored is not None,
            # What a first group/key edit fills the rest of the board with.
            "startingFrom": {"id": start["id"], "name": start["name"]} if start else None,
            "message": None if stored else
                       "This plugin has never written a profile. Linux cannot read the "
                       "existing map off the controller, so there is nothing to restore.",
        }

    def cmd_presets(self, _req):
        """The shipped colour maps for the active keyboard, with metadata
        split from the applicable profile so a caller can hand the profile
        straight back to `apply`."""
        return {"presets": self.presets(self.kind(self.active()))}

    def cmd_apply(self, req):
        profile = req.get("profile")
        if not isinstance(profile, dict):
            raise ValueError("apply needs a 'profile' object")
        # The snapshot is the layer stack and nothing else; a preset document's
        # notes and provenance must not ride along into it.
        profile = {k: v for k, v in profile.items() if k in PROFILE_FIELDS}
        return self.commit(profile, self.active())

    def cmd_set_base(self, req):
        color = model.format_color(model.parse_color(req.get("color")))
        active = self.active()
        # "Board" as the first write means paint the whole board, so it does
        # not inherit the default preset's groups the way a key edit does.
        profile = self.mutate(lambda p: p.__setitem__("base", color), fresh={"base": color},
                              kind=self.kind(active))
        return self.commit(profile, active)

    def cmd_set_group(self, req):
        group = req.get("group")
        if not isinstance(group, str):
            raise ValueError("'group' must be a string")
        active = self.active()
        km = self.layout(active)
        members = set(km.group_members(group))  # validates, raises KeymapError with the known list
        color = model.format_color(model.parse_color(req.get("color")))

        def change(p):
            p["groups"][group] = color
            # The edit must be visible. Per-key overrides and smaller groups
            # inside this one sit above it in the stack and would mask it
            # completely - "Esc + Enter" did nothing while both keys were
            # pinned red. The latest edit wins, so drop what it covers.
            for key in list(p["keys"]):
                if km.canonical(key) in members:
                    del p["keys"][key]
            for other in list(p["groups"]):
                if other != group and other in km.groups and set(km.group_members(other)) <= members:
                    del p["groups"][other]

        profile = self.mutate(change, kind=self.kind(active))
        return self.commit(profile, active)

    def cmd_set_key(self, req):
        active = self.active()
        km = self.layout(active)
        key = km.canonical(req.get("key"))
        if key not in km.keys:
            raise ValueError("unknown key %r for keymap %s" % (req.get("key"), km.id))
        color = model.format_color(model.parse_color(req.get("color")))
        profile = self.mutate(lambda p: p["keys"].__setitem__(key, color), kind=self.kind(active))
        return self.commit(profile, active)

    def cmd_off(self, _req):
        """Black the board without destroying the stored profile, so restore works."""
        device = self.ready(self.active())
        zoned = self.zone_keyboard(device)
        if zoned is not None:
            with apex3_hid.Apex3Device(device.get("control_node"), keyboard=zoned) as dev:
                reports = dev.apply([BLACK] * zoned.zones)
            return {"keys": zoned.zones, "reports": reports, "off": True}
        km = self.keymap()
        hid_colors = model.to_hid_map(model.blackout(km), km)
        with klc_hid.KLCDevice(product_id=device["product_id"]) as dev:
            reports = dev.apply(hid_colors)
        return {"keys": len(hid_colors), "reports": reports, "off": True}

    def cmd_restore(self, _req):
        active = self.active()
        profile = self.current_profile(self.kind(active))
        if profile is None:
            raise RuntimeError(
                "nothing to restore: this plugin has never written a profile, and Linux "
                "cannot read the original map off the controller"
            )
        return self.write(profile, self.ready(active))

    def cmd_store(self, _req):
        """Keep the look the keyboard is showing after an unplug.

        Only the Apex 3 needs it: its colours are sent live and stored
        separately, so a burst of edits costs one write to its flash memory.
        The KLC stores on every write and the Apex 3 TKL has no onboard
        memory, so for those this answers without sending anything.
        """
        active = self.active()
        zoned = self.zone_keyboard(active)
        if zoned is None or not zoned.stores:
            return {"stored": False}
        device = self.ready(active)
        with apex3_hid.Apex3Device(device.get("control_node"), keyboard=zoned) as dev:
            reports = dev.store()
        return {"stored": True, "reports": reports}

    # -- dispatch ---------------------------------------------------------

    HANDLERS = {
        "detect": cmd_detect, "state": cmd_state, "keymap": cmd_keymap,
        "presets": cmd_presets, "models": cmd_models, "set_model": cmd_set_model,
        "set_device": cmd_set_device,
        "apply": cmd_apply, "set_base": cmd_set_base, "set_group": cmd_set_group,
        "set_key": cmd_set_key,
        "off": cmd_off, "restore": cmd_restore, "store": cmd_store,
    }

    # Protocol-owned keys. A command result must never overwrite these or the
    # caller loses response correlation.
    RESERVED = ("ok", "cmd", "id", "error")

    def handle(self, request):
        command = request.get("cmd")
        handler = self.HANDLERS.get(command)
        response = {"ok": False, "cmd": command}
        if "id" in request:
            response["id"] = request["id"]
        if handler is None:
            response["error"] = "unknown command %r. Known: %s" % (
                command, ", ".join(sorted(self.HANDLERS)))
            return response
        try:
            result = handler(self, request)
        except PermissionError as exc:
            response["error"] = str(exc)
            response["needsAccess"] = True
        except (keymap_mod.KeymapError, model.ProfileError, klc_hid.KLCError,
                apex3_hid.Apex3Error, ValueError, RuntimeError, OSError) as exc:
            response["error"] = str(exc)
        except Exception as exc:  # noqa: BLE001 - the loop must outlive any one request
            # A request Service.qml did not expect to send, or a state file
            # edited by hand. Answering keeps every queued request alive; a
            # traceback would take the bridge and all of them down.
            response["error"] = "internal error: %s: %s" % (type(exc).__name__, exc)
        else:
            collisions = [k for k in result if k in self.RESERVED]
            if collisions:
                response["error"] = "handler %r returned reserved keys: %s" % (
                    command, ", ".join(collisions))
                return response
            response["ok"] = True
            response.update(result)
        return response


def main(stdin=None, stdout=None, argv=None):
    if os.geteuid() == 0:
        sys.stderr.write(
            "OmasteelRGB: refusing to run as root. Install the udev rule for your keyboard "
            "(udev/70-steelseries-*.rules) so the active session user gets access instead.\n")
        return 1

    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    argv = sys.argv[1:] if argv is None else argv
    bridge = Bridge()

    # Service.qml queues requests until it sees this, because data written to
    # a process that has not finished starting is dropped. Opt-in so plain
    # pipelines and the tests keep one response per request.
    if "--ready" in argv:
        stdout.write(json.dumps({"ok": True, "event": "ready"}) + "\n")
        stdout.flush()

    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("request must be a JSON object")
        except ValueError as exc:
            response = {"ok": False, "error": "bad JSON: %s" % exc}
        else:
            response = bridge.handle(request)
        stdout.write(json.dumps(response) + "\n")
        stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
