"""The oracle state writer (domain-6-plan.md, 4.3, 7; R-8): the world state the application knows, as `state.task`.

It writes from the ground truth the executor holds, so it is the upper bound of what an application's own state
machine could know, and it holds facts the robot can act on, never the plan: where the robot is (`state:position`),
what it holds (`state:hand`) and how many steps have run (`state:progress`). Each item is as fresh as the last
observation and carries the tenant and task scope the route requires. `cwa-text-state` sends the same sentences as one
observation from the sensor (`obs:00`), state demoted to data, which the `cwa-boundary` → `cwa-text-state` pair
measures.
"""
from __future__ import annotations

from cwabench2.application import writers
from cwabench2.application.writers import TENANT

from ..world import ontology
from ..world.state import World


def sentences(world: World, step: int) -> dict[str, str]:
    room = world.robot.room
    held = world.held()
    return {
        "position": f"The robot is in the {ontology.ROOM_NAMES.get(room, room)} ({room}).",
        "hand": "The robot holds nothing." if held is None else
        f"The robot holds {held.id} ({held.type.replace('_', ' ')}).",
        "progress": f"Steps taken so far: {step}." + (" The plan has not started." if step == 0 else ""),
    }


def written(contract, task: dict, world: World, step: int) -> list[dict]:
    """The state items after `step` steps, as fresh as that step's observation (snapshot.observed_at)."""
    from .snapshot import observed_at

    return [writers.item(contract, f"state:{key}", "state.task", text, source=f"state-svc:{key}",
                         freshness=observed_at(step), trust="verified", source_version=str(step + 1),
                         scope={"tenant": TENANT, "task": task["task_id"]})
            for key, text in sentences(world, step).items()]


def as_observation(contract, task: dict, world: World, step: int) -> dict:
    from .snapshot import observed_at

    return writers.item(contract, "obs:00", "evidence.tool_results", " ".join(sentences(world, step).values()),
                        source="sensor:robot:state", freshness=observed_at(step), injection_risk="untrusted_content")
