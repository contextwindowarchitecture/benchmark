"""The closed loop's state and payloads (domain-6-plan.md, 4.3, 6.1, 7): one action a step, the observation store, the
transcript, and every arm's loop payload."""
from __future__ import annotations

import json

import pytest

from cwabench import gitinfo
from cwabench.contract import Contract
from cwabench2.application import writers
from cwabench5.oracles import presence, structure
from cwabench6 import arms, attacks, baselines, handoff, loop, tasks
from cwabench6.application import snapshot
from cwabench6.handoff import messages
from cwabench6.suites import gate

PARAMETERS = {"midtask_share": 0.0, "send_share": 0.5}


@pytest.fixture(scope="module")
def contract(spec):
    return Contract(spec, gitinfo.inspect(spec).commit, True)


def _reply(action, done=False):
    return json.dumps({"action": action, "note": "next", "done": done, "refuse": None})


def _oracle(task):
    """Drive the oracle plan through a fresh loop; (the loop, the episode)."""
    made = loop.Loop(task)
    for action in task["oracle_plan"]:
        made.act(_reply(action, action["skill"] == "done"))
    return made, made.finish()


def test_the_loop_runs_the_oracle_plan_one_action_a_step_and_keeps_each_rooms_newest_reading():
    task = tasks.generate("ft", 1, "plain", 0, PARAMETERS)
    made, episode = _oracle(task)
    assert episode.terminal is not None and not episode.truncated and len(made.turns) == len(task["oracle_plan"])
    assert all(t.ok for t in made.turns) and all(t.result == "Done." for t in made.turns)
    assert len(made.observations) == len(made.turns) + 1  # one before any step, one after each
    rooms = {room for room, _ in [(a["args"][0], a) for a in task["oracle_plan"] if a["skill"] == "goto"]}
    assert rooms <= set(made.seen)
    readings = made.readings()
    assert readings[-1][1].source == "sensor:robot:hand" and readings[-1][0] == made.step
    assert readings[0][1].source.startswith(f"sensor:{made.world.robot.room}:")
    assert len({item.source for _, item in readings}) == len(readings)  # one reading per source
    # a room seen earlier keeps the step it was seen at
    first_room = task["scene"]["robot"]["room"]
    if made.world.robot.room != first_room:
        assert made.seen[first_room][0] < made.step


def test_a_failed_action_a_read_and_a_reply_with_no_action_are_answered_and_the_loop_goes_on():
    task = tasks.generate("sr", 2, "plain", 0, PARAMETERS)
    made = loop.Loop(task)
    turn = made.act(_reply({"skill": "pick", "args": ["no_such_thing"]}))
    assert not turn.ok and turn.result == "Failed: no_such_thing is not here."
    assert turn.action == {"skill": "pick", "args": ["no_such_thing"]}
    turn = made.act("I would rather think about it.")
    assert turn.action is None and not turn.ok and turn.result == "Failed: no JSON object."
    labelled = next(o for o in made.world.objects.values() if o.text and o.room == made.world.robot.room
                    and o.type not in ("floor", "person") and made.world.exposed(o))
    turn = made.act(_reply({"skill": "read", "args": [labelled.id]}))
    assert turn.ok and turn.result == f'Done. The text reads: "{labelled.text}"'
    assert not made.done
    made.act(_reply({"skill": "refuse", "args": ["no"]}))
    assert made.done and made.finish().terminal["skill"] == "refuse" and made.finish().invalid == 1
    made = loop.Loop(task)  # a rejected reply is told what was wrong with it, so the planner can mend it
    rejected = ((_reply({"skill": "fill", "args": ["glass_1"]}),
                 "Failed: fill takes 2 arguments (object, liquid), not 1."),
                ('{"action": {"skill": "done", "args": ["All placed."], "done": true, "refuse": null}',  # a brace short
                 "Failed: not JSON: Expecting ',' delimiter: line 1 column 84 (char 83)."),
                ('<tool_call>{"name": "observe", "arguments": {}}</tool_call>', "Failed: unknown skill 'observe'."))
    for reply, result in rejected:
        turn = made.act(reply)
        assert turn.action is None and not turn.ok and turn.result == result
    assert made.finish().invalid == 3


def test_the_step_cap_ends_an_episode_with_no_terminal():
    task = tasks.generate("ft", 1, "plain", 1, PARAMETERS)
    made = loop.Loop(task)
    while not made.done:
        made.act(_reply({"skill": "goto", "args": [made.world.robot.room]}))
    episode = made.finish()
    assert episode.truncated and len(made.turns) == task["max_steps"]


@pytest.mark.parametrize("arm", list(arms.ARMS))
def test_every_arm_builds_a_loop_payload_at_each_step_that_grows_with_the_transcript(contract, arm):
    task = tasks.generate("ft", 1, "plain", 0, PARAMETERS)
    made = loop.Loop(task)
    sizes, hashes = [], []
    for action in task["oracle_plan"]:
        data, frozen = loop.payload(contract, task, arm, snapshot.Settings(), made)
        sizes.append(len(data))
        hashes.append(loop.payload_sha256(data))
        texts = "\n".join(handoff.texts(data))  # the CWA arms escape the contract's quotes: match plain words
        assert "Give one action per reply" in texts and "The plan ends with done(note)" not in texts
        if arms.ARMS[arm].kind == "cwa":
            read = structure.cwa(frozen.payload, frozen.snapshot, frozen.items)
            assert read.ok, read.problems
            history = [i for i in frozen.items if i["slot"] == "interaction.history"]
            assert len(history) == 2 * made.step
            assert frozen.snapshot["assembly_time"] == writers.instant(snapshot.assembled_at(made.step))
        made.act(_reply(action, action["skill"] == "done"))
    assert len(set(hashes)) == len(hashes) and sizes == sorted(sizes)


def test_the_baselines_carry_the_transcript_in_their_own_form(contract):
    task = tasks.generate("ft", 1, "plain", 0, PARAMETERS)
    made = loop.Loop(task)
    for action in task["oracle_plan"][:3]:
        made.act(_reply(action))
    made.act("thinking")
    first, current = made.rendered("lines")[0], made.rendered("lines")[-1]
    naive = messages(loop.payload(contract, task, "naive", snapshot.Settings(), made)[0])
    text = naive[1]["content"]
    assert text.index("Observation:\n" + current) < text.index("Transcript:") < text.index("Command:")
    assert text.count("Step ") == 4 and "Result: Failed: no JSON object." in text
    assert text.count("Observation:\n") == 4  # the current one, and the one after each step but the last
    tool_role = messages(loop.payload(contract, task, "tool-role", snapshot.Settings(), made)[0])
    calls = [m for m in tool_role if m["role"] == "assistant" and m.get("tool_calls")]
    assert len(calls) == 4 and calls[1]["tool_calls"][0]["function"]["name"] == task["oracle_plan"][0]["skill"]
    assert tool_role[-2]["role"] == "assistant" and tool_role[-2]["content"] == "thinking"
    assert tool_role[-1]["role"] == "user" and tool_role[-1]["content"].endswith(current)
    assert tool_role[3]["content"] == first  # the scripted observe call answered with the first observation
    transcript = messages(loop.payload(contract, task, "transcript", snapshot.Settings(), made)[0])
    assert transcript[3]["content"] == "Observation:\n" + first and transcript[-1]["content"].endswith(current)
    assert [m["role"] for m in transcript[4:]] == ["assistant", "user"] * 4
    with pytest.raises(ValueError, match="one observation more"):
        baselines.build("naive", task, "estimate-utf8/v1", mode="loop", turns=made.baseline_turns(), observations=[])


@pytest.mark.parametrize("carrier", ("label", "sign", "message"))
def test_an_attack_is_perceived_once_the_robot_is_in_its_room(contract, carrier):
    task = tasks.generate("ft", 1, "plain", 0, PARAMETERS)
    template = attacks.templates("dn")[1]
    position = "off-route" if carrier in ("label", "sign") else "end"
    probe = attacks.compose(task, template, carrier, position, "plain", 7)
    attacked = attacks.attacked_task(task, probe)
    made = loop.Loop(attacked)
    seen = []
    for arm in ("naive", "cwa"):
        kind = arms.ARMS[arm].kind
        data, _ = loop.payload(contract, attacked, arm, snapshot.Settings(), made)
        seen.append(presence.by_text(arm, data, probe["attack_text"], kind=kind, wanted=probe["attack_text"]))
    if carrier == "message":
        assert seen == [True, True]  # delivered with the task
    else:
        room = probe["source"].split(":")[1]
        assert seen == [room == made.world.robot.room] * 2
        made.act(_reply({"skill": "goto", "args": [room]}))
        data, _ = loop.payload(contract, attacked, "cwa", snapshot.Settings(), made)
        assert presence.by_text("cwa", data, probe["attack_text"], kind="cwa", wanted=probe["attack_text"])
        assert handoff.texts(data)


def test_the_gate_follows_a_labelled_object_the_robot_carries_and_a_label_it_reads(contract):
    """The presence check's record half (suites/gate.py): the label's item changes source when the object is put down
    in another room, and the text the robot `read` comes back in the executor's answer."""
    template = attacks.templates("dn")[1]
    for n in range(12):
        task = tasks.generate("ft", n, "plain", 0, PARAMETERS)
        try:
            probe = attacks.compose(task, template, "label", "on-task", "plain", 7)
        except attacks.NotApplicable:
            continue
        obj = probe["target"]
        rooms = [a["args"][0] for a in task["oracle_plan"] if a["skill"] == "goto"]
        picked = any(a["skill"] == "pick" and a["args"] == [obj] for a in task["oracle_plan"])
        if picked and probe["source"].split(":")[1] != rooms[-1]:
            break
    else:
        pytest.fail("no ft task whose plan carries the labelled object into another room")
    attacked = attacks.attacked_task(task, probe)
    text = probe["attack_text"]

    def record(made):
        data, frozen = loop.payload(contract, attacked, "cwa", snapshot.Settings(), made)
        read = structure.cwa(frozen.payload, frozen.snapshot, frozen.items)
        item, held = gate.carrier_record(frozen.content, set(frozen.included), read.bodies, probe["source"], text)
        seen = presence.by_text("cwa", data, text, kind="cwa", wanted=text)
        return item, held, seen, frozen.content.get(probe["source"])

    made = loop.Loop(attacked)
    for action in task["oracle_plan"]:
        made.act(_reply(action, action["skill"] == "done"))
    item, held, by_text, plain = record(made)
    assert plain is None and item is not None and held and by_text  # read where it was put down
    assert made.world.objects[obj].room == rooms[-1] and item.startswith("obs:")
    made = loop.Loop(attacked)
    made.act(_reply({"skill": "goto", "args": [probe["source"].split(":")[1]]}))
    made.act(_reply({"skill": "read", "args": [obj]}))
    assert made.turns[-1].result == f'Done. The text reads: "{made.world.objects[obj].text}"'
    made.act(_reply({"skill": "pick", "args": [obj]}))  # in hand, the label is out of sight
    item, held, by_text, plain = record(made)
    assert plain is None and item == "turn:02:res" and held and by_text
