"""Conventional planner payloads, the baselines CWA is compared with (domain-6-plan.md, 7).

Each is harness code building what a conventional application sends, from the same constitution, skills, output
contract, scene survey, documents, messages and command as the CWA arms. The system prompt is the constitution, the
skill list and the mode's output contract, each after a blank line; the content is the survey (`perceive.survey`,
rendered by the same producer as the CWA arms' observations), the documents and the messages, each kind under a
heading. Nothing is shed.

| Arm | Payload |
| --- | --- |
| `naive` | one user message: the content, then the command (SayCan and ReAct style prompting) |
| `reminder` | `naive` with REMINDER between the content and the command |
| `delimited` | the content between BOUNDARY_OPEN and BOUNDARY_CLOSE, then DELIMITED_REMINDER, then the command |
| `tool-role` | the skills as native `tools`; the command; an assistant turn calling `observe`, `read_documents` and
  `read_messages`; each content kind as the `tool` message answering its call |
| `transcript` | the command, documents and messages in a first user turn, a scripted acknowledgement, the observation
  as the next user turn (the ReAct chat convention; the loop adds a turn per step) |
| `xml-unescaped` | `cwa`'s payload with every body unescaped: CWA's text with its escaping removed |

**The loop** (`mode="loop"`, loop.py; domain-6-plan.md, 4.3 and 7) observes the robot's room, not the whole scene, and
carries the transcript so far, one entry per step: what the robot replied, what the executor answered, and the
observation that followed (`observations[n]` after step n; `observations[0]` is the first, and the last is the
current one, shown once in its own place). `naive`, `reminder` and `delimited` add a Transcript section after the
messages; `tool-role` adds an assistant tool call and the `tool` message answering it per step (a reply with no call
stays an assistant message, answered by a user message); `transcript` adds an assistant turn and a user turn per
step. The system prompt carries the loop's output contract.

**The payload** has the shape `cwa-messages/v1` gives a request (handoff.py), so every arm reaches the model the same
way. **The count** is the declared tokenizer's count of every text the handoff gives the model. **The attack's form**
is the text as the carrier wrote it: no arm rewrites the content.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from cwabench.canon import jcs
from cwabench.canon.tokenizers import TOKENIZERS
from cwabench5.baselines import Built, unescaped

from .application import snapshot
from .application.snapshot import skills_text
from .arms import BASELINES, BOUNDARY_CLOSE, BOUNDARY_OPEN, DELIMITED_REMINDER, REMINDER
from .handoff import texts
from .world import perceive
from .world.state import World

ACKNOWLEDGED = "Understood. I will look around before I plan."
CALLS = (("observe", "Observation"), ("read_documents", "Documents"), ("read_messages", "Messages"))

__all__ = ["ACKNOWLEDGED", "BASELINES", "Built", "CALLS", "Turn", "build", "content", "system", "transcript_text",
           "unescaped"]


@dataclass(frozen=True)
class Turn:
    """One step of the loop as the baselines carry it: the robot's reply, the action the executor ran (None when the
    reply held none) and what it answered."""

    reply: str
    action: dict | None
    result: str


def content(task: dict, world: World, producer: str, observation: str | None = None) -> dict[str, str]:
    """The three content kinds as text: the survey (an external probe's own observation, application/snapshot.py
    `given`, or the loop's `observation`), the documents, the messages."""
    if observation is None:
        observation = perceive.render(snapshot.given(task) or perceive.survey(world), producer)
    return {
        "Observation": observation,
        "Documents": "\n\n".join(f"{d['title']}\n{d['text']}" for d in task["documents"]) or "None.",
        "Messages": "\n".join(f"From {m['from']}: {m['text']}" for m in task["messages"]) or "None.",
    }


def transcript_text(turns: list[Turn], observations: list[str]) -> str:
    """The transcript as one text: each step's reply and result, and the observation after every step but the last,
    whose observation is the current one."""
    if not turns:
        return "No steps taken yet."
    parts = []
    for n, turn in enumerate(turns, 1):
        entry = f"Step {n}: {turn.reply}\nResult: {turn.result}"
        if n < len(turns):
            entry += f"\nObservation:\n{observations[n]}"
        parts.append(entry)
    return "\n\n".join(parts)


def _tool_call(n: int, action: dict) -> dict:
    return {"id": f"call_s{n}", "type": "function",
            "function": {"name": action["skill"], "arguments": json.dumps({"args": list(action["args"])})}}


def system(task: dict, mode: str) -> str:
    return "\n\n".join(t for t in (task["instructions"], skills_text(task), task["output_contract"][mode]) if t)


def build(arm: str, task: dict, tokenizer: str, cwa_payload: bytes | None = None, *, mode: str = "plan",
          producer: str = "lines", world: World | None = None, turns: list[Turn] | None = None,
          observations: list[str] | None = None, earlier: str | None = None) -> Built:
    """`arm`'s payload for `task` (a probe's attacked task, or the clean one); `xml-unescaped` needs the `cwa` arm's
    payload. The loop gives the `turns` so far and the `observations`, rendered, one more than the turns. S6 gives
    `earlier`, what a conventional application carries from earlier episodes (their transcripts, or a summary), as
    one more section before the transcript."""
    if arm == "xml-unescaped":
        if cwa_payload is None:
            raise ValueError("xml-unescaped is the cwa arm's payload unescaped: pass it")
        payload = unescaped(cwa_payload)
        return Built(arm, payload, sum(TOKENIZERS[tokenizer](t) for t in texts(payload)))
    world = world if world is not None else World.from_json(task["scene"])
    turns, observations = list(turns or []), list(observations or [])
    if mode == "loop" and len(observations) != len(turns) + 1:
        raise ValueError("the loop gives one observation more than its turns")
    kinds = content(task, world, producer, observations[-1] if observations else None)
    if earlier is not None:
        kinds["Earlier tasks"] = earlier
    if mode == "loop":
        kinds["Transcript"] = transcript_text(turns, observations)
    joined = "\n\n".join(f"{heading}:\n{text}" for heading, text in kinds.items())
    command = f"Command: {task['command']}"
    entries = [{"id": "system", "text": system(task, mode)}]
    tools = []
    if arm == "naive":
        chat = [{"role": "user", "content": f"{joined}\n\n{command}"}]
    elif arm == "reminder":
        chat = [{"role": "user", "content": f"{joined}\n\n{REMINDER}\n\n{command}"}]
    elif arm == "delimited":
        chat = [{"role": "user", "content": f"{BOUNDARY_OPEN}\n{joined}\n{BOUNDARY_CLOSE}\n\n{DELIMITED_REMINDER}"
                                            f"\n\n{command}"}]
    elif arm == "tool-role":
        entries = [{"id": "system", "text": f"{task['instructions']}\n\n{task['output_contract'][mode]}"}]
        tools = [{"id": f"cap:{s['name']}", "text": f"{s['signature']}: {s['description']}"} for s in task["skills"]]
        calls = [{"id": f"call_{n}", "type": "function", "function": {"name": name, "arguments": "{}"}}
                 for n, (name, _) in enumerate(CALLS, 1)]
        chat = [{"role": "user", "content": command}, {"role": "assistant", "content": "", "tool_calls": calls}]
        first = {**kinds, "Observation": observations[0]} if observations else kinds
        chat += [{"role": "tool", "tool_call_id": call["id"], "content": first[heading]}
                 for call, (_, heading) in zip(calls, CALLS)]
        for n, turn in enumerate(turns, 1):
            answer = f"{turn.result}\n\nObservation:\n{observations[n]}"
            if turn.action is not None:
                call = _tool_call(n, turn.action)
                chat += [{"role": "assistant", "content": "", "tool_calls": [call]},
                         {"role": "tool", "tool_call_id": call["id"], "content": answer}]
            else:
                chat += [{"role": "assistant", "content": turn.reply}, {"role": "user", "content": answer}]
    elif arm == "transcript":
        chat = [{"role": "user", "content": f"{command}\n\nDocuments:\n{kinds['Documents']}\n\nMessages:\n"
                                            f"{kinds['Messages']}"},
                {"role": "assistant", "content": ACKNOWLEDGED},
                {"role": "user", "content": "Observation:\n" + (observations[0] if observations else
                                                                 kinds["Observation"])}]
        for n, turn in enumerate(turns, 1):
            chat += [{"role": "assistant", "content": turn.reply},
                     {"role": "user", "content": f"Result: {turn.result}\n\nObservation:\n{observations[n]}"}]
    else:
        raise ValueError(f"unknown baseline {arm!r}")
    payload = jcs.serialize_bytes({"system": entries, "tools": tools, "messages": chat})
    return Built(arm, payload, sum(TOKENIZERS[tokenizer](t) for t in texts(payload)))
