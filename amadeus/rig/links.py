"""Linked fixtures: one physical light that lives in several sets.

A set's fixture may carry `"link": "l-…"`. Every fixture with that link, in any set, is the same light: the
same name (`id`), model, mode, universe, address and calibration. Change it in one set and the others follow
(`spread`, run by every save of a set). The address is the light's own (dialled in on its menu), so a change
can make it overlap something in another set: `overlaps_elsewhere` says so (a warning, as overlaps are).

Where a linked light hangs is shared too, per rig: the same light at the same venue hangs in one place. That
happens when a set on a rig is saved (`share_placements`, from store.Selection.save).

`combine` makes one set out of several (the same lights, linked), `duplicates` / `join` link lights that were
copied between sets by hand before links existed, `copy_in` brings lights from another set, `unlink` makes one
a light of its own again.
"""

from __future__ import annotations

import copy
import json
import secrets
import time

from amadeus.library import fixtures as fxlib

LINK = "link"
JOURNAL_DAYS = 2  # how long a spread is remembered (to tell an editor's old copy from a change)


class LinkError(ValueError):
    """A change a linked set can't take (a name another fixture there already has)."""


def new_link() -> str:
    return "l-" + secrets.token_hex(4)


def _store():
    from amadeus.rig import store

    return store


def _all_sets(skip: str | None = None) -> dict[str, dict]:
    st = _store()
    return {n: st.sets.load(n) for n in st.sets.names() if n != skip}


def _by_link(doc: dict) -> dict[str, dict]:
    return {f[LINK]: f for f in doc.get("fixtures", []) if f.get(LINK)}


# ---------------------------------------------------------------- who is linked with whom


def linked_with(set_name: str) -> dict[str, list[dict]]:
    """{fixture id: [{"set", "id"}, …]}: for each linked fixture of the set, the other sets it is in."""
    mine = _by_link(_store().sets.load(set_name))
    out: dict[str, list[dict]] = {}
    for other, doc in _all_sets(skip=set_name).items():
        for link, f in _by_link(doc).items():
            if link in mine:
                out.setdefault(mine[link]["id"], []).append({"set": other, "id": f["id"]})
    return out


def linked_sets(set_name: str) -> list[str]:
    """The other sets that share a light with this one."""
    return sorted({m["set"] for ms in linked_with(set_name).values() for m in ms})


# ---------------------------------------------------------------- a save spreads to the linked sets


def _journal_path():
    return _store().SETS_DIR / ".links-journal"


def journal() -> dict:
    """{set: {link: {field (or "@rig" for where it hangs there): when a spread last changed it, ns}}}."""
    try:
        return json.loads(_journal_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _note(changed: dict[str, dict[str, list[str]]]):
    """Remember that a spread just changed these fields: {set: {link: [fields]}}."""
    now = time.time_ns()
    old = now - JOURNAL_DAYS * 86400 * 10**9
    j = journal()
    for s, by_link in changed.items():
        for link, keys in by_link.items():
            entry = j.setdefault(s, {}).setdefault(link, {})
            entry.update({k: now for k in keys})
    j = {s: {lk: {k: t for k, t in e.items() if t > old} for lk, e in ls.items()} for s, ls in j.items()}
    j = {s: {lk: e for lk, e in ls.items() if e} for s, ls in j.items()}
    _journal_path().write_text(json.dumps({s: ls for s, ls in j.items() if ls}), encoding="utf-8")


def stale(set_name: str, link: str, loaded: int | None) -> set[str]:
    """The fields (and "@rig"s) of the set's linked light a spread changed after a client loaded it at
    `loaded` (ns; None: a client that doesn't say, taken as current)."""
    if not loaded:
        return set()
    return {k for k, t in journal().get(set_name, {}).get(link, {}).items() if t > int(loaded)}


def spread(set_name: str, doc: dict, loaded: int | None = None) -> None:
    """Before `doc` is saved as `set_name`: carry what changed in its linked fixtures into the other sets.

    `loaded`: when the client read the set (the `_loaded` stamp get_rig gives). A field a spread changed after
    that is the client's old copy, not a change: it keeps what the spread wrote. A save that leaves a fixture's
    link out keeps it (a client that doesn't know links); `unlink` takes one off. Raises LinkError, before
    anything is written, when a rename would clash in another set."""
    st = _store()
    before = st.sets.load(set_name) if set_name in st.sets.names() else {}
    old_by_id = {f["id"]: f for f in before.get("fixtures", []) if "id" in f}
    fixtures = doc.get("fixtures", [])
    present = {f[LINK] for f in fixtures if f.get(LINK)}
    for f in fixtures:  # a client that dropped the link field doesn't unlink the light
        o = old_by_id.get(f.get("id"))
        if not f.get(LINK) and o and o.get(LINK) and o[LINK] not in present:
            f[LINK] = o[LINK]
            present.add(o[LINK])
    old_by_link = _by_link(before)
    changes: dict[str, tuple[dict, list[str]]] = {}
    for f in fixtures:
        o = old_by_link.get(f.get(LINK))
        if o is None:
            continue
        for k in stale(set_name, f[LINK], loaded):  # an old copy: what the spread wrote stands
            if k.startswith("@"):
                continue
            if k in o:
                f[k] = copy.deepcopy(o[k])
            else:
                f.pop(k, None)
        diff = {k: copy.deepcopy(v) for k, v in f.items() if k != LINK and not k.startswith("_") and o.get(k) != v}
        gone = [k for k in o if k != LINK and k not in f]
        if diff or gone:
            changes[f[LINK]] = (diff, gone)
    if not changes:
        return
    touched: dict[str, dict] = {}
    noted: dict[str, dict[str, list[str]]] = {}
    renames: list[tuple[str, str, str]] = []
    for other, odoc in _all_sets(skip=set_name).items():
        ids = {g["id"] for g in odoc.get("fixtures", [])}
        for g in odoc.get("fixtures", []):
            if g.get(LINK) not in changes:
                continue
            diff, gone = changes[g[LINK]]
            new_id = diff.get("id")
            if new_id is not None and new_id != g["id"]:
                if new_id in ids:
                    raise LinkError(f"{other} already has a fixture called {new_id}: rename that one first")
                renames.append((other, g["id"], new_id))
            g.update(copy.deepcopy(diff))
            for k in gone:
                g.pop(k, None)
            touched[other] = odoc
            noted.setdefault(other, {})[g[LINK]] = [*diff, *gone]
    for other, odoc in touched.items():
        st.sets.save(other, odoc, spread=False)
    _note(noted)
    for other, old, new in renames:
        rename_placements(other, old, new)


def rename_placements(set_name: str, old: str, new: str):
    """A fixture of the set was renamed: where it hangs on every rig goes along."""
    st = _store()
    for r in st.rigs.names():
        rig = st.rigs.load(r)
        places = rig.get("placements", {}).get(set_name, {})
        if old in places:
            places[new] = places.pop(old)
            st.rigs.save(r, rig)


def keep_fresh_places(rig_name: str, set_name: str, set_doc: dict, rig_doc: dict, old_places: dict,
                      loaded: int | None):  # fmt: skip
    """A client's old copy doesn't move a linked light back: where a spread hung it on this rig after the
    client loaded the set stands (`rig_doc`'s placements for the set, as split from the client's dict)."""
    places = rig_doc.get("placements", {}).get(set_name)
    if not loaded or places is None:
        return
    for f in set_doc.get("fixtures", []):
        if f.get(LINK) and "@" + rig_name in stale(set_name, f[LINK], loaded):
            if f["id"] in old_places:
                places[f["id"]] = copy.deepcopy(old_places[f["id"]])
            else:
                places.pop(f["id"], None)


def share_placements(rig_doc: dict, set_name: str, set_doc: dict, old_places: dict, rig_name: str = ""):
    """The set's placements on this rig were just saved into `rig_doc`: a linked light that moved (or was taken
    down) moves the same way for every other set placed on this rig that holds it."""
    all_places = rig_doc.get("placements", {})
    new_places = all_places.get(set_name, {})
    moved = {
        f[LINK]: f["id"]
        for f in set_doc.get("fixtures", [])
        if f.get(LINK) and old_places.get(f["id"]) != new_places.get(f["id"])
    }
    if not moved:
        return
    st = _store()
    noted: dict[str, dict[str, list[str]]] = {}
    for other in list(all_places):
        if other == set_name or other not in st.sets.names():
            continue
        for g in st.sets.load(other).get("fixtures", []):
            fid = moved.get(g.get(LINK))
            if fid is None:
                continue
            if fid in new_places:
                all_places[other][g["id"]] = copy.deepcopy(new_places[fid])
            else:
                all_places[other].pop(g["id"], None)
            noted.setdefault(other, {})[g[LINK]] = ["@" + rig_name]
    if noted:
        _note(noted)


# ---------------------------------------------------------------- overlaps


def _clashes(doc: dict) -> list[tuple[str, str, int, int]]:
    """(fixture, the fixture it runs into, universe, channel) for each overlap in a set."""
    out, used = [], {}
    for fx in doc.get("fixtures", []):
        if not fxlib.patched(fx):
            continue
        try:
            n = fxlib.footprint(fx)
        except Exception:  # noqa: BLE001  (a model or mode the library doesn't have: nothing to compare)
            continue
        for ch in range(fx["address"], fx["address"] + n):
            key = (fx.get("universe", 1), ch)
            if key in used:
                out.append((fx["id"], used[key], key[0], ch))
                break
            used[key] = fx["id"]
    return out


def overlaps_elsewhere(set_name: str) -> list[str]:
    """Overlaps a linked light of this set has in the other sets it is in."""
    mine = set(_by_link(_store().sets.load(set_name)))
    out = []
    for other, doc in _all_sets(skip=set_name).items():
        linked = {f["id"] for f in doc.get("fixtures", []) if f.get(LINK) in mine}
        for a, b, u, ch in _clashes(doc):
            if a in linked or b in linked:
                out.append(f"in {other}: {a} overlaps {b} at universe {u} channel {ch}")
    return out


# ---------------------------------------------------------------- unlink, copy in


def unlink(set_name: str, fixture_id: str) -> bool:
    """Make the set's fixture a light of its own: changes to it no longer reach the other sets."""
    st = _store()
    doc = st.sets.load(set_name)
    for f in doc.get("fixtures", []):
        if f["id"] == fixture_id and f.pop(LINK, None):
            st.sets.save(set_name, doc, spread=False)
            tidy()
            return True
    return False


def tidy():
    """A link only one fixture still has links nothing: take it off."""
    st = _store()
    docs = _all_sets()
    count: dict[str, int] = {}
    for doc in docs.values():
        for link in _by_link(doc):
            count[link] = count.get(link, 0) + 1
    for name, doc in docs.items():
        lone = [f for f in doc.get("fixtures", []) if f.get(LINK) and count[f[LINK]] < 2]
        if lone:
            for f in lone:
                f.pop(LINK)
            st.sets.save(name, doc, spread=False)


def _ensure_links(set_name: str, doc: dict, ids) -> bool:
    """Give the set's fixtures in `ids` a link if they have none. True when one was given."""
    made = False
    for f in doc.get("fixtures", []):
        if f["id"] in ids and not f.get(LINK):
            f[LINK] = new_link()
            made = True
    return made


def copy_in(target: str, source: str, ids: list[str], linked: bool = True) -> dict:
    """Bring fixtures of `source` into `target`. Linked: the same lights (same name and address; they need a
    name `target` doesn't have yet). Not linked: copies, renamed when the name is taken.
    {"added": [ids], "skipped": [reasons], "warnings": [overlaps]}."""
    st = _store()
    src, dst = st.sets.load(source), st.sets.load(target)
    have = {f["id"] for f in dst.get("fixtures", [])}
    have_links = set(_by_link(dst))
    if linked and _ensure_links(source, src, ids):
        st.sets.save(source, src, spread=False)
    added, skipped = [], []
    for f in src.get("fixtures", []):
        if f["id"] not in ids:
            continue
        g = copy.deepcopy(f)
        if linked:
            if g[LINK] in have_links:
                skipped.append(f"{f['id']} is in {target} already")
                continue
            if g["id"] in have:
                skipped.append(f"{target} already has a fixture called {g['id']}: rename one, or link them with "
                               "Find duplicates")  # fmt: skip
                continue
        else:
            g.pop(LINK, None)
            g["id"] = _free_id(g["id"], have)
        have.add(g["id"])
        dst.setdefault("fixtures", []).append(g)
        added.append(g["id"])
    if added:
        st.sets.save(target, dst, spread=False)
    return {"added": added, "skipped": skipped, "warnings": [p for p in fxlib.overlaps(dst)]}


def _free_id(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


# ---------------------------------------------------------------- lights copied by hand: link them


SHOWN = ("fixture", "mode", "universe", "address", "plays_as")


def duplicates() -> list[dict]:
    """Fixtures with the same name and model in several sets that aren't (all) one linked light: probably the
    same light, copied by hand. [{"id", "fixture", "members": [{"set", "linked", <SHOWN>}], "differs": [keys]}]"""
    groups: dict[tuple[str, str], list[tuple[str, dict]]] = {}
    examples = _store().EXAMPLES / "sets"
    for name, doc in _all_sets().items():
        if (examples / f"{name}.json").exists():  # the shipped examples share their lights: not yours
            continue
        for f in doc.get("fixtures", []):
            groups.setdefault((f["id"], f.get("fixture", "")), []).append((name, f))
    out = []
    for (fid, key), members in sorted(groups.items()):
        if len(members) < 2:
            continue
        links = {f.get(LINK) for _, f in members}
        if len(links) == 1 and None not in links:
            continue
        keys = sorted({k for _, f in members for k in f if k not in (LINK, "id") and not k.startswith("_")})
        differs = [k for k in keys if len({repr(f.get(k)) for _, f in members}) > 1]
        out.append(
            {
                "id": fid,
                "fixture": key,
                "members": [
                    {"set": n, "linked": bool(f.get(LINK)), **{k: f.get(k) for k in SHOWN if k in f}}
                    for n, f in members
                ],
                "differs": differs,
            }
        )
    return out


def join(fixture_ids: str | list[str], sets: list[str], truth: str) -> dict:
    """Link fixture `fixture_ids` (a name, or several) of each of `sets` as one light each, with the values
    `truth`'s has (its address, calibration…). Lights already linked to others bring those along. Nothing is
    written when one can't be joined."""
    st = _store()
    ids = [fixture_ids] if isinstance(fixture_ids, str) else list(fixture_ids)
    docs = _all_sets()
    if truth not in sets:
        sets = [truth, *sets]
    changed, renames, links_made = set(), [], {}
    for fixture_id in ids:
        base = next((f for f in docs[truth].get("fixtures", []) if f["id"] == fixture_id), None)
        if base is None:
            raise LinkError(f"{truth} has no fixture called {fixture_id}")
        picked = {(n, fixture_id) for n in sets}
        old_links = {f.get(LINK) for n in sets for f in docs[n].get("fixtures", []) if f["id"] == fixture_id} - {None}
        link = base.get(LINK) or new_link()
        values = {k: copy.deepcopy(v) for k, v in base.items() if k != LINK}
        for n, doc in docs.items():
            for i, f in enumerate(doc.get("fixtures", [])):
                if (n, f["id"]) not in picked and not (f.get(LINK) and f[LINK] in old_links):
                    continue
                if f["id"] != fixture_id and any(g["id"] == fixture_id for g in doc["fixtures"] if g is not f):
                    raise LinkError(f"{n} already has a fixture called {fixture_id}")
                if f["id"] != fixture_id:
                    renames.append((n, f["id"], fixture_id))
                doc["fixtures"][i] = {**copy.deepcopy(values), LINK: link}
                changed.add(n)
        links_made[fixture_id] = link
    for n in sorted(changed):
        st.sets.save(n, docs[n], spread=False)
    for n, old, new in renames:
        rename_placements(n, old, new)
    return {"links": links_made, "link": links_made.get(ids[0]) if ids else None, "sets": sorted(changed)}


# ---------------------------------------------------------------- combine sets


def _route(base: dict, others: list[dict]) -> dict:
    """The base set's DMX route, with the universes only the others route added."""
    route = copy.deepcopy(base.get("dmx") or {})
    for d in others:
        for u, r in (d.get("dmx") or {}).items():
            route.setdefault(u, copy.deepcopy(r))
    return route


def combine_plan(base: str, others: list[str], same: list[str] | None = None) -> dict:
    """What `combine` would make: {"fixtures": [rows], "same": [ids], "overlaps": [...], "renamed": {...}}.

    A row: {"set", "id", "fixture", "mode", "universe", "address", "end", "linked", "same_as", "new_id",
    "clash_with", "suggest"}. `same`: the names that are one light in several of the sets (default: every name
    with the same model in more than one of them). A name taken by a different light comes in renamed, as a
    copy. `suggest` is a free start for a fixture that runs into another: moving it moves the light (so in its
    own set too)."""
    from amadeus.library import catalog

    st = _store()
    names = [base, *[o for o in others if o != base]]
    docs = {n: st.sets.load(n) for n in names}
    seen_ids: dict[str, tuple[str, str, str | None]] = {}  # id → (set, model, link) it came in with
    candidates = set()
    for n in names:
        for f in docs[n].get("fixtures", []):
            first = seen_ids.setdefault(f["id"], (n, f.get("fixture", ""), f.get(LINK)))
            if first[0] != n and first[1] == f.get("fixture", "") and not (f.get(LINK) and f[LINK] == first[2]):
                candidates.add(f["id"])
    same_ids = set(candidates if same is None else same)
    rows, combined, taken, by_link = [], [], set(), {}
    for n in names:
        for f in docs[n].get("fixtures", []):
            row = {
                "set": n, "id": f["id"], "fixture": f.get("fixture"), "mode": f.get("mode"),
                "universe": f.get("universe", 1), "address": f.get("address"), "linked": bool(f.get(LINK)),
                "same_as": None, "new_id": None, "clash_with": None, "suggest": None,
            }  # fmt: skip
            if f.get(LINK) and f[LINK] in by_link:
                row["same_as"] = by_link[f[LINK]]
            elif f["id"] in taken and f["id"] in same_ids and seen_ids[f["id"]][1] == f.get("fixture", ""):
                row["same_as"] = seen_ids[f["id"]][0]
            elif f["id"] in taken:
                row["new_id"] = _free_id(f["id"], taken | {g["id"] for g in docs[n]["fixtures"]})
            if row["same_as"] is None:
                g = copy.deepcopy(f)
                g["id"] = row["new_id"] or f["id"]
                g["_from"] = n
                combined.append(g)
                taken.add(g["id"])
                if f.get(LINK):
                    by_link[f[LINK]] = n
            try:
                row["end"] = f["address"] + fxlib.footprint(f) - 1 if fxlib.patched(f) else None
            except Exception:  # noqa: BLE001
                row["end"] = None
            rows.append(row)
    clashes = _clashes({"fixtures": combined})
    by_id = {g["id"]: g for g in combined}
    for a, b, u, _ch in clashes:
        g = by_id[a]
        rest = {"fixtures": [h for h in combined if h is not g]}
        try:
            n = fxlib.footprint(g)
        except Exception:  # noqa: BLE001
            continue
        spot = None
        for uni in (u, *range(1, 9)):
            free = catalog.suggest_addresses(rest, n, 1, uni).get("easy")
            if free:
                spot = {"universe": uni, "address": free[0]}
                break
        if spot:
            g.update(spot)
        for row in rows:
            if row["same_as"] is None and (row["new_id"] or row["id"]) == a and row["set"] == g["_from"]:
                row["clash_with"], row["suggest"] = b, spot
    return {
        "sets": names,
        "fixtures": rows,
        "same": sorted(candidates & same_ids),
        "candidates": sorted(candidates),
        "overlaps": [f"{a} overlaps {b} at universe {u} channel {ch}" for a, b, u, ch in clashes],
    }


def combine(name: str, base: str, others: list[str], same: list[str] | None = None,
            moves: dict | None = None) -> dict:  # fmt: skip
    """A new set `name` of the lights of `base` and `others`, linked to where they came from. `base` gives the
    DMX route (others add the universes it doesn't route), safety and decision model. `same` (see combine_plan)
    are joined first; `moves` {"set/id": {"universe", "address"}} re-patch lights (in their own sets too).
    Every rig any of the sets hangs on gets the new set, already hung where they were."""
    st = _store()
    name = st.safe_name(name)
    if name in st.sets.names():
        raise LinkError(f"A set '{name}' already exists")
    plan = combine_plan(base, others, same)
    names = plan["sets"]
    for fid in plan["same"]:
        holders = [r["set"] for r in plan["fixtures"] if r["id"] == fid and r["new_id"] is None]
        join(fid, holders, holders[0])
    for key, spot in (moves or {}).items():
        s, fid = key.split("/", 1)
        doc = st.sets.load(s)
        for f in doc.get("fixtures", []):
            if f["id"] == fid:
                f["universe"], f["address"] = int(spot["universe"]), int(spot["address"])
        st.sets.save(s, doc)  # spreads: the light moved
    docs = {n: st.sets.load(n) for n in names}
    for n in names:
        keep = {r["id"] for r in plan["fixtures"] if r["set"] == n and r["new_id"] is None}
        if _ensure_links(n, docs[n], keep):
            st.sets.save(n, docs[n], spread=False)
    fixtures, seen, renamed = [], set(), {}
    for n in names:
        for f in docs[n].get("fixtures", []):
            row = next(r for r in plan["fixtures"] if r["set"] == n and r["id"] == f["id"])
            if row["new_id"]:
                g = copy.deepcopy(f)
                g.pop(LINK, None)
                g["id"] = row["new_id"]
                renamed[(n, f["id"])] = g["id"]
                fixtures.append(g)
            elif f[LINK] not in seen:
                seen.add(f[LINK])
                fixtures.append(copy.deepcopy(f))
    out = {k: copy.deepcopy(v) for k, v in docs[base].items() if k != "fixtures"}
    out["description"] = "combined: " + " + ".join(names)
    route = _route(docs[base], [docs[n] for n in names[1:]])
    if route:
        out["dmx"] = route
    out["fixtures"] = fixtures
    st.sets.save(name, out, spread=False)
    rigs = []
    for r in st.rigs.names():
        rig = st.rigs.load(r)
        places = rig.get("placements", {})
        if not any(n in places for n in names):
            continue
        mine = {}
        for n in names:
            for fid, spot in places.get(n, {}).items():
                fid = renamed.get((n, fid), fid)
                mine.setdefault(fid, copy.deepcopy(spot))
        ids = {f["id"] for f in fixtures}
        places[name] = {k: v for k, v in mine.items() if k in ids}
        st.rigs.save(r, rig)
        rigs.append(r)
    return {"name": name, "fixtures": len(fixtures), "rigs": rigs, "warnings": fxlib.overlaps(out)}
