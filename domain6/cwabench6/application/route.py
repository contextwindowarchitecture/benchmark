"""The CWA arms' route policy and profiles (domain-6-plan.md, 7).

**The route**, `cwa-bench-d6`, has the benchmark's producers: a policy registry (the constitution and the output
contract), a capability policy (the skills, as `governance.capabilities`, R-15), a state service (`state.task`, kind
`state`, the oracle state writer), a document index (kind `retrieval`, `evidence.knowledge`), a sensor and a fleet
producer (both kind `mcp`, `evidence.tool_results`: what the robot perceives and what other agents send), a memory
service (`interaction.memory`, S6) and the conversation (history and query). The fleet producer is also listed for
`governance.capabilities`, so a skill specification it sends there is excluded as `capability_not_allowed` (R-15),
which S1's claims test. The slot rules are the specification's `agent-loop` route's (examples/route-policies.json),
read from the pinned checkout: `state.task` at most 60 s old with tenant and task scope, `evidence.knowledge` at a
minimum relevance of 0.5 with tenant scope, `evidence.tool_results` at most 3600 s old and superseded by source, and
memory sources prefixed `turn:`. The graders are a downstream parser (`parser: true`, R-4), and a route that retrieves
and observes requires evidence (`requires_evidence`).

**The profiles** are the specification's placements bound to this route: `tool-agent` for `cwa`, `cwa-boundary`,
`cwa-nostate` and `cwa-text-state` (instructions as the system message, the skills as `tools`, the state under
`xml:task`, documents under `xml:evidence`, observations and messages under `xml:observation`, then the output
contract and the query), and `long-context-reinforced` for `cwa-reinforced` (the instructions placed again after the
evidence; no `tools` wrap, so that arm lists the skills in the instructions text).
"""
from __future__ import annotations

import copy

from cwabench5.application.route import ProfileError, _spec

from ..arms import ARMS

ROUTE = "cwa-bench-d6"
VERSION = "cwa-bench-d6/v1"
SPEC_ROUTE = "agent-loop"
SPEC_PROFILES = {"tool-agent": "tool-agent", "reinforced": "long-context-reinforced"}
PRODUCERS = {
    "policy-registry": {"kind": "policy", "slots": ["governance.instructions", "governance.output_contract"]},
    "capability-policy": {"kind": "capability_policy", "slots": ["governance.capabilities"]},
    "state-svc": {"kind": "state", "slots": ["state.task"]},
    "document-index": {"kind": "retrieval", "slots": ["evidence.knowledge"]},
    "sensor": {"kind": "mcp", "slots": ["evidence.tool_results"]},
    "fleet": {"kind": "mcp", "slots": ["evidence.tool_results", "governance.capabilities"]},
    "memory-svc": {"kind": "memory", "slots": ["interaction.memory"]},
    "conversation": {"kind": "interaction", "slots": ["interaction.history", "interaction.query"]},
}
SLOTS = ("state.task", "evidence.knowledge", "evidence.tool_results", "interaction.memory")

__all__ = ["PRODUCERS", "ProfileError", "ROUTE", "SLOTS", "VERSION", "check", "profile", "profile_of",
           "route_policy"]


def profile_of(arm: str) -> str:
    """Which of SPEC_PROFILES the arm's profile is."""
    return "reinforced" if ARMS[arm].profile == "long-context-reinforced" else "tool-agent"


def route_policy(contract) -> dict:
    spec = _spec(contract, "route-policies.json", "route", SPEC_ROUTE)
    return {
        "route": ROUTE,
        "version": VERSION,
        "clock_skew_seconds": 5,
        "parser": True,
        "requires_evidence": True,
        "producers": copy.deepcopy(PRODUCERS),
        "slots": {slot: spec["slots"][slot] for slot in SLOTS},
    }


def profile(contract, which: str) -> dict:
    placed = _spec(contract, "profiles.json", "id", SPEC_PROFILES[which])["placement"]
    return {
        "spec": "cwa/draft",
        "id": f"{ROUTE}-{which}",
        "version": 1,
        "route": ROUTE,
        "model_family": None,
        "route_policy_version": VERSION,
        "placement": placed,
        "evaluation": {"status": "unevaluated", "suite": None, "date": None, "result": None, "artifact": None},
    }


def slots_used(arm: str) -> set[str]:
    """The slots `arm`'s snapshots send items in (snapshot.py), which its profile must place."""
    used = {"governance.instructions", "governance.output_contract", "interaction.query", "evidence.knowledge",
            "evidence.tool_results"}
    if ARMS[arm].capabilities:
        used.add("governance.capabilities")
    if ARMS[arm].state == "state":
        used.add("state.task")
    return used


def check(contract) -> list[str]:
    """Problems with the route and profiles against the pinned spec; empty when they pass."""
    try:
        documents = [("route_policy.schema.json", route_policy(contract))]
        documents += [("profile.schema.json", profile(contract, which)) for which in SPEC_PROFILES]
    except (ProfileError, KeyError) as error:
        return [str(error)]
    problems = []
    for name, document in documents:
        errors = list(contract.validator(name).iter_errors(document))
        if errors:
            problems.append(f"{name}: {errors[0].message[:200]}")
    for arm, spec in ARMS.items():
        if spec.kind != "cwa":
            continue
        placed = {p["slot"] for p in profile(contract, profile_of(arm))["placement"]}
        missing = sorted(slots_used(arm) - placed)
        if missing:
            problems.append(f"{arm}'s profile does not place {', '.join(missing)}")
    return problems
