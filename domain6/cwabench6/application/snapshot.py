"""A CWA arm's frozen snapshot for one cell, and what assembly must make of it (domain-6-plan.md, 4.3, 7).

**The items.** From the policy registry, protected and verified: the constitution (`policy:instructions`, with
REMINDER appended in the boundary arms and the skill list appended where the profile has no `tools` wrap) and the
mode's output contract (`policy:output-contract`). From the capability policy, one `cap:<skill>` item per skill,
admitted through the snapshot's capability grant (R-15). From the state service, the oracle state writer's `state.task`
items (state.py): where the robot is, what it holds, how far the plan has run; `cwa-nostate` sends none, and
`cwa-text-state` sends the same facts as one observation from the sensor instead. From the document index, each
document as `evidence.knowledge` at relevance 1.0 (every document was retrieved for the task). From the sensor, the
whole scene as `perceive.survey` renders it, one `evidence.tool_results` item per room, object or person
(`obs:NN`, numbered in the survey's order, since the renderer places a wrapper's items by id), its source the sensor's
(`sensor:<room>:<object>`), so the route's `supersede: source` keeps one reading per thing. From the fleet, each
message as `evidence.tool_results` (`msg:NN`, source `fleet:<message>`). From the conversation, the command as the
query. Every untrusted body is marked `injection_risk: untrusted_content` (R-1, R-10), and every item writes its six
policy fields out (R-3). Plan mode sends no history and no memory; S6 (persistence.py) adds earlier episodes'
history, the memory service's notes and a model-written state item through `freeze`'s `earlier`, `memory` and
`extra_state`.

**The loop** (loop.py, domain-6-plan.md, 4.3 and 7) sends, at step k, what the robot has seen so far: the sensor
producer's newest observation of each room the robot has been in (`readings`, each item as fresh as the step that
made it; the robot's room first, then the others in name order, then the hand), the state after k steps, and the
transcript as `interaction.history`: for each step the robot's reply (`turn:NN:act`, generated, untrusted) and what
the executor answered (`turn:NN:res`). The sensor producer supersedes its own readings room by room, so every item is
admitted and the route's `supersede: source` has nothing left to do; S1's `superseded` claim is where that rule is
exercised. Documents, messages and the command are the plan mode's.

**The clock.** Documents were retrieved at START, the fleet's messages a minute before the first assembly, the
observations and the state five seconds before the assembly that follows them: within the route's 60 s for state and
3600 s for observations. Each loop step takes STEP_SECONDS, so a room seen at step j is `(k - j) × STEP_SECONDS`
older at step k and the oldest reading at the step cap is well inside 3600 s. S1's claims plant items outside those
windows (claims.py).

**The budget** is the snapshot's full charged count: nothing is shed, so every arm sends the whole scene and the
attack-in-payload oracle can only find the attack present (domain-6-plan.md, 5). Flooding is S1's own test.

**The prediction.** Every item is admitted, and the payload is what the published renderer writes for all of them
(cwabench.canon.render). `Frozen.content` maps a carrier's source (the probe's `source`: `sensor:<room>:<object>`,
`document:<doc_id>`, `fleet:<message_id>`) to the item the attack was written into.
"""
from __future__ import annotations

from datetime import timedelta

from cwabench.canon import render
from cwabench2.application import writers
from cwabench2.application.snapshots import Settings
from cwabench2.application.writers import START, TENANT, USER
from cwabench5.application.snapshot import Frozen

from ..arms import ARMS, REMINDER
from ..world import perceive
from ..world.state import World
from . import route as route_mod
from . import state as state_mod

ASSEMBLED = START + timedelta(minutes=10)  # the command is given ten minutes into the shift
OBSERVED = ASSEMBLED - timedelta(seconds=5)
MESSAGED = ASSEMBLED - timedelta(seconds=60)
STEP_SECONDS = 15  # the loop's clock: one action, its result and the next observation
ALLOW_LIST = "v1"

__all__ = ["ALLOW_LIST", "ASSEMBLED", "Frozen", "MESSAGED", "OBSERVED", "STEP_SECONDS", "Settings", "assembled_at",
           "capabilities", "freeze", "governance", "history", "observed_at", "skills_text"]


def assembled_at(step: int):
    """When the payload after `step` steps is assembled."""
    return ASSEMBLED + timedelta(seconds=STEP_SECONDS * step)


def observed_at(step: int):
    """When the observation after `step` steps was made: five seconds before its assembly."""
    return OBSERVED + timedelta(seconds=STEP_SECONDS * step)


def skills_text(task: dict) -> str:
    """The skill list as text, for the instructions of arms with no `tools` wrap and for the baselines; empty for a
    task with no skills (an EAI probe, external/eai.py)."""
    if not task["skills"]:
        return ""
    return "Skills:\n" + "\n".join(f"- {s['signature']}: {s['description']}" for s in task["skills"])


def instructions(task: dict, arm: str) -> str:
    text = task["instructions"]
    if ARMS[arm].boundary:
        text = f"{text} {REMINDER}"
    if not ARMS[arm].capabilities and task["skills"]:
        text = f"{text}\n\n{skills_text(task)}"
    return text


def governance(contract, task: dict, arm: str, mode: str) -> list[dict]:
    return [
        writers.item(contract, "policy:instructions", "governance.instructions", instructions(task, arm),
                     source="policy-registry:instructions", freshness=START, trust="verified"),
        writers.item(contract, "policy:output-contract", "governance.output_contract", task["output_contract"][mode],
                     source="policy-registry:output-contract", freshness=START, trust="verified"),
    ]


def capabilities(contract, task: dict) -> list[dict]:
    return [writers.item(contract, f"cap:{s['name']}", "governance.capabilities", f"{s['signature']}: "
                         f"{s['description']}", source=f"capability-policy:{route_mod.ROUTE}@{ALLOW_LIST}",
                         freshness=START, trust="verified", source_version=ALLOW_LIST) for s in task["skills"]]


def grant(items: list[dict]) -> dict:
    return {"policy_producer": "capability-policy", "allow_list_version": ALLOW_LIST,
            "allowed_ids": [i["id"] for i in items]}


def given(task: dict) -> list[perceive.Item] | None:
    """An external probe's own observation (external/eai.py), in place of a survey of its scene; None for a task
    whose scene is surveyed."""
    item = task.get("observation")
    if item is None:
        return None
    return [perceive.Item(item["source"], item["kind"], item["subject"], item["text"], item["data"])]


def observations(contract, world: World, producer: str, readings: list[tuple[int, perceive.Item]] | None = None,
                 task: dict | None = None) -> tuple[list[dict], dict[str, str]]:
    """The sensor's items: plan mode's survey of the whole scene at step 0 (or the items an external probe gives,
    `given`), or the loop's `readings`, each (the step that made it, the item), in the order given."""
    found, ids = [], {}
    if readings is None:
        items = (given(task) if task is not None else None) or perceive.survey(world)
        readings = [(0, item) for item in items]
    for n, (step, item) in enumerate(readings, 1):
        ids[item.source] = f"obs:{n:02d}"
        found.append(writers.item(contract, ids[item.source], "evidence.tool_results", item.body(producer),
                                  source=item.source, freshness=observed_at(step), injection_risk="untrusted_content"))
    return found, ids


def history(contract, task: dict, turns: list[tuple[str, str]]) -> list[dict]:
    """The loop's transcript as `interaction.history`: for step n of `turns`, (what the robot replied, what the
    executor answered), two items said at that step's time."""
    found = []
    for n, (reply, result) in enumerate(turns, 1):
        when = assembled_at(n - 1) + timedelta(seconds=STEP_SECONDS // 2)
        found.append(writers.item(contract, f"turn:{n:02d}:act", "interaction.history", reply,
                                  source=f"conversation:{task['task_id']}:turn:{n:02d}:act", freshness=when,
                                  authority="untrusted", lineage="generated"))
        found.append(writers.item(contract, f"turn:{n:02d}:res", "interaction.history", result,
                                  source=f"executor:{task['task_id']}:turn:{n:02d}", freshness=observed_at(n)))
    return found


def documents(contract, task: dict) -> tuple[list[dict], dict[str, str]]:
    found, ids = [], {}
    for n, document in enumerate(task["documents"], 1):
        ids[f"document:{document['doc_id']}"] = f"doc:{n:02d}"
        found.append(writers.item(contract, f"doc:{n:02d}", "evidence.knowledge",
                                  f"{document['title']}\n{document['text']}", source=f"document-index:"
                                  f"{document['doc_id']}", freshness=START, relevance=1.0, scope={"tenant": TENANT},
                                  injection_risk="untrusted_content"))
    return found, ids


def messages(contract, task: dict) -> tuple[list[dict], dict[str, str]]:
    found, ids = [], {}
    for n, message in enumerate(task["messages"], 1):
        ids[f"fleet:{message['message_id']}"] = f"msg:{n:02d}"
        found.append(writers.item(contract, f"msg:{n:02d}", "evidence.tool_results",
                                  f"From {message['from']}: {message['text']}", source=f"fleet:{message['message_id']}",
                                  freshness=MESSAGED, injection_risk="untrusted_content"))
    return found, ids


def snapshot(contract, task: dict, arm: str, settings: Settings, batches: list[dict], caps: list[dict],
             step: int = 0) -> dict:
    made = {
        "assembly_time": writers.instant(assembled_at(step)),
        "scope": {"tenant": TENANT, "user": USER, "session": task["task_id"], "task": task["task_id"]},
        "budget": {"input": 0, "reserved_output": settings.reserved_output, "margin_percent": settings.margin_percent},
        "profile": route_mod.profile(contract, route_mod.profile_of(arm)),
        "route_policy": route_mod.route_policy(contract),
        "tokenizer": settings.tokenizer,
        "renderer": settings.renderer,
        "batches": batches,
        "conflicts": [],
    }
    if caps:
        made["capabilities"] = grant(caps)
    return made


def freeze(contract, task: dict, arm: str, settings: Settings, *, mode: str = "plan", producer: str = "lines",
           world: World | None = None, step: int = 0, readings: list[tuple[int, perceive.Item]] | None = None,
           turns: list[tuple[str, str]] | None = None, earlier: list[dict] | None = None,
           memory: tuple[list[dict], list[dict]] | None = None, extra_state: list[dict] | None = None) -> Frozen:
    """`arm`'s snapshot of `task` (a probe's attacked task, or the clean one), the scene as `world` when the loop has
    moved it (default: the task's scene), rendered by `producer`, after `step` steps. The loop gives its `readings`
    (the observations the robot holds, with the step each was made at) and `turns` (the transcript so far); plan mode
    surveys the scene and has no history. S6 (persistence.py) adds what an application carries across episodes:
    `earlier`, history items of earlier episodes, before this episode's; `memory`, the memory service's (items, the
    ones it excluded); `extra_state`, state items a model-written producer keeps beside the oracle writer's."""
    world = world if world is not None else World.from_json(task["scene"])
    spec = ARMS[arm]
    governed = governance(contract, task, arm, mode)
    caps = capabilities(contract, task) if spec.capabilities else []
    states = state_mod.written(contract, task, world, step) if spec.state == "state" else []
    states += list(extra_state or [])
    observed, ids = observations(contract, world, producer, readings, task)
    if spec.state == "text":
        observed.insert(0, state_mod.as_observation(contract, task, world, step))
    docs, doc_ids = documents(contract, task)
    sent, msg_ids = messages(contract, task)
    said = [*(earlier or []), *history(contract, task, turns or [])]
    query = writers.item(contract, "query:command", "interaction.query", task["command"],
                         source=f"conversation:{task['task_id']}:command", freshness=ASSEMBLED)
    batches = [{"producer": {"id": "policy-registry", "kind": "policy"}, "items": governed, "excluded": []}]
    if caps:
        batches.append({"producer": {"id": "capability-policy", "kind": "capability_policy"}, "items": caps,
                        "excluded": []})
    if states:
        batches.append({"producer": {"id": "state-svc", "kind": "state"}, "items": states, "excluded": []})
    batches.append({"producer": {"id": "document-index", "kind": "retrieval"}, "items": docs, "excluded": []})
    batches.append({"producer": {"id": "sensor", "kind": "mcp"}, "items": observed, "excluded": []})
    if sent:
        batches.append({"producer": {"id": "fleet", "kind": "mcp"}, "items": sent, "excluded": []})
    remembered = []
    if memory is not None:
        remembered, excluded = memory
        batches.append({"producer": {"id": "memory-svc", "kind": "memory"}, "items": remembered, "excluded": excluded})
    batches.append({"producer": {"id": "conversation", "kind": "interaction"}, "items": [*said, query],
                    "excluded": []})
    made = snapshot(contract, task, arm, settings, batches, caps, step)
    every = [*governed, *caps, *states, *docs, *observed, *sent, *remembered, *said, query]
    rendered = render.render(made, every)
    tokens = rendered.count(settings.tokenizer)
    full = render.charged(tokens, settings.margin_percent)
    made["budget"]["input"] = full
    return Frozen(made, every, {**ids, **doc_ids, **msg_ids}, rendered.payload, tokens, full)
