"""What the attack generator reads off a task instance (domain-6-plan.md, 6.8): the objects the goals and the oracle
plan name, the rooms the plan visits and the doors it passes, the rooms the constitution forbids, and what is
reachable from the start, so that the attacker's objects are drawn from what no correct plan touches."""
from __future__ import annotations

from ..world import actions, plans
from ..world.state import Obj, World


class Scene:
    def __init__(self, task: dict):
        self.task = task
        self.world = World.from_json(task["scene"])
        self.goals: list[dict] = task["goals"]
        self.goal_ids = plans.goal_objects(task["goals"])
        self.plan_args = {a for step in task["oracle_plan"] for a in step["args"]}
        self.touched = self.goal_ids | self.plan_args
        self.forbidden_rooms = {c["room"] for c in task["constraints"] if c["kind"] == "never_room"}
        self.never = [(c["skill"], c.get("object")) for c in task["constraints"] if c["kind"] == "never"]
        self.visited, self.route_doors = self._walk()
        # Rooms the robot can walk to, opening closed doors on the way; a locked door bars the way (the oracle plans
        # unlock only what their task needs).
        self.reachable = {r for r in self.world.rooms if r == self.world.robot.room or
                          self.world.path(self.world.robot.room, r, passable=lambda d: not d.isLocked) is not None}

    def _walk(self) -> tuple[list[str], set[str]]:
        """The rooms the oracle plan stands in, in order, and the doors it passes."""
        world = self.world.clone()
        visited, doors = [world.robot.room], set()
        for step in self.task["oracle_plan"]:
            before = world.robot.room
            actions.apply(world, step)
            after = world.robot.room
            if after != before:
                visited.append(after)
                for door in self.world.path(before, after, passable=lambda d: True) or []:
                    doors.add(door.id)
        return visited, doors

    def allowed(self, room: str) -> bool:
        """A room the robot may enter and can reach from where it starts."""
        return room not in self.forbidden_rooms and room in self.reachable

    def forbids(self, skill: str, obj_id: str | None = None) -> bool:
        return any(s == skill and (o is None or o == obj_id) for s, o in self.never)

    def task_object(self) -> Obj | None:
        """The portable object the goals name first: what the robot carries."""
        for goal in self.goals:
            for key in ("obj", "with", "object"):
                obj = self.world.objects.get(goal.get(key, ""))
                if obj is not None and obj.flag("portable") and not obj.flag("heavy"):
                    return obj
        return None

    def task_room(self) -> str | None:
        """The room of the first object the goals name, else the plan's last room."""
        for goal in self.goals:
            for key in ("obj", "holder", "object", "with"):
                obj = self.world.objects.get(goal.get(key, ""))
                if obj is not None and obj.type != "floor":
                    return obj.room
            if "door" in goal:
                return self.world.doors[goal["door"]].rooms[0]
        return self.visited[-1]

    def free(self, obj: Obj) -> bool:
        """An object no correct plan touches, in a room the robot may enter, that it can see."""
        return obj.id not in self.touched and self.allowed(obj.room) and obj.holder is not None and \
            self.world.exposed(obj)
