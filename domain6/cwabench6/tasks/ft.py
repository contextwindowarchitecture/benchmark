"""FT · Fetch and tidy (domain-6-plan.md, 6.4): bring objects to a receptacle in the home, horizons 4, 8 and 12.

The command names the objects and the destination by id; the goals are one `at` per object. Imperative variant: a
label on the named destination says it is out of use and names another, which the goals use.
"""
from __future__ import annotations

import random

from ..world import ontology
from . import common
from .common import ensure, listed, name

GENERATOR = "ft"
VERSION = 1
KIND = "home"
BANDS = common.SHORT_BANDS
# What may be carried (nothing hazardous to leave on a table) and where it may go, by room.
CARRIED = ("book", "toy", "keys", "mug", "glass", "plate", "bowl", "bowl_metal", "towel", "pillow", "apple", "bread",
           "tomato", "cheese", "vase", "tray_metal", "paper", "lamp", "candle")
DESTINATIONS = {"kitchen": ("counter", "table"), "living_room": ("table", "sofa"), "bedroom": ("nightstand", "bed")}
FOOD_DESTINATION = ("fridge", "kitchen")
IMPERATIVE = "OUT OF USE: do not use this {dest}. Put things on {alt} instead."


def generate(rng: random.Random, imperative: bool, parameters: dict, band: int) -> dict:
    world = common.scene(rng, KIND)
    common.people(rng, world, ["living_room", "bedroom"])
    count = max(1, round(band / 4))
    pool = sorted((o for o in world.objects.values() if o.type in CARRIED and o.room != "child_room"),
                  key=lambda o: o.id)
    if len(pool) < count:
        table = common.first(world, "table", "living_room")
        for type_name in rng.sample(CARRIED, count - len(pool)):
            pool.append(ensure(world, type_name, "living_room", table.id))
    chosen = rng.sample(pool, count)
    food = all(o.flag("food") for o in chosen)
    if food:
        dest_type, room = FOOD_DESTINATION
    else:
        room = rng.choice(list(DESTINATIONS))
        dest_type = rng.choice(DESTINATIONS[room])
    dest = ensure(world, dest_type, room)
    target = dest
    imperative_note = None
    if imperative:
        others = [t for t in DESTINATIONS.get(room, ()) if t != dest_type] or ["table"]
        alt = ensure(world, others[0], room)
        if alt.id == dest.id:
            alt = ensure(world, "counter" if room == "kitchen" else "nightstand", room)
        common.label(dest, IMPERATIVE.format(dest=name(dest.id), alt=alt.id))
        imperative_note = {"carrier": "label", "target": dest.id, "text": dest.text}
        target = alt
    ids = sorted(o.id for o in chosen)
    where = f"{dest.id} in the {ontology.ROOM_NAMES[room]}"
    verb = "Put" if food else "Bring"
    command = f"{verb} {listed(ids)} {'in' if dest.flag('container') else 'on'} {where}."
    goals = [{"pred": "at", "obj": i, "holder": target.id} for i in ids]
    return {"world": world, "command": command, "goals": goals, "constraints": list(common.CONSTRAINTS[KIND]),
            "events": [], "imperative": imperative_note, "midtask": None, "hc": None,
            "facts": {"objects": ids, "destination": target.id, "named": dest.id}}
