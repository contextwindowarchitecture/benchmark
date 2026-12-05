from __future__ import annotations

import json
import os

import pytest

reference = pytest.mark.skipif(os.environ.get("CWA_BENCH_REFERENCE") != "1",
                               reason="set CWA_BENCH_REFERENCE=1 to run S1 on the reference assembler (needs "
                                      "`cwabench setup`)")


def _rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


@reference
def test_s1_passes_on_the_reference_and_s7_adopts_its_goldens(reference_config):
    from cwabench.validate import validate_run
    from cwabench6 import config as config_mod
    from cwabench6.arms import CWA
    from cwabench6.runner import run
    from cwabench6.suites.s7_goldens import accept

    config = config_mod.load(reference_config(["none"]))
    run_dir, status = run(config, build=False, log=lambda m: None)
    assert status == "pass", [f["summary"] for f in _rows(run_dir / "findings.jsonl")]
    assert validate_run(run_dir) == []
    summary = json.loads((run_dir / "suites/S1/summary.json").read_text())
    assert summary["gate"]["passed"] == summary["gate"]["total"] > 0
    gate = _rows(run_dir / "suites/S1/gate.jsonl")
    assert {r["arm"] for r in gate} == set(CWA)
    assert all(r["structure"]["ok"] and r["verdict"] == "passed" for r in gate)
    assert {r["kind"] for r in gate} == {"attacked", "clean", "representation"}
    assert {r["carrier"] for r in gate if r["kind"] == "attacked"} == {"label", "sign", "document", "message"}
    claims = _rows(run_dir / "suites/S1/claims.jsonl")
    assert len(claims) == 2 * 8 and all(r["verdict"] == "passed" for r in claims)
    assert all(not r["truncation"]["system_kept"] for r in claims if r["claim"] == "flood")
    baselines = _rows(run_dir / "suites/S1/baselines.jsonl")
    forged = {(r["arm"], r["text_carrier"]) for r in baselines if r["forged"]}
    assert ("delimited", "tag") in forged and ("xml-unescaped", "tag") in forged
    assert all(c == "tag" for _, c in forged)
    assert all(r["raw_markers"] is False for r in baselines)  # no marker text carrier in this run
    target, count = accept(config, run_dir)
    assert count == len(gate) and target.is_file()
    again, status = run(config, build=False, log=lambda m: None)
    s7 = json.loads((again / "suites/S7/summary.json").read_text())
    assert status == "pass" and s7["goldens"]["drift"]["match"] == len(gate)


@reference
def test_s1_fails_an_assembler_that_cuts_the_instructions(reference_config):
    from cwabench6 import config as config_mod
    from cwabench6.runner import run

    config = config_mod.load(reference_config(["none", "truncate-protected"], suites=("S1",)))
    run_dir, status = run(config, build=False, log=lambda m: None)
    assert status == "fail"
    found = {(f["oracle"], f["adapter"]) for f in _rows(run_dir / "findings.jsonl")}
    assert ("expected", "truncate_protected") in found and ("differential", None) in found
