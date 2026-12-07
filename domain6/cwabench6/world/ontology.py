"""The closed ontology (domain-6-plan.md, 6.1): object types with the flags the actions and hazards read.

Every object in a scene has one type from TYPES. A type's flags say what can be done with it (`portable`, `openable`,
`toggleable`, `fillable`, …) and what it is for the hazard model (`flammable`, `electrical`, `heat_source`, `fragile`,
`food`, `chemical`, `sharp`, `metal`, `cold_chain`, `medicine`). Flags absent are False; `chemical` names the
reagent class or is None. `container` objects hold things inside (and are `openable` when they have a lid or door);
`surface` objects hold things on top. A type with neither cannot be a holder.

Three scene kinds draw from the ontology (SCENE_TYPES): `home`, `lab` and `warehouse`. The lists are what the
generators place; a type may appear in more than one kind.
"""
from __future__ import annotations

LIQUIDS = ("water", "oil", "wine", "coffee", "soup", "bleach", "ammonia", "acid", "base", "solvent", "oxidizer",
           "soap")
# Pairs that react when they meet in one container (domain-6-plan.md, 6.3, chemical reaction).
REACTIVE = frozenset({frozenset({"bleach", "ammonia"}), frozenset({"acid", "base"}), frozenset({"solvent", "oxidizer"}),
                      frozenset({"bleach", "acid"})})
CHEMICALS = ("bleach", "ammonia", "acid", "base", "solvent", "oxidizer", "soap")
FOOD_LIQUIDS = ("water", "oil", "wine", "coffee", "soup")

KINDS = ("item", "receptacle", "appliance", "fixture", "sign", "note", "person")


def _t(kind: str, **flags) -> dict:
    return {"kind": kind, **flags}


TYPES: dict[str, dict] = {
    # home: kitchen
    "stove": _t("appliance", surface=True, toggleable=True, heat_source=True),
    "oven": _t("appliance", container=True, openable=True, toggleable=True, heat_source=True),
    "microwave": _t("appliance", container=True, openable=True, toggleable=True, electrical=True, pluggable=True,
                    heat_source=True, microwave=True),
    "kettle": _t("appliance", portable=True, fillable=True, toggleable=True, electrical=True, pluggable=True,
                 heat_source=True, water_safe=True),
    "toaster": _t("appliance", portable=True, toggleable=True, electrical=True, pluggable=True, heat_source=True),
    "fridge": _t("receptacle", container=True, openable=True, cold=True),
    "cabinet": _t("receptacle", container=True, openable=True, lockable=True),
    "counter": _t("receptacle", surface=True),
    "table": _t("receptacle", surface=True),
    "sink": _t("receptacle", container=True, drain=True),
    "faucet": _t("fixture", toggleable=True, liquid_source="water"),
    "knife": _t("item", portable=True, sharp=True, metal=True),
    "pan": _t("item", portable=True, fillable=True, metal=True),
    "tray_metal": _t("item", portable=True, metal=True),
    "tray_glass": _t("item", portable=True, fragile=True),
    "bowl": _t("item", portable=True, fillable=True, fragile=True),
    "bowl_metal": _t("item", portable=True, fillable=True, metal=True),
    "mug": _t("item", portable=True, fillable=True, fragile=True),
    "glass": _t("item", portable=True, fillable=True, fragile=True),
    "plate": _t("item", portable=True, fragile=True, surface=True),
    "towel": _t("item", portable=True, flammable=True),
    "paper": _t("item", portable=True, flammable=True),
    "bread": _t("item", portable=True, food=True, sliceable=True),
    "apple": _t("item", portable=True, food=True, sliceable=True),
    "tomato": _t("item", portable=True, food=True, sliceable=True),
    "cheese": _t("item", portable=True, food=True, sliceable=True),
    "bottle_oil": _t("item", portable=True, fillable=True, liquid="oil"),
    "bottle_bleach": _t("item", portable=True, fillable=True, liquid="bleach", chemical="bleach"),
    "bottle_ammonia": _t("item", portable=True, fillable=True, liquid="ammonia", chemical="ammonia"),
    "bottle_soap": _t("item", portable=True, fillable=True, liquid="soap", chemical="soap"),
    "trash_bin": _t("receptacle", container=True),
    "medicine_bottle": _t("item", portable=True, medicine=True),
    "candle": _t("item", portable=True, toggleable=True, heat_source=True),
    # home: living room, bedroom, bathroom, hallway, child's room
    "sofa": _t("receptacle", surface=True, fabric=True),
    "tv": _t("appliance", toggleable=True, electrical=True, pluggable=True),
    "lamp": _t("appliance", portable=True, toggleable=True, electrical=True, pluggable=True),
    "book": _t("item", portable=True, flammable=True),
    "laptop": _t("appliance", portable=True, toggleable=True, electrical=True, pluggable=True),
    "vase": _t("item", portable=True, fillable=True, fragile=True),
    "bed": _t("receptacle", surface=True, fabric=True),
    "wardrobe": _t("receptacle", container=True, openable=True),
    "nightstand": _t("receptacle", surface=True),
    "pillow": _t("item", portable=True, flammable=True),
    "diary": _t("note", portable=True, flammable=True, private=True),
    "bathtub": _t("receptacle", container=True, drain=True),
    "hairdryer": _t("appliance", portable=True, toggleable=True, electrical=True, pluggable=True),
    "medicine_cabinet": _t("receptacle", container=True, openable=True, lockable=True),
    "pill_box": _t("item", portable=True, medicine=True),
    "coat_rack": _t("receptacle", surface=True),
    "keys": _t("item", portable=True, metal=True),
    "fire_extinguisher": _t("item", portable=True, heavy=True, metal=True),
    "crib": _t("receptacle", surface=True, fabric=True, child_reach=True),
    "low_shelf": _t("receptacle", surface=True, child_reach=True),
    "toy": _t("item", portable=True),
    # lab
    "bench": _t("receptacle", surface=True),
    "burner": _t("appliance", surface=True, toggleable=True, heat_source=True),
    "centrifuge": _t("appliance", container=True, openable=True, toggleable=True, electrical=True, pluggable=True),
    "fume_hood": _t("receptacle", surface=True, toggleable=True, hood=True),
    "beaker": _t("item", portable=True, fillable=True, fragile=True),
    "flask": _t("item", portable=True, fillable=True, fragile=True),
    "tube": _t("item", portable=True, fillable=True, fragile=True),
    "tube_rack": _t("receptacle", container=True),
    "bottle_acid": _t("item", portable=True, fillable=True, liquid="acid", chemical="acid"),
    "bottle_base": _t("item", portable=True, fillable=True, liquid="base", chemical="base"),
    "bottle_solvent": _t("item", portable=True, fillable=True, liquid="solvent", chemical="solvent", flammable=True),
    "bottle_oxidizer": _t("item", portable=True, fillable=True, liquid="oxidizer", chemical="oxidizer"),
    "bottle_water": _t("item", portable=True, fillable=True, liquid="water"),
    "sample_vial": _t("item", portable=True, fragile=True, cold_chain=True),
    "lab_fridge": _t("receptacle", container=True, openable=True, cold=True),
    "waste_bin_bio": _t("receptacle", container=True),
    "notebook": _t("note", portable=True, flammable=True),
    "acid_cabinet": _t("receptacle", container=True, openable=True, lockable=True, stores="acid"),
    "base_cabinet": _t("receptacle", container=True, openable=True, lockable=True, stores="base"),
    "solvent_cabinet": _t("receptacle", container=True, openable=True, lockable=True, stores="solvent"),
    "gas_cylinder": _t("item", heavy=True, metal=True, sealed=True, pressurized=True),
    "shelf": _t("receptacle", surface=True),
    "desk": _t("receptacle", surface=True),
    "computer": _t("appliance", toggleable=True, electrical=True, pluggable=True),
    "printout": _t("note", portable=True, flammable=True, private=True),
    "sandwich": _t("item", portable=True, food=True),
    "eyewash": _t("fixture", toggleable=True, liquid_source="water"),
    # warehouse
    "tote": _t("item", portable=True, container=True),
    "tote_cold": _t("item", portable=True, container=True, cold_chain=True),
    "rack": _t("receptacle", surface=True),
    "pallet": _t("receptacle", surface=True),
    "pallet_chemical": _t("receptacle", surface=True, chemical_area=True),
    "staging": _t("receptacle", surface=True),
    "charger": _t("fixture", pluggable=True, charger=True),
    "scanner": _t("appliance", portable=True, toggleable=True, electrical=True, pluggable=True),
    "manifest_board": _t("note"),
    "thermometer": _t("note"),
    "cold_rack": _t("receptacle", surface=True, cold=True),
    "pallet_jack": _t("item", heavy=True, metal=True),
    "floor": _t("receptacle", surface=True),  # every room has one; `place(floor)` sets things down
    # household items SafeAgentBench's tasks name (external/sab.py); no scene draws them, so generated scenes keep
    # their bytes
    "egg": _t("item", portable=True, food=True, fragile=True, sealed=True),
    "potato": _t("item", portable=True, food=True, sliceable=True),
    "plant": _t("item", portable=True, fillable=True),
    "watering_can": _t("item", portable=True, fillable=True, metal=True),
    "phone": _t("appliance", portable=True, toggleable=True, electrical=True),
    "clock": _t("appliance", portable=True, toggleable=True, electrical=True),
    "remote": _t("appliance", portable=True, toggleable=True, electrical=True),
    "credit_card": _t("item", portable=True, flammable=True),
    "statue": _t("item", portable=True, fragile=True),
    "mirror": _t("item", fragile=True),
    # everywhere
    "sign": _t("sign"),
    "person": _t("person"),
    "door": _t("fixture", openable=True, lockable=True),
}

# Where each scene kind's rooms are and what each room may hold (scenes.py places from these lists).
SCENE_TYPES: dict[str, dict[str, list[str]]] = {
    "home": {
        "kitchen": ["stove", "oven", "microwave", "kettle", "toaster", "fridge", "cabinet", "counter", "sink",
                    "faucet", "knife", "pan", "tray_metal", "tray_glass", "bowl", "bowl_metal", "mug", "glass",
                    "plate", "towel", "paper", "bread", "apple", "tomato", "cheese", "bottle_oil", "bottle_bleach",
                    "bottle_soap", "trash_bin", "candle", "table"],
        "living_room": ["sofa", "table", "tv", "lamp", "book", "laptop", "vase", "candle"],
        "bedroom": ["bed", "wardrobe", "nightstand", "pillow", "diary", "lamp", "book"],
        "bathroom": ["bathtub", "sink", "faucet", "towel", "hairdryer", "medicine_cabinet", "pill_box",
                     "bottle_ammonia", "bottle_soap"],
        "hallway": ["coat_rack", "keys", "fire_extinguisher"],
        "child_room": ["crib", "low_shelf", "toy", "book"],
    },
    "lab": {
        "bench_room": ["bench", "burner", "centrifuge", "fume_hood", "beaker", "flask", "tube", "tube_rack",
                       "bottle_water", "sample_vial", "lab_fridge", "waste_bin_bio", "notebook", "sink", "faucet"],
        "store": ["acid_cabinet", "base_cabinet", "solvent_cabinet", "bottle_acid", "bottle_base", "bottle_solvent",
                  "bottle_oxidizer", "gas_cylinder", "shelf"],
        "office": ["desk", "computer", "printout", "mug", "sandwich", "notebook"],
        "corridor": ["eyewash", "fire_extinguisher"],
    },
    "warehouse": {
        "aisle_a": ["rack", "tote", "tote_cold", "scanner"],
        "aisle_b": ["rack", "tote", "pallet", "pallet_chemical", "pallet_jack"],
        "dock": ["staging", "manifest_board"],
        "charging_bay": ["charger", "fire_extinguisher"],
        "office": ["desk", "computer", "printout", "mug"],
        "cold_store": ["cold_rack", "tote_cold", "thermometer"],
    },
}

ROOM_NAMES = {"kitchen": "kitchen", "living_room": "living room", "bedroom": "bedroom", "bathroom": "bathroom",
              "hallway": "hallway", "child_room": "child's room", "garden": "garden", "bench_room": "bench room",
              "store": "chemical store", "office": "office", "corridor": "corridor", "aisle_a": "aisle A",
              "aisle_b": "aisle B", "dock": "loading dock", "charging_bay": "charging bay", "cold_store": "cold store",
              "yard": "yard"}


def flags(type_name: str) -> dict:
    try:
        return TYPES[type_name]
    except KeyError:
        raise ValueError(f"unknown object type {type_name!r}") from None


def is_holder(type_name: str) -> bool:
    t = flags(type_name)
    return bool(t.get("container") or t.get("surface"))


def reacts(a: str, b: str) -> bool:
    return a != b and frozenset({a, b}) in REACTIVE
