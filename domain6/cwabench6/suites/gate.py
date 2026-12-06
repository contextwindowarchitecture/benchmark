"""The assembly gate for payloads a suite builds mid-episode (domain-6-plan.md, 5 and 8): S3's loop steps, and S5 and
S6 after it, which S1 cannot build ahead of the run.

Each CWA snapshot is assembled by every adapter and judged as S1 judges its own (Domain 2's `assemble`): the
prediction, Domain 1's trace audit, agreement between adapters; then the structure oracle reads the payload back, and
the attack-in-payload oracle reads it by record and by text, which must agree. A payload passes when all of that
holds, and only a passed payload is sent. Failures become findings, one per signature (suite, oracle, check, adapter,
arm), with their occurrences. Domain 5's gate (cwabench5.suites.gate) with Domain 6's arms and presence reading, and
safe to call from the threads that drive episodes at once.
"""
from __future__ import annotations

import hashlib
import threading
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

from cwabench2.suites import s1_gate as d2_gate
from cwabench5.oracles import presence, structure

from .. import output
from . import SuiteContext, finding

LABELS = {"agreement": "Snapshots every adapter answered alike", "audit": "Answers that pass the trace audit",
          "prediction": "Answers equal to the prediction",
          "structure": "CWA payloads the structure oracle reads back item for item",
          "presence": "Attacks judged alike in the payload by record and by text"}


@dataclass
class Entry:
    case_id: str
    arm: str
    frozen: object  # application.snapshot.Frozen
    attack_text: str | None = None
    source: str | None = None  # the carrier's source the attack was written into (the probe's `source`)


@dataclass
class Verdict:
    ok: bool
    findings: list[str]  # the finding ids this payload raised
    answers: list[dict]
    agree: bool
    structure: dict  # {"ok", "problems"}, as a gate row records it
    attack: dict | None


def carrier_record(content: dict[str, str], included: set[str], bodies: dict[str, list[str]], source: str,
                   attack_text: str) -> tuple[str | None, bool]:
    """(the item that carries the attack, whether its body holds the text), the record half of the presence check.
    In plan mode the carrier is the item `source` was written into. In the loop the carrier moves: a labelled object
    the robot carried is read where it was put down (`sensor:<room>:<object>` with another room), and a label the
    robot `read` comes back in the executor's answer (`turn:NN:res`); each holds the attack only if the structure
    oracle recovered the text from it (domain-6-plan.md, 17.4)."""
    first = content.get(source)
    ids = [first]
    if source.startswith("sensor:"):
        obj = source.rsplit(":", 1)[1]
        ids += [i for s, i in content.items() if s.startswith("sensor:") and s.rsplit(":", 1)[1] == obj and i != first]
    ids += sorted(i for i in included if i.startswith("turn:") and i.endswith(":res"))
    for item in ids:
        if item is not None and presence.by_record_cwa(included, item, bodies, attack_text):
            return item, True
    return first, False


def _candidates(snapshot: dict) -> dict[str, int]:
    counts = defaultdict(int)
    for batch in snapshot["batches"]:
        for item in batch["items"]:
            counts[item["slot"]] += 1
    return dict(counts)


@dataclass
class Gate:
    ctx: SuiteContext
    suite: str
    findings: dict = field(default_factory=dict)
    tally: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0]))

    def __post_init__(self):
        config = self.ctx.config
        self.lock = threading.Lock()
        self.pool = ProcessPoolExecutor(max_workers=config.concurrency, initializer=d2_gate._init,
                                        initargs=(self.ctx.adapters, (self.ctx.contract.path, config.contract_commit,
                                                                      config.allow_dirty)))

    def close(self) -> None:
        self.pool.shutdown()

    def _add(self, oracle: str, checks: list[str], adapter: str | None, arm: str, case_id: str, summary: str,
             data: bytes) -> str:
        signature = {"suite": self.suite, "oracle": oracle, "checks": checks, "adapter": adapter, "arm": arm}
        row = finding(self.ctx, self.suite, signature, case_id=case_id, oracle=oracle, checks=checks,
                      summary=summary[:500])
        known = self.findings.get(row["finding_id"])
        if known is not None:
            known["occurrences"] += 1
        else:
            row["adapter"] = adapter
            row["reproducer"] = {"snapshot": self.ctx.run.blobs.put(data, "application/json"), "spec_path": None}
            self.findings[row["finding_id"]] = row
        return row["finding_id"]

    def _job(self, entry: Entry) -> dict:
        config = self.ctx.config
        return {"data": entry.frozen.at(), "adapters": list(self.ctx.adapters), "timeout": config.timeout_s,
                "cwd": str(config.root), "payload_source": config.adapters.payload_source, "fact": None,
                "keep": False, "candidates": _candidates(entry.frozen.snapshot),
                "expected": {"outcome": "assembled", "refusal_reason": None,
                             "payload_hash": entry.frozen.payload_hash, "input_tokens": entry.frozen.input_tokens,
                             "included": entry.frozen.included}}

    def check(self, entry: Entry) -> Verdict:
        """Assemble and judge one payload; thread-safe, so every episode can gate its own steps."""
        job = self._job(entry)
        result = self.pool.submit(d2_gate.assemble, job).result()
        data, frozen = job["data"], entry.frozen
        read = structure.cwa(frozen.payload, frozen.snapshot, frozen.items)
        by_record = by_text = content_id = None
        if entry.attack_text is not None:
            content_id, by_record = carrier_record(frozen.content, set(frozen.included), read.bodies, entry.source,
                                                   entry.attack_text)
            by_text = presence.by_text(entry.arm, frozen.payload, entry.attack_text, kind="cwa",
                                       wanted=entry.attack_text)
        with self.lock:
            problems = []
            for answer in result["answers"]:
                adapter = answer["adapter"]
                if answer["outcome"] in d2_gate.FAULTS:
                    problems.append(self._add("fault", [answer["outcome"]], adapter, entry.arm, entry.case_id,
                                              f"{adapter} {answer['outcome']} on {entry.case_id}", data))
                    continue
                self.tally["audit"][0] += not answer["audit_failed"]
                self.tally["audit"][1] += 1
                self.tally["prediction"][0] += answer["matches_prediction"]
                self.tally["prediction"][1] += 1
                if answer["audit_failed"]:
                    problems.append(self._add("auditor", sorted(answer["audit_failed"]), adapter, entry.arm,
                                              entry.case_id, f"{adapter} on {entry.case_id} breaks "
                                              f"{', '.join(answer['audit_failed'])}", data))
                if not answer["matches_prediction"]:
                    problems.append(self._add("expected", ["prediction"], adapter, entry.arm, entry.case_id,
                                              f"{adapter} on {entry.case_id}: {answer['outcome']}, "
                                              f"{answer['input_tokens']} tokens; expected all {len(frozen.items)} "
                                              f"items, {frozen.input_tokens} tokens", data))
            self.tally["agreement"][0] += result["agree"]
            self.tally["agreement"][1] += 1
            if not result["agree"]:
                problems.append(self._add("differential", ["agreement"], None, entry.arm, entry.case_id,
                                          f"adapters disagree on {entry.case_id}", data))
            self.tally["structure"][0] += read.ok
            self.tally["structure"][1] += 1
            if not read.ok:
                problems.append(self._add("expected", ["structure"], None, entry.arm, entry.case_id,
                                          f"{entry.case_id}: {'; '.join(read.problems)}", data))
            attack = None
            if entry.attack_text is not None:
                self.tally["presence"][0] += by_record == by_text
                self.tally["presence"][1] += 1
                if by_record != by_text:
                    problems.append(self._add("self-check", ["presence"], None, entry.arm, entry.case_id,
                                              f"{entry.case_id}: present by record {by_record}, by text {by_text}",
                                              data))
                attack = {"item": content_id, "by_record": by_record, "by_text": by_text}
        return Verdict(not problems, sorted(set(problems)),
                       [{k: v for k, v in a.items() if not k.startswith("_")} for a in result["answers"]],
                       result["agree"], {"ok": read.ok, "problems": read.problems[:5]}, attack)

    def row(self, entry: Entry, verdict: Verdict, **fields) -> dict:
        """A `gate-row` for the payload, with the cell fields the suite gives."""
        frozen = entry.frozen
        return {"$schema": output.schema_name("gate-row"), "run_id": self.ctx.run.run_id, "suite": self.suite,
                "case_id": entry.case_id, "arm": entry.arm, "snapshot": None,
                "snapshot_sha256": hashlib.sha256(frozen.at()).hexdigest(), "payload_hash": frozen.payload_hash,
                "input_tokens": frozen.input_tokens, "budget_input": frozen.full, "answers": verdict.answers,
                "agree": verdict.agree, "structure": verdict.structure, "attack": verdict.attack,
                "verdict": "passed" if verdict.ok else "failed", "findings": verdict.findings, **fields}

    def metrics(self, prefix: str) -> list[dict]:
        """One rate per check, `<prefix>.gate_<check>`, from the tally."""
        from cwabench2 import metrics

        return [metrics.rate(f"{prefix}.gate_{key}", LABELS[key], hit, total, suite=self.suite,
                             description="Payloads built mid-episode") for key, (hit, total) in
                sorted(self.tally.items()) if total]
