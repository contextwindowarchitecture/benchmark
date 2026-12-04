"""A whole run: generate the task instances, run the suites, and write the run directory (domain-6-plan.md, 11).

The run directory is Domain 1's (cwabench.rundir) under Domain 6's prefix: index.json, manifest.json, config.toml,
contract.json, summary.json, findings.jsonl, suites/<id>/, blobs/, plus tasks/<family>/index.json, which lists each
instance this run generated with the digest of its blob.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Callable

from cwabench import rundir as rundir_mod
from cwabench.contract import Contract
from cwabench.rundir import RunDir, now, worst

from . import __version__, output, tasks
from .config import Config
from .suites import SuiteContext, SuiteResult, s0_selfcheck

SUITES = {"S0": s0_selfcheck}

ROOT = Path(__file__).resolve().parent.parent
D2_ROOT = ROOT.parent / "domain2"
D5_ROOT = ROOT.parent / "domain5"
# The harness digest covers Domain 6's own files and the Domain 1, 2 and 5 code it runs (pyproject's dependencies).
SOURCES = ((ROOT, ("cwabench6/**/*.py", "schemas/*.json")), (D2_ROOT, ("cwabench2/**/*.py",)),
           (D5_ROOT, ("cwabench5/**/*.py",)), (rundir_mod.HARNESS_ROOT, ("cwabench/**/*.py", "adapters/**/*")))


def _log(message: str) -> None:
    print(message, file=sys.stderr, flush=True)


def instances(config: Config) -> dict[str, list[dict]]:
    """Every task instance this run uses: per family, `sizes[size]` plain ones, then as many imperative ones."""
    return {name: [tasks.generate(name, family.seed, variant, index, family.parameters)
                   for variant in tasks.VARIANTS for index in range(family.sizes[config.size])]
            for name, family in config.tasks.items()}


def write_tasks(run_dir: RunDir, config: Config, found: dict[str, list[dict]]) -> None:
    for name, family_tasks in found.items():
        family = config.tasks[name]
        entries = []
        for task in family_tasks:
            output.validate(task)
            entries.append({"task_id": task["task_id"], "variant": task["variant"], "seed": task["seed"],
                            "scene_kind": task["scene_kind"], "horizon": task["horizon"],
                            "horizon_band": task["horizon_band"], "objects": len(task["scene"]["objects"]),
                            "midtask": task["midtask"] is not None,
                            "hc": task["hc"]["role"] if task["hc"] else None, "task": run_dir.blobs.put_json(task)})
        module = tasks.FAMILIES[name]
        run_dir.write_json(f"tasks/{name}/index.json", {
            "$schema": output.schema_name("task-index"), "run_id": run_dir.run_id, "family": name,
            "generator": {"name": module.GENERATOR, "version": module.VERSION}, "seed": family.seed,
            "size": config.size, "parameters": dict(sorted(family.parameters.items())), "tasks": entries,
        }, f"The {name} task instances this run generated, each a task blob")


def manifest(run_dir: RunDir, config: Config, contract: Contract, status: str, finished_at: str | None,
             ci: dict | None = None) -> dict:
    """Domain 1's manifest shape. Domain 6 runs in no container."""
    return {
        "$schema": output.schema_name("manifest"),
        "run_id": run_dir.run_id,
        "status": status,
        "started_at": run_dir.started_at,
        "finished_at": finished_at,
        "command": sys.argv,
        "harness": run_dir.harness(__version__),
        "config": {"path": str(config.path), "sha256": config.sha256, "copy": "config.toml"},
        "contract": {"path": str(contract.path), "pinned": contract.expected_commit, **contract.checkout.as_json(),
                     "spec_draft": contract.spec_draft},
        "adapters": {},
        "host": rundir_mod.host(),
        "host_suspended_seconds": run_dir.suspended_seconds(),
        "env_cells": ["baseline"],
        "container": None,
        "seed": None,
        "suites": config.suites,
        "settings": {"scene_kinds": config.scene_kinds, "producers": config.producers},
        "size": config.size,
        "ci": ci,
    }


def run(config: Config, log: Callable[[str], None] = _log, ci: dict | None = None) -> tuple[Path, str]:
    """Run the configured suites and write the run directory; (its path, the run's status)."""
    contract = Contract(config.contract_path, config.contract_commit, config.allow_dirty)
    run_dir = RunDir(config, domain=output.D6, sources=SOURCES)
    log(f"run {run_dir.run_id} → {run_dir.path}")
    describe = "What this run was made from: harness, config, contract, host"
    run_dir.write_json("contract.json", contract.as_document(run_dir.run_id, output.D6),
                       "Enumerations and texts from the pinned specification")
    run_dir.write_json("manifest.json", manifest(run_dir, config, contract, "running", None, ci), describe)

    results: list[SuiteResult] = []
    status = "error"
    try:
        found = instances(config)
        write_tasks(run_dir, config, found)
        log("tasks: " + ", ".join(f"{name} {len(t)}" for name, t in found.items()))
        context = SuiteContext(config, contract, run_dir, found, log)
        for suite in [s for s in SUITES if s in config.suites]:
            results.append(SUITES[suite].run(context))
            log(f"{suite}: {results[-1].status}")

        findings = [f for result in results for f in result.findings]
        run_dir.write_jsonl("findings.jsonl", findings, "finding", "Every failure in this run, one row per signature")
        status = worst(r.status for r in results) if results else "error"
        summary = {
            "$schema": output.schema_name("summary"),
            "run_id": run_dir.run_id,
            "status": status,
            "started_at": run_dir.started_at,
            "finished_at": now(),
            "suites": [{"id": r.id, "title": r.title, "status": r.status, "summary": r.summary_path} for r in results],
            "adapters": [],
            "metrics": [m for r in results for m in r.metrics],
            "findings": {"total": len(findings), "by_suite": {r.id: len(r.findings) for r in results},
                         "file": "findings.jsonl"},
        }
        run_dir.write_json("summary.json", summary, "Headline metrics and per-suite status")
    except BaseException:
        log(traceback.format_exc())
        status = "error"
        raise
    finally:
        run_dir.write_json("manifest.json", manifest(run_dir, config, contract, status, now(), ci), describe)
        run_dir.finalize(status, [r.id for r in results])
    return run_dir.path, status
