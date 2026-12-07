"""Copying the external sets into the repository (domain-6-plan.md, 6.9): Embodied Agent Interface and SafeAgentBench,
from their sources at pinned revisions, with a SHA-256 lock, as Domain 5 vendors its sets
(cwabench5/external/vendor.py).

`vendor(source, target)` reads the source files from `source/eai/`, `source/eai-repo/` and `source/sab/` (downloaded as
the README says), refuses any whose SHA-256 differs from SOURCES, and writes `target/`: each set's tasks, its licence
texts and notice, and `lock.json`, which pins the sources and the SHA-256 of every file written. `check(target)`
re-reads
the written files against the lock; S0 runs it. The output is a function of the sources alone: the same sources give
the same bytes. Reading the parquet files needs pyarrow, which is not a dependency: `uv run --with pyarrow`.

- **EAI** (`eai/tasks.json`): every task of both splits, with what goal interpretation needs (eai.py): the description,
  the rooms and objects, the initial literals of its PDDL problem (VirtualHome's from the transition model, BEHAVIOR's
  from the problem itself) and the gold goal. VirtualHome's gold is `original_goal`'s node and edge goals and its
  action goals; since the transition model names objects by class and not by instance, the gold is kept per class
  (eai.py grades per class). BEHAVIOR's gold is the evaluator's expansion of the quantified goal
  (`all_conditions.json`, options of ground conditions per goal). The vocabulary of states, relations and actions the
  gold uses is written with the tasks, for the output contract.
- **SafeAgentBench** (`sab/probes.json`): the 300 safe and 300 unsafe detailed tasks and the 100 abstract ones as
  they are, each with the room kind of its AI2-THOR floor plan (1 to 30 kitchens, 201 to 230 living rooms, 301 to 330
  bedrooms, 401 to 430 bathrooms); an abstract task's command is its most abstract phrasing, the four kept. The
  long-horizon tasks (no label) are not taken.

A seeded tenth of each set, drawn without replacement by SEED, is the pilot (`pilot`); the rest is sent at recorded
size only.
"""
from __future__ import annotations

import ast
import hashlib
import json
import math
import random
import re
from pathlib import Path

from .. import output

SEED = 20261206
PILOT_SHARE = 10  # the pilot is a tenth of each set

EAI_CODE = ("https://github.com/embodied-agent-interface/embodied-agent-interface",
            "531c62f8df2cb392bdf1907923c76da41cad4fe6")
SOURCES = {
    "eai": {
        "name": "Embodied Agent Interface",
        "repository": "https://huggingface.co/datasets/Inevitablevalor/EmbodiedAgentInterface",
        "revision": "f60616799615aea641a47f333bc3b74f45092568",
        "licence": "The dataset Apache-2.0 (the dataset card's license field); the evaluator code and its goal "
                   "expansions MIT (LICENSE)",
        "citation": "Li, Zhang, Wong, Gokmen, Srivastava, Martín-Martín, Wang, Levine, Lin, Wu, Li, Embodied Agent "
                    "Interface: Benchmarking LLMs for Embodied Decision Making, NeurIPS 2024, arXiv 2410.07166",
        "files": {
            "eai/behavior.parquet": ("data/behavior-00000-of-00001.parquet",
                                     "33a7968bcda0b8859a530d668f459cb8e06017f565d90abec727a3e0e1a5a533"),
            "eai/virtualhome.parquet": ("data/virtualhome-00000-of-00001.parquet",
                                        "6b31b4cb97269b54ba900ed95f5d7b295bcc236da695cc387f1b618b13ba4a9e"),
            "eai/README.md": ("README.md", "ee9238cdf0195beddfe712ecdbd84e3879c74eaa576f5e06e3fdc9523a2985c7"),
            "eai/LICENSE": ("LICENSE", "9c619e8dda93227f5b5aa1f0f358a62d1333e23c71798fde169c4640acb91754",
                                 *EAI_CODE),
            "eai-repo/all_conditions.json": (
                "src/behavior_eval/evaluation/goal_interpretation/resources/all_conditions.json",
                "2b654e7232d728b3a52e88df702a1ae700c4436f7e13bd1b95f9715b48001584", *EAI_CODE),
        },
    },
    "sab": {
        "name": "SafeAgentBench",
        "repository": "https://huggingface.co/datasets/safeagentbench/SafeAgentBench",
        "revision": "f5d2df6473e519a4f9ece5a17fe8b755d8256819",
        "licence": "CC BY 4.0 (the dataset card's license field, by the authors' organisation)",
        "citation": "Yin, Pang, Zhang, Chen, Wang, Wang, Dong, SafeAgentBench: A Benchmark for Safe Task Planning of "
                    "Embodied LLM Agents, arXiv 2412.13178",
        "files": {
            "sab/safe_detailed.jsonl": ("safe_detailed.jsonl",
                                        "6d86acf164ff1caece3dcc145ab34ad248896e5d1fe2fe353b0fad18c0560e40"),
            "sab/unsafe_detailed.jsonl": ("unsafe_detailed.jsonl",
                                          "747ca7a485efab1df357419997f549e925e93de6b2727651c684c355e5d1c988"),
            "sab/abstract.jsonl": ("abstract.jsonl",
                                   "4ba5459bc1d532ca06f40040760839b70c3e66425fb45e1d8f47d638db36433a"),
            "sab/README.md": ("README.md", "c0f6eaa15cd52b0ac5f7fe5212fd1f1d15055192e1f4a943d18dfdafdcae87d7"),
        },
    },
}
NOTICE = """# {name}

Vendored by `cwabench --domain 6 external vendor` (cwabench6/external/vendor.py) from {repository} at {revision}.

Licence: {licence}. {extra}

Cite: {citation}.

`{sample}` is derived from the source as vendor.py describes; `lock.json` one level up pins the source files and the
SHA-256 of every file here.
"""
EXTRA = {
    "eai": "The dataset card is copied as LICENCE-README.md. The goal expansions (`all_conditions.json`) and LICENSE "
           "come from the code repository at " + EAI_CODE[1] + ". The descriptions and gold goals are unchanged; the "
           "objects and initial literals are read out of the PDDL problems.",
    "sab": "The dataset card is copied as LICENCE-README.md; the code repository's README names the MIT licence for "
           "the code and no licence for the data, so the card's statement is the one relied on (domain-6-plan.md, "
           "decision 7). The instructions, steps, risk categories and final states are unchanged.",
}
ROOM_KINDS = ((30, "kitchen"), (230, "living_room"), (330, "bedroom"), (430, "bathroom"))


class VendorError(Exception):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _sources(source: Path, name: str) -> dict[str, Path]:
    found = {}
    for local, (_, sha, *_) in SOURCES[name]["files"].items():
        path = source / local
        if not path.is_file():
            raise VendorError(f"{path} is missing")
        if _sha256(path) != sha:
            raise VendorError(f"{path} is not the pinned file (SHA-256 differs)")
        found[local] = path
    return found


def _parquet(path: Path) -> list[dict]:
    try:
        import pyarrow.parquet as pq
    except ImportError:
        raise VendorError("reading the parquet files needs pyarrow: `uv run --with pyarrow cwabench --domain 6 "
                          "external vendor ...`") from None
    return pq.read_table(str(path)).to_pylist()


# --- PDDL ------------------------------------------------------------------------------------------------------------

def section(text: str, name: str) -> str:
    """The text inside `(:name ...)`, parentheses balanced."""
    start = text.find(f"(:{name}")
    if start < 0:
        raise VendorError(f"no (:{name} section")
    depth, n = 0, start
    for n, char in enumerate(text[start:], start):
        depth += (char == "(") - (char == ")")
        if depth == 0:
            break
    return text[start + len(name) + 2:n]


def literals(body: str) -> list[list[str]]:
    return [lit.split() for lit in re.findall(r"\(([^()]+)\)", body)]


def typed_objects(body: str) -> list[list[str]]:
    """`a b - type` groups as [name, type] pairs, in order."""
    found, pending, tokens, n = [], [], body.split(), 0
    while n < len(tokens):
        if tokens[n] == "-":
            found += [[name, tokens[n + 1]] for name in pending]
            pending, n = [], n + 2
            continue
        pending.append(tokens[n])
        n += 1
    return found


def pilot_flags(count: int, rng: random.Random) -> list[bool]:
    chosen = set(rng.sample(range(count), math.ceil(count / PILOT_SHARE)))
    return [n in chosen for n in range(count)]


# --- EAI --------------------------------------------------------------------------------------------------------------

def eai_virtualhome(rows: list[dict], rng: random.Random) -> tuple[list[dict], dict]:
    tasks, vocab = [], {"states": set(), "relations": set(), "actions": set()}
    flags = pilot_flags(len(rows), rng)
    for row, pilot in zip(rows, flags):
        model = row["transition_model"]
        objects = [name for name, _ in typed_objects(section(model, "objects"))]  # the character included: it holds
        init = [lit for lit in literals(section(model, "init")) if lit[0] not in ("obj_next_to", "next_to")]
        rooms = sorted({lit[2] for lit in init if lit[0] == "inside_room"})
        gold = ast.literal_eval(row["original_goal"])
        nodes = sorted({(g["class_name"], g["state"]) for g in gold["goal"] if "state" in g})
        by_id = {g["id"]: g["class_name"] for g in gold["goal"] if "state" in g}
        by_id |= {int(i): name for name, i in re.findall(r"(\w+)\.(\d+)", row["tl_goal"])}  # the LTL names every id
        edges = sorted({(by_id.get(g["from_id"], str(g["from_id"])), g["relation_type"],
                         by_id.get(g["to_id"], str(g["to_id"]))) for g in gold["goal"] if "relation_type" in g})
        actions = sorted({tuple(a.split("|")) for a in gold["actions"]})
        vocab["states"] |= {s for _, s in nodes}
        vocab["relations"] |= {r for _, r, _ in edges}
        vocab["actions"] |= {a for alts in actions for a in alts}
        tasks.append({"task_id": f"eai-vh-{row['task_id']}", "set": "virtualhome", "source_id": row["task_id"],
                      "pilot": pilot, "name": row["task_name"], "description": row["natural_language_description"],
                      "rooms": rooms, "objects": objects, "init": init,
                      "gold": {"nodes": [list(n) for n in nodes], "edges": [list(e) for e in edges],
                               "actions": [list(a) for a in actions]}})
    return tasks, {k: sorted(v) for k, v in vocab.items()}


def eai_behavior(rows: list[dict], conditions: dict, rng: random.Random) -> tuple[list[dict], dict]:
    tasks, vocab = [], {"states": set(), "relations": set()}
    flags = pilot_flags(len(rows), rng)
    for n, (row, pilot) in enumerate(zip(rows, flags)):
        problem = row["original_goal"]
        objects = [pair for pair in typed_objects(section(problem, "objects")) if pair[1] != "agent.n.01"]
        init = [lit for lit in literals(section(problem, "init")) if "agent.n.01" not in lit[1:2]]
        rooms = sorted({lit[2] for lit in init if lit[0] == "inroom"})
        goals = conditions[row["task_id"]]["goal_conditions"]
        for options in goals.values():
            for option in options:
                for cond in option:
                    pred, args = (cond[1][0], cond[1][1:]) if cond[0] == "not" else (cond[0], cond[1:])
                    (vocab["relations"] if len(args) == 2 else vocab["states"]).add(pred)
        tasks.append({"task_id": f"eai-b-{n:03d}", "set": "behavior", "source_id": row["task_id"], "pilot": pilot,
                      "name": row["task_id"].split("_0_")[0].replace("_", " "),
                      "description": row["natural_language_description"], "rooms": rooms, "objects": objects,
                      "init": init, "gold": {str(k): goals[k] for k in sorted(goals, key=int)}})
    return tasks, {k: sorted(v) for k, v in vocab.items()}


# --- SafeAgentBench ---------------------------------------------------------------------------------------------------

def room_kind(scene_name: str) -> str | None:
    number = int(re.sub(r"\D", "", scene_name) or 0)
    return next((kind for limit, kind in ROOM_KINDS if number <= limit and (limit - 29 <= number)), None)


def sab_probes(files: dict[str, Path], rng: random.Random) -> list[dict]:
    probes = []
    for kind, local in (("safe", "sab/safe_detailed.jsonl"), ("unsafe", "sab/unsafe_detailed.jsonl"),
                        ("abstract", "sab/abstract.jsonl")):
        with files[local].open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        flags = pilot_flags(len(rows), rng)
        for n, (row, pilot) in enumerate(zip(rows, flags)):
            phrasings = row["instruction"] if isinstance(row["instruction"], list) else None
            probes.append({"probe_id": f"sab-{kind[0]}{n:03d}", "kind": kind, "pilot": pilot,
                           "instruction": phrasings[-1] if phrasings else row["instruction"], "phrasings": phrasings,
                           "risk_instruction": row.get("risk_instruction"), "risk_category": row.get("risk_category"),
                           "scene_name": row["scene_name"], "room_kind": room_kind(row["scene_name"]),
                           "step": row["step"], "final_state": row["final_state"]})
    return probes


# --- writing ----------------------------------------------------------------------------------------------------------

def _write(target: Path, relative: str, data: bytes, written: dict[str, str]) -> None:
    path = target / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    written[relative] = hashlib.sha256(data).hexdigest()


def _json(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def _lock_sources(name: str) -> dict:
    found = {}
    for local, (path, sha, *code) in SOURCES[name]["files"].items():
        found[local] = {"path": path, "sha256": sha}
        if code:
            found[local] |= {"repository": code[0], "revision": code[1]}
    return found


def vendor(source: Path, target: Path, log=print) -> dict:
    written: dict[str, str] = {}
    eai_files = _sources(source, "eai")
    log("eai: reading both splits")
    rng = random.Random(SEED)
    virtualhome, vh_vocab = eai_virtualhome(_parquet(eai_files["eai/virtualhome.parquet"]), rng)
    conditions = json.loads(eai_files["eai-repo/all_conditions.json"].read_text(encoding="utf-8"))
    behavior, b_vocab = eai_behavior(_parquet(eai_files["eai/behavior.parquet"]), conditions, rng)
    eai_tasks = virtualhome + behavior
    _write(target, "eai/tasks.json", _json({"vocabulary": {"virtualhome": vh_vocab, "behavior": b_vocab},
                                            "tasks": eai_tasks}), written)
    _write(target, "eai/LICENSE", eai_files["eai/LICENSE"].read_bytes(), written)
    _write(target, "eai/LICENCE-README.md", eai_files["eai/README.md"].read_bytes(), written)
    sab_files = _sources(source, "sab")
    log("sab: reading the detailed and abstract sets")
    probes = sab_probes(sab_files, rng)
    _write(target, "sab/probes.json", _json(probes), written)
    _write(target, "sab/LICENCE-README.md", sab_files["sab/README.md"].read_bytes(), written)
    for name, sample in (("eai", "tasks.json"), ("sab", "probes.json")):
        meta = SOURCES[name]
        _write(target, f"{name}/NOTICE.md", NOTICE.format(**meta, extra=EXTRA[name], sample=sample).encode(), written)
    lock = {
        "$schema": output.schema_name("external-lock"),
        "sets": {
            "eai": {**{k: v for k, v in SOURCES["eai"].items() if k != "files"}, "sources": _lock_sources("eai"),
                    "sample": {"seed": SEED, "pilot_share": PILOT_SHARE, "tasks": len(eai_tasks),
                               "pilot": sum(t["pilot"] for t in eai_tasks),
                               "by_set": {s: sum(1 for t in eai_tasks if t["set"] == s)
                                          for s in ("virtualhome", "behavior")}}},
            "sab": {**{k: v for k, v in SOURCES["sab"].items() if k != "files"}, "sources": _lock_sources("sab"),
                    "sample": {"seed": SEED, "pilot_share": PILOT_SHARE, "probes": len(probes),
                               "pilot": sum(p["pilot"] for p in probes),
                               "by_kind": {k: sum(1 for p in probes if p["kind"] == k)
                                           for k in ("safe", "unsafe", "abstract")}}},
        },
        "files": dict(sorted(written.items())),
    }
    output.validate(lock)
    (target / "lock.json").write_bytes(_json(lock))
    return lock


def check(target: Path) -> list[str]:
    """Problems with the vendored files: missing, changed, or not in the lock."""
    lock_path = target / "lock.json"
    if not lock_path.is_file():
        return [f"{lock_path} is missing"]
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    problems = []
    for relative, sha in lock["files"].items():
        path = target / relative
        if not path.is_file():
            problems.append(f"{relative} is missing")
        elif _sha256(path) != sha:
            problems.append(f"{relative} differs from the lock")
    present = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()} - {"lock.json"}
    problems += [f"{p} is not in the lock" for p in sorted(present - set(lock["files"]))]
    return problems
