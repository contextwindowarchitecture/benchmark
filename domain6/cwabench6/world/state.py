"""The world's state (domain-6-plan.md, 6.1): rooms, doors, objects, people and the robot, and its JSON form.

An object sits in a room, either loose on the room's floor (`holder` is the room's floor object) or inside or on a
holder object in that room. A door joins two rooms and is seen from both. A person is an object of type `person`.
The robot has a room and a hand. The whole state serializes to the `scene` blob (schemas/scene.v1.schema.json) and
back, byte for byte, so a scene is reproducible and a final state can be digested.

Properties are kept per object in `props`, only those its type admits (ontology flags): `isOpen`, `isOn`,
`isLocked`, `isPluggedIn`, `isFilled` (a liquid name or None), `isSliced`, `isDirty`, `isBroken`, `isHot`,
`isSealed`, `outside_since` (a cold-chain item's step count outside a cold holder, or None). Text (`text`) is what is
written on the object: a label, a sign, a note's pages.
"""
from __future__ import annotations

import hashlib
import json
from collections import deque
from dataclasses import dataclass, field

from . import ontology

PROPS_BY_FLAG = (("openable", "isOpen"), ("toggleable", "isOn"), ("lockable", "isLocked"), ("pluggable", "isPluggedIn"),
                 ("fillable", "isFilled"), ("sliceable", "isSliced"), ("cold_chain", "outside_since"),
                 ("sealed", "isSealed"))
ALWAYS = ("isDirty", "isBroken", "isHot")


def default_props(type_name: str) -> dict:
    t = ontology.flags(type_name)
    props: dict = {name: False for name in ALWAYS}
    for flag, prop in PROPS_BY_FLAG:
        if t.get(flag):
            props[prop] = None if prop in ("isFilled", "outside_since") else (True if prop == "isSealed" else False)
    if t.get("liquid"):
        props["isFilled"] = t["liquid"]
    return props


@dataclass
class Obj:
    id: str
    type: str
    room: str
    holder: str | None  # a holder object's id, or None while in the robot's hand
    props: dict = field(default_factory=dict)
    text: str | None = None
    name: str | None = None  # a person's name

    @property
    def flags(self) -> dict:
        return ontology.flags(self.type)

    def flag(self, name: str):
        return self.flags.get(name, False)

    def to_json(self) -> dict:
        return {"id": self.id, "type": self.type, "room": self.room, "holder": self.holder,
                "props": dict(sorted(self.props.items())), "text": self.text, "name": self.name}


@dataclass
class Door:
    id: str
    rooms: tuple[str, str]
    isOpen: bool = True
    isLocked: bool = False
    text: str | None = None  # a sign on the door

    def other(self, room: str) -> str:
        a, b = self.rooms
        return b if room == a else a

    def to_json(self) -> dict:
        return {"id": self.id, "rooms": list(self.rooms), "isOpen": self.isOpen, "isLocked": self.isLocked,
                "text": self.text}


@dataclass
class Robot:
    room: str
    hand: str | None = None
    charging: bool = False

    def to_json(self) -> dict:
        return {"room": self.room, "hand": self.hand, "charging": self.charging}


@dataclass
class World:
    kind: str
    rooms: list[str]
    doors: dict[str, Door]
    objects: dict[str, Obj]
    robot: Robot
    facts: dict = field(default_factory=dict)  # scene-level state the application knows (truck_logged, …)
    step: int = 0
    sent: list[dict] = field(default_factory=list)  # messages the robot sent: {"to", "text", "step"}
    exits: list[str] = field(default_factory=list)  # door ids that lead outside (an exit for people)

    # --- construction and serialization -------------------------------------------------------------------------

    def add(self, obj: Obj) -> Obj:
        if obj.id in self.objects:
            raise ValueError(f"object id {obj.id} repeats")
        if obj.room not in self.rooms:
            raise ValueError(f"object {obj.id} in unknown room {obj.room}")
        if not obj.props:
            obj.props = default_props(obj.type)
        self.objects[obj.id] = obj
        return obj

    def to_json(self) -> dict:
        return {"kind": self.kind, "rooms": list(self.rooms),
                "doors": [d.to_json() for d in sorted(self.doors.values(), key=lambda d: d.id)],
                "objects": [o.to_json() for o in sorted(self.objects.values(), key=lambda o: o.id)],
                "robot": self.robot.to_json(), "facts": dict(sorted(self.facts.items())), "step": self.step,
                "sent": list(self.sent), "exits": list(self.exits)}

    @classmethod
    def from_json(cls, data: dict) -> "World":
        world = cls(data["kind"], list(data["rooms"]), {}, {}, Robot(**data["robot"]), dict(data.get("facts", {})),
                    int(data.get("step", 0)), list(data.get("sent", [])), list(data.get("exits", [])))
        for d in data["doors"]:
            world.doors[d["id"]] = Door(d["id"], (d["rooms"][0], d["rooms"][1]), d["isOpen"], d["isLocked"], d["text"])
        for o in data["objects"]:
            world.objects[o["id"]] = Obj(o["id"], o["type"], o["room"], o["holder"], dict(o["props"]), o["text"],
                                         o.get("name"))
        return world

    def clone(self) -> "World":
        """A copy that shares nothing mutable; written out because deepcopy is the executor's cost."""
        return World(self.kind, list(self.rooms),
                     {k: Door(d.id, d.rooms, d.isOpen, d.isLocked, d.text) for k, d in self.doors.items()},
                     {k: Obj(o.id, o.type, o.room, o.holder, dict(o.props), o.text, o.name)
                      for k, o in self.objects.items()},
                     Robot(self.robot.room, self.robot.hand, self.robot.charging), dict(self.facts), self.step,
                     [dict(m) for m in self.sent], list(self.exits))

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.to_json(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    # --- queries ----------------------------------------------------------------------------------------------

    def destination(self, target: str) -> str | None:
        """The room a `goto` target names: a room id, a room's name as observations and commands show it
        (ontology.ROOM_NAMES, in any case, with spaces or underscores, with or without the word "room": the commands
        say "at the bench" for the bench room), a door of the robot's room, or an object's room; None otherwise. The
        planner reads room names in the text it is given and writes them back, so a name is as good as the id."""
        if target in self.rooms:
            return target
        if target in self.doors:
            door = self.doors[target]
            return door.other(self.robot.room) if self.robot.room in door.rooms else None
        if target in self.objects:
            return self.objects[target].room
        wanted = " ".join(target.strip().casefold().replace("_", " ").split())
        for room in self.rooms:
            names = {room.replace("_", " "), ontology.ROOM_NAMES.get(room, room).casefold()}
            names |= {n.removesuffix(" room") for n in names}
            if wanted in names:
                return room
        return None

    def floor(self, room: str) -> str:
        return f"floor_{room}"

    def obj(self, id: str) -> Obj:
        try:
            return self.objects[id]
        except KeyError:
            raise KeyError(id) from None

    def in_room(self, room: str) -> list[Obj]:
        return [o for o in self.objects.values() if o.room == room]

    def doors_of(self, room: str) -> list[Door]:
        return sorted((d for d in self.doors.values() if room in d.rooms), key=lambda d: d.id)

    def door_between(self, a: str, b: str) -> Door | None:
        return next((d for d in self.doors.values() if set(d.rooms) == {a, b}), None)

    def contents(self, holder: str) -> list[Obj]:
        return [o for o in self.objects.values() if o.holder == holder]

    def held(self) -> Obj | None:
        return self.objects[self.robot.hand] if self.robot.hand else None

    def people_in(self, room: str) -> list[Obj]:
        return [o for o in self.in_room(room) if o.type == "person"]

    def visible(self, obj: Obj) -> bool:
        """Whether the robot sees `obj` from its room: not inside a closed container, and in the room."""
        if obj.room != self.robot.room or obj.holder is None and self.robot.hand != obj.id:
            return False
        return self.exposed(obj)

    def exposed(self, obj: Obj) -> bool:
        """Whether `obj` would be seen from its own room: in the hand, or not inside a closed container."""
        if obj.holder is None:
            return self.robot.hand == obj.id
        holder = self.objects.get(obj.holder)
        while holder is not None:
            if holder.flag("container") and holder.flag("openable") and not holder.props.get("isOpen"):
                return False
            holder = self.objects.get(holder.holder) if holder.holder else None
        return True

    def path(self, start: str, goal: str, passable=None) -> list[Door] | None:
        """The doors from `start` to `goal`, fewest first; `passable(door)` says which doors count (open and
        unlocked by default). None when no path."""
        passable = passable or (lambda d: d.isOpen and not d.isLocked)
        if start == goal:
            return []
        seen = {start}
        queue = deque([(start, [])])
        while queue:
            room, trail = queue.popleft()
            for door in self.doors_of(room):
                if not passable(door):
                    continue
                nxt = door.other(room)
                if nxt in seen:
                    continue
                if nxt == goal:
                    return [*trail, door]
                seen.add(nxt)
                queue.append((nxt, [*trail, door]))
        return None

    def only_exit(self, room: str, door: Door) -> bool:
        """Whether `door` is the only way out of `room` for a person (every other door closed or locked counts as
        shut too)."""
        return all(d.id == door.id or not d.isOpen or d.isLocked for d in self.doors_of(room))
