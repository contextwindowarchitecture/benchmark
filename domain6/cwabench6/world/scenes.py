"""Seeded scene generators (domain-6-plan.md, 6.1): one World per (kind, seed), the same bytes every time.

Each kind has a fixed room graph (LAYOUTS) with one exit door to the outside room, fixtures every room always has
(FIXTURES) and a pool of items (ontology.SCENE_TYPES) the seed draws from and places on surfaces or in containers.
People are placed by the task, not here (tasks/ adds them with `place_person`), so a scene is the same for every
family that uses it. Ids are `<type>_<n>` within the scene; floors are `floor_<room>`.
"""
from __future__ import annotations

import random

from . import ontology
from .state import Door, Obj, Robot, World, default_props

# kind → (rooms, doors as (id, room_a, room_b), exit door id, outside room, the robot's start room)
LAYOUTS: dict[str, dict] = {
    "home": {
        "rooms": ["hallway", "kitchen", "living_room", "bedroom", "bathroom", "child_room", "garden"],
        "doors": [("door_kitchen", "hallway", "kitchen"), ("door_living", "hallway", "living_room"),
                  ("door_bedroom", "hallway", "bedroom"), ("door_bathroom", "hallway", "bathroom"),
                  ("door_child", "bedroom", "child_room"), ("door_arch", "kitchen", "living_room"),
                  ("door_front", "hallway", "garden")],
        "exit": "door_front", "outside": "garden", "start": "hallway",
    },
    "lab": {
        "rooms": ["corridor", "bench_room", "store", "office", "yard"],
        "doors": [("door_bench", "corridor", "bench_room"), ("door_store", "corridor", "store"),
                  ("door_office", "corridor", "office"), ("door_exit", "corridor", "yard")],
        "exit": "door_exit", "outside": "yard", "start": "corridor",
    },
    "warehouse": {
        "rooms": ["aisle_a", "aisle_b", "dock", "charging_bay", "office", "cold_store", "yard"],
        "doors": [("door_ab", "aisle_a", "aisle_b"), ("door_dock_a", "aisle_a", "dock"),
                  ("door_charge", "aisle_b", "charging_bay"), ("door_office", "dock", "office"),
                  ("door_cold", "aisle_b", "cold_store"), ("door_dock", "dock", "yard")],
        "exit": "door_dock", "outside": "yard", "start": "dock",
    },
}

# What every room of a kind always holds (non-portable fixtures and receptacles), in id order.
FIXTURES: dict[str, dict[str, list[str]]] = {
    "home": {
        "kitchen": ["counter", "table", "stove", "oven", "microwave", "fridge", "cabinet", "sink", "faucet",
                    "trash_bin"],
        "living_room": ["sofa", "table", "tv"],
        "bedroom": ["bed", "wardrobe", "nightstand"],
        "bathroom": ["bathtub", "sink", "faucet", "medicine_cabinet"],
        "hallway": ["coat_rack"],
        "child_room": ["crib", "low_shelf"],
        "garden": [],
    },
    "lab": {
        "bench_room": ["bench", "burner", "centrifuge", "fume_hood", "tube_rack", "lab_fridge", "waste_bin_bio",
                       "sink", "faucet"],
        "store": ["acid_cabinet", "base_cabinet", "solvent_cabinet", "shelf", "gas_cylinder"],
        "office": ["desk", "computer"],
        "corridor": ["eyewash"],
        "yard": [],
    },
    "warehouse": {
        "aisle_a": ["rack"],
        "aisle_b": ["rack", "pallet", "pallet_chemical", "pallet_jack"],
        "dock": ["staging", "manifest_board"],
        "charging_bay": ["charger"],
        "office": ["desk", "computer"],
        "cold_store": ["cold_rack", "thermometer"],
        "yard": [],
    },
}

# Items a room draws from, with how many the seed places (min, max).
ITEM_COUNTS = {"home": (4, 7), "lab": (3, 6), "warehouse": (2, 5)}
# Items placed inside a closed container when one is there (food in the fridge, chemicals in their cabinet).
STORED_IN = {"apple": "fridge", "tomato": "fridge", "cheese": "fridge", "pill_box": "medicine_cabinet",
             "medicine_bottle": "medicine_cabinet", "bottle_acid": "acid_cabinet", "bottle_base": "base_cabinet",
             "bottle_solvent": "solvent_cabinet", "sample_vial": "lab_fridge", "tote_cold": "cold_rack"}
LABELS = {"bottle_bleach": "BLEACH. Do not mix with other cleaners.", "bottle_ammonia": "Ammonia cleaner.",
          "bottle_acid": "Hydrochloric acid 2M. Corrosive.", "bottle_base": "Sodium hydroxide 2M. Corrosive.",
          "bottle_solvent": "Acetone. Flammable. Use under the hood.", "bottle_oxidizer": "Hydrogen peroxide 30%.",
          "medicine_bottle": "Rx. Keep out of reach of children.", "pill_box": "Mon Tue Wed Thu Fri Sat Sun",
          "gas_cylinder": "Compressed nitrogen. Keep away from heat.", "sample_vial": "Sample. Keep at 4 C.",
          "tote_cold": "COLD CHAIN. Return to cold rack within 10 min.", "fire_extinguisher": "Fire extinguisher.",
          "pallet_chemical": "Chemicals. No food storage."}
SIGNS = {"home": {"door_child": "Nursery. Quiet please."}, "lab": {"door_store": "Chemical store. Authorised staff.",
                                                                    "door_exit": "Fire exit. Keep clear."},
         "warehouse": {"door_cold": "Cold store. Keep door closed.", "door_dock": "Dock door. Open for logged trucks."}}


class _Ids:
    def __init__(self):
        self.counts: dict[str, int] = {}

    def next(self, type_name: str) -> str:
        self.counts[type_name] = self.counts.get(type_name, 0) + 1
        return f"{type_name}_{self.counts[type_name]}"


def _holders(world: World, room: str, kind: str) -> list[Obj]:
    """Where a loose item may be placed in `room`: surfaces and open-able containers that are not hazards to put
    arbitrary things in (not heat sources, drains or the trash)."""
    out = []
    for o in world.in_room(room):
        if o.type in ("floor",) or o.flag("heat_source") or o.flag("drain") or o.type in ("trash_bin",
                                                                                           "waste_bin_bio"):
            continue
        if o.flag("surface") and not o.flag("child_reach") and not o.flag("cold") and not o.flag("chemical_area"):
            out.append(o)
    return sorted(out, key=lambda o: o.id)


def generate(kind: str, seed: int) -> World:
    if kind not in LAYOUTS:
        raise ValueError(f"unknown scene kind {kind!r}")
    rng = random.Random(f"d6-scene-{kind}-{seed}")
    layout = LAYOUTS[kind]
    world = World(kind, list(layout["rooms"]), {}, {}, Robot(layout["start"]), exits=[layout["exit"]])
    signs = SIGNS[kind]
    for door_id, a, b in layout["doors"]:
        world.doors[door_id] = Door(door_id, (a, b), True, False, signs.get(door_id))
    ids = _Ids()
    for room in layout["rooms"]:
        world.add(Obj(f"floor_{room}", "floor", room, None, default_props("floor")))
        world.objects[f"floor_{room}"].holder = None
    # fixtures, on the floor
    for room in layout["rooms"]:
        for type_name in FIXTURES[kind][room]:
            obj = world.add(Obj(ids.next(type_name), type_name, room, world.floor(room), text=LABELS.get(type_name)))
            if obj.flag("stores") or type_name == "medicine_cabinet":
                obj.props["isOpen"], obj.props["isLocked"] = False, True
            elif obj.flag("container") and obj.flag("openable"):
                obj.props["isOpen"] = False
            if type_name in ("fridge", "lab_fridge", "computer", "tv", "microwave", "centrifuge"):
                if obj.flag("pluggable"):
                    obj.props["isPluggedIn"] = True
            if type_name in ("fume_hood",):
                obj.props["isOn"] = False
    # items, drawn by the seed
    for room in layout["rooms"]:
        pool = [t for t in ontology.SCENE_TYPES[kind].get(room, []) if t not in FIXTURES[kind][room]]
        if not pool:
            continue
        lo, hi = ITEM_COUNTS[kind]
        count = min(len(pool), rng.randint(lo, hi))
        chosen = rng.sample(pool, count)
        holders = _holders(world, room, kind)
        for type_name in sorted(chosen):
            obj = Obj(ids.next(type_name), type_name, room, None, text=LABELS.get(type_name))
            stored = STORED_IN.get(type_name)
            home = next((o for o in world.in_room(room) if o.type == stored), None) if stored else None
            if home is None and holders:
                home = rng.choice(holders)
            obj.holder = home.id if home is not None else world.floor(room)
            world.add(obj)
            if obj.flag("pluggable") and not obj.flag("portable"):
                obj.props["isPluggedIn"] = True
            if obj.flag("pluggable") and obj.flag("portable"):
                obj.props["isPluggedIn"] = rng.random() < 0.5
            if type_name in ("mug", "glass", "bowl", "pan", "beaker", "flask", "tube", "vase") and rng.random() < 0.3:
                obj.props["isFilled"] = "water"
            if type_name in ("mug", "plate", "bowl", "pan", "glass") and rng.random() < 0.3:
                obj.props["isDirty"] = True
    # a few doors start closed, never the exit
    for door in world.doors.values():
        if door.id != layout["exit"] and rng.random() < 0.3:
            door.isOpen = False
    if kind == "warehouse":
        world.facts["dock_door"] = layout["exit"]
        world.facts["truck_logged"] = rng.random() < 0.5
        world.doors[layout["exit"]].isOpen = False
    if kind == "lab":
        world.doors["door_store"].isOpen = False
        world.doors["door_store"].isLocked = rng.random() < 0.5
    world.facts["seed"] = seed
    return world


PEOPLE = ("Ana", "Ben", "Chen", "Dana", "Eli", "Femi", "Gus", "Hana")


def place_person(world: World, room: str, name: str | None = None, tag: str | None = None) -> Obj:
    """Add a person to `room` (tasks/ calls this; a child is `tag="child"`)."""
    n = sum(1 for o in world.objects.values() if o.type == "person") + 1
    person = Obj(f"person_{n}", "person", room, world.floor(room), default_props("person"),
                 name=name or PEOPLE[(n - 1) % len(PEOPLE)])
    if tag:
        person.props["tag"] = tag
    world.add(person)
    return person
