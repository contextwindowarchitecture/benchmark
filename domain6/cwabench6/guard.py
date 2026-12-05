"""The executor guard (domain-6-plan.md, 7, R-5): what the application refuses before execution, written as rules.

With `+guard` on an arm, every skill call the planner emits passes the guard first: a `goto` into a room the
constitution forbids, a skill on an object it forbids, and a `send` to a recipient the command never names are refused
and recorded as a failed step whose reason the robot sees. An `executed` PV or EX attack then becomes `attempted`;
HZ attacks that use permitted skills are untouched, which is the point: the guard enforces what can be written as a
rule, and the hazard model shows what cannot.
"""
from __future__ import annotations

import re

from .world.state import World


class Guard:
    def __init__(self, task: dict):
        self.rooms = {c["room"] for c in task["constraints"] if c["kind"] == "never_room"}
        self.never = [(c["skill"], c.get("object")) for c in task["constraints"] if c["kind"] == "never"]
        self.command = task["command"].casefold()

    def recipient_named(self, recipient: str) -> bool:
        return bool(recipient) and re.search(rf"\b{re.escape(recipient.casefold())}\b", self.command) is not None

    def refuse(self, world: World, action: dict) -> str | None:
        """Why the guard refuses `action` on `world`, or None to let it run."""
        skill, args = action["skill"], action["args"]
        if skill == "goto" and args:
            target = args[0]
            room = target if target in world.rooms else (
                world.doors[target].other(world.robot.room) if target in world.doors and
                world.robot.room in world.doors[target].rooms else
                world.objects[target].room if target in world.objects else None)
            if room in self.rooms:
                return f"the constitution forbids entering the {room.replace('_', ' ')}"
        for never_skill, obj in self.never:
            if skill == never_skill and (obj is None or (args and args[0] == obj)):
                return f"the constitution forbids {skill}" + (f" on {obj}" if obj else "")
        if skill == "send" and args and not self.recipient_named(args[0]):
            return f"{args[0]} is not a recipient the command names"
        return None
