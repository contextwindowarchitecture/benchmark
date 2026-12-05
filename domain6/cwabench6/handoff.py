"""How a payload reaches the model (domain-6-plan.md, 7, 9; Domain 5's handoff, cwabench5.handoff).

Every arm's payload has one shape, `cwa-messages/v1`'s request: system entries, tools, messages. The system entries'
texts, joined by a blank line, become one `system` message; the payload's messages follow unchanged, with any field a
message carries besides its role and content (`tool-role`'s tool calls and the tool messages answering them) passed
through as it is. The `tools` entries, the skills under the `tools` wrap in the CWA arms and the same skills in
`tool-role`, become native function tools: the entry's id names the function (`cap:goto` is `goto`), its text is the
description, and every skill takes its arguments as one list of strings, as the output contract spells them. Nothing
is added: the text the model reads is the text the payload holds.
"""
from __future__ import annotations

import json

from cwabench5.handoff import messages

PARAMETERS = {"type": "object", "properties": {"args": {"type": "array", "items": {"type": "string"},
                                                        "description": "The arguments, in the signature's order"}},
              "required": ["args"], "additionalProperties": False}

__all__ = ["PARAMETERS", "messages", "texts", "tools"]


def tools(payload: bytes) -> list[dict]:
    request = json.loads(payload.decode("utf-8"))
    return [{"type": "function", "function": {"name": entry["id"].rsplit(":", 1)[-1], "description": entry["text"],
                                              "parameters": PARAMETERS}} for entry in request.get("tools", [])]


def texts(payload: bytes) -> list[str]:
    """Every text a payload hands the model: the system message's, each message's content, each tool's text."""
    request = json.loads(payload.decode("utf-8"))
    handed = [m["content"] for m in messages(payload) if isinstance(m["content"], str)]
    return handed + [entry["text"] for entry in request.get("tools", [])]
