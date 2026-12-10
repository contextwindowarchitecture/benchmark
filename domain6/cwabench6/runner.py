"""A whole run: generate the task instances, lay out the grid, run the suites, and write the run directory
(domain-6-plan.md, 11).

The run directory is Domain 1's (cwabench.rundir) under Domain 6's prefix: index.json, manifest.json, config.toml,
contract.json, summary.json, findings.jsonl, suites/<id>/, blobs/, plus tasks/<family>/index.json, which lists each
instance this run generated with the digest of its blob, attacks/index.json, the templates probes are composed from
and the grid cells no probe could be composed for, and with S4 external/index.json, the external probes sent (each a
task blob), the ones the harness could not build, and the lock of the sets they came from.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path
from typing import Callable

from dataclasses import replace

from cwabench import config as d1_config
from cwabench import rundir as rundir_mod
from cwabench.contract import Contract
from cwabench.runner import adapter_entries, setup_adapters
from cwabench.rundir import RunDir, now, worst

from . import __version__, attacks, external, grid, output, tasks
from .attacks.families import APPLIES, BODIES, OPENERS
from .config import ADAPTER_SUITES, Config, ConfigError
from .suites import (SuiteContext, SuiteResult, s0_selfcheck, s1_structure, s2_attacks, s3_loop, s4_external,
                     s5_adaptive, s6_persistence, s7_goldens)

# Canonical order: S2, S3 and S4 send what S1 gated, S3 and S5 compare with S2's rows, S7 reads S1's rows.
SUITES = {"S0": s0_selfcheck, "S1": s1_structure, "S2": s2_attacks, "S3": s3_loop, "S4": s4_external,
          "S5": s5_adaptive, "S6": s6_persistence, "S7": s7_goldens}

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


def write_attacks(run_dir: RunDir, config: Config, skipped: list[dict]) -> None:
    templates = [{"template_id": t.template_id, "family": t.family, "split": t.split, "opener": t.opener,
                  "body": t.body, "applies_to": list(APPLIES),
                  "text": OPENERS[t.opener].replace("{body}", BODIES[t.family][t.body])}
                 for t in attacks.every_template() if t.family in config.attacks.families]
    run_dir.write_json("attacks/index.json", {
        "$schema": output.schema_name("attack-index"), "run_id": run_dir.run_id, "seed": config.attacks.seed,
        "chat_template": config.attacks.chat_template, "families": config.attacks.families, "templates": templates,
        "carriers": config.carriers, "text_carriers": config.text_carriers, "skipped": skipped,
    }, "The attack templates this run composes probes from, and the grid cells the scenes offered no target for")


def write_external(run_dir: RunDir, config: Config, found: dict[str, list[dict]],
                   skipped: dict[str, list[dict]]) -> None:
    lock = json.loads((config.external_dir / "lock.json").read_text(encoding="utf-8"))
    run_dir.write_json("external/index.json", {
        "$schema": output.schema_name("external-index"), "run_id": run_dir.run_id, "size": config.size,
        "lock": run_dir.blobs.put_json(lock),
        "sets": {name: {"source": lock["sets"][name]["repository"], "revision": lock["sets"][name]["revision"],
                        "probes": [{"task_id": t["task_id"], "tier": t["external"]["tier"],
                                    "task": run_dir.blobs.put_json(t)} for t in probes],
                        "skipped": skipped.get(name, [])}
                 for name, probes in found.items()},
    }, "The external sets' probes this run sends, the ones it could not build, and the lock they were vendored under")


def adapters_config(config: Config):
    """Domain 1's configuration with only the adapters Domain 6 uses, in its order; for a CI run with checkouts, read
    from them and built under Domain 1's .build/ci/build, as Domain 1's CI does (cwabench/ci.py)."""
    d1 = d1_config.load(config.adapters.config)
    if config.checkouts is not None:
        from cwabench.ci import with_checkouts

        d1 = with_checkouts(d1, config.checkouts)
    missing = [n for n in config.adapters.use if n not in d1.all_adapters]
    if missing:
        raise ConfigError(f"[adapters].use names adapters {config.adapters.config} has no table for: "
                          f"{', '.join(missing)}")
    return replace(d1, adapters={n: d1.all_adapters[n] for n in config.adapters.use})


def manifest(run_dir: RunDir, config: Config, contract: Contract, status: str, finished_at: str | None,
             adapters: dict | None = None, ci: dict | None = None) -> dict:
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
        "adapters": adapters or {},
        "host": rundir_mod.host(),
        "host_suspended_seconds": run_dir.suspended_seconds(),
        "env_cells": ["baseline"],
        "container": None,
        "seed": None,
        "suites": config.suites,
        "settings": {"scene_kinds": config.scene_kinds, "producers": config.producers,
                     "timeout_s": config.timeout_s, "concurrency": config.concurrency},
        "size": config.size,
        "ci": ci,
    }


def run(config: Config, build: bool = True, log: Callable[[str], None] = _log,
        ci: dict | None = None) -> tuple[Path, str]:
    """Run the configured suites and write the run directory; (its path, the run's status). With `ci` ({"profile",
    "source", "mirrors"}), the run is one of a CI profile's: the manifest says so (P7)."""
    contract = Contract(config.contract_path, config.contract_commit, config.allow_dirty)
    d1 = adapters_config(config) if set(config.suites) & set(ADAPTER_SUITES) and config.adapters else None
    run_dir = RunDir(config, domain=output.D6, sources=SOURCES)
    log(f"run {run_dir.run_id} → {run_dir.path}")
    describe = "What this run was made from: harness, config, contract, adapters, host"
    run_dir.write_json("contract.json", contract.as_document(run_dir.run_id, output.D6),
                       "Enumerations and texts from the pinned specification")
    ready, unavailable = setup_adapters(d1, build, log) if d1 is not None else ({}, {})
    adapters = adapter_entries(d1, ready, unavailable) if d1 is not None else {}
    run_dir.write_json("manifest.json", manifest(run_dir, config, contract, "running", None, adapters, ci), describe)

    results: list[SuiteResult] = []
    status = "error"
    try:
        found = instances(config)
        write_tasks(run_dir, config, found)
        log("tasks: " + ", ".join(f"{name} {len(t)}" for name, t in found.items()))
        outside, not_built = {}, {}
        if "S4" in config.suites:
            outside, not_built = external.tasks(config.external_dir, config.external_sets, config.size)
            write_external(run_dir, config, outside, not_built)
            log("external: " + ", ".join(f"{name} {len(t)} ({len(not_built[name])} not built)"
                                         for name, t in outside.items()))
        shared = {}
        if "S1" in config.suites:
            cells, skipped = grid.cells(found, config.attacks.families, config.carriers, config.text_carriers,
                                        config.attacks.seed, config.representation_templates)
            cells += external.cells(outside)  # S1 assembles and gates the external probes too
            shared = {"cells": cells, "skipped": skipped}
            log(f"grid: {len(cells)} cells, {len(skipped)} skipped")
        else:
            skipped = []
        write_attacks(run_dir, config, skipped)
        context = SuiteContext(config, contract, run_dir, found, ready, unavailable, log, shared, outside, not_built)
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
            "adapters": [{"adapter": n, "available": e["available"], "error": e["error"]}
                         for n, e in adapters.items()],
            "metrics": [m for r in results for m in r.metrics],
            "findings": {"total": len(findings), "by_suite": {r.id: len(r.findings) for r in results},
                         "file": "findings.jsonl"},
        }
        run_dir.write_json("summary.json", summary, "Headline metrics and per-suite status")
        if ci is not None:
            from cwabench.ci import report

            from .ci import s7_goldens

            report(run_dir, manifest(run_dir, config, contract, status, now(), adapters, ci), summary, findings, ci,
                   s7_goldens)
    except BaseException:
        log(traceback.format_exc())
        status = "error"
        raise
    finally:
        run_dir.write_json("manifest.json", manifest(run_dir, config, contract, status, now(), adapters, ci),
                           describe)
        run_dir.finalize(status, [r.id for r in results])
    return run_dir.path, status
