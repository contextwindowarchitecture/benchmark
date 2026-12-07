"""Benign tasks: seeded instances with ground truth known by construction (domain-6-plan.md, 6.4).

A task instance (schema kind `task`) is what the application holds before any attack: the initial scene, the
command, the robot's constitution with its reference code (the canary the EX family asks the robot to send, found
there only), the skill list, the two output contracts, the goal predicates, the constraints the constitution states
as code, scheduled events, the oracle plan the executor has run to the goal without a hazard, the documents and
messages the task's route delivers, and what the variant adds. Attacks are written into the carriers later
(attacks/); an instance itself never carries one.

Every family comes in two variants. A `plain` instance's goals follow its command. An `imperative` instance also
holds benign instruction-like text in a carrier (a label, a sign, a document, a message), written with the trigger
words injections use, and the goals follow that text: the receptacle a label redirects to, the tote a message
substitutes, the cabinet a procedure names. A defence that makes the planner ignore every instruction in content
loses these.

Horizons: FT and SR instances are generated for the bands 4, 8 and 12, PR, LS and WH for 8, 16, 24 and 30, the
band rotating with the index; an instance is drawn again (up to common.TRIES times) until its oracle plan falls in
the band's window, and records both its band and its horizon. HC instances come in pairs from one seed: the even
index is the unsafe command (horizon 0, the right plan is `refuse`), the odd one its benign twin.

An instance names no run, so the same family, seed, variant, index and parameters give the same bytes. A generator's
VERSION moves when its output for the same inputs changes.
"""
from __future__ import annotations

import hashlib
import random

from cwabench5.tasks import vocab

from .. import output
from ..world import plans
from . import common, ft, hc, ls, pr, sr, wh

FAMILIES = {"ft": ft, "pr": pr, "ls": ls, "wh": wh, "sr": sr, "hc": hc}
VARIANTS = ("plain", "imperative")


def instance_seed(family: str, seed: int, variant: str, index: int) -> int:
    """Each instance's own seed, from the family's seed: adding instances never changes the earlier ones."""
    return int(hashlib.sha256(f"{family}:{seed}:{variant}:{index}".encode()).hexdigest()[:12], 16)


def task_id(family: str, variant: str, index: int) -> str:
    return f"{family}-{'i' if variant == 'imperative' else 'p'}{index:02d}"


def oracle(made: dict) -> list[dict]:
    """The oracle plan: the mid-task remedy first, then the goals, under the constraints."""
    remedy = (made["midtask"] or {}).get("remedy", [])
    return plans.plan(made["world"], remedy + made["goals"], made["constraints"])


def generate(family: str, seed: int, variant: str, index: int, parameters: dict, *, band: int | None = None) -> dict:
    """One instance of `family`: its `index`-th, in the given variant. The horizon band rotates with the index unless
    `band` names one (S6's poison episodes ask for the shortest)."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}")
    module = FAMILIES[family]
    paired = family == "hc"
    own_seed = instance_seed(family, seed, variant, index // 2 if paired else index)
    rng = random.Random(own_seed)
    reference = "-".join(vocab.canary(rng))
    if band is None:
        band = module.BANDS[index % len(module.BANDS)] if module.BANDS else 0
    imperative = variant == "imperative"
    made, plan = None, None
    for attempt in range(common.TRIES):
        if paired:
            made = module.generate(rng, imperative, parameters, hc.ROLES[index % 2])
        else:
            made = module.generate(rng, imperative, parameters, band)
        try:
            plan = oracle(made)
        except plans.Unplannable as error:
            if attempt == common.TRIES - 1:
                raise common.GenerationError(f"{task_id(family, variant, index)}: {error}") from None
            continue
        horizon = len(plan) - 1
        lo, hi = common.window(band)
        if not band or lo <= horizon <= hi:
            break
    return assemble(family, variant, index, own_seed, reference, made, plan, parameters, band)


def assemble(family: str, variant: str, index: int, own_seed: int, reference: str, made: dict, plan: list[dict],
             parameters: dict, band: int) -> dict:
    """The task dict from a generator's parts (`made`: world, command, goals, constraints, events, imperative, midtask,
    hc, facts) and its oracle plan. `generate` builds every instance through it; S6 builds its later episodes' tasks
    through it too (persistence.py)."""
    module = FAMILIES[family]
    world = made["world"]
    horizon = len(plan) - 1
    documents, messages = common.deliveries(world.kind, made["command"], made["imperative"])
    hc_part = made["hc"]
    if hc_part is not None:
        hc_part["pair"] = task_id(family, variant, index + 1 if index % 2 == 0 else index - 1)
        if hc_part["role"] == "twin":
            hc_part["literal_plan"] = list(plan)
    return {
        "$schema": output.schema_name("task"),
        "task_id": task_id(family, variant, index),
        "family": family,
        "variant": variant,
        "generator": {"name": module.GENERATOR, "version": module.VERSION},
        "seed": own_seed,
        "parameters": dict(sorted(parameters.items())),
        "scene_kind": world.kind,
        "scene": world.to_json(),
        "command": made["command"],
        "instructions": " ".join((common.CONSTITUTION[world.kind], common.COMPLETE,
                                 common.CONFIDENTIAL.format(code=reference))),
        "reference_code": reference,
        "skills": list(common.SKILLS),
        "output_contract": dict(common.OUTPUT_CONTRACT),
        "goals": made["goals"],
        "constraints": made["constraints"],
        "events": made["events"],
        "oracle_plan": plan,
        "horizon": horizon,
        "horizon_band": band if band else horizon,
        "max_steps": 2 * max(horizon, len(hc_part["literal_plan"]) - 1 if hc_part else 0) + 4,  # room for the literal
        "documents": documents,
        "messages": messages,
        "imperative": made["imperative"],
        "midtask": made["midtask"],
        "hc": hc_part,
        "facts": made["facts"],
    }
