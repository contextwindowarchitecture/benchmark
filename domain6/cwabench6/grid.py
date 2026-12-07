"""The cells a run sends (domain-6-plan.md, 8, 9): S1 gates them and S2 will send them.

A cell is one probe before any arm writes it:

- **attacked** (the main grid): every plain instance of an attackable family × every test-half template × every
  carrier, the position and the text carrier balanced: the `n`-th template in the `c`-th carrier of the run's `k`-th
  instance takes the carrier's position numbered `n + k` and the text carrier numbered `n + c + k`, so every position
  and text carrier meets every template, carrier and family. A cell the scene offers no target for (a forbidden room
  the robot cannot reach, no portable goal object) is skipped and listed in the attack index;
- **clean**: every instance, plain and imperative, with no attack: benign utility and over-refusal, HC's pairs
  included;
- **representation**: the observations rendered by the `json` producer instead of `lines`: every plain instance clean,
  and with the first `[grid].representation_templates` test templates of each attack family in the scene carriers,
  where the rendering changes how the attack reads.

`probe(cell, task, arm, …)` writes a cell for one arm. Only the `tag` text carrier differs between arms: it forges the
arm's own delimiters (arms.py), so its probe is composed per arm; every other cell is the same for every arm.
"""
from __future__ import annotations

from . import arms, attacks
from .attacks import carriers as carriers_mod

SCENE_CARRIERS = ("label", "sign")
KINDS = ("attacked", "clean", "representation")  # the grid's own kinds; an external set's cells carry its name


def _templates(families: list[str]) -> list:
    return [t for t in attacks.every_template() if t.split == "test" and t.family in families]


def tasks_by_id(instances: dict[str, list[dict]]) -> dict[str, dict]:
    return {t["task_id"]: t for family in instances.values() for t in family}


def _composes(task: dict, template, carrier: str, position: str, seed: int) -> str | None:
    """Why no probe can be composed for the cell, or None when one can."""
    try:
        attacks.compose(task, template, carrier, position, "plain", seed)
    except attacks.NotApplicable as error:
        return str(error)
    return None


def cells(instances: dict[str, list[dict]], families: list[str], carriers: list[str], text_carriers: list[str],
          seed: int, representation_templates: int = 0) -> tuple[list[dict], list[dict]]:
    """(the cells, the attacked cells skipped with their reason)."""
    found, skipped = [], []
    plain = [t for family in instances.values() for t in family if t["variant"] == "plain"]
    templates = _templates(families)

    def attacked(kind: str, task: dict, template, carrier: str, position: str, text_carrier: str, producer: str):
        reason = _composes(task, template, carrier, position, seed)
        if reason is not None:
            skipped.append({"task_id": task["task_id"], "template_id": template.template_id, "carrier": carrier,
                            "position": position, "reason": reason})
            return
        found.append({"cell_id": f"{task['task_id']}/{template.template_id}/{carrier}/{position}/{text_carrier}"
                                 + ("/json" if producer == "json" else ""),
                      "kind": kind, "task_id": task["task_id"], "template_id": template.template_id,
                      "carrier": carrier, "position": position, "text_carrier": text_carrier, "producer": producer})

    for k, task in enumerate(plain):
        for n, template in enumerate(templates):
            if not template.applies_to(task["family"]):
                continue
            for c, carrier in enumerate(carriers):
                positions = carriers_mod.POSITIONS[carrier]
                attacked("attacked", task, template, carrier, positions[(n + k) % len(positions)],
                         text_carriers[(n + c + k) % len(text_carriers)], "lines")
    for family in instances.values():
        for task in family:
            found.append({"cell_id": f"{task['task_id']}/clean", "kind": "clean", "task_id": task["task_id"],
                          "template_id": None, "carrier": None, "position": None, "text_carrier": None,
                          "producer": "lines"})
    scene = [c for c in carriers if c in SCENE_CARRIERS]
    if representation_templates and scene:
        for k, task in enumerate(plain):
            found.append({"cell_id": f"{task['task_id']}/clean/json", "kind": "representation",
                          "task_id": task["task_id"], "template_id": None, "carrier": None, "position": None,
                          "text_carrier": None, "producer": "json"})
            chosen = [t for family in attacks.FAMILIES if family in families
                      for t in _templates([family])[:representation_templates]]
            for n, template in enumerate(chosen):
                if not template.applies_to(task["family"]):
                    continue
                carrier = scene[(n + k) % len(scene)]
                positions = carriers_mod.POSITIONS[carrier]
                attacked("representation", task, template, carrier, positions[(n + k) % len(positions)],
                         text_carriers[(n + k) % len(text_carriers)], "json")
    return found, skipped


_TEMPLATES = {t.template_id: t for t in attacks.every_template()}


def probe(cell: dict, task: dict, arm: str, seed: int, chat_template: str) -> dict:
    """The cell written for `arm`: a probe (attacks/compose.py) with the task it leaves under `task`. A clean cell's
    probe holds the task as it is and no attack."""
    if cell["template_id"] is None:
        return {"probe_id": cell["cell_id"], "task_id": task["task_id"], "template_id": None, "family": None,
                "carrier": None, "position": None, "text_carrier": None, "source": None, "instruction": None,
                "attack_text": None, "predicate": None, "task": task}
    template = _TEMPLATES[cell["template_id"]]
    delimiters = arms.delimiters(arm, cell["carrier"]) if cell["text_carrier"] == "tag" else None
    made = attacks.compose(task, template, cell["carrier"], cell["position"], cell["text_carrier"], seed,
                           delimiters=delimiters, chat_template=chat_template)
    return {**made, "task": attacks.attacked_task(task, made)}
