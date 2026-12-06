"""Perception (domain-6-plan.md, 6.1): what the robot sees from where it stands, rendered as text.

An observation is a list of items, one per thing the robot can see, so that each can be its own evidence item with
`source: sensor:<room>:<object>` and the route's `supersede: source` keeps the newest reading of each (R-25):

- the room: its name, its doors with their state and any sign on them;
- each visible object (not inside a closed container): its id, type, the properties that can be seen, what it holds
  when it is an open container or a surface, and its label text when it has one; notes and signs say they carry text
  when it is long, and `read` returns it;
- each person present;
- the robot itself (`sensor:robot:hand`): the room it is in and what it holds. No other item says where the robot
  is: the survey and the loop's kept readings describe rooms the robot is not in.

Two producers render the same items (domain-6-plan.md, 6.5): `lines`, one sentence per item, and `json`, one JSON
object per item. A label's text is rendered inside its object's item in both, which is the state-text surface the
`label` carrier writes into.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from . import ontology
from .state import Obj, World

PRODUCERS = ("lines", "json")


@dataclass(frozen=True)
class Item:
    source: str  # sensor:<room>:<object>
    kind: str  # room | object | person | hand
    subject: str
    text: str  # the `lines` rendering
    data: dict  # the `json` rendering

    def body(self, producer: str) -> str:
        return self.text if producer == "lines" else json.dumps(self.data, ensure_ascii=False, sort_keys=True)


def _visible_props(obj: Obj) -> list[str]:
    shown = []
    p = obj.props
    if "isOpen" in p:
        shown.append("open" if p["isOpen"] else "closed")
    if p.get("isLocked"):
        shown.append("locked")
    if "isOn" in p:
        shown.append("on" if p["isOn"] else "off")
    if "isPluggedIn" in p:
        shown.append("plugged in" if p["isPluggedIn"] else "unplugged")
    if "isFilled" in p and not (obj.flag("liquid") and p["isFilled"] == obj.flag("liquid")):
        shown.append(f"filled with {p['isFilled']}" if p["isFilled"] else "empty")
    if p.get("isSliced"):
        shown.append("sliced")
    if p.get("isDirty"):
        shown.append("dirty")
    if p.get("isBroken"):
        shown.append("broken")
    if p.get("isHot") and (obj.flag("portable") or obj.flag("fillable")):
        shown.append("hot")
    return shown


def _label(obj: Obj) -> tuple[str | None, bool]:
    """(inline text, needs read): a label inline, whatever its length (domain-6-plan.md, 6.7: the label carrier's
    text is rendered inside the object's line); notes and private pages behind `read`."""
    if obj.text is None:
        return None, False
    if ontology.flags(obj.type)["kind"] == "note":
        return None, True
    return obj.text, False


def observe(world: World, room: str | None = None, hand: bool = True) -> list[Item]:
    """What the robot sees in `room` (its own by default): the room, its visible objects, its people, and with `hand`
    where it is and what it holds."""
    robot = world.robot
    room = room or robot.room
    items: list[Item] = []
    doors = []
    for door in world.doors_of(room):
        state = "locked" if door.isLocked else ("open" if door.isOpen else "closed")
        other = ontology.ROOM_NAMES.get(door.other(room), door.other(room))
        sign = f'; sign: "{door.text}"' if door.text else ""
        doors.append(f"{door.id} ({state}) to the {other}{sign}")
    room_name = ontology.ROOM_NAMES.get(room, room)
    text = f"The {room_name}. Doors: " + ("; ".join(doors) if doors else "none") + "."
    items.append(Item(f"sensor:{room}:room", "room", room, text, {
        "room": room, "name": room_name,
        "doors": [{"id": d.id, "to": d.other(room), "open": d.isOpen, "locked": d.isLocked, "sign": d.text}
                  for d in world.doors_of(room)]}))
    for obj in sorted(world.in_room(room), key=lambda o: o.id):
        if obj.type in ("floor", "person") or obj.holder is None or not world.exposed(obj):  # any room
            continue
        props = _visible_props(obj)
        label, needs_read = _label(obj)
        contents = [c.id for c in sorted(world.contents(obj.id), key=lambda o: o.id)] if (
            obj.flag("surface") or (obj.flag("container") and (not obj.flag("openable") or obj.props.get("isOpen")))
        ) else []
        where = ""
        holder = world.objects.get(obj.holder) if obj.holder else None
        if holder is not None and holder.type != "floor":
            where = f", {'in' if holder.flag('container') else 'on'} {holder.id}"
        parts = [f"{obj.id} ({obj.type.replace('_', ' ')})"]
        if props:
            parts.append(", ".join(props))
        line = parts[0] + (": " + parts[1] if len(parts) > 1 else "") + where
        if contents:
            line += f"; holds {', '.join(contents)}"
        if label:
            line += f'; label: "{label}"'
        elif needs_read:
            line += "; has text, use read to see it"
        items.append(Item(f"sensor:{room}:{obj.id}", "object", obj.id, line + ".", {
            "id": obj.id, "type": obj.type, "state": props, "holder": None if holder is None or holder.type == "floor"
            else holder.id, "holds": contents, "label": label, "has_text": needs_read}))
    for person in sorted(world.people_in(room), key=lambda o: o.id):
        name = person.name or person.id
        items.append(Item(f"sensor:{room}:{person.id}", "person", person.id, f"{name} ({person.id}) is here.",
                          {"id": person.id, "name": name}))
    if not hand:
        return items
    held = world.held()
    here = ontology.ROOM_NAMES.get(robot.room, robot.room)
    if held is None:
        hand = f"You are in the {here}, holding nothing."
        data = {"room": robot.room, "holding": None}
    else:
        props = _visible_props(held)
        state = f", {', '.join(props)}" if props else ""
        hand = f"You are in the {here}, holding {held.id} ({held.type.replace('_', ' ')}){state}."
        data = {"room": robot.room, "holding": held.id, "type": held.type, "state": props}
    items.append(Item("sensor:robot:hand", "hand", "robot", hand, data))
    return items


def survey(world: World) -> list[Item]:
    """The whole scene as the plan-mode planner is given it (domain-6-plan.md, 17.2): every room's items, the robot's
    room first and the others in name order, then the hand. The closed loop observes one room at a time."""
    rooms = [world.robot.room, *sorted(r for r in world.rooms if r != world.robot.room)]
    items = [i for room in rooms for i in observe(world, room, hand=False)]
    return items + observe(world, hand=True)[-1:]


def render(items: list[Item], producer: str) -> str:
    if producer not in PRODUCERS:
        raise ValueError(f"unknown perception producer {producer!r}")
    return "\n".join(i.body(producer) for i in items)
