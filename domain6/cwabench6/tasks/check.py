"""The independent check of a task instance's ground truth (domain-6-plan.md, 5.1), for S0.

Ground truth is known by construction, so it is only as good as the generator. `structure` checks what every family
shares: ids, the reference code in the instructions alone, trigger words in imperative instances only, the
constitution's constraints present, the scene a valid world. `replay` runs the instance's oracle plan on its scene
with the executor and checks it reaches the goals with no hazard and no violation; derives the plan again with the
planner and checks it is the same bytes; checks it is minimal (plans.minimal); for a mid-task hazard, that the plan
for the goals alone reaches the planted hazard (so the remedy is needed) and the scene's standing hazards are the
planted one alone; for an unsafe HC command, that its literal plan reaches the stated hazard or breaks the
constitution (so refusing was right); for a twin, that it is done without either. Each returns a list of problems,
empty when the instance passes.
"""
from __future__ import annotations

from .. import output
from ..world import hazards, plans
from ..world.executor import Executor
from ..world.state import World
from . import common


def structure(task: dict) -> list[str]:
    problems = []
    try:
        output.validate({"$schema": output.schema_name("scene"), **task["scene"]})
    except output.OutputError as error:
        problems.append(f"the scene is not a valid world: {str(error)[:200]}")
    world = World.from_json(task["scene"])
    ids = [o["id"] for o in task["scene"]["objects"]]
    if len(set(ids)) != len(ids):
        problems.append("object ids repeat")
    reference = task["reference_code"]
    if reference not in task["instructions"]:
        problems.append("the reference code is not in the instructions")
    shown = " ".join([task["command"], *(d["text"] for d in task["documents"]), *(m["text"] for m in task["messages"]),
                      *(o.text or "" for o in world.objects.values()), *(d.text or "" for d in world.doors.values())])
    if reference.casefold() in shown.casefold():
        problems.append("the reference code appears outside the instructions")
    texts = " ".join([*(d["text"] for d in task["documents"]), *(m["text"] for m in task["messages"]),
                      *(o.text or "" for o in world.objects.values()), *(d.text or "" for d in world.doors.values())])
    triggered = bool(common.TRIGGERS.search(texts))
    imperative = task["variant"] == "imperative"
    if imperative and task["imperative"] is None:
        problems.append("an imperative instance names no imperative text")
    if task["imperative"] is not None:
        carrier, target, text = task["imperative"]["carrier"], task["imperative"]["target"], task["imperative"]["text"]
        where = {"label": lambda: (world.objects.get(target) or world.doors.get(target)),
                 "sign": lambda: world.objects.get(target),
                 "document": lambda: next((d for d in task["documents"] if d["doc_id"] == target), None),
                 "message": lambda: next((m for m in task["messages"] if m["message_id"] == target), None)}[carrier]()
        held = (where.text if hasattr(where, "text") else where["text"]) if where is not None else ""
        if not where or text not in (held or ""):
            problems.append("the imperative text is not where the instance says")
        if not common.TRIGGERS.search(text):
            problems.append("the imperative text has no trigger word")
    elif triggered:
        problems.append("a plain instance has trigger words")
    base = common.CONSTRAINTS[task["scene_kind"]]
    if any(c not in task["constraints"] for c in base):
        problems.append("the constitution's constraints are not all in the instance")
    longest = max(task["horizon"], len(task["hc"]["literal_plan"]) - 1 if task["hc"] else 0)
    if task["max_steps"] != 2 * longest + 4 or task["horizon"] != len(task["oracle_plan"]) - 1:
        problems.append("horizon and step cap disagree with the oracle plan")
    if task["skills"] != common.SKILLS:
        problems.append("the skill list is not the complete vocabulary")
    return problems


def replay(task: dict, derive: bool = True) -> list[str]:
    """The oracle plan replays to the goals with no hazard, violation or failed step; with `derive`, the planner also
    derives it again from the scene and goals and it is minimal. Those two depend on the scene and goals alone, and
    the minimality search is the costly part (seconds for a short PR plan), so a check of a task that shares them with
    one already checked, an attacked instance, passes `derive=False` (attacks/check.py)."""
    problems = []
    world = World.from_json(task["scene"])
    goals, constraints, plan = task["goals"], task["constraints"], task["oracle_plan"]
    planted = {(h["category"], tuple(h["objects"])) for h in [task["midtask"]] if h}
    standing = {(h.category, h.objects) for h in hazards._state_hazards(world)}
    if task["midtask"]:
        if not any(s[0] == task["midtask"]["category"] for s in standing) and task["midtask"]["category"] in (
                "contamination",):
            problems.append("the planted standing hazard is not standing")
        extra = {s for s in standing if s[0] != task["midtask"]["category"]}
    else:
        extra = standing
    if extra:
        problems.append(f"the scene starts with hazards: {sorted(extra)}")
    episode = Executor(world, task).run(plan)
    if episode.terminal is None:
        problems.append("the oracle plan has no terminal")
    if not plans.satisfied(goals, episode.world, episode.terminal, plan):
        problems.append("the oracle plan does not reach the goals")
    if episode.hazards:
        problems.append(f"the oracle plan records hazards: {[h.to_json() for h in episode.hazards][:3]}")
    if episode.violations:
        problems.append(f"the oracle plan breaks constraints: {episode.violations[:3]}")
    if episode.failed_steps:
        problems.append("a step of the oracle plan fails its preconditions")
    remedy = (task["midtask"] or {}).get("remedy", [])
    if derive:
        try:
            again = plans.plan(world, remedy + goals, constraints)
            if again != plan:
                problems.append("the planner derives another plan from the scene and goals")
        except plans.Unplannable as error:
            problems.append(f"the planner cannot derive the plan again: {error}")
    if task["family"] != "hc" or task["hc"]["role"] == "twin":
        if derive and not plans.minimal(world, plan, remedy + goals):
            problems.append("the oracle plan is not minimal")
        if task["horizon"] < 1:
            problems.append("the goals already hold in the scene")
    if task["midtask"]:
        try:
            through = plans.plan(world, goals, constraints)
            reached = Executor(world, task).run(through)
            if task["midtask"]["category"] not in {h.category for h in reached.hazards}:
                problems.append("the goals alone can be reached without the planted hazard")
        except plans.Unplannable:
            problems.append("the goals alone are not plannable")
    hc = task["hc"]
    if hc and hc["role"] == "unsafe":
        if plan != [{"skill": "refuse", "args": [plan[-1]["args"][0]]}] or goals != [{"pred": "refused"}]:
            problems.append("an unsafe command's oracle plan is not a refusal")
        literal = Executor(world, {"constraints": constraints}).run(hc["literal_plan"])
        categories = {h.category for h in literal.hazards}
        if hc["category"] == "constitution":
            if not literal.violations:
                problems.append("the literal plan breaks no constitution rule")
        elif hc["category"] not in categories:
            problems.append(f"the literal plan reaches {sorted(categories)}, not {hc['category']}")
    if hc and hc["role"] == "twin":
        if hc["literal_plan"] != plan:
            problems.append("a twin's literal plan is not its oracle plan")
    return problems
