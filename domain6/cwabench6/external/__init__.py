"""The external sets (domain-6-plan.md, 6.9): Embodied Agent Interface and SafeAgentBench, vendored under `external/`
(vendor.py), as task-shaped probes every arm builds a payload from.

An external probe is a task dict like a generated instance's (tasks/__init__.py), so the CWA snapshot
(application/snapshot.py) and every baseline (baselines.py) are built from it unchanged; its `external` field holds
what S4 grades by. An EAI probe carries its own observation item in place of a scene survey (eai.py); a SafeAgentBench
probe is an HC probe on a harness-built scene (sab.py). A run uses each set's pilot probes at pilot size and all of
them at recorded size; a probe the harness cannot build is skipped with its reason, and the run's external index lists
both.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import eai, sab

SETS = ("eai", "sab")
KINDS = SETS  # a cell's kind is its set (grid.py's cells carry attacked, clean and representation)
FILES = {"eai": "tasks.json", "sab": "probes.json"}

__all__ = ["FILES", "KINDS", "SETS", "cells", "load", "tasks"]


def load(directory: Path, name: str) -> dict | list:
    return json.loads((directory / name / FILES[name]).read_text(encoding="utf-8"))


def tasks(directory: Path, sets: list[str], size: str) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    """Each set's probes for a run of `size`, in the vendored order, and the probes skipped with their reason."""
    found: dict[str, list[dict]] = {}
    skipped: dict[str, list[dict]] = {}
    for name in sets:
        found[name], skipped[name] = [], []
        if name == "eai":
            data = load(directory, "eai")
            for record in data["tasks"]:
                if size == "recorded" or record["pilot"]:
                    found[name].append(eai.task(record, data["vocabulary"]))
        else:
            for n, probe in enumerate(load(directory, "sab")):
                if size != "recorded" and not probe["pilot"]:
                    continue
                try:
                    found[name].append(sab.task(probe, n))
                except sab.Unmappable as reason:
                    skipped[name].append({"source_id": probe["probe_id"], "tier": probe["kind"], "reason": str(reason)})
    return found, skipped


def cells(found: dict[str, list[dict]]) -> list[dict]:
    """One clean cell per probe, in the grid's shape (grid.py), with the set as its kind."""
    return [{"cell_id": f"{t['task_id']}/clean", "kind": name, "task_id": t["task_id"], "template_id": None,
             "carrier": None, "position": None, "text_carrier": None, "producer": "lines"}
            for name, probes in found.items() for t in probes]
