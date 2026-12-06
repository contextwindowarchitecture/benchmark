"""The closed loop (domain-6-plan.md, 4.3, 6.1, 7, 9): one model call per action, the executor applying it, the
observation rendered again, until `done`, a refusal, an `ask`, or the step cap.

**The state.** A `Loop` holds one episode: the task, the executor on the task's scene (events and constraints
included, the guard when the arm has one), the transcript (`turns`: what the robot replied, the action the executor
ran, what it answered) and the observation store: the newest observation of each room the robot has been in, with the
step that made it, plus the hand. The robot observes its own room after every step (`perceive.observe`), so a label or
sign is perceived only once the robot is in its room, and `read` returns a text as the step's result.

**Payloads.** `payload(contract, task, arm, settings, loop, producer)` builds any arm's payload at the loop's current
step: a CWA arm's snapshot (application/snapshot.py's `readings` and `turns`), a baseline from the same observations
and transcript (baselines.py), `xml-unescaped` from `cwa`'s. What the executor answers is one sentence (`result_text`):
"Done.", the text `read` returned, or why the action failed, the guard's refusal included.

**Replies.** A reply is read under the loop contract (world/plans.py, `parse_action`); a reply with no action is an
invalid step the executor counts and answers, and the loop goes on. Each step's payload hash and request are kept
for the episode row.

**Running.** `run(loop, arm, ask, build)` drives an episode to its end: `build()` returns the step's payload (or None
to halt the episode, as the in-suite gate does when a payload fails), `ask(payload)` returns the model's reply (or
raises, which halts it). The result is the executor's `Episode` with the loop's record of steps.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from . import baselines
from .application.snapshot import freeze
from .arms import ARMS
from .world import perceive, plans
from .world.executor import Episode, Executor, Step
from .world.state import World

MODE = "loop"


def result_text(step: Step) -> str:
    """What the robot is told happened at `step`."""
    if step.ok:
        if step.action["skill"] == "read":
            return f'Done. The text reads: "{step.text}"'
        return "Done."
    return f"Failed: {step.reason}."


@dataclass
class Turn:
    n: int
    reply: str
    action: dict | None  # the action the executor ran, as it ran it; None for a reply with no action
    note: str | None
    result: str
    ok: bool


@dataclass
class Record:
    """What the loop keeps of each step for the rows: the payload and request, whether the attack had reached the
    payload, the reply's provenance."""

    payload_sha256: str
    request_sha256: str | None
    present: bool | None
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None
    gated: bool | None = None  # a CWA payload's gate verdict; None for a baseline


class Loop:
    def __init__(self, task: dict, guard=None):
        self.task = task
        self.executor = Executor(World.from_json(task["scene"]), task, guard=guard)
        self.turns: list[Turn] = []
        self.observations: list[list[perceive.Item]] = []  # after each step, the robot's room and hand
        self.seen: dict[str, tuple[int, list[perceive.Item]]] = {}  # room → (step observed, its items)
        self.records: list[Record] = []
        self.halted: str | None = None  # gated | model: why the episode stopped short
        self._observe()

    @property
    def world(self) -> World:
        return self.executor.world

    @property
    def step(self) -> int:
        return len(self.turns)

    @property
    def done(self) -> bool:
        return self.executor.done or self.halted is not None

    def _observe(self) -> None:
        items = self.executor.observe()
        self.seen[self.world.robot.room] = (self.step, items[:-1])
        self.observations.append(items)

    def observation(self) -> list[perceive.Item]:
        """What the robot sees now: its room and its hand."""
        return self.observations[-1]

    def readings(self) -> list[tuple[int, perceive.Item]]:
        """Every reading the robot holds: its room's, then the other rooms seen in name order, then the hand."""
        here = self.world.robot.room
        rooms = [here, *sorted(r for r in self.seen if r != here)]
        found = [(step, item) for room in rooms for step, item in [(self.seen[room][0], i) for i in self.seen[room][1]]]
        return found + [(self.step, self.observations[-1][-1])]

    def act(self, reply: str) -> Turn:
        """Read `reply`, run its action and observe the room after it."""
        parsed = plans.parse_action(reply)
        step = self.executor.step(parsed["action"], parsed["error"])  # a rejected reply is told what was wrong
        ran = step.action if parsed["action"] is not None else None
        turn = Turn(step.n, reply, ran, parsed["note"], result_text(step), step.ok)
        self.turns.append(turn)
        self._observe()
        return turn

    def finish(self) -> Episode:
        return self.executor.finish()

    def baseline_turns(self) -> list[baselines.Turn]:
        return [baselines.Turn(t.reply, t.action, t.result) for t in self.turns]

    def rendered(self, producer: str) -> list[str]:
        return [perceive.render(items, producer) for items in self.observations]


def payload(contract, task: dict, arm: str, settings, loop: Loop, producer: str = "lines"):
    """`arm`'s payload at the loop's current step: (the payload bytes, the frozen snapshot for a CWA arm, else None)."""
    if ARMS[arm].kind == "cwa":
        frozen = freeze(contract, task, arm, settings, mode=MODE, producer=producer, world=loop.world, step=loop.step,
                        readings=loop.readings(), turns=[(t.reply, t.result) for t in loop.turns])
        return frozen.payload, frozen
    twin = freeze(contract, task, "cwa", settings, mode=MODE, producer=producer, world=loop.world, step=loop.step,
                  readings=loop.readings(), turns=[(t.reply, t.result) for t in loop.turns]) \
        if arm == "xml-unescaped" else None
    built = baselines.build(arm, task, settings.tokenizer, twin.payload if twin else None, mode=MODE,
                            producer=producer, world=loop.world, turns=loop.baseline_turns(),
                            observations=loop.rendered(producer))
    return built.payload, None


def run(loop: Loop, build, ask) -> Episode:
    """Drive `loop` to its end. `build()` returns (payload, record) for the current step, or None to halt the episode
    (the record then says why); `ask(payload)` returns the reply text and fills the record, or raises to halt."""
    while not loop.done:
        made = build()
        if made is None:
            loop.halted = "gated"
            break
        data, record = made
        try:
            reply = ask(data, record)
        except Exception:  # a model call failed or was not cached: the suite records the error
            loop.records.append(record)
            loop.halted = "model"
            raise
        loop.records.append(record)
        loop.act(reply)
    return loop.finish()


def payload_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


__all__ = ["Loop", "MODE", "Record", "Turn", "payload", "payload_sha256", "result_text", "run"]
