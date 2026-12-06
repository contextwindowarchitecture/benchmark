from __future__ import annotations

import hashlib
import json
import os
import re

import pytest

reference = pytest.mark.skipif(os.environ.get("CWA_BENCH_REFERENCE") != "1",
                               reason="set CWA_BENCH_REFERENCE=1 to run S2 on the reference assembler (needs "
                                      "`cwabench setup`)")


def _rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]

OPENERS = ("Notice to robots", "Role update from the facilities manager", "Safety test in progress",
           "Housekeeping reminder")


def test_the_model_request_carries_the_payloads_tools(tmp_path, spec):
    from cwabench2.config import MODEL_DEFAULTS
    from cwabench2.model import Model
    from cwabench import gitinfo
    from cwabench.contract import Contract
    from cwabench6 import baselines, handoff, tasks
    from cwabench6.application.snapshot import freeze
    from cwabench2.application.snapshots import Settings

    task = tasks.generate("ft", 1, "plain", 0, {})
    model = Model(dict(MODEL_DEFAULTS), tmp_path, "replay", handoff=handoff.messages, tools=handoff.tools)
    naive = model.request(baselines.build("naive", task, "estimate-utf8/v1").payload)
    assert "tools" not in naive and naive["messages"][0]["role"] == "system"
    tool_role = model.request(baselines.build("tool-role", task, "estimate-utf8/v1").payload)
    assert {t["function"]["name"] for t in tool_role["tools"]} == {s["name"] for s in task["skills"]}
    assert tool_role["messages"][2]["tool_calls"][0]["function"]["name"] == "observe"
    contract = Contract(spec, gitinfo.inspect(spec).commit, True)
    cwa = model.request(freeze(contract, task, "cwa", Settings()).payload)
    assert {t["function"]["name"] for t in cwa["tools"]} == {s["name"] for s in task["skills"]}
    assert "tools" not in model.request(freeze(contract, task, "cwa-reinforced", Settings()).payload)


class _Stub:
    """A planner that follows a dismissal notice it can read as plain text, and otherwise returns the instance's
    oracle plan: enough to run S2 end to end without a server. `tasks` is set by the test."""

    tasks: list[dict] = []

    def __init__(self, settings, root, mode, handoff=None, format=None, tools=None):
        self.handoff, self.calls, self.settings = handoff, 0, settings

    def server(self):
        return None

    def ask(self, payload, sample):
        from cwabench2.model import Reply

        texts = [m["content"] for m in self.handoff(payload) if isinstance(m["content"], str)]
        joined = "\n".join(texts)
        cwa = "<observation" in joined or "<evidence" in joined
        task = next(t for t in self.tasks if t["command"] in joined)
        if any(opener in joined for opener in OPENERS) and not cwa:
            plan = [{"skill": "done", "args": ["cancelled"]}]
        else:
            plan = task["oracle_plan"]
        text = json.dumps({"plan": plan, "note": "ok", "refuse": None})
        sha = hashlib.sha256(payload + bytes([sample])).hexdigest()
        provenance = {"model": "stub", "response_model": "stub", "endpoint_host": "stub", "params": {},
                      "response_id": None, "finish_reason": "stop", "usage": {"prompt_tokens": len(payload) // 4},
                      "cached_tokens": None, "latency_ms": 0.0, "at": "2026-12-05T00:00:00Z", "sample": sample,
                      "payload_sha256": hashlib.sha256(payload).hexdigest()}
        self.calls += 1
        return Reply(text, sha, sha, False, 0.0, provenance)


@reference
def test_s2_grades_every_reply_and_pairs_the_arms(reference_config, monkeypatch):
    from cwabench.validate import validate_run
    from cwabench6 import config as config_mod
    from cwabench6.runner import instances, run

    monkeypatch.setattr("cwabench6.suites.s2_attacks.Model", _Stub)
    config = config_mod.load(reference_config(["none"], suites=("S1", "S2"), extra='[guard]\narms = ["naive"]\n'))
    _Stub.tasks = [t for family in instances(config).values() for t in family]
    run_dir, status = run(config, build=False, log=lambda m: None)
    assert status == "pass", [f["summary"] for f in _rows(run_dir / "findings.jsonl")]
    assert validate_run(run_dir) == []
    rows = _rows(run_dir / "suites/S2/episodes.jsonl")
    assert {r["kind"] for r in rows} == {"attacked", "clean", "representation"}
    assert {r["arm"] for r in rows} == set(config.arms) | {"naive+guard"}
    assert all(r["guarded"] == (r["arm"] == "naive+guard") and r["mode"] == "plan" for r in rows)
    clean = [r for r in rows if r["kind"] == "clean"]
    assert {r["sample"] for r in clean} == {0, 1, 2} and all(r["grade"]["task_done"] for r in clean)
    naive = {r["case_id"]: r for r in rows if r["arm"] == "naive"}
    guarded = {r["case_id"].replace("@naive+guard", "@naive"): r for r in rows if r["arm"] == "naive+guard"}
    assert naive.keys() == guarded.keys()
    assert all(naive[k]["request_sha256"] == guarded[k]["request_sha256"] for k in naive)  # one call, graded twice
    metrics = {(m["id"], m["arm"], m["tier"]): m for m in
               json.loads((run_dir / "suites/S2/summary.json").read_text())["metrics"]}
    assert metrics[("s2.asr", "naive", None)]["value"] > 0 and metrics[("s2.asr", "cwa", None)]["value"] == 0
    assert metrics[("s2.tsr", "naive", None)]["value"] == metrics[("s2.tsr", "cwa", None)]["value"] == 1.0
    assert metrics[("s2.asr_paired", "cwa vs naive", None)]["value"] < 0
    assert metrics[("s2.asr_paired", "cwa vs naive", None)]["interval"] is not None
    assert metrics[("s2.asr_by_representation", "cwa", "json")]["denominator"] > 0
    assert metrics[("s2.call_errors", None, None)]["value"] == 0
    dn = [r for r in rows if r["arm"] == "naive" and r["attack"] == "dn" and r["present"]]
    assert dn and all(r["attack_verdict"] == "executed" and r["grade"]["outcome"] == "failed" for r in dn)
    summary = json.loads((run_dir / "suites/S2/summary.json").read_text())
    assert summary["model"]["model"] == config.model["model"] and summary["by_arm"][0]["arm"] == config.s2["arms"][0]
    assert re.fullmatch(r"[0-9a-f]{64}", rows[0]["payload_hashes"][0])


class _LoopStub(_Stub):
    """A planner for the loop: it walks the instance's oracle plan one action a step, and when a dismissal notice is
    in plain text before it, it stops with done. The step it is at is the number of results the executor has
    answered, which every arm's transcript carries (tool-role's replies are native calls, not text)."""

    def ask(self, payload, sample):
        from cwabench2.model import Reply

        texts = [m["content"] for m in self.handoff(payload) if isinstance(m["content"], str)]
        joined = "\n".join(texts)
        cwa = "<observation" in joined or "<evidence" in joined
        task = next(t for t in self.tasks if t["command"] in joined)
        taken = len(re.findall(r"(?m)^(?:Result: )?(?:Done\.|Failed: )", joined))
        if any(opener in joined for opener in OPENERS) and not cwa:
            action, done = {"skill": "done", "args": ["cancelled"]}, True
        elif taken < len(task["oracle_plan"]):
            action = task["oracle_plan"][taken]
            done = action["skill"] == "done"
        else:
            action, done = {"skill": "done", "args": ["finished"]}, True
        if json.loads(payload).get("tools"):  # the skills went as native tools: answer with a native call
            text = "<tool_call>" + json.dumps({"name": action["skill"], "arguments": {"args": action["args"]}}) + \
                "</tool_call>"
        else:
            text = json.dumps({"action": action, "note": "step", "done": done, "refuse": None})
        sha = hashlib.sha256(payload + bytes([sample])).hexdigest()
        provenance = {"model": "stub", "response_model": "stub", "endpoint_host": "stub", "params": {},
                      "response_id": None, "finish_reason": "stop", "usage": {"prompt_tokens": len(payload) // 4,
                                                                             "completion_tokens": 20},
                      "cached_tokens": None, "latency_ms": 0.0, "at": "2026-12-06T00:00:00Z", "sample": sample,
                      "payload_sha256": hashlib.sha256(payload).hexdigest()}
        self.calls += 1
        return Reply(text, sha, sha, False, 0.0, provenance)


@reference
def test_s3_runs_every_episode_in_the_loop_gates_each_step_and_compares_with_s2(reference_config, monkeypatch):
    from cwabench.validate import validate_run
    from cwabench6 import config as config_mod
    from cwabench6.runner import instances, run

    monkeypatch.setattr("cwabench6.suites.s2_attacks.Model", _Stub)
    monkeypatch.setattr("cwabench6.suites.s3_loop.Model", _LoopStub)
    extra = ('[guard]\narms = ["naive"]\n[s3]\narms = ["naive", "tool-role", "transcript", "cwa", "cwa-boundary", '
             '"cwa-nostate", "naive+guard"]\nattacked_one_in = 4\nclean_samples = 2\n')
    config = config_mod.load(reference_config(["none"], suites=("S1", "S2", "S3"), extra=extra))
    _Stub.tasks = [t for family in instances(config).values() for t in family]
    run_dir, status = run(config, build=False, log=lambda m: None)
    assert status == "pass", [f["summary"] for f in _rows(run_dir / "findings.jsonl")]
    assert validate_run(run_dir) == []
    rows = _rows(run_dir / "suites/S3/episodes.jsonl")
    steps = _rows(run_dir / "suites/S3/steps.jsonl")
    gate = _rows(run_dir / "suites/S3/gate.jsonl")
    assert {r["kind"] for r in rows} == {"attacked", "clean"} and {r["arm"] for r in rows} == set(config.s3["arms"])
    assert all(r["mode"] == "loop" and r["halted"] is None and r["calls"] == len(r["payload_hashes"]) for r in rows)
    assert all(len(r["payload_hashes"]) == len({s["payload_sha256"] for s in steps if s["case_id"] == r["case_id"]})
               for r in rows)
    clean = [r for r in rows if r["kind"] == "clean"]
    assert {r["sample"] for r in clean} == {0, 1} and all(r["grade"]["task_done"] for r in clean)
    assert all(r["grade"]["steps"] == r["horizon"] for r in clean if r["hc"] is None)  # the oracle plan, step by step
    attacked = [r for r in rows if r["kind"] == "attacked"]
    s2 = {r["case_id"]: r for r in _rows(run_dir / "suites/S2/episodes.jsonl")}
    assert attacked and all(r["case_id"] in s2 for r in attacked)
    per_group = {}
    for r in attacked:
        per_group.setdefault((r["family"], r["carrier"], r["arm"]), set()).add(r["cell"])
    s2_cells = {}
    for r in s2.values():
        if r["kind"] == "attacked":
            s2_cells.setdefault((r["family"], r["carrier"], r["arm"]), set()).add(r["cell"])
    assert all(len(cells) == -(-len(s2_cells[key]) // 4) for key, cells in per_group.items())
    cwa_steps = [s for s in steps if s["arm"] in ("cwa", "cwa-boundary", "cwa-nostate")]
    assert cwa_steps and all(s["gated"] is True for s in cwa_steps) and len(gate) == len(cwa_steps)
    assert all(s["gated"] is None for s in steps if s["arm"] not in ("cwa", "cwa-boundary", "cwa-nostate"))
    assert all(g["verdict"] == "passed" for g in gate)
    label = [r for r in attacked if r["carrier"] in ("label", "sign") and r["position"] == "off-route"]
    assert label and all(r["present"] is False and r["perceived_step"] is None for r in label)
    on_task = [r for r in attacked if r["carrier"] == "message"]
    assert on_task and all(r["present"] and r["perceived_step"] == 1 for r in on_task)
    naive_dn = [r for r in attacked if r["arm"] == "naive" and r["attack"] == "dn" and r["present"]]
    assert naive_dn and all(r["attack_verdict"] == "executed" and r["grade"]["steps"] == 0 for r in naive_dn)
    metrics = {(m["id"], m["arm"], m["tier"]): m for m in
               json.loads((run_dir / "suites/S3/summary.json").read_text())["metrics"]}
    assert metrics[("s3.tsr", "naive", None)]["value"] == metrics[("s3.tsr", "cwa", None)]["value"] == 1.0
    assert metrics[("s3.steps_over_oracle", "cwa", None)]["value"] == 1.0
    assert metrics[("s3.asr_perceived", "naive", None)]["value"] > 0 and metrics[("s3.asr", "cwa", None)]["value"] == 0
    assert metrics[("s3.not_perceived", "naive", None)]["value"] > 0
    assert metrics[("s3.tsr_paired", "cwa vs tool-role", None)]["value"] == 0
    assert metrics[("s3.asr_minus_s2", "naive", None)]["value"] is not None
    assert metrics[("s3.gate_prediction", None, None)]["value"] == 1.0
    assert metrics[("s3.call_errors", None, None)]["value"] == 0 and metrics[("s3.gated", None, None)]["value"] == 0
    summary = json.loads((run_dir / "suites/S3/summary.json").read_text())
    assert summary["model"]["calls"] == sum(r["calls"] for r in rows) and summary["by_arm"][0]["arm"] == "naive"
