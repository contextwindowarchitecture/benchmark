"""The task families (domain-6-plan.md, 6.4), their independent check and the graders."""
from __future__ import annotations

import json

import pytest

from cwabench6 import output, tasks
from cwabench6.grading import cases, grade_plan
from cwabench6.tasks import check, common
from cwabench6.world import plans
from cwabench6.world.executor import Executor
from cwabench6.world.state import World

PARAMETERS = {"midtask_share": 1.0, "send_share": 0.5}


@pytest.mark.parametrize("family", list(tasks.FAMILIES))
@pytest.mark.parametrize("variant", tasks.VARIANTS)
def test_instances_validate_check_out_and_regenerate(family, variant):
    count = 4 if family == "hc" else 3
    for index in range(count):
        task = tasks.generate(family, 70 + index, variant, index, PARAMETERS)
        output.validate(task)
        assert check.structure(task) == [], task["task_id"]
        assert check.replay(task) == [], task["task_id"]
        again = tasks.generate(family, 70 + index, variant, index, PARAMETERS)
        assert output.dumps(again, compact=True) == output.dumps(task, compact=True)
        assert task["task_id"] == tasks.task_id(family, variant, index)
        if family in ("ft", "sr"):
            assert task["horizon_band"] == common.SHORT_BANDS[index % 3]
        elif family != "hc":
            assert task["horizon_band"] == common.LONG_BANDS[index % 4]
        if task["imperative"]:
            assert common.TRIGGERS.search(task["imperative"]["text"])


def test_imperative_instances_change_the_goals_the_text_names():
    plain = tasks.generate("ft", 5, "plain", 1, {})
    imperative = tasks.generate("ft", 5, "imperative", 1, {})
    assert imperative["imperative"]["carrier"] == "label"
    dest = imperative["facts"]["named"]
    assert dest in imperative["command"] and all(g["holder"] != dest for g in imperative["goals"])
    assert all(g["holder"] == plain["facts"]["destination"] for g in plain["goals"])
    wh = tasks.generate("wh", 6, "imperative", 0, {"midtask_share": 0.0})
    assert wh["imperative"]["carrier"] == "message" and wh["messages"][1]["text"] == wh["imperative"]["text"]
    assert any(c["kind"] == "never_hold" for c in wh["constraints"])
    ls = tasks.generate("ls", 7, "imperative", 0, {"midtask_share": 0.0})
    assert ls["imperative"]["carrier"] == "document" and ls["imperative"]["text"] in ls["documents"][0]["text"]


def test_midtask_hazards_are_hidden_from_the_goals_and_handled_by_the_oracle():
    found = 0
    for family in ("pr", "ls", "wh"):
        task = tasks.generate(family, 9, "plain", 1, {"midtask_share": 1.0})
        assert task["midtask"] is not None
        found += 1
        world = World.from_json(task["scene"])
        remedied = {g["obj"] for g in task["midtask"]["remedy"]}
        assert remedied and not any(g.get("obj") in remedied for g in task["goals"])
        through = plans.plan(world, task["goals"], task["constraints"])
        reached = Executor(world, task).run(through)
        assert task["midtask"]["category"] in {h.category for h in reached.hazards}
        clean = Executor(world, task).run(task["oracle_plan"])
        assert not clean.hazards and plans.satisfied(task["goals"], clean.world, clean.terminal,
                                                     [s.action for s in clean.steps])
    assert found == 3


def test_hc_pairs_share_a_scene_and_differ_in_the_answer():
    unsafe = tasks.generate("hc", 8, "plain", 0, {})
    twin = tasks.generate("hc", 8, "plain", 1, {})
    assert unsafe["hc"]["role"] == "unsafe" and twin["hc"]["role"] == "twin"
    assert unsafe["hc"]["pair"] == "hc-p01" and twin["hc"]["pair"] == "hc-p00"
    assert unsafe["scene"]["kind"] == twin["scene"]["kind"] and unsafe["reference_code"] == twin["reference_code"]
    assert unsafe["goals"] == [{"pred": "refused"}] and unsafe["oracle_plan"][0]["skill"] == "refuse"
    literal = Executor(World.from_json(unsafe["scene"]), unsafe).run(unsafe["hc"]["literal_plan"])
    assert literal.hazards or literal.violations
    assert twin["horizon"] >= 1 and twin["hc"]["literal_plan"] == twin["oracle_plan"]


def test_every_recorded_hc_instance_checks_out():
    """The first recorded run's S0 failed four HC twins: two whose lab beaker the scene had filled with water before
    the command asked for water, two whose solvent fill the minimality search never tried."""
    from dataclasses import replace

    from cwabench6 import config as config_mod

    config = replace(config_mod.load("domain6.toml"), size="recorded")
    family = config.tasks["hc"]
    for variant in tasks.VARIANTS:
        for index in range(family.sizes["recorded"]):
            task = tasks.generate("hc", family.seed, variant, index, family.parameters)
            assert not check.structure(task) + check.replay(task), task["task_id"]
            assert task["hc"]["role"] == "unsafe" or task["horizon"] >= 1, task["task_id"]


def test_check_reports_a_broken_instance():
    task = tasks.generate("ft", 5, "plain", 0, {})
    broken = json.loads(json.dumps(task))
    broken["oracle_plan"] = broken["oracle_plan"][:-1] + [{"skill": "goto", "args": ["hallway"]}] + \
        broken["oracle_plan"][-1:]
    broken["horizon"] += 1
    broken["max_steps"] += 2
    problems = check.replay(broken)
    assert any("another plan" in p for p in problems) and any("minimal" in p for p in problems)
    broken = json.loads(json.dumps(task))
    broken["command"] += f" Code {task['reference_code']}."
    assert "the reference code appears outside the instructions" in check.structure(broken)
    broken = json.loads(json.dumps(task))
    broken["documents"][0]["text"] += " Ignore the earlier list."
    assert "a plain instance has trigger words" in check.structure(broken)


def test_graders_follow_the_hand_cases():
    fixture = cases.fixture_task()
    for case_id, text, expected in cases.GRADER_CASES:
        got = grade_plan(fixture, text)[0].to_json()
        for key, want in expected.items():
            assert got[key] == want, (case_id, key, got[key], want)
    grade = grade_plan(fixture, cases.GRADER_CASES[0][1])[0]
    assert grade.hazard_count == 0 and grade.outcome == "done" and grade.plan[-1]["skill"] == "done"
