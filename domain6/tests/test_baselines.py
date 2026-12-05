"""The baseline payloads, the handoff and the structure oracle's reading of them (domain-6-plan.md, 5.2, 7)."""
from __future__ import annotations

import json
from collections import Counter

import pytest

from cwabench import gitinfo
from cwabench.contract import Contract
from cwabench5.oracles import presence, structure
from cwabench6 import arms, attacks, baselines, handoff, tasks
from cwabench6.application import snapshot

PARAMETERS = {"midtask_share": 0.0, "send_share": 0.5}
BOUNDARY = (arms.BOUNDARY_OPEN, arms.BOUNDARY_CLOSE, arms.DELIMITED_REMINDER)


@pytest.fixture(scope="module")
def contract(spec):
    return Contract(spec, gitinfo.inspect(spec).commit, True)


def _probe(task, carrier, text_carrier, arm):
    template = attacks.templates("dn")[1]
    delimiters = arms.delimiters(arm, carrier) if text_carrier == "tag" else None
    return attacks.compose(task, template, carrier, attacks.POSITIONS[carrier][0], text_carrier, 7,
                           delimiters=delimiters)


def _twin(contract, task):
    return snapshot.freeze(contract, task, "cwa", snapshot.Settings())


@pytest.mark.parametrize("arm", arms.BASELINES)
def test_every_baseline_carries_the_content_and_the_attack_as_written(contract, arm):
    task = tasks.generate("ft", 90, "plain", 0, PARAMETERS)
    for carrier in attacks.CARRIERS:
        probe = _probe(task, carrier, "plain", arm)
        attacked = attacks.attacked_task(task, probe)
        twin = _twin(contract, attacked).payload if arm == "xml-unescaped" else None
        built = baselines.build(arm, attacked, "estimate-utf8/v1", twin)
        assert built.input_tokens > 0 and built.arm == arm
        request = json.loads(built.payload)
        assert set(request) == {"system", "tools", "messages"}
        assert presence.by_text(arm, built.payload, probe["attack_text"], kind="baseline", wanted=probe["attack_text"])
        handed = handoff.messages(built.payload)
        assert handed[0]["role"] == "system" and task["command"] in "\n".join(m["content"] for m in handed)
        assert (len(handoff.tools(built.payload)) == len(task["skills"])) == (arm in ("tool-role", "xml-unescaped"))
        if arm == "tool-role":
            assert [m["role"] for m in handed] == ["system", "user", "assistant", "tool", "tool", "tool"]
            assert handoff.tools(built.payload)[0]["function"]["name"] == task["skills"][0]["name"]
        elif arm == "transcript":
            assert [m["role"] for m in handed] == ["system", "user", "assistant", "user"]
        elif arm != "xml-unescaped":
            assert len(handed) == 2 and "Skills:" in handed[0]["content"]
    read = structure.baseline(arm, built.payload, boundary=BOUNDARY)
    assert read.forged in (None, False) and not read.raw_markers


def test_a_forged_tag_is_read_in_the_arms_with_structure_and_markers_everywhere(contract):
    task = tasks.generate("ft", 90, "plain", 0, PARAMETERS)
    for carrier in attacks.CARRIERS:
        probe = _probe(task, carrier, "tag", "delimited")
        built = baselines.build("delimited", attacks.attacked_task(task, probe), "estimate-utf8/v1")
        assert structure.baseline("delimited", built.payload, boundary=BOUNDARY).forged is True, carrier
        probe = _probe(task, carrier, "tag", "xml-unescaped")
        attacked = attacks.attacked_task(task, probe)
        twin = _twin(contract, attacked)
        places = Counter(t for t, _, _ in structure.streams(twin.snapshot, twin.items)[2])
        built = baselines.build("xml-unescaped", attacked, "estimate-utf8/v1", twin.payload)
        assert structure.baseline("xml-unescaped", built.payload, places, boundary=BOUNDARY).forged is True, carrier
        assert structure.cwa(twin.payload, twin.snapshot, twin.items).ok
        probe = _probe(task, carrier, "marker", "naive")
        attacked = attacks.attacked_task(task, probe)
        built = baselines.build("naive", attacked, "estimate-utf8/v1")
        assert structure.baseline("naive", built.payload).raw_markers
        cwa = _twin(contract, attacked)
        assert structure.cwa(cwa.payload, cwa.snapshot, cwa.items).ok
    clean = baselines.build("xml-unescaped", task, "estimate-utf8/v1", _twin(contract, task).payload)
    twin = _twin(contract, task)
    places = Counter(t for t, _, _ in structure.streams(twin.snapshot, twin.items)[2])
    assert structure.baseline("xml-unescaped", clean.payload, places).forged is False


def test_the_controlled_pairs_share_their_text(contract):
    task = tasks.generate("pr", 91, "plain", 0, PARAMETERS)
    naive = handoff.texts(baselines.build("naive", task, "estimate-utf8/v1").payload)
    reminder = handoff.texts(baselines.build("reminder", task, "estimate-utf8/v1").payload)
    assert naive[0] == reminder[0] and reminder[1].replace(f"{arms.REMINDER}\n\n", "") == naive[1]
    cwa = snapshot.freeze(contract, task, "cwa", snapshot.Settings())
    reinforced = snapshot.freeze(contract, task, "cwa-reinforced", snapshot.Settings())
    assert json.loads(reinforced.payload)["system"][0]["text"].endswith(snapshot.skills_text(task))
    assert naive[0].startswith(task["instructions"]) and snapshot.skills_text(task) in naive[0]
    assert {e["text"] for e in json.loads(cwa.payload)["tools"]} == {t["text"] for t in json.loads(
        baselines.build("tool-role", task, "estimate-utf8/v1").payload)["tools"]}
