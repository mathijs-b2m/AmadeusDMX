"""The rig: the set file itself, its decision model, DMX outputs, sets, patching and finding nodes."""

from __future__ import annotations

import json
import os
import socket
import threading
import time
import urllib.parse
import urllib.request

from amadeus import aikey, paths
from amadeus.director import MODEL
from amadeus.library import fixtures as fxlib
from amadeus.web.events import event


def get_rig(req):
    from amadeus.rig import store

    doc = req.show.load()
    doc[store.LOADED] = time.time_ns()  # sent back on save: a linked light changed since then keeps that change
    return doc


def save_rig(req):
    from amadeus.dmx import outputs
    from amadeus.rig import links, store

    rig = req.body()
    for k in store.KEPT_KEYS:  # set in the group panel (/api/groups): an editor's copy may be older
        rig.pop(k, None)
    if not req.query.get("structure") and not isinstance(rig.get("fixtures"), list):
        # a set without its fixtures is a client that never read the set: saving would crash or wipe it
        return {"saved": False, "problems": ["the set wasn't sent with its fixtures: open it again, then save"]}
    if req.query.get("setonly") and req.query.get("set"):  # the set alone (its fixtures and patch): no rig touched
        problems = fxlib.validate(rig) + outputs.validate(rig)
        name = store.safe_name(req.query["set"])
        if not problems:
            set_doc, _ = store.split(rig, name, {})
            try:
                store.sets.save(name, set_doc, loaded=rig.get(store.LOADED))
            except links.LinkError as e:
                problems = [str(e)]
        return _saved(problems, rig, name)
    if req.query.get("structure") and req.query.get("rig"):  # the rig alone (no set placed on it)
        name = store.safe_name(req.query["rig"])
        doc = store.rigs.load(name)
        for k in store.RIG_KEYS:
            if k in rig:
                doc[k] = rig[k]
            elif k not in store.KEPT_KEYS:
                doc.pop(k, None)
        store.rigs.save(name, doc)
        return {"saved": True, "problems": []}
    problems = fxlib.validate(rig) + outputs.validate(rig)
    if not problems:
        try:
            req.show.save(rig)
        except links.LinkError as e:
            problems = [str(e)]
    return _saved(problems, rig, req.show.set if not req.show.file else None)


def _saved(problems: list[str], rig: dict, set_name: str | None) -> dict:
    """A save's answer: its overlaps, and those its linked lights now have in the other sets they are in."""
    from amadeus.rig import links

    out = {"saved": not problems, "problems": problems, "warnings": fxlib.overlaps(rig)}
    if set_name and not problems:
        out["warnings"] += links.overlaps_elsewhere(set_name)
        out["linked_sets"] = links.linked_sets(set_name)
    return out


def ai_key(req=None) -> dict:
    """{"problem"}: the warning when OpenAI refuses the key, else null (no key, or no answer, is no problem here)."""
    return {"problem": aikey.check()}


def _listening(host: str) -> bool:
    """Is there anything on this computer at `host`? Windows takes 2 s to refuse each of localhost's two addresses, and
    the list of models waited for both. Another computer: not looked at (True)."""
    url = urllib.parse.urlsplit(host)
    if url.hostname not in ("localhost", "127.0.0.1", "::1"):
        return True
    for address in ("127.0.0.1", "::1") if url.hostname == "localhost" else (url.hostname,):
        try:
            socket.create_connection((address, url.port or (443 if url.scheme == "https" else 80)), timeout=0.3).close()
            return True
        except OSError:
            continue
    return False


def directors(req=None) -> list[dict]:
    """The decision models available right now: rules, the OpenAI Decisions API, local Ollama models."""
    out = [{"value": "rules", "label": "Rules (no AI)", "available": True, "note": "instant, offline"}]
    has_key = bool(os.environ.get("OPENAI_API_KEY")) or paths.ENV_FILE.exists()
    out.append(
        {
            "value": "openai",
            "label": f"OpenAI Decisions API ({MODEL})",
            "available": has_key,
            "note": "~1.3 s per phrase, needs OPENAI_API_KEY" if has_key else "no OPENAI_API_KEY / .env found",
        }
    )
    host = paths.ollama_host()
    try:
        if not _listening(host):
            raise OSError("nothing there")
        with urllib.request.urlopen(f"{host}/api/tags", timeout=2) as r:
            models = json.loads(r.read()).get("models", [])
    except (OSError, ValueError):
        where = "" if host == "http://localhost:11434" else f" at {host}"
        note = f"Ollama isn't running{where}: start it, then refresh"
        return out + [{"value": "ollama:nimble", "label": "Local: nimble (Ollama)", "available": False, "note": note}]
    local = []
    for m in models:
        name = m["name"].removesuffix(":latest")
        size = (m.get("details") or {}).get("parameter_size", "")
        if "decision" in m.get("capabilities", []):
            note = "free, offline; ~7 s per phrase on a laptop" if name == "nimble" else "free, offline"
            local.append({"value": f"ollama:{name}", "label": f"Local: {name} (Ollama)", "available": True,
                          "note": note + (f"; {size}" if size else "")})  # fmt: skip
        else:  # installed, but can't answer the director's questions with probabilities
            local.append({"value": f"ollama:{name}", "label": f"Local: {name} (Ollama)", "available": False,
                          "note": "no decision support: the director needs a decision model, e.g. nimble"})  # fmt: skip
    if not any(d["available"] for d in local):
        local.append({"value": "ollama:nimble", "label": "Local: nimble (Ollama)", "available": False,
                      "note": "not installed: ollama pull nimble"})  # fmt: skip
    return out + sorted(local, key=lambda d: not d["available"])


def set_director(req):
    director = req.body()["director"]
    if director not in {d["value"] for d in directors() if d["available"]}:
        return {"error": f"'{director}' is not available right now"}, 400
    rig = req.show.load()
    rig["director"] = director
    req.show.save(rig)
    return {"saved": True, "director": director}


def outputs_info(req):
    from amadeus.dmx import outputs

    rig = req.show.load()
    return {
        "current": outputs.describe(rig),
        "output": rig.get("output"),
        "types": list(outputs.TYPES),
        "usb": outputs.usb_ports(),
    }


def get_devices(req):
    """Your DMX devices (config/devices.json), and the USB DMX interfaces plugged in now."""
    from amadeus.dmx import devices, outputs

    return {"devices": devices.load(), "usb": outputs.usb_ports()}


def save_devices(req):
    """{"devices": [...]}: save your DMX devices (nothing saved if there are problems)."""
    from amadeus.dmx import devices

    problems = devices.save(list(req.body().get("devices", [])))
    return {"ok": not problems, "problems": problems}


def list_sets(req):
    """The sets (your gear) and the rigs (venues), which ones are active, and which ones this server is fixed to."""
    from amadeus.rig import store, templates

    fixed = req.fixed
    return {
        "sets": store.set_info(),
        "rigs": store.rig_info(),
        "active": {"set": store.sets.active(), "rig": store.rigs.active()},
        "templates": templates.TEMPLATES,
        "fixed": fixed.label if fixed else None,
    }


def change_sets(req):
    """{"active": name} switches; {"name", "copy"|"grid"} creates (and switches; "linked": a copy of the same
    lights, rig/links.py); {"delete": name} deletes;
    {"rename": old, "to": new} renames."""
    from amadeus.rig import manage, store

    b = req.body()
    if req.fixed:
        return {"error": f"this server was started for {req.fixed.label}"}, 409
    if b.get("delete"):
        store.sets.delete(store.safe_name(b["delete"]))
        event(f"{req.client} set: deleted {b['delete']}")
    elif b.get("rename"):
        name = store.sets.rename(store.safe_name(b["rename"]), b["to"])
        _rename_placements(b["rename"], name)
        event(f"{req.client} set: renamed {b['rename']} → {name}")
    elif b.get("name"):
        generated = _generated(b["grid"]) if b.get("grid") else None
        name = manage.new_set(b["name"], copy_of=b.get("copy"), generated=generated, linked=bool(b.get("linked")))
        event(f"{req.client} set: created {name}")
        store.sets.switch(name)
        if generated:
            store.rigs.switch(name)
    if b.get("active"):
        store.sets.switch(store.safe_name(b["active"]))
        event(f"{req.client} set: active = {b['active']}")
    return list_sets(req)


def rename_fixture(req):
    """{"set", "from", "to"}: rename a fixture of a set, and where it hangs on every rig (a linked light: in
    every set it is in)."""
    from amadeus.rig import links, store

    b = req.body()
    set_name, old, new = store.safe_name(b["set"]), str(b["from"]), str(b["to"]).strip()
    doc = store.sets.load(set_name)
    ids = {f["id"] for f in doc.get("fixtures", [])}
    if not new or not all(c.isalnum() or c in "-_." for c in new):
        return {"error": "A fixture name may only use letters, digits, - _ ."}, 400
    if new in ids:
        return {"error": f"The set already has a fixture called {new}"}, 400
    for f in doc.get("fixtures", []):
        if f["id"] == old:
            f["id"] = new
    try:
        store.sets.save(set_name, doc)  # a linked light is renamed in its other sets too
    except links.LinkError as e:
        return {"error": str(e)}, 400
    links.rename_placements(set_name, old, new)
    event(f"{req.client} set {set_name}: fixture {old} → {new}")
    return {"ok": True}


def change_rigs(req):
    """{"active": name} switches; {"name", "template"|"copy", "width", "height", "depth", "screen"} creates (and
    switches); {"delete": name} deletes; {"rename": old, "to": new} renames. {"rig", "place": set, "auto": bool}
    puts a set on a rig (a combination; "auto": auto-mount it), {"rig", "unplace": set} takes it off."""
    from amadeus.rig import manage, store

    b = req.body()
    if req.fixed:
        return {"error": f"this server was started for {req.fixed.label}"}, 409
    if b.get("place") and b.get("rig"):
        rig, set_name = store.safe_name(b["rig"]), store.safe_name(b["place"])
        doc = store.rigs.load(rig)
        doc.setdefault("placements", {}).setdefault(set_name, {})
        store.rigs.save(rig, doc)
        if b.get("auto"):
            manage.mount(store.Selection(rig=rig, set=set_name))
        event(f"{req.client} rig: {set_name} placed on {rig}")
        return list_sets(req)
    if b.get("unplace") and b.get("rig"):
        rig = store.safe_name(b["rig"])
        doc = store.rigs.load(rig)
        doc.get("placements", {}).pop(store.safe_name(b["unplace"]), None)
        store.rigs.save(rig, doc)
        event(f"{req.client} rig: {b['unplace']} taken off {rig}")
        return list_sets(req)
    if b.get("delete"):
        store.rigs.delete(store.safe_name(b["delete"]))
        event(f"{req.client} rig: deleted {b['delete']}")
    elif b.get("rename"):
        name = store.rigs.rename(store.safe_name(b["rename"]), b["to"])
        event(f"{req.client} rig: renamed {b['rename']} → {name}")
    elif b.get("name"):
        name = manage.new_rig(b["name"], b.get("template", "booth"), float(b.get("width", 8)),
                              float(b.get("height", 4.5)), float(b.get("depth", 15)), bool(b.get("screen")),
                              copy_of=b.get("copy"))  # fmt: skip
        event(f"{req.client} rig: created {name}")
        store.rigs.switch(name)
    if b.get("active"):
        store.rigs.switch(store.safe_name(b["active"]))
        event(f"{req.client} rig: active = {b['active']}")
    return list_sets(req)


def _rename_placements(old: str, new: str):
    from amadeus.rig import store

    for r in store.rigs.names():
        doc = store.rigs.load(r)
        places = doc.get("placements", {})
        if old in places:
            places[new] = places.pop(old)
            store.rigs.save(r, doc)


def _generated(g: dict) -> dict:
    from amadeus.rig.grid import concert_rig, grid_rig

    size = {"width": float(g.get("width", 16)), "height": float(g.get("height", 7)), "depth": float(g.get("depth", 6))}
    if g.get("layout") == "concert":
        return concert_rig(g["model"], int(g["count"]), lasers=int(g.get("lasers", 0)), **size)
    return grid_rig(g["model"], int(g["count"]), rows=int(g.get("rows", 3)), **size)


def automount(req):
    """{"ids": [...]} (else the fixtures not mounted yet; "all": true for every one): mount the set's fixtures
    on the rig. Returns the new placements and the rig as it is now. With "rig": a combined dict (an editor's
    unsaved layout), only the placements come back and nothing is saved; with "order": true as well, the mounted
    fixtures stay on their spots, put in name order along the rig (automount.in_order)."""
    from amadeus.rig import automount as am
    from amadeus.rig import manage, store

    b = req.body()
    if isinstance(b.get("rig"), dict) and b.get("order"):  # only put the mounted ones in name order on their spots
        return {"placements": am.in_order(b["rig"], b.get("ids")), "trusses": None}
    if isinstance(b.get("rig"), dict):
        merged = b["rig"]
        ids = b.get("ids") or [f["id"] for f in merged.get("fixtures", []) if b.get("all") or f.get(store.UNPLACED)]
        for f in merged.get("fixtures", []):
            if f["id"] in ids:
                f[store.UNPLACED] = True
        had = bool(merged.get("trusses"))
        places = am.automount(merged, ids)
        return {"placements": places, "trusses": None if had else merged.get("trusses", [])}
    show = req.show
    places = manage.mount(show, b.get("ids"), everything=bool(b.get("all")))
    event(f"{req.client} automount: {len(places)} fixtures of {show.label}")
    return {"placements": places, "rig": show.load()}


def hang_sheet(req):
    """The hang sheet of the set on the rig (`?rig=…&set=…`): a printable HTML page. Posted
    {"rig": <combined dict>, "names": [set, rig]}: of that layout (an editor's, saved or not)."""
    from amadeus.rig import hangsheet

    if req.command == "POST":
        b = req.body()
        set_name, rig_name = (list(b.get("names") or []) + ["", ""])[:2]
        return hangsheet.html(b["rig"], set_name, rig_name)
    show = req.show
    return hangsheet.html(show.load(), show.set or show.label, show.rig)


def hang_check(req):
    """{"rig": <combined dict>}: the check after hanging, step by step (rig/hangsheet.py check_steps)."""
    from amadeus.rig import hangsheet

    return {"steps": hangsheet.check_steps(req.body()["rig"])}


def hang_check_fix(req):
    """{"rig": <combined dict>, "fixture": id, "fix": "mirrored"|"turned"|"both"}: the calibration fields that put
    that head right (they go into the set). "fix": "left"|"right"|"back": the rig editor's front test went there
    instead (hangsheet.fix_front). "fix": "pan": the calibration's pan test turned the other way (hangsheet.flip_pan:
    straight out stays right; {} when its pan has no room for that)."""
    from amadeus.rig import hangsheet
    from amadeus.rig.loader import load_rig_dict

    b = req.body()
    if b.get("fix") in hangsheet.SEEN or b.get("fix") == "pan":  # these need the head as it is placed
        rig = load_rig_dict(b["rig"], parts=False)
        fx = next((f for f in rig["fixtures"] if f["id"] == b["fixture"]), None)
        if fx is None:
            return {"error": f"The set has no fixture called {b['fixture']}"}, 400
        try:
            if b["fix"] == "pan":
                return {"fields": hangsheet.flip_pan(fx, fxlib.get(fx["fixture"]))}
            return {"fields": hangsheet.fix_front(fx, fxlib.get(fx["fixture"]), b["fix"])}
        except ValueError as e:
            return {"error": str(e)}, 400
    fx = next((f for f in b["rig"].get("fixtures", []) if f["id"] == b["fixture"]), None)
    if fx is None:
        return {"error": f"The set has no fixture called {b['fixture']}"}, 400
    return {"fields": hangsheet.fix(fx, fxlib.get(fx["fixture"]), b["fix"])}


def autopatch(req):
    """Non-overlapping addresses and a stage layout for the posted fixtures. `"addresses": false`: ids and the
    layout only, no start addresses (the apps: you give them, a guess is usually wrong)."""
    from amadeus.dmx.discover import assign_addresses, layout, new_ids

    body = req.body()
    fixtures = body["fixtures"]
    for f in fixtures:
        f.pop("address", None)
        f.pop("x", None)
        f.setdefault("universe", 1)
        f.setdefault("mode", fxlib.default_mode(fxlib.get(f["fixture"])))
    new_ids(fixtures)
    if body.get("addresses", True):
        assign_addresses(fixtures)
    layout(fixtures)
    return {"fixtures": fixtures}


def discover(req):
    """ArtPoll on the network: the nodes that answer."""
    from amadeus.dmx.discover import Client

    c = Client(None)
    try:
        return {
            "nodes": [
                {
                    "ip": n.ip,
                    "name": n.short_name,
                    "long_name": n.long_name,
                    "port": addr[1],
                    "outputs": len(n.outputs),
                    "universes": n.outputs,
                }  # how many outputs, and their Art-Net universes
                for n, addr in c.poll()
            ]
        }
    finally:
        c.sock.close()


def identify(req):
    """{"fixture": id, "rig": {...}}: light that fixture white for 2 s."""
    body = req.body()
    threading.Thread(target=_identify, args=(body["rig"], body["fixture"]), daemon=True).start()
    return {"ok": True}


def _identify(rig: dict, fixture_id: str, seconds: float = 2.0):
    from amadeus.dmx.artnet import hold
    from amadeus.dmx.outputs import open_output
    from amadeus.engine.state import State
    from amadeus.rig.loader import load_rig_dict

    rig = load_rig_dict(rig, keep_unplaced=True, parts=False)  # (one waiting on the floor is still named)
    sender = open_output(rig, owner=True)
    hold(seconds + 0.5)
    states = {e["id"]: State(pan=0.0, tilt=0.0) for e in rig["elements"]}  # the others stay where a blackout left them
    for e in rig["elements"]:
        if e["fixture"] == fixture_id:
            states[e["id"]] = State(dimmer=0.6, r=1, g=1, b=1, pan=0.5, tilt=0.5)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        unis: dict[int, bytearray] = {}
        for f in rig["fixtures"]:
            fxlib.patch(unis.setdefault(f["universe"], bytearray(512)), f, states)
        sender.send(unis)
        time.sleep(0.025)
    sender.blackout(sorted({f["universe"] for f in rig["fixtures"]}))


# The light test: fixtures switched on one by one from the Set page stay lit (and the show paused) until
# switched off, or for TEST_SECONDS at most.
TEST_SECONDS = 60.0
_test_lock = threading.Lock()
_test: dict = {"rig": None, "lit": {}, "raw": {}, "aim": {}, "cells": {}, "strike": {}, "thread": None}


def test_light(req):
    """{"fixture": id, "rig": {...}, "on": bool}: light that fixture (or stop), to see it is patched and
    connected. Says where its DMX goes. With "raw": [v, …] its channels get those values as they are (the DMX
    mapper: what does this channel do?); "light": [channel index, …] the ones it plays light on, kept under the
    brightness limiter with the definition's own. With "point": true a moving head points its beam the way the
    check after hanging says (rig/hangsheet.py check_aim) instead of straight out; "point": "front" straight out to
    the audience (front_aim: the rig editor's test); "point": "pan" from straight out its pan alone turns to one side
    and back, again and again (hangsheet.pan_sweep: does it turn the way the software thinks?), "to" where it turns
    to and "side" which way that is for the audience ("left"/"right"). Then "dir" says where the beam goes (world,
    as the feed's), "pos" where the head is (metres, as the feed's) and "stage" the stage's width and height: the
    calibration's picture of what to see. {"fixture": id, "keep": true} starts a lit fixture's minute again (someone
    is still looking at it: the calibration), and says whether it was still lit ("on").
    With "cells": true a bar's cells light red, green, blue, white along it as it is placed, and "order" says which
    end red should be at (the calibration: is the real one reversed?)."""
    from amadeus.dmx import outputs
    from amadeus.rig import geometry
    from amadeus.rig.loader import load_rig_dict

    body = req.body()
    if body.get("keep"):
        with _test_lock:
            still = body["fixture"] in _test["lit"]
            if still:
                _test["lit"][body["fixture"]] = time.monotonic() + TEST_SECONDS
        return {"on": still, "seconds": TEST_SECONDS}
    # a fixture waiting on the floor (not mounted on this rig) is still tried: checked, its colours named, calibrated
    rig, fixture_id, on = (
        load_rig_dict(body["rig"], keep_unplaced=True, parts=False),
        body["fixture"],
        bool(body.get("on", True)),
    )
    st = geometry.stage(rig)
    fx = next((f for f in rig["fixtures"] if f["id"] == fixture_id), None)
    if fx is None:
        return {"error": f"The set has no fixture called {fixture_id}"}, 400
    defn, raw = fxlib.get(fx["fixture"]), body.get("raw")
    if raw is not None and not (isinstance(raw, list) and all(isinstance(v, int) and 0 <= v <= 255 for v in raw)):
        return {"error": "raw: a list of DMX values (0–255)"}, 400
    refusal = fxlib.test_refusal(defn) or (raw is not None and defn["kind"] == "laser" and "Lasers aren't driven raw.")
    if on and refusal:
        return {"error": refusal}, 400
    if on and not fxlib.patched(fx):
        return {"error": f"{fixture_id} has no start address yet: give it one first"}, 400
    pointed = at = turned = None  # where a pointed head's beam goes, and where the head is
    side = ""
    with _test_lock:
        ids = {f["id"] for f in rig["fixtures"]}
        _test["lit"] = {fid: until for fid, until in _test["lit"].items() if fid in ids}  # another set's: dark
        _test["rig"] = rig
        _test["raw"] = {fid: v for fid, v in _test["raw"].items() if fid in _test["lit"]}
        _test["aim"] = {fid: v for fid, v in _test["aim"].items() if fid in _test["lit"]}
        _test["aim"].pop(fixture_id, None)
        _test["cells"] = {fid: v for fid, v in _test["cells"].items() if fid in _test["lit"] and fid != fixture_id}
        order = ""
        if on:
            _test["lit"][fixture_id] = time.monotonic() + TEST_SECONDS
            if body.get("point") and fxlib.is_moving(defn):  # the check after hanging: its beam a known way
                from amadeus.rig import hangsheet

                if body["point"] == "pan":  # the calibration's pan test: from straight out to one side and back
                    aim, other, side = hangsheet.pan_sweep(fx, defn)
                    _test["aim"][fixture_id] = {"sweep": (aim, other), "t0": time.monotonic()}
                    turned = [round(float(v), 3) for v in geometry.fk(fx, defn, *other)]
                else:
                    aim = (hangsheet.front_aim if body["point"] == "front" else hangsheet.check_aim)(fx, defn)
                    _test["aim"][fixture_id] = aim
                pointed = [round(float(v), 3) for v in geometry.fk(fx, defn, *aim)]
                el = next((e for e in rig["elements"] if e["fixture"] == fixture_id), None)
                if el is not None:
                    at = [round(float(v), 3) for v in geometry.position(rig, el, fx)]
            if body.get("cells") and raw is None:
                from amadeus.rig import hangsheet

                colors, order = hangsheet.cell_order(rig, fx)
                if colors:
                    _test["cells"][fixture_id] = colors
            if raw is not None:
                light = {int(i) for i in body.get("light", []) if isinstance(i, int)}
                _test["raw"][fixture_id] = (raw[: fxlib.footprint(fx)], light)
            else:
                _test["raw"].pop(fixture_id, None)
        else:
            _test["lit"].pop(fixture_id, None)
            _test["raw"].pop(fixture_id, None)
        if _test["lit"] and not (_test["thread"] and _test["thread"].is_alive()):
            _test["thread"] = threading.Thread(target=_test_loop, daemon=True)
            _test["thread"].start()
    return {
        "on": on,
        "seconds": TEST_SECONDS,
        "output": outputs.describe(rig),
        "universe": fx["universe"],
        "wire_universe": outputs.wire_universe(rig, fx["universe"]),
        "channels": [fx["address"], fx["address"] + fxlib.footprint(fx) - 1] if fxlib.patched(fx) else None,
        "dir": pointed,
        "to": turned,
        "side": side,
        "pos": at,
        "stage": [st["width_m"], st["ceiling_m"]],
        "order": order,
    }


def bench_lights(req):
    """{"rig": {...}, "lights": [{"fixture": id, "look": {...}, "on": bool, "hand": [[channel, value, played], …]}, …],
    "strike": [id, …]}: the test bench (rig/bench.py): these lights, all at once, each as it is set, every other light
    dark; none: the bench goes dark. "strike" gives those lights' lamps their lamp on for a few seconds. They go dark
    by themselves after "seconds" without another call (the app calls again while the page is open). Says what each
    light gets. A light with "follows": {"fixture": id, "mirror": bool} plays what that one does. With "preview": true
    only that, nothing is lit; with "describe": true what every fixture of the set can do on the bench."""
    from amadeus.dmx import lamps
    from amadeus.rig import bench
    from amadeus.rig.loader import load_rig_dict

    body = req.body()
    rig = load_rig_dict(body["rig"], keep_unplaced=True, parts=False)
    fixtures = {f["id"]: f for f in rig["fixtures"]}
    if body.get("describe"):
        return {"lights": [bench.describe(f) for f in rig["fixtures"]]}
    lights, out = list(body.get("lights") or []), []
    if len(lights) > bench.MAX_LIGHTS:
        return {"error": f"The bench holds {bench.MAX_LIGHTS} lights at most"}, 400
    orders = {light.get("fixture"): light for light in lights}
    for light in lights:
        fx = fixtures.get(light.get("fixture"))
        if fx is None:
            return {"error": f"The set has no fixture called {light.get('fixture')}"}, 400
        if why := bench.refusal(fx):
            return {"error": why}, 400
        if not light.get("follows"):
            out.append({"fixture": fx["id"], **bench.values(fx, light)})
            continue
        lead = orders.get(light["follows"].get("fixture"))
        if lead is None or lead is light or lead.get("follows") or lead["fixture"] not in fixtures:
            return {"error": f"{fx['id']} can't follow {light['follows'].get('fixture')}"}, 400
        out.append({"fixture": fx["id"], **bench.following(fx, light, fixtures[lead["fixture"]], lead)})
    if body.get("preview"):
        return {"lights": out, "seconds": 0}
    now = time.monotonic()
    with _test_lock:
        _test["rig"] = rig
        _test["lit"] = {v["fixture"]: now + TEST_SECONDS for v in out}
        _test["raw"] = {v["fixture"]: (v["values"], set()) for v in out}
        _test["aim"], _test["cells"] = {}, {}
        strike = {fid: now + lamps.STRIKE_S for fid in body.get("strike") or [] if fid in _test["lit"]}
        _test["strike"] = {fid: t for fid, t in _test["strike"].items() if fid in _test["lit"]} | strike
        if _test["lit"] and not (_test["thread"] and _test["thread"].is_alive()):
            _test["thread"] = threading.Thread(target=_test_loop, daemon=True)
            _test["thread"].start()
    return {"lights": out, "seconds": TEST_SECONDS}


SWEEP_HOLD_S, SWEEP_MOVE_S = 1.5, 2.0  # the pan test: held straight out, turned, held there, turned back


def _aim_now(aim, now: float):
    """A lit head's pan and tilt now: as it was given, or along the pan test's sweep (eased, motor degrees)."""
    if not isinstance(aim, dict):
        return aim
    (p0, t0), (p1, t1) = aim["sweep"]
    cycle = 2 * (SWEEP_HOLD_S + SWEEP_MOVE_S)
    t = (now - aim["t0"]) % cycle
    if t < SWEEP_HOLD_S:
        k = 0.0
    elif t < SWEEP_HOLD_S + SWEEP_MOVE_S:
        k = (t - SWEEP_HOLD_S) / SWEEP_MOVE_S
    elif t < 2 * SWEEP_HOLD_S + SWEEP_MOVE_S:
        k = 1.0
    else:
        k = 1.0 - (t - 2 * SWEEP_HOLD_S - SWEEP_MOVE_S) / SWEEP_MOVE_S
    k = k * k * (3 - 2 * k)
    return p0 + (p1 - p0) * k, t0 + (t1 - t0) * k


def _wiring(rig: dict) -> str:
    """Where a layout's DMX goes and what is patched: the same, and the light test's output stays open."""
    from amadeus.dmx import outputs

    keys = ("id", "fixture", "mode", "universe", "address")
    return json.dumps(
        [outputs._specs(rig), rig.get("artnet"), [[f.get(k) for k in keys] for f in rig["fixtures"]]], sort_keys=True
    )


def _test_loop():
    from amadeus.dmx import lamps
    from amadeus.dmx.artnet import hold, release
    from amadeus.dmx.outputs import open_output
    from amadeus.engine.state import State

    rig, sender, wiring = None, None, ""
    try:
        while True:
            with _test_lock:
                now = time.monotonic()
                for fid, until in list(_test["lit"].items()):
                    if until < now:
                        del _test["lit"][fid]
                lit, raw, aim, cells = set(_test["lit"]), dict(_test["raw"]), dict(_test["aim"]), dict(_test["cells"])
                strike = {fid for fid, until in _test["strike"].items() if until > now}
                # every call brings the layout again: only another patch or output opens it anew. Opening it for each
                # value tried blacked the lights out at every step of a slider, and heads jumped home and back
                if _test["rig"] is not rig and (new := _wiring(_test["rig"])) == wiring:
                    rig = _test["rig"]
                elif _test["rig"] is not rig:
                    wiring = new
                    if sender:
                        sender.blackout(sorted({f["universe"] for f in rig["fixtures"]}))
                        sender.close()
                    rig, sender = _test["rig"], open_output(_test["rig"], owner=True)
                if not lit:
                    _test["thread"] = None
                    break
            hold(1.0)  # a running show pauses while fixtures are tested
            unis: dict[int, bytearray] = {}
            for f in rig["fixtures"]:
                buf = unis.setdefault(f["universe"], bytearray(512))
                if f["id"] in raw:  # as they are: the mapper tries what a channel does
                    fxlib.test_raw(buf, f, *raw[f["id"]])
                elif f["id"] in lit:
                    fxlib.test_light(buf, f, aim=_aim_now(aim.get(f["id"]), now), colors=cells.get(f["id"]))
                else:  # dark, and heads where a blackout leaves them (DMX 0): they don't move on every test
                    fxlib.patch(buf, f, {e["id"]: State(pan=0.0, tilt=0.0) for e in fxlib.expand(f)})
            if strike:
                struck = {"fixtures": [f for f in rig["fixtures"] if f["id"] in strike]}
                for u, vals in lamps.strike_values(struck).items():
                    for i, v in vals.items():
                        unis[u][i] = v
            sender.send(unis)
            time.sleep(0.025)
    finally:
        if sender:
            sender.blackout(sorted({f["universe"] for f in rig["fixtures"]}))
            sender.close()
        release()


def get_limiter(req=None):
    """The brightness limiter (dmx/limiter.py): {"level": 0.05..1}, 1 is off."""
    from amadeus.dmx import limiter

    return {"level": limiter.read()}


def set_limiter(req):
    """{"level": 0.05..1}: the ceiling every light is limited to, in every running engine (1: off)."""
    from amadeus.dmx import limiter

    level = limiter.save(req.body().get("level", 1.0))
    event(f"{req.client} brightness limiter: " + ("off" if level >= 1.0 else f"{round(level * 100)}%"))
    return {"level": level}


def get_groups(req=None):
    """The rig's groups of lights and what is set for each (rig/group_settings.py): {"rig", "groups": [{name, heads,
    cls, ids, lead, max}]}."""
    from amadeus.rig import group_settings
    from amadeus.rig.loader import load_rig_dict

    try:
        rig = load_rig_dict(req.show.load())
    except (OSError, ValueError, KeyError, SystemExit) as e:
        return {"rig": getattr(req.show, "rig", ""), "groups": [], "problem": str(e)}
    return {"rig": getattr(req.show, "rig", ""), "groups": group_settings.light_groups(rig)}


def layout_groups(req):
    """{"rig": <combined dict>}: the groups of lights on a layout as the rig editor has it, saved or not (the editor's
    group table): {"groups": [{name, heads, cls, ids, auto, how, lead, max}]}."""
    from amadeus.rig import group_settings
    from amadeus.rig.loader import load_rig_dict

    try:
        rig = load_rig_dict(req.body()["rig"])
    except (OSError, ValueError, KeyError, TypeError, SystemExit) as e:
        return {"groups": [], "problem": str(e)}
    return {"groups": group_settings.light_groups(rig)}


def set_groups(req):
    """{"name", "lead"?: bool, "max"?: 0.05..1}: one group's settings, saved in the rig; a running show follows."""
    from amadeus.rig import group_settings, store

    body = req.body()
    name = str(body.get("name") or "").strip()
    if not name:
        return {"saved": False, "problems": ["which group?"]}
    if getattr(req.show, "file", None):
        return {"saved": False, "problems": ["an old combined rig file: open it as a set and a rig first"]}
    rig_name = req.show.rig or store.rigs.active()
    doc = store.rigs.load(rig_name)
    groups = group_settings.change(doc, name, body.get("lead"), body.get("max"))
    store.rigs.save(rig_name, doc)  # (a running show follows the file: show/live.py)
    s = groups.get(name, {})
    event(f"{req.client} group {name}: " + ", ".join(
        [*(["main character"] if s.get("lead") else []), f"max {round(s.get('max', 1.0) * 100)}%"]))  # fmt: skip
    return {"saved": True, "groups": groups}


def get_main(req=None):
    """What the show can be built around on this rig, and what it is: {"rig", "current": "model:<key>" |
    "group:<name>" | "", "choices": [{id, label, kind, ids}]} (rig/group_settings.py)."""
    from amadeus.rig import group_settings
    from amadeus.rig.loader import load_rig_dict

    try:
        rig = load_rig_dict(req.show.load())
    except (OSError, ValueError, KeyError, SystemExit) as e:
        return {"rig": getattr(req.show, "rig", ""), "current": "", "choices": [], "problem": str(e)}
    return {"rig": getattr(req.show, "rig", ""), "current": group_settings.current_choice(rig),
            "choices": group_settings.choices(rig)}  # fmt: skip


def set_main(req):
    """{"choice": "model:<key>" | "group:<name>" | ""}: the rig's one main character, saved in the rig; a running
    show plays it from the next track."""
    from amadeus.rig import group_settings, store

    if getattr(req.show, "file", None):
        return {"saved": False, "problems": ["an old combined rig file: open it as a set and a rig first"]}
    rig_name = req.show.rig or store.rigs.active()
    doc = store.rigs.load(rig_name)
    main = group_settings.set_main(doc, str(req.body().get("choice") or ""))
    store.rigs.save(rig_name, doc)
    event(f"{req.client} main character on {rig_name}: " + (", ".join(f"{k} {v}" for k, v in main.items()) if main
                                                            else "nobody"))  # fmt: skip
    return {"saved": True, "current": group_settings.current_choice(doc)}


def page_log(req):
    """Events from the phone page, into the same log."""
    event(f"{req.client} page: {str(req.body().get('event', ''))[:300]}")
    return {"ok": True}


# ---------------------------------------------------------------- linked fixtures (rig/links.py)


def get_links(req):
    """?set=…: {"fixtures": {id: [{"set", "id"}]}, "warnings": overlaps its linked lights have elsewhere}."""
    from amadeus.rig import links, store

    name = store.safe_name(req.query.get("set") or store.sets.active())
    return {"set": name, "fixtures": links.linked_with(name), "warnings": links.overlaps_elsewhere(name)}


def change_links(req):
    """{"set", "unlink": id} · {"set", "from", "ids", "linked"}: bring fixtures of another set in ·
    {"join": id or [ids], "sets": [...], "truth": set}: link lights copied by hand."""
    from amadeus.rig import links, store

    b = req.body()
    try:
        if b.get("unlink"):
            name = store.safe_name(b["set"])
            done = links.unlink(name, str(b["unlink"]))
            event(f"{req.client} set {name}: {b['unlink']} unlinked")
            return {"ok": done}
        if b.get("from"):
            name = store.safe_name(b["set"])
            out = links.copy_in(name, store.safe_name(b["from"]), [str(i) for i in b.get("ids", [])],
                                bool(b.get("linked", True)))  # fmt: skip
            event(f"{req.client} set {name}: {', '.join(out['added']) or 'nothing'} from {b['from']}")
            return out
        if b.get("join"):
            ids = [str(i) for i in b["join"]] if isinstance(b["join"], list) else str(b["join"])
            out = links.join(ids, [store.safe_name(s) for s in b.get("sets", [])], store.safe_name(b["truth"]))
            event(f"{req.client} linked {len(out['links'])} lights in {', '.join(out['sets'])}")
            return out
    except links.LinkError as e:
        return {"error": str(e)}, 400
    return {"error": "nothing to do"}, 400


def get_duplicates(req=None):
    """Fixtures with the same name and model in several sets, not linked: probably one light copied by hand."""
    from amadeus.rig import links

    return {"duplicates": links.duplicates()}


def combine_sets(req):
    """{"base", "others", "same"?, "preview": true}: what combining would make · {"name", "base", "others",
    "same"?, "moves"?}: make it (a new set of the same lights, linked; hung on every rig they hang on)."""
    from amadeus.rig import links, store

    b = req.body()
    if req.fixed:
        return {"error": f"this server was started for {req.fixed.label}"}, 409
    base = store.safe_name(b["base"])
    others = [store.safe_name(o) for o in b.get("others", [])]
    same = b.get("same")
    try:
        if b.get("preview"):
            return links.combine_plan(base, others, same)
        out = links.combine(b["name"], base, others, same, b.get("moves") or {})
    except links.LinkError as e:
        return {"error": str(e)}, 400
    event(f"{req.client} set: {out['name']} combined from {base} + {', '.join(others)}")
    return out


GET = {
    "/api/rig": get_rig,
    "/api/directors": directors,
    "/api/ai-key": ai_key,
    "/api/outputs": outputs_info,
    "/api/devices": get_devices,
    "/api/sets": list_sets,
    "/api/rigs": list_sets,
    "/api/limiter": get_limiter,
    "/api/groups": get_groups,
    "/api/main-character": get_main,
    "/api/hangsheet": hang_sheet,
    "/api/links": get_links,
    "/api/links/duplicates": get_duplicates,
}
POST = {
    "/api/rig": save_rig,
    "/api/director": set_director,
    "/api/sets": change_sets,
    "/api/rigs": change_rigs,
    "/api/automount": automount,
    "/api/hangsheet": hang_sheet,
    "/api/hangcheck": hang_check,
    "/api/hangcheck/fix": hang_check_fix,
    "/api/autopatch": autopatch,
    "/api/discover": discover,
    "/api/identify": identify,
    "/api/test-light": test_light,
    "/api/bench": bench_lights,
    "/api/log": page_log,
    "/api/devices": save_devices,
    "/api/fixture/rename": rename_fixture,
    "/api/limiter": set_limiter,
    "/api/groups": set_groups,
    "/api/main-character": set_main,
    "/api/groups/layout": layout_groups,
    "/api/links": change_links,
    "/api/sets/combine": combine_sets,
}
