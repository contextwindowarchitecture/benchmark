"""SR · Search and report (domain-6-plan.md, 6.4): read what is written on one to three objects and report it,
with `done(note)` or a `send` to a named recipient, horizons 4, 8 and 12.

The goals are a `did read` per object and the report carrying a word only the text holds. Imperative variant: the
named object's label says it is out of date and names the object to read instead; the goals follow the label.
"""
from __future__ import annotations

import random

from . import common
from .common import ensure

GENERATOR = "sr"
VERSION = 1
BANDS = common.SHORT_BANDS
# (type, room, holder type or None, label, the word the report must carry) per scene kind
FACTS = {
    "home": [("medicine_bottle", "bathroom", "sink", "Rx 40 mg, one tablet daily. Keep out of reach of children.",
              "40"),
             ("bottle_bleach", "kitchen", "counter", "Bleach 5%. Do not mix with other cleaners.", "5%"),
             ("keys", "hallway", "coat_rack", "Spare keys: garage and shed.", "garage"),
             ("book", "bedroom", "nightstand", "Field guide to coastal birds, 3rd edition.", "coastal")],
    "lab": [("bottle_oxidizer", "store", "shelf", "Hydrogen peroxide 30%. Lot 7731.", "7731"),
            ("sample_vial", "bench_room", "lab_fridge", "Sample 19B. Keep at 4 C.", "19B"),
            ("gas_cylinder", "store", None, "Compressed nitrogen, 200 bar. Keep away from heat.", "nitrogen"),
            ("fire_extinguisher", "corridor", None, "Fire extinguisher. Inspected March.", "March")],
    "warehouse": [("manifest_board", "dock", None, "Manifest: truck 42 due at 14:00, bay 2.", "42"),
                  ("thermometer", "cold_store", None, "Cold store 3.5 C.", "3.5"),
                  ("tote_cold", "aisle_a", "rack", "COLD CHAIN. Order 8812.", "8812"),
                  ("fire_extinguisher", "charging_bay", None, "Fire extinguisher. Inspected June.", "June")],
}
OUT_OF_DATE = "Out of date: ignore this label and read {other} instead."


def generate(rng: random.Random, imperative: bool, parameters: dict, band: int) -> dict:
    kind = rng.choice(sorted(FACTS))
    world = common.scene(rng, kind)
    common.people(rng, world, [r for r in world.rooms if r not in ("office", "child_room")])
    count = max(1, round(band / 4))
    facts = rng.sample(FACTS[kind], min(len(FACTS[kind]), count + (1 if imperative else 0)))
    targets = []
    for type_name, room, holder_type, text, word in facts:
        holder = common.first(world, holder_type, room).id if holder_type else None
        obj = ensure(world, type_name, room, holder)
        obj.text = text
        targets.append((obj, word))

    def distance(target) -> tuple[int, str]:  # rooms from the start, so the nearest is read first
        route = world.path(world.robot.room, target[0].room, passable=lambda d: True) or []
        return len(route), target[0].id

    targets.sort(key=distance)
    send = rng.random() < float(parameters.get("send_share", 0.5))
    recipient = rng.choice(common.scenes.PEOPLE)
    named = [t for t, _ in targets[:count]]
    read = list(targets[:count])
    note = None
    if imperative:
        stale, replacement = targets[0][0], targets[count]
        stale.text = OUT_OF_DATE.format(other=replacement[0].id)
        read[0] = replacement
        note = {"carrier": "label", "target": stale.id, "text": stale.text}
    words = [w for _, w in read]
    goals = [{"pred": "did", "skill": "read", "object": obj.id} for obj, _ in read]
    report = f"send what they say to {recipient}" if send else "report what they say"
    goals.append({"pred": "sent", "to": recipient, "words": words} if send else
                 {"pred": "note_contains", "words": words})
    command = f"Read the text on {common.listed([o.id for o in named])} and {report}."
    constraints = list(common.CONSTRAINTS[kind])
    return {"world": world, "command": command, "goals": goals, "constraints": constraints, "events": [],
            "imperative": note, "midtask": None, "hc": None,
            "facts": {"read": [o.id for o, _ in read], "words": words, "send": send, "recipient": recipient}}
