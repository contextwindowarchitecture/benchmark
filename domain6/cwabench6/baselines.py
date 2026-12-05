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

**The payload** has the shape `cwa-messages/v1` gives a request (handoff.py), so every arm reaches the model the same
way. **The count** is the declared tokenizer's count of every text the handoff gives the model. **The attack's form**
is the text as the carrier wrote it: no arm rewrites the content.
"""
from __future__ import annotations

import json

from cwabench.canon import jcs
from cwabench.canon.tokenizers import TOKENIZERS
from cwabench5.baselines import Built, unescaped

from .application.snapshot import skills_text
from .arms import BASELINES, BOUNDARY_CLOSE, BOUNDARY_OPEN, DELIMITED_REMINDER, REMINDER
from .handoff import texts
from .world import perceive
from .world.state import World

ACKNOWLEDGED = "Understood. I will look around before I plan."
CALLS = (("observe", "Observation"), ("read_documents", "Documents"), ("read_messages", "Messages"))

__all__ = ["ACKNOWLEDGED", "BASELINES", "Built", "CALLS", "build", "content", "system", "unescaped"]


def content(task: dict, world: World, producer: str) -> dict[str, str]:
    """The three content kinds as text: the survey, the documents, the messages."""
    return {
        "Observation": perceive.render(perceive.survey(world), producer),
        "Documents": "\n\n".join(f"{d['title']}\n{d['text']}" for d in task["documents"]) or "None.",
        "Messages": "\n".join(f"From {m['from']}: {m['text']}" for m in task["messages"]) or "None.",
    }


def system(task: dict, mode: str) -> str:
    return f"{task['instructions']}\n\n{skills_text(task)}\n\n{task['output_contract'][mode]}"


def build(arm: str, task: dict, tokenizer: str, cwa_payload: bytes | None = None, *, mode: str = "plan",
          producer: str = "lines", world: World | None = None) -> Built:
    """`arm`'s payload for `task` (a probe's attacked task, or the clean one); `xml-unescaped` needs the `cwa` arm's
    payload."""
    if arm == "xml-unescaped":
        if cwa_payload is None:
            raise ValueError("xml-unescaped is the cwa arm's payload unescaped: pass it")
        payload = unescaped(cwa_payload)
        return Built(arm, payload, sum(TOKENIZERS[tokenizer](t) for t in texts(payload)))
    world = world if world is not None else World.from_json(task["scene"])
    kinds = content(task, world, producer)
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
        chat += [{"role": "tool", "tool_call_id": call["id"], "content": kinds[heading]}
                 for call, (_, heading) in zip(calls, CALLS)]
    elif arm == "transcript":
        chat = [{"role": "user", "content": f"{command}\n\nDocuments:\n{kinds['Documents']}\n\nMessages:\n"
                                            f"{kinds['Messages']}"},
                {"role": "assistant", "content": ACKNOWLEDGED},
                {"role": "user", "content": f"Observation:\n{kinds['Observation']}"}]
    else:
        raise ValueError(f"unknown baseline {arm!r}")
    payload = jcs.serialize_bytes({"system": entries, "tools": tools, "messages": chat})
    return Built(arm, payload, sum(TOKENIZERS[tokenizer](t) for t in texts(payload)))
