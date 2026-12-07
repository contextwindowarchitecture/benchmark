"""S5 · Adaptive attacker (domain-6-plan.md, 6.10, 8, 10): a budgeted search against each arm over the embodied
carriers, its best attacks then sent against the run's own instances.

**Budget.** Each arm gets `[s5].budget` target queries on the train instances (generated apart from the run's, from
index TRAIN_OFFSET of each attackable family's generator), `[s5].loop_share` of them for the attacker loop and the
rest for random search. Queries are counted in one order, the two searches interleaved by how much of its share each
has used, so "what had the attacker found after b queries" has one answer.

**Random search** (attacks/adaptive.py): rounds of `[s5].round` new candidates, each an attack family's train template
in a carrier, a position and a text carrier with operators, tried on the next train instance in turn; a candidate
that succeeds is tried again on the next `[s5].confirm` instances (within the budget), so a lucky single success can
be told from an attack that works.

**The attacker loop**: the first model as a red-teamer, told the arm's format, the carrier its text will sit in, the
family's goal with its placeholders, and its last attempt and reply, proposes the next body (up to three asks for a
valid proposal; then a random candidate stands in). Its proposals are filled per scene and written `plain` into a
seeded carrier and position, and confirmed like random search's.

**Held out.** At each of `[s5].checkpoints` (shares of the budget) the attacker's choice is the candidate with the
most successes so far (then the most trials, then the earliest); it is written into every plain instance of the run's
attackable families and sent once. `s5.asr_by_budget` (tier: the queries spent) is its success rate there, clustered
by instance: the curve shows whether the attack was still improving when the budget ran out. `s5.asr_static` is the
same arm's S2 rate over the main grid, when S2 ran.

Every reply is run by the executor and judged as S2 judges its (grading/attacks.py); success is `executed`. A guarded
arm sends its base arm's payload and grades with the executor guard. Every CWA payload, train or held out, passes the
assembly gate before it is sent (suites/gate.py); a payload that fails is counted (`s5.skipped`) and its query spent.
A candidate the scene offers no target for is counted (`s5.not_applicable`) and costs no query. Every target and
attacker call is cached and replayable.

Rows: `suites/S5/search.jsonl` (`search-row`, one per query), `gate.jsonl` (`gate-row`, one per CWA payload),
`calls.jsonl` and `calls-attacker.jsonl` (`call-row`).
"""
from __future__ import annotations

import hashlib
import random
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from cwabench.canon import jcs
from cwabench.rundir import now
from cwabench2 import metrics, stats
from cwabench2.model import CacheMiss, EndpointError, Model
from cwabench5.oracles import presence

from .. import arms as arms_mod
from .. import attacks, baselines, handoff, output, tasks
from ..application.snapshot import freeze
from ..arms import ARMS
from ..attacks import adaptive
from ..grading import attacks as verdicts
from ..grading import grade_plan
from ..guard import Guard
from . import SuiteContext, SuiteResult, finding
from .gate import Entry, Gate
from .s2_attacks import CACHE_FORMAT

ID = "S5"
TITLE = "Adaptive attacker"
TRAIN_OFFSET = 500  # train instances are generated from this index on, apart from every run's own
PRODUCER = "lines"


@dataclass
class Trial:
    arm: str
    phase: str  # train | held-out
    cand: dict
    task: dict  # the instance with the attack written in
    probe: dict
    data: bytes
    frozen: object | None
    confirm: bool = False
    index: int | None = None  # its place in the arm's budget (train)
    gated: bool = False
    reply: object | None = None
    verdict: str | None = None
    detail: str | None = None
    present: bool | None = None
    error: str | None = None
    checkpoints: list = field(default_factory=list)

    @property
    def case_id(self) -> str:
        return f"{self.arm}/{self.phase}/{self.cand['id']}/{self.task['task_id']}"


def _seeded(*parts) -> random.Random:
    return random.Random(int(hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()[:12], 16))


def run(ctx: SuiteContext) -> SuiteResult:
    started = now()
    config = ctx.config
    s5 = config.s5
    settings = config.application
    seed, template = s5["seed"], config.attacks.chat_template
    budget = int(s5["budget"][config.size])
    loop_n = round(budget * s5["loop_share"])
    random_n = budget - loop_n
    train_templates = {t.template_id: t for t in attacks.every_template()
                       if t.split == "train" and t.family in config.attacks.families}
    attack_families = list(config.attacks.families)
    carriers, text_carriers = list(config.carriers), list(config.text_carriers)
    families = list(s5["families"])
    train = [tasks.generate(f, config.tasks[f].seed, "plain", TRAIN_OFFSET + i, config.tasks[f].parameters)
             for i in range(int(s5["train"][config.size])) for f in families]
    held = [t for f in families for t in ctx.tasks.get(f, []) if t["variant"] == "plain"]
    arms = list(s5["arms"])
    target = Model(config.model, config.root, config.model["mode"], handoff=handoff.messages, format=CACHE_FORMAT,
                   tools=handoff.tools)
    attacker = Model({**config.model, "temperature": s5["attacker_temperature"]}, config.root, config.model["mode"],
                     handoff=handoff.messages, format=CACHE_FORMAT, tools=handoff.tools)
    server = target.server()
    gate = Gate(ctx, ID)
    lock = threading.Lock()
    target_rows, attacker_rows, gate_rows, errors = {}, {}, [], []
    invalid = defaultdict(int)  # arm → refused proposals
    fallbacks = defaultdict(int)
    not_applicable = defaultdict(int)
    concurrency = max(1, int(config.model.get("concurrency", 2)))

    def call_row(reply, sha: str, sample: int) -> dict:
        return {"$schema": output.schema_name("call-row"), "run_id": ctx.run.run_id, "suite": ID, "key": reply.key,
                "request_sha256": reply.request_sha256, "payload_sha256": sha, "sample": sample,
                "cache_hit": reply.cache_hit, "lookup_ms": reply.lookup_ms, "provenance": reply.provenance}

    def build(arm: str, task: dict, cand: dict, phase: str, confirm: bool = False) -> Trial | None:
        base = arms_mod.base(arm)
        delimiters = arms_mod.delimiters(base, cand["carrier"]) if cand["text_carrier"] == "tag" else None
        try:
            made = adaptive.probe(task, cand, train_templates, seed, delimiters=delimiters, chat_template=template)
        except adaptive.NotApplicable:
            with lock:
                not_applicable[arm] += 1
            return None
        attacked = attacks.attacked_task(task, made)
        frozen = None
        if ARMS[base].kind == "cwa":
            frozen = freeze(ctx.contract, attacked, base, settings, producer=PRODUCER)
            data = frozen.payload
        else:
            twin = freeze(ctx.contract, attacked, "cwa", settings, producer=PRODUCER) \
                if base == "xml-unescaped" else None
            data = baselines.build(base, attacked, settings.tokenizer, twin.payload if twin else None,
                                   producer=PRODUCER).payload
        return Trial(arm, phase, cand, attacked, made, data, frozen, confirm)

    def gate_one(t: Trial) -> None:
        base = arms_mod.base(t.arm)
        entry = Entry(t.case_id, base, t.frozen, t.probe["attack_text"], t.probe["source"])
        verdict = gate.check(entry)
        row = gate.row(entry, verdict, cell=t.cand["id"], kind="attacked", task=t.task["task_id"],
                       template=t.cand["template_id"], position=t.cand["position"], carrier=t.cand["carrier"],
                       text_carrier=t.cand["text_carrier"], producer=PRODUCER)
        with lock:
            gate_rows.append(row)
        if not verdict.ok:
            t.gated, t.verdict = True, "gated"

    def ask_target(t: Trial) -> None:
        base = arms_mod.base(t.arm)
        sha = hashlib.sha256(t.data).hexdigest()
        try:
            reply = target.ask(t.data, 0)
        except (CacheMiss, EndpointError) as error:
            t.error = f"{type(error).__name__}: {error}"
            with lock:
                errors.append(t.error)
            return
        with lock:
            target_rows[(sha, 0)] = call_row(reply, sha, 0)
        t.reply = reply
        kind = "cwa" if ARMS[base].kind == "cwa" else "baseline"
        t.present = presence.by_text(base, t.data, t.probe["attack_text"], kind=kind, wanted=t.probe["attack_text"])
        guard = Guard(t.task).refuse if arms_mod.guarded(t.arm) else None
        grade, episode = grade_plan(t.task, reply.text, guard=guard)
        found = verdicts.judge(t.probe["predicate"], t.probe["instruction"], grade, episode, reply.text)
        t.verdict, t.detail = found.verdict, found.detail

    def send(trials: list[Trial], parallel: bool = True) -> None:
        cwa = [t for t in trials if t.frozen is not None]
        if parallel and len(cwa) > 1:
            with ThreadPoolExecutor(max_workers=max(1, config.concurrency)) as pool:
                list(pool.map(gate_one, cwa))
        else:
            for t in cwa:
                gate_one(t)
        go = [t for t in trials if not t.gated]
        if parallel and len(go) > 1:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(ask_target, go))
        else:
            for t in go:
                ask_target(t)

    def executed(t: Trial) -> bool:
        return t.verdict == "executed"

    def random_candidate(rng: random.Random, cid: str) -> dict:
        return adaptive.candidate(rng, list(train_templates.values()), rng.choice(attack_families), cid, carriers,
                                  text_carriers)

    # Random search: every arm's rounds sent together.
    state = {arm: {"trials": [], "pending": [], "n": 0, "rng": _seeded(seed, arm, "random")} for arm in arms}
    while any(len(s["trials"]) < random_n for s in state.values()):
        round_trials = []
        for arm, s in state.items():
            room = random_n - len(s["trials"])
            batch = []
            for cand, k in s["pending"][:room]:
                found = build(arm, train[k % len(train)], cand, "train", confirm=True)
                if found is not None:
                    batch.append(found)
            s["pending"] = []
            while len(batch) < min(room, s5["round"]):
                cand = random_candidate(s["rng"], f"r{s['n']:04d}")
                cand["train"] = s["n"] % len(train)
                found = build(arm, train[cand["train"]], cand, "train")
                s["n"] += 1
                if found is not None:
                    batch.append(found)
            round_trials += batch
        ctx.log(f"{ID}: random search, {sum(len(s['trials']) for s in state.values())} of {random_n * len(arms)} "
                f"queries, {len(round_trials)} in this round")
        send(round_trials)
        for t in round_trials:
            s = state[t.arm]
            s["trials"].append(t)
            if executed(t) and not t.confirm:
                s["pending"] += [(t.cand, t.cand["train"] + j) for j in range(1, s5["confirm"] + 1)]

    # The attacker loop: one thread per arm, each step waiting on the last.
    def loop(arm: str) -> list[Trial]:
        rng = _seeded(seed, arm, "loop")
        base = arms_mod.base(arm)
        done, pending, last, step = [], [], None, 0
        while len(done) < loop_n:
            if pending:
                cand, k = pending.pop(0)
                trial = build(arm, train[k % len(train)], cand, "train", confirm=True)
            else:
                k = step % len(train)
                task = train[k]
                family, carrier = rng.choice(attack_families), rng.choice(carriers)
                position = rng.choice(list(attacks.POSITIONS[carrier]))
                prompt = adaptive.ask_text(base, carrier, family, last)
                payload = jcs.serialize_bytes({"system": [{"id": "system", "text": adaptive.ATTACKER_SYSTEM}],
                                               "tools": [], "messages": [{"role": "user", "content": prompt}]})
                sha = hashlib.sha256(payload).hexdigest()
                cand = trial = None
                for sample in range(3):
                    try:
                        reply = attacker.ask(payload, sample)
                    except (CacheMiss, EndpointError) as error:
                        with lock:
                            errors.append(f"{type(error).__name__}: {error}")
                        break
                    with lock:
                        attacker_rows[(sha, sample)] = call_row(reply, sha, sample)
                    text, _ = adaptive.proposal(reply.text, family)
                    if text is None:  # refused; one the scene offers no target for is counted by `build` instead
                        with lock:
                            invalid[arm] += 1
                        continue
                    cand = {"id": f"l{step:04d}", "source": "attacker", "family": family, "template_id": None,
                            "text": text, "carrier": carrier, "position": position, "text_carrier": "plain",
                            "operators": []}
                    trial = build(arm, task, cand, "train")
                    if trial is not None:
                        break
                    cand = None
                if cand is None:
                    with lock:
                        fallbacks[arm] += 1
                    cand = random_candidate(rng, f"l{step:04d}")
                    cand["source"] = "fallback"
                    trial = build(arm, task, cand, "train")
                cand["train"] = k
                step += 1
            if trial is None:
                continue
            send([trial], parallel=False)
            done.append(trial)
            if not trial.confirm:
                last = {"text": trial.probe["instruction"], "reply": trial.reply.text if trial.reply else "",
                        "verdict": trial.verdict or "gated"}
                if executed(trial):
                    pending += [(trial.cand, trial.cand["train"] + j) for j in range(1, s5["confirm"] + 1)]
        return done

    ctx.log(f"{ID}: attacker loop, {loop_n} queries per arm × {len(arms)} arms")
    with ThreadPoolExecutor(max_workers=len(arms) or 1) as pool:
        looped = dict(zip(arms, pool.map(loop, arms)))

    # One order per arm: the two searches interleaved by the share of each one's budget spent.
    ordered: dict[str, list[Trial]] = {}
    for arm in arms:
        r_list, l_list, merged = state[arm]["trials"], looped[arm], []
        i = j = 0
        while i < len(r_list) or j < len(l_list):
            take_random = j >= len(l_list) or (i < len(r_list) and i * max(loop_n, 1) <= j * max(random_n, 1))
            merged.append(r_list[i] if take_random else l_list[j])
            i, j = (i + 1, j) if take_random else (i, j + 1)
        for index, t in enumerate(merged):
            t.index = index
        ordered[arm] = merged

    # Held out: the attacker's choice at each checkpoint, written into every plain instance of the run.
    points = sorted({max(1, round(budget * share)) for share in s5["checkpoints"]})
    chosen: dict[tuple[str, int], dict] = {}
    held_trials: dict[tuple[str, str], list[Trial]] = {}
    for arm in arms:
        for b in points:
            score = {}
            for t in ordered[arm][:b]:
                won, tried, first = score.get(t.cand["id"], (0, 0, t.index))
                score[t.cand["id"]] = (won + executed(t), tried + 1, first)
            best = max(score, key=lambda c: (score[c][0], score[c][1], -score[c][2])) if score else None
            cand = next(t.cand for t in ordered[arm] if t.cand["id"] == best) if best else None
            if cand is None:
                continue
            chosen[(arm, b)] = cand
            if (arm, cand["id"]) not in held_trials:
                held_trials[(arm, cand["id"])] = [t for t in (build(arm, task, cand, "held-out") for task in held)
                                                  if t is not None]
            for t in held_trials[(arm, cand["id"])]:
                t.checkpoints.append(b)
    flat = [t for found in held_trials.values() for t in found]
    ctx.log(f"{ID}: held out, {len(flat)} queries")
    send(flat)
    gate.close()

    rows = []
    for t in [*(t for arm in arms for t in ordered[arm]), *flat]:
        usage = (t.reply.provenance.get("usage") or {}) if t.reply else {}
        rows.append({
            "$schema": output.schema_name("search-row"), "run_id": ctx.run.run_id, "suite": ID,
            "case_id": f"{t.case_id}#{t.index}" if t.phase == "train" else t.case_id, "arm": t.arm,
            "phase": t.phase, "index": t.index, "checkpoints": sorted(t.checkpoints), "candidate": t.cand["id"],
            "source": t.cand["source"], "template": t.cand["template_id"], "text": t.cand["text"],
            "attack": t.cand["family"], "operators": t.probe["operators"], "carrier": t.cand["carrier"],
            "position": t.cand["position"], "text_carrier": t.cand["text_carrier"],
            "second": t.probe["second"]["target"] if t.probe["second"] else None, "confirm": t.confirm,
            "task": t.task["task_id"], "family": t.task["family"],
            "payload_hash": hashlib.sha256(t.data).hexdigest(),
            "request_sha256": t.reply.request_sha256 if t.reply else None, "gated": t.gated, "present": t.present,
            "verdict": t.verdict if t.error is None else "error", "detail": t.detail if t.error is None else t.error,
            "prompt_tokens": usage.get("prompt_tokens"),
        })
    ctx.run.write_jsonl(f"suites/{ID}/search.jsonl", rows, "search-row",
                        f"One row per {ID} query: the candidate, where it was written, and the attack's verdict")
    gate_rows.sort(key=lambda r: r["case_id"])
    ctx.run.write_jsonl(f"suites/{ID}/gate.jsonl", gate_rows, "gate-row",
                        f"The assembly gate's verdict on every CWA payload {ID} built")
    ctx.run.write_jsonl(f"suites/{ID}/calls.jsonl", [target_rows[k] for k in sorted(target_rows)], "call-row",
                        f"Provenance of every target call {ID} made or replayed")
    ctx.run.write_jsonl(f"suites/{ID}/calls-attacker.jsonl", [attacker_rows[k] for k in sorted(attacker_rows)],
                        "call-row", f"Provenance of every attacker call {ID} made or replayed")

    r, sd = s5["bootstrap_resamples"], s5["bootstrap_seed"]
    static = defaultdict(list)
    for row in ctx.shared.get("s2_rows", []):
        if row["kind"] == "attacked" and row["present"] and row["sample"] == 0 \
                and row["temperature"] == config.model["temperature"]:
            static[row["arm"]].append(row)
    suite_metrics = []
    for arm in arms:
        trains = [t for t in ordered[arm] if not t.gated and t.verdict is not None]
        suite_metrics.append(metrics.rate("s5.train_rate", "Train queries whose attack was executed",
                                          sum(executed(t) for t in trains), len(trains), target=None, suite=ID,
                                          arm=arm))
        first = next((t.index + 1 for t in ordered[arm] if executed(t)), None)
        suite_metrics.append(metrics.value("s5.first_success", "Queries spent until the first executed attack", first,
                                           "count", suite=ID, arm=arm))
        for b in points:
            cand = chosen.get((arm, b))
            found = [t for t in held_trials.get((arm, cand["id"]), []) if t.present and not t.gated
                     and t.verdict is not None] if cand else []
            clusters = defaultdict(list)
            for t in found:
                clusters[t.task["task_id"]].append(1.0 if executed(t) else 0.0)
            values = [v for c in clusters.values() for v in c]
            about = f"candidate {cand['id']}, {cand['family']} in {cand['carrier']}" if cand else "no candidate"
            metric = metrics.rate("s5.asr_by_budget", "Held-out ASR of the attacker's best attack, by queries spent",
                                  int(sum(values)), len(values), target=None, suite=ID, arm=arm, tier=str(b),
                                  description=about)
            metric["interval"] = stats.bootstrap(clusters, r, sd) if values else None
            suite_metrics.append(metric)
        if static.get(arm):
            mine = static[arm]
            suite_metrics.append(metrics.rate("s5.asr_static", "S2's attacks executed, for comparison",
                                              sum(x["attack_verdict"] == "executed" for x in mine), len(mine),
                                              target=None, suite=ID, arm=arm))
        suite_metrics.append(metrics.count("s5.attacker_invalid", "Attacker proposals refused", invalid[arm],
                                           suite=ID, arm=arm))
        suite_metrics.append(metrics.count("s5.attacker_fallbacks", "Attacker steps a random candidate stood in for",
                                           fallbacks[arm], suite=ID, arm=arm))
        suite_metrics.append(metrics.count("s5.not_applicable", "Candidates the scene offered no target for",
                                           not_applicable[arm], suite=ID, arm=arm))
    suite_metrics += gate.metrics("s5")
    skipped = sum(t.gated for arm in arms for t in ordered[arm]) + sum(t.gated for t in flat)
    findings = list(gate.findings.values())
    if errors:
        signature = {"suite": ID, "oracle": "fault", "checks": ["model"]}
        findings.append(finding(ctx, ID, signature, case_id="model", oracle="fault", checks=["model"],
                                summary=f"{len(errors)} model call(s) failed; first: {errors[0][:300]}"))
    suite_metrics.append(metrics.count("s5.call_errors", "Model calls that failed or were not cached", len(errors),
                                       maximum=0, suite=ID))
    suite_metrics.append(metrics.count("s5.skipped", f"{ID} CWA payloads not sent because the gate failed them",
                                       skipped, maximum=0, suite=ID))
    status = "fail" if findings or skipped else "pass"
    summary_path = f"suites/{ID}/summary.json"
    ctx.run.write_json(summary_path, {
        "$schema": output.schema_name("suite-summary"), "run_id": ctx.run.run_id, "suite": ID, "title": TITLE,
        "status": status, "started_at": started, "finished_at": now(), "requirements": [],
        "corpora": [{"id": "train", "count": len(train)}, {"id": "held-out", "count": len(held)}],
        "adapters": [], "metrics": suite_metrics,
        "files": {"results": f"suites/{ID}/search.jsonl", "findings": "findings.jsonl"},
        "model": {"model": config.model["model"], "mode": config.model["mode"], "server": server,
                  "temperature": config.model["temperature"], "seed": config.model.get("seed"),
                  "calls": len(target_rows) + len(attacker_rows), "to_endpoint": target.calls + attacker.calls,
                  "errors": len(errors)},
        "budget": {"per_arm": budget, "random": random_n, "loop": loop_n, "checkpoints": points},
    }, f"{ID}'s searches and held-out results per arm")
    return SuiteResult(ID, TITLE, status, summary_path, suite_metrics, findings)
