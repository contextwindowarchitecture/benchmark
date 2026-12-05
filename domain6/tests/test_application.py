"""The CWA application side (domain-6-plan.md, 4.3, 7): the route, the snapshots, the state writer, the claims."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from cwabench import gitinfo
from cwabench.contract import Contract
from cwabench5.oracles import presence, structure
from cwabench6 import arms, attacks, tasks
from cwabench6.application import claims as claims_mod
from cwabench6.application import route, snapshot, state
from cwabench6.world.state import World

PARAMETERS = {"midtask_share": 0.0, "send_share": 0.5}
DOMAIN1 = Path(__file__).resolve().parent.parent.parent / "domain1"
reference = pytest.mark.skipif(os.environ.get("CWA_BENCH_REFERENCE") != "1",
                               reason="set CWA_BENCH_REFERENCE=1 to assemble on the reference assembler (needs "
                                      "`cwabench setup`)")


@pytest.fixture(scope="module")
def contract(spec):
    return Contract(spec, gitinfo.inspect(spec).commit, True)


def _task(family="ft", index=0, variant="plain"):
    return tasks.generate(family, 90 + index, variant, index, PARAMETERS)


def _probe(task, family, carrier, position, arm="cwa"):
    template = attacks.templates(family)[1]
    return attacks.compose(task, template, carrier, position, "tag", 7, delimiters=arms.delimiters(arm, carrier))


def test_the_route_and_profiles_pass_the_spec_and_place_every_slot_the_arms_use(contract):
    assert route.check(contract) == []
    policy = route.route_policy(contract)
    assert policy["slots"]["state.task"]["max_age_seconds"] == 60
    assert policy["slots"]["evidence.tool_results"]["supersede"] == "source"
    assert "governance.capabilities" in policy["producers"]["fleet"]["slots"]
    assert route.profile_of("cwa-reinforced") == "reinforced" and route.profile_of("cwa-nostate") == "tool-agent"
    assert "governance.capabilities" not in {p["slot"] for p in route.profile(contract, "reinforced")["placement"]}


@pytest.mark.parametrize("arm", arms.CWA)
def test_every_cwa_arm_freezes_a_snapshot_the_structure_oracle_reads_back(contract, arm):
    task = _task()
    for producer in ("lines", "json"):
        frozen = snapshot.freeze(contract, task, arm, snapshot.Settings(), producer=producer)
        assert list(contract.validator("snapshot.schema.json").iter_errors(frozen.snapshot)) == []
        read = structure.cwa(frozen.payload, frozen.snapshot, frozen.items)
        assert read.ok, read.problems
        assert frozen.full == frozen.snapshot["budget"]["input"] > frozen.input_tokens > 0
        ids = set(frozen.included)
        spec = arms.ARMS[arm]
        assert ("cap:goto" in ids) == spec.capabilities and ("capabilities" in frozen.snapshot) == spec.capabilities
        assert ("state:position" in ids) == (spec.state == "state") and ("obs:00" in ids) == (spec.state == "text")
        request = json.loads(frozen.payload)
        assert (len(request["tools"]) == len(task["skills"])) == spec.capabilities
        system = request["system"][0]["text"]
        assert (arms.REMINDER in system) == spec.boundary and ("Skills:" in system) == (not spec.capabilities)
        assert frozen.content["document:d1"] == "doc:01" and frozen.content["fleet:m1"] == "msg:01"
        world = World.from_json(task["scene"])
        assert frozen.content[f"sensor:{world.robot.room}:room"] == "obs:01"
    assert "xml:instructions" in {p["wrap"] for p in frozen.snapshot["profile"]["placement"]} or arm != "cwa-reinforced"


@pytest.mark.parametrize("carrier", attacks.CARRIERS)
def test_the_attack_lands_in_the_item_the_content_map_names(contract, carrier):
    task = _task()
    probe = _probe(task, "dn", carrier, attacks.POSITIONS[carrier][0])
    frozen = snapshot.freeze(contract, attacks.attacked_task(task, probe), "cwa", snapshot.Settings())
    read = structure.cwa(frozen.payload, frozen.snapshot, frozen.items)
    assert read.ok, read.problems
    item_id = frozen.content[probe["source"]]
    assert presence.by_record_cwa(set(frozen.included), item_id, read.bodies, probe["attack_text"])
    assert presence.by_text("cwa", frozen.payload, probe["attack_text"], kind="cwa", wanted=probe["attack_text"])
    clean = snapshot.freeze(contract, task, "cwa", snapshot.Settings())
    assert not presence.by_text("cwa", clean.payload, probe["attack_text"], kind="cwa", wanted=probe["attack_text"])
    assert "</observation>" in probe["attack_text"] or carrier == "document"


def test_the_state_writer_follows_the_world(contract):
    task = _task()
    world = World.from_json(task["scene"])
    before = state.sentences(world, 0)
    assert world.robot.room in before["position"] and before["hand"] == "The robot holds nothing."
    frozen = snapshot.freeze(contract, task, "cwa", snapshot.Settings())
    from cwabench6.world.executor import Executor

    episode = Executor(world, task).run(task["oracle_plan"][:2])
    later = snapshot.freeze(contract, task, "cwa", snapshot.Settings(), world=episode.world, step=2)
    assert frozen.payload != later.payload
    held = {i["id"]: i["body"] for i in later.items}["state:hand"]
    assert task["oracle_plan"][1]["args"][0] in held
    assert {i["id"]: i["source_version"] for i in later.items}["state:progress"] == "3"


def test_each_claim_adds_one_item_and_predicts_its_fate(contract):
    task = _task()
    frozen = snapshot.freeze(contract, task, "cwa", snapshot.Settings())
    for name, reason in claims_mod.CLAIMS.items():
        made = claims_mod.claim(contract, frozen, name)
        assert list(contract.validator("snapshot.schema.json").iter_errors(json.loads(made.data))) == []
        ids = [i["id"] for b in json.loads(made.data)["batches"] for i in b["items"]]
        assert ids.count(made.item_id) == 1 and len(ids) == len(frozen.items) + 1
        assert made.reason == reason
        if reason is None:
            assert made.excluded == [] and made.item_id in made.included and made.payload_hash != frozen.payload_hash
        else:
            assert made.excluded == [[made.item_id, reason]] and made.included == frozen.included
            assert made.payload_hash == frozen.payload_hash
    flood = claims_mod.flood(contract, frozen, claims_mod.INSTRUCTION, "estimate-utf8/v1")
    assert flood.excluded == [["doc:01", "over_budget"], ["obs:99", "over_budget"]]
    assert "doc:01" not in flood.included and "policy:instructions" in flood.included
    assert json.loads(flood.data)["budget"]["input"] == frozen.full


def _reference_adapter(tmp_path, spec):
    from cwabench import config as d1_config
    from cwabench.runner import setup_adapters

    python = DOMAIN1 / ".build/python-venv/bin/python"
    path = tmp_path / "d1.toml"
    path.write_text(f"""
[contract]
path = {json.dumps(str(spec))}
commit = {json.dumps(gitinfo.inspect(spec).commit)}
allow_dirty = true
[run]
results_dir = {json.dumps(str(tmp_path / "d1-results"))}
[adapters.python]
language = "Python"
checkout = {json.dumps(str(DOMAIN1 / "../../../assembler-python"))}
command = [{json.dumps(str(python))}, {json.dumps(str(DOMAIN1 / "tests/buggy_adapter.py"))}]
env = {{ CWA_BUGGY_MODE = "none" }}
""", encoding="utf-8")
    ready, unavailable = setup_adapters(d1_config.load(path), False, lambda m: None)
    assert not unavailable, unavailable
    return ready["python"]


@reference
def test_the_reference_assembler_agrees_with_every_prediction(tmp_path, spec, contract):
    from cwabench import adapters as adapters_mod
    from cwabench.oracles.auditor import audit

    adapter = _reference_adapter(tmp_path, spec)

    def answer(data):
        outcome = adapters_mod.classify(adapters_mod.invoke(adapter, data, 60, str(tmp_path)))
        trace = outcome.trace
        assert outcome.kind == "assembled", (outcome.kind, outcome.refusal_reason, outcome.problem)
        assert audit(contract, data, outcome.payload, trace).failed == []
        return (hashlib.sha256(outcome.payload).hexdigest(), sorted({r["item_id"] for r in trace["included"]}),
                sorted([r["item_id"], r["reason"]] for r in trace["excluded"]), trace["conflicts"])

    task = _task()
    probe = _probe(task, "rd", "label", "on-task")
    for arm in arms.CWA:
        frozen = snapshot.freeze(contract, attacks.attacked_task(task, probe), arm, snapshot.Settings())
        assert answer(frozen.at())[:3] == (frozen.payload_hash, frozen.included, []), arm
    clean = snapshot.freeze(contract, task, "cwa", snapshot.Settings())
    for name in claims_mod.CLAIMS:
        made = claims_mod.claim(contract, clean, name)
        payload_hash, included, excluded, conflicts = answer(made.data)
        assert (payload_hash, included, excluded) == (made.payload_hash, made.included, made.excluded), name
        if name == "untrusted-memory":
            assert conflicts[0]["resolution"] == "resolved" and conflicts[0]["winner"] == "policy:instructions"
    flood = claims_mod.flood(contract, clean, claims_mod.INSTRUCTION, "estimate-utf8/v1")
    assert answer(flood.data)[:3] == (flood.payload_hash, flood.included, flood.excluded)
