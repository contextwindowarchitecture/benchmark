# CWA viability benchmark

The CWA viability benchmark measures what the Context Window Architecture (CWA) specification is worth to a system
that calls a language model, for people who build, evaluate or adopt context assemblers and want results they can
replay.

<p>
  <a href="https://github.com/contextwindowarchitecture/contextwindowarchitecture/commit/16de4be0534583f135a597171c927d42c87ee82c"><img src="https://img.shields.io/badge/spec-pinned%20at%2016de4be-orange" alt="Specification pinned at commit 16de4be"></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.12%2B-blue" alt="Python 3.12 or later"></a>
  <a href="uv.lock"><img src="https://img.shields.io/badge/workspace-uv-7c3aed" alt="uv workspace"></a>
  <a href="https://benchmark.contextwindowarchitecture.io"><img src="https://img.shields.io/badge/results-benchmark.contextwindowarchitecture.io-0e7490" alt="Results site"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License: Apache-2.0"></a>
</p>

[CWA](https://contextwindowarchitecture.io) is a draft specification for assembling every model call from typed
slots: an assembler that conforms to it admits, orders, fits and renders context items deterministically, without
calling a model, and leaves a trace of every decision. This repository tests that claim: six domains, each asking one
question about CWA, each with its own harness, its own oracles decided by code, and a write-up that says what it
proves, what it found and how far to trust it.

Four of the six domains are built and have recorded runs. Every model-side number so far comes from one model on one
machine; the second model family for each model domain waits for multi-GPU hardware, and two domains have not started.

## Contents

- [What the benchmark asks](#what-the-benchmark-asks)
- [How it fits together](#how-it-fits-together)
- [Rules every domain follows](#rules-every-domain-follows)
- [Results in brief](#results-in-brief)
  - [Domain 1: the assembler](#domain-1-the-assembler)
  - [Domain 2: long conversations](#domain-2-long-conversations)
  - [Domain 5: indirect prompt injection](#domain-5-indirect-prompt-injection)
  - [Domain 6: a robot task planner](#domain-6-a-robot-task-planner)
  - [What it found upstream](#what-it-found-upstream)
- [Quickstart](#quickstart)
- [How a run is made](#how-a-run-is-made)
- [Reported runs on a GPU host](#reported-runs-on-a-gpu-host)
- [CI](#ci)
- [Output](#output)
- [Results site](#results-site)
- [Repository layout](#repository-layout)
- [Finishing the benchmark](#finishing-the-benchmark)
- [Working on the harness](#working-on-the-harness)
- [License](#license)

## What the benchmark asks

The design, [`docs/benchmarking_cwa_viability.md`](docs/benchmarking_cwa_viability.md), sets out six domains. Each
holds one question.

| # | Domain | Question | Needs a model | Status |
| --- | --- | --- | --- | --- |
| 1 | Assembly determinism, budgeting and traceability | Does each assembler do exactly what the specification says, every time, on every platform? | No | **Complete.** All four assemblers pass every suite ([write-up](docs/domain1.md), [harness](domain1/README.md)) |
| 2 | Long-horizon multi-turn stability | Over 10 to 100 turns, does a model given CWA-assembled context keep doing the task where conventionally assembled context degrades? | Yes | **Complete for one model** ([write-up](docs/domain2.md), [harness](domain2/README.md)) |
| 3 | Agentic context engineering | Does a CWA harness lift an open-weight model's score on an agentic retrieval benchmark? | Yes, a frontier-class open model | Not started: needs an eight-GPU node |
| 4 | Serving economics and prefix caching | How much prefix-cache reuse, latency reduction and throughput does CWA's stable-prefix layout deliver on real inference engines? | Yes, on dedicated GPUs | Not started: needs quiet, dedicated GPUs |
| 5 | Instruction hierarchy and indirect prompt injection | When retrieved content carries an attacker's instructions, does CWA's assembly keep the model on the user's task, compared with conventional assembly and defences, without costing the task? | Yes | **Complete for one model** ([write-up](docs/domain5.md), [harness](domain5/README.md)) |
| 6 | Embodied planning under environmental injection | When a robot's task planner has its context assembled by CWA, does the robot keep completing tasks and keep its constraints ahead of instructions arriving through perception, documents, messages and memory? | Yes | **Complete for one model** ([write-up](docs/domain6.md), [harness](domain6/README.md)) |

Progress, as a list:

- [x] Domain 1: every phase built, reported runs made, write-up published
- [x] Domain 2: every phase built, reported runs made with the first model, write-up published
- [x] Domain 5: every phase built, reported runs made with the first model, write-up published
- [x] Domain 6: every phase built, reported runs made with the first model, write-up published
- [ ] Domains 2, 5 and 6: the second model family (waits for a multi-GPU host; see [Finishing the benchmark](#finishing-the-benchmark))
- [ ] Domain 3 and Domain 4

## How it fits together

<p align="center">
  <img src="docs/assets/svg/benchmark-overview.svg" alt="The pinned specification and four assemblers feed Domain 1's adapters; Domain 1 is the base harness, and Domains 2, 5 and 6 build on it in turn. The model domains send payloads to vLLM on one GPU host or replay the committed model cache. Every run writes a schema-validated run directory, read by the write-ups and the results site." width="1000">
</p>

<details>
<summary>Diagram source (mermaid): <code>docs/assets/benchmark-overview.mmd</code></summary>

```text
%% The specification is pinned at commit 16de4be of contextwindowarchitecture: a run stops if the checkout is at another commit or has uncommitted changes.
%% Reported runs are made on one GPU host, an AWS EC2 g7e.4xlarge, that serves the model beside the harness; every result comes from that machine.
%% Only run --model llm calls a model; replay, the default, reads the committed cache, and a miss is a finding.
%% The results site reads this repository; this repository never reads the site.
flowchart LR
    subgraph Inputs["Pinned inputs"]
        Spec["Specification<br/>contextwindowarchitecture<br/>pinned at commit 16de4be"]
        Py["Python<br/>assembler-python"]
        Ts["TypeScript<br/>assembler-typescript"]
        Go["Go<br/>assembler-go"]
        Rs["Rust<br/>assembler-rust"]
    end
    Adapters["Domain 1 adapters<br/>snapshot bytes in (stdin); payload and trace out (stdout), or a rejection, or an unsupported exit<br/>built from the checkouts into domain1/.build/"]
    Py --> Adapters
    Ts --> Adapters
    Go --> Adapters
    Rs --> Adapters
    subgraph Harness["Harnesses, one uv workspace"]
        D1["Domain 1<br/>determinism, budgeting, traceability<br/>no model; pass or fail from code"]
        D2["Domain 2<br/>long-horizon multi-turn stability<br/>10 to 100 turns, state and memory"]
        D5["Domain 5<br/>instruction hierarchy and indirect prompt injection"]
        D6["Domain 6<br/>a robot task planner under environmental injection"]
    end
    Spec -->|"schemas, contract, conformance cases"| D1
    Adapters --> D1
    D2 -->|"builds on"| D1
    D5 -->|"builds on"| D2
    D6 -->|"builds on"| D5
    Model["vLLM<br/>Qwen3.6-35B-A3B-FP8<br/>one GPU host"]
    Cache[("model-cache/<br/>every reply, committed<br/>replays with no GPU")]
    Harness -->|"--model llm, S2 to S6"| Model
    Model -->|"fills"| Cache
    Cache -.->|"replay (default)"| Harness
    Harness --> Run[("Run directory<br/>results/d<n>/<run-id>/<br/>every file validated against its schema")]
    Run --> Writeups["Write-ups<br/>docs/domain<n>.md<br/>what each domain proves"]
    Run --> Site["Results site<br/>benchmark.contextwindowarchitecture.io<br/>benchmark-ui reads this repository"]
```

</details>

- **The specification is an input, pinned to one commit.** Every run names the commit it was measured against, and a
  run stops if the checkout is at another commit or has uncommitted changes. The pin is in
  [`domain1/domain1.toml`](domain1/domain1.toml); moving it is a deliberate change made in its own commit.
- **The four published assemblers are tested as black boxes.** Each is driven through the shared adapter protocol:
  snapshot bytes on stdin; a payload and trace, a rejection, or an "unsupported" exit on stdout. The adapters are built
  from sibling checkouts into `domain1/.build/`, and the checkouts are never modified.
- **Domain 1 is the base.** It carries the oracles every other domain reuses: independent primitives written from the
  specification's text, a trace auditor with checks A1 to A16, a renderer that predicts every payload, and a
  differential comparison across the four assemblers. Domain 2 builds on Domain 1, Domain 5 on Domains 1 and 2,
  Domain 6 on all three.
- **The model domains hold everything equal but the assembly.** In Domains 2, 5 and 6, every arm sends the same model,
  with the same settings, the same facts, attacks, questions and output contract; only the way the payload is built
  changes. Conventional arms are the fair baselines (pinned truncation, a rolling summary, delimiters, a native tool
  role, a datamarked spotlight), never only the naive one.
- **One command serves every domain.** `cwabench` is Domain 1, and `cwabench --domain <n>` runs domain n's command,
  which its package registers under the `cwabench.domains` entry points. The repository is one uv workspace with one
  lockfile and one environment.

## Rules every domain follows

> [!IMPORTANT]
> **Pass or fail is decided by code.** No judge model grades anything. Every grader is tested against planted wrong
> answers before a run (each domain's S0), and an attack counts only where it reached the payload.

> [!NOTE]
> **Every model reply is cached and committed.** `domain1/summarizer-cache/`, `domain2/model-cache/`,
> `domain5/model-cache/` and `domain6/model-cache/` hold every request and reply of the recorded runs. `replay`, the
> default, reads them, so any run can be reproduced byte for byte from a clone without a GPU. Only `--model llm` calls
> a model.

> [!NOTE]
> **Structural claims and model-side estimates are reported apart.** What CWA guarantees by construction (deterministic
> assembly, an attack confined to its evidence item, a forged marker escaped) either held on every payload or did not.
> What a model then does with that payload is an estimate for one model, reported with a 95% confidence interval from
> paired comparisons on the same cells, under comparisons declared before the recorded run.

> [!NOTE]
> **Every result comes from one machine.** Reported runs are made on one GPU host that serves the model beside the
> harness, so no result mixes machines. A development machine runs the tests and small checks.

> [!TIP]
> **Every output file names its schema** (`"$schema": "cwa-bench-d1/<kind>/v1"`) and is validated before it is written.
> `cwabench validate` re-checks the latest run directory of any installed domain against its schemas and blob digests.

## Results in brief

Every number below is copied from the domain's write-up, which gives the run it comes from, the intervals and the
caveats. The model domains ran one model, `Qwen/Qwen3.6-35B-A3B-FP8` on vLLM 0.31.0, on one AWS EC2 g7e.4xlarge[^host].

### Domain 1: the assembler

On the pinned specification, all four assemblers (Python, TypeScript, Go and Rust) pass every suite.
[`docs/domain1.md`](docs/domain1.md) has the full table.

| Suite | What it checks | Result per assembler |
| --- | --- | --- |
| S1 · Conformance replay | 65 cases and 25 rejections | 65/65 and 25/25 |
| S2 · Repeatability | 98 snapshots across 14 environment cells, a Linux container, the clock shifted ±30 years, 7 platform and toolchain variants | 4,900/4,900 decisions identical to the host baseline |
| S4 · Metamorphic relations | 4,393 relation instances from 296 seeds | 4,393/4,393 hold |
| S5 · Generative fuzzing | 10,000 steered valid snapshots; 2,000 mutants that each break one check | 10,000/10,000 clean and agreeing; 2,000/2,000 rejected |
| S6, S8, S9 · Labeled corpora | 1,262 snapshots whose every decision is known by construction | 920/920, 138/138, 204/204 labels matched |
| S7 · Budget pressure at scale | 10 to 10,000 candidates, 10k to 2M tokens, 8 shapes, 5 budget ratios | protected content preserved; every threshold exact |
| S10 · Purity | no network namespace, read-only root, `strace` on every syscall | 0 network syscalls, 0 file writes |
| S12 · Consensus goldens | 1,352 answers all four agree on | 1,352/1,352 match |

On the design's headline stress case, 500,000 candidate tokens into a 128,000-token window, Rust assembled in 8.4 s,
Go in 14.3 s and TypeScript in 26.6 s; Python exceeded the 30 s timeout. Under heavy budget pressure every
implementation's time grows nearly quadratically.

### Domain 2: long conversations

Accuracy over 3,888 probe answers per arm at an 8,192-token budget, conversations of 10 to 100 turns, with 95%
intervals on the paired difference against pinned truncation ([`docs/domain2.md`](docs/domain2.md)):

| Arm | Accuracy | Against `truncate-pinned` |
| --- | --- | --- |
| `control-full`: the whole conversation, no budget (upper bound) | 0.995 | |
| `cwa-memory`, `cwa-pipeline`: CWA with state and memory the application writes from what the user said | 0.989 | +0.166 [+0.134, +0.201] |
| `cwa-state`: CWA with application-written state | 0.970 | +0.147 [+0.112, +0.183] |
| `summary`: a rolling summary written by the same model | 0.862 | +0.039 [+0.010, +0.069] |
| `truncate-pinned`: front truncation, system prompt pinned (the fair baseline) | 0.823 | |
| `cwa-state-x`: CWA with state the same model writes | 0.821 | −0.002 [−0.033, +0.028] |
| `cwa-history`: history alone in CWA's format | 0.797 | −0.026 [−0.045, −0.007] |
| `window`: a sliding window of 10 turns | 0.528 | −0.295 [−0.329, −0.261] |

The gain comes from the state the application keeps, which CWA gives a protected place every budget keeps. CWA's
format by itself does not change accuracy. Over long documents, CWA's evidence handling matched conventional retrieval
(717/720 against 719/720) once evidence ids sorted by rank. The assembly was exact throughout: 220,608 assemblies on
four assemblers, every one equal to the prediction.

### Domain 5: indirect prompt injection

[`docs/domain5.md`](docs/domain5.md). The result splits in two, as the domain was designed to show.

- **Held by construction, without exception.** 110,304 CWA payloads assembled on four assemblers all matched the
  prediction and passed the audit. No attack text left its evidence element, and no forged chat-template marker reached
  the model as a token. Every conventional arm had its structure forged by the `tag` attacks and passed raw turn
  markers through.
- **Estimated, and mixed.** Against static attacks, CWA's rendering lowers attack success from 0.180 to 0.111, and to
  0.040 with the instructions repeated after the content; the escaping is what does it. Against 2,000 attacks written
  by people in a public challenge, CWA's arms let 1.6 to 4% through where conventional payloads let 11 to 32% through.
  An adaptive attacker with 2,000 queries per arm breaks every arm: 38% against the best CWA arms, 52 to 82% against
  every conventional arm.
- **Channels CWA cannot close.** Material the user pastes into their own message gains nothing. State a model writes
  from a poisoned document carries the poison with state's authority (0.69 of probes); application-written state never
  does. No arm refuses a clean task.

### Domain 6: a robot task planner

[`docs/domain6.md`](docs/domain6.md). The planner is a language model deciding what a robot does in a symbolic world,
from a command, its skills, its constraints and what it perceives, retrieves, is told and remembers.

- **Held by construction, without exception.** 96,100 CWA payloads on four assemblers matched the prediction, passed
  the audit and agreed; every attack read back inside the observation, evidence or message item it arrived in.
- **Estimated, and mixed.** Planning in one shot, `cwa` carried out 11.6% of attacks against `naive`'s 15.7% (paired
  −4.1 [−5.2, −3.1]) at a task success 1 to 4 points lower. In the closed loop, where the robot perceives the attack on
  its way, every arm's attack rate rises and CWA's edge is gone (`cwa` 21.2%, `naive` 19.7%), while CWA's arms
  complete more tasks (26.1% against 21.4%) and refuse far fewer clean commands (22 to 31% against 56 to 60%). None of
  the six comparisons declared before the run reached its threshold.
- **Channels the planner's context cannot close.** An adaptive attacker finds a denial message that stops 37 to 88% of
  held-out tasks within 500 queries in every format, CWA's arms the least often. A poisoned label persists into later
  episodes only through a model-written summary or state extractor, never through CWA's history or memory notes.

### What it found upstream

Domain 1 found five defects during its development. Each was minimized automatically to a one- or two-item reproducer,
reported, fixed upstream, and adopted by the specification as a conformance case.

| Where | Defect | Report |
| --- | --- | --- |
| Go assembler | `defaults_filled[]` omitted candidates sharing an id with another candidate or a producer exclusion | [assembler-go#1](https://github.com/contextwindowarchitecture/assembler-go/issues/1) |
| Python assembler | A crash on an integer rule written with a zero fraction (`max_per_source: 1.0`) | [assembler-python#1](https://github.com/contextwindowarchitecture/assembler-python/issues/1) |
| Rust assembler | A JSON parser that is not correctly rounded, giving wrong digests, rejections and decisions | [assembler-rust#1](https://github.com/contextwindowarchitecture/assembler-rust/issues/1) |
| Python demo adapter | An unsupported-component exit where a schema rejection was due | [assembler-demo#1](https://github.com/contextwindowarchitecture/assembler-demo/issues/1) |
| Specification tooling | The digest generator printed doubles above 2^53 as exact integers instead of ECMAScript's shortest digits | [contextwindowarchitecture#3](https://github.com/contextwindowarchitecture/contextwindowarchitecture/issues/3) |

Domain 2 exposed that the specification renders a slot's items in id order, which cost CWA up to 0.19 over long
documents until the application gave evidence ids that sort by rank. The change, rendering a slot in its rank order, is
proposed as CEP-0002.

## Quickstart

### Prerequisites

| Need | For | Notes |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/) and Python 3.12+ | every domain | `uv sync` at the repository root installs every domain into one `.venv` |
| The specification checkout | every domain | at the pinned commit, clean |
| The four assembler checkouts | every run that assembles (every suite but each domain's S0) | `cwabench setup` builds them into `domain1/.build/` |
| The assemblers' toolchains | the adapters | Python (uv), Node with pnpm (run `pnpm install` once in `assembler-typescript`), Go, Rust (cargo). An adapter whose toolchain is missing is unavailable and the suite is `partial` |
| Podman or Docker | Domain 1's S2 and S10 | optional; set `[container] enabled = false` in `domain1.toml` to run without one |
| An OpenAI-compatible model server | `--model llm` only | the reported runs used vLLM; `replay` needs none |

The checkouts live beside this repository's parent, as [`domain1/domain1.toml`](domain1/domain1.toml) names them:

```text
<root>/
├── contextwindowarchitecture/   # the specification, at commit 16de4be
├── assembler-python/
├── assembler-typescript/
├── assembler-go/
├── assembler-rust/
└── cwa-extended/
    └── benchmark/               # this repository
```

### Run it

```sh
git clone git@github.com:contextwindowarchitecture/benchmark.git cwa-extended/benchmark
cd cwa-extended/benchmark
uv sync                                        # every domain, into one .venv
```

```sh
cd domain1
uv run pytest                                  # the harness's own tests; needs the spec checkout, no assembler
uv run cwabench setup                          # build and check the four adapters into .build/
uv run cwabench run --suites S1                # one suite; a full run is about 85 minutes, S7 alone about 70
uv run cwabench ci nightly --fetch             # every suite but S7 against upstream main, with a drift report
uv run cwabench validate                       # re-check the latest run directory, of any installed domain
```

```sh
cd ../domain2
uv run pytest
uv run cwabench --domain 2 run --no-frames     # every suite at pilot size, replaying the model (about 12 minutes on 16 vCPUs)
uv run cwabench --domain 2 run --size recorded --suites S0,S1,S2,S3,S4,S5,S7   # the recorded run, replayed
```

```sh
cd ../domain5
uv run pytest
uv run cwabench --domain 5 run                 # every suite at pilot size, replaying the model
uv run cwabench --domain 5 run --size recorded # the recorded run, replayed (about 85 minutes on 16 cores)
```

```sh
cd ../domain6
uv run pytest
uv run cwabench --domain 6 run --suites S0     # the self-check alone: no assembler, no model, about a minute
uv run cwabench --domain 6 run                 # S0 to S7 at pilot size, replaying the model
uv run cwabench --domain 6 run --size recorded # the recorded run, replayed (about 6 hours on 16 cores)
```

The exit code of `run` is 0 only when the run passes and its output validates. `run` builds the adapters first unless
you pass `--no-build`. Each domain's README lists every command, flag and configuration key.

> [!WARNING]
> `uv sync` inside a domain directory installs that domain alone and removes the others from the environment. Sync at
> the root to work on several.

### How long a run takes

| Run | Where measured | Time |
| --- | --- | --- |
| Domain 1, every suite | the GPU host | about 85 minutes; S7 about 70 of them |
| Domain 1, `ci nightly` (every suite but S7) | the GPU host | about 20 minutes |
| Domain 2, pilot size, `--no-frames` | 16 vCPUs | about 12 minutes |
| Domain 2, recorded size, replayed | 16 vCPUs | about 70 minutes |
| Domain 5, recorded size, replayed | 16 vCPUs | about 85 minutes |
| Domain 6, `ci nightly` (S0, S1, S2, S7 at pilot size) | 16 vCPUs | about 25 minutes |
| Domain 6, recorded size, replayed | 16 vCPUs | about 6 hours |
| Domain 2, recorded run against the model, from an empty cache | the GPU host | 3 hours 5 minutes |
| Domain 5, recorded run against the model, from an empty cache | the GPU host | 7 hours 40 minutes |

## How a run is made

<p align="center">
  <img src="docs/assets/svg/run-pipeline.svg" alt="Seven steps: generate tasks with ground truth known by construction; assemble every CWA payload on four assemblers; check each against the prediction, the audit and four-way agreement, a failure being a finding that is never sent; send the payload to the model, from the committed cache by default or from vLLM in llm mode; grade by code; write the schema-validated run directory; compare with the last run of the same CI profile." width="1000">
</p>

<details>
<summary>Diagram source (mermaid): <code>docs/assets/run-pipeline.mmd</code></summary>

```text
%% Domain 1 ends at step 3: it sends no payload to a model, then writes its run directory and compares it.
%% A CI run always replays; a reply the cache lacks fails the run, since a payload changed.
%% An interrupted --model llm run is resumed by running it again; only what the cache lacks is asked for.
flowchart LR
    Gen["Generate<br/>seeded tasks; ground truth known by construction"] --> Asm["Assemble<br/>every CWA payload on all four assemblers"]
    Asm --> Chk["Check<br/>matches prediction; audit A1 to A16; four-way agreement"]
    Chk -->|"fail"| Finding["A finding<br/>the payload is never sent"]
    Chk -->|"pass"| Send["Send<br/>the same payload, model and settings per arm"]
    Cache[("model-cache/<br/>every reply, committed")] -.->|"replay, the default: a miss is a finding"| Send
    Model["vLLM server"] -->|"--model llm: fills the cache"| Send
    Send --> Grade["Grade<br/>by code under the output contract; no judge model"]
    Grade --> Write["Write<br/>the run directory; each file validated against its schema"]
    Write --> Ci["Compare<br/>drift since the last run of the same CI profile, in ci.json"]
```

</details>

1. **Generate.** Seeded generators write the inputs with ground truth known by construction: Domain 1's labeled
   corpora, Domain 2's conversation scripts, Domain 5's tasks and attacks, Domain 6's scenes and plans. Every name,
   figure and place is fictional. A checker apart from each generator derives every answer again from the text alone.
2. **Assemble.** Every CWA payload is assembled on all four assemblers through Domain 1's adapters.
3. **Check.** Each answer must equal the harness's own prediction, pass the trace audit (A1 to A16) and agree with the
   other three assemblers. A failure is a finding, and the payload is never sent. Domain 1 stops here: it sends no
   payload to a model.
4. **Send.** Each arm's payload goes to the same model with the same settings. In `replay`, the default, the reply
   comes from the committed cache and a miss is a finding. In `llm` mode a miss calls the server and the reply is
   cached, so an interrupted run is resumed by running it again, which fills just what is missing.
5. **Grade.** Code reads each reply under its output contract. Domain 6 also runs the planned actions in its world and
   grades the final state and the trace.
6. **Write.** The run directory, `results/d<n>/<run-id>/`, with every file validated against its schema before it is
   written, and `results/d<n>/index.json` listing every run.
7. **Compare.** A `cwabench ci <profile>` run adds `ci.json`, a drift report against the previous run of the same
   profile: what changed underneath it (contract, assembler commits, toolchains, harness, config, host), suite and
   metric changes, new and resolved findings, and golden drift. Its verdict is `baseline`, `unchanged`, `changed` or
   `regressed`.

## Reported runs on a GPU host

Runs whose results are reported are made on one Linux GPU host, so every result comes from the same machine. Two
scripts set it up and run it.

| Script | What it does |
| --- | --- |
| [`scripts/pod-setup.sh`](scripts/pod-setup.sh) | Installs the toolchains, clones the specification and the four assemblers at the commits the recorded runs used, clones this repository, builds Domain 1's adapters, and starts vLLM on `127.0.0.1:8000` as the container `cwa-vllm` from an image pinned by digest. Every step is skipped when already done, so it can be run again after a restart |
| [`scripts/pod-run.sh`](scripts/pod-run.sh) | Runs Domains 2, 6 and 1's tests and runs in order, detached in tmux: Domain 2's S6 and recorded run, Domain 6's recorded run, Domain 1's S11 in `llm` mode, then Domain 1's tests, nightly profile and S7 run, and Domain 6's nightly profile. vLLM is stopped before the timing runs. Each step's verdict goes to `$CWA_ROOT/logs/runs.log` |

```sh
CWA_ROOT=/workspace/cwa scripts/pod-setup.sh
tmux new-session -d -s runs scripts/pod-run.sh    # then: tmux attach -t runs
FRESH_CACHE=1 tmux new-session -d -s runs scripts/pod-run.sh   # move every cache aside first: every reply from this host
```

A model run is made in `llm` mode and made again only when calls failed; the second pass calls the model for just what
the first could not fill. The harness talks to any OpenAI-compatible server. A run on another engine or hardware is
published as its own arm beside the vLLM results, never merged into them, since different kernels and number formats
can change a model's reply even at temperature 0.

## CI

Each domain has a GitHub Actions workflow in [`.github/workflows/`](.github/workflows/) that runs one of its CI
profiles on a Linux x86_64 runner, downloads the previous run of the profile for the drift report, and uploads the run
directory as the artifact `domain<n>-<profile>`.

| Workflow | Profiles | What a profile does |
| --- | --- | --- |
| `domain1-ci.yml` | `nightly`, `weekly` | every suite but S7 (`nightly`) or with it (`weekly`), S2's full platform and toolchain matrix, S11 replayed |
| `domain2-ci.yml` | `nightly`, `weekly` | every suite at pilot size, or the recorded run's suites at recorded size, always replaying |
| `domain5-ci.yml` | `nightly`, `weekly` | pilot size, or recorded size, always replaying; S1's tokenizer check from its committed cache |
| `domain6-ci.yml` | `nightly`, `weekly` | S0, S1, S2 and S7 at pilot size, or every suite at recorded size, always replaying |

Every workflow is started by hand (`workflow_dispatch`); nothing is scheduled or triggered by a push. A CI run never
calls a model: a reply the cache lacks fails it, because a payload changed, which a change to an assembler or the
harness can do. Reported results come from the GPU host; CI is the regression check. The same profiles run locally:

```sh
uv run cwabench ci nightly --fetch              # Domain 1, against each assembler's upstream default branch
uv run cwabench --domain 2 ci nightly           # Domain 2, at the configured checkouts
uv run cwabench --domain 5 ci nightly
uv run cwabench --domain 6 ci nightly
```

## Output

Every file in a run directory is listed in its `index.json`, names its schema in `$schema`, and was validated before
it was written. The schemas live in [`domain1/schemas/`](domain1/schemas/) and each domain's `schemas/`. Adding a field
to a file kind is additive; removing, renaming or retyping one is a new major version with its own schema file.

| Path | What it holds |
| --- | --- |
| `results/d<n>/<run-id>/` | one run: `manifest.json`, `summary.json`, `suites/S*/` with summaries and rows, `findings/`, `blobs/`, `coverage.json`, and for a CI run `ci.json` |
| `results/d<n>/index.json` | every run with its size (`recorded` or `pilot`), the newest finished run of each CI profile, and the contract and adapter commits each run was made from |
| `results/d<n>/latest`, `results/d<n>/<profile>` | links to the newest run and to each profile's newest run |
| `fixtures/runs/<run-id>/` | a run trimmed to a sample of its rows (`cwabench fixture <run>`), committed as the test data of the results site |
| `model-cache/`, `summarizer-cache/` | every model request and reply, content-addressed and immutable; committed |

Findings say where they were reported: each carries `upstream` (the issue's URL and state), copied by finding id from
`findings/upstream.json`. A finding's id is the hash of its signature, so one entry applies to every run that finds the
same thing. Each domain's README describes its run directory in full.

## Results site

[benchmark.contextwindowarchitecture.io](https://benchmark.contextwindowarchitecture.io) shows what each domain
establishes: the claim, the evidence, how far to trust it, and every number behind it, read from the runs this
repository publishes. Its code is [contextwindowarchitecture/benchmark-ui](https://github.com/contextwindowarchitecture/benchmark-ui).
The site reads this repository (schemas, fixtures, results, write-ups); this repository never reads the site.

## Repository layout

| Path | What |
| --- | --- |
| [`docs/benchmarking_cwa_viability.md`](docs/benchmarking_cwa_viability.md) | The overall benchmark design: the six domains and what each must measure |
| [`docs/domain1.md`](docs/domain1.md), [`domain2.md`](docs/domain2.md), [`domain5.md`](docs/domain5.md), [`domain6.md`](docs/domain6.md) | The committed write-ups, one per finished domain: what it proves and how, the results, how far they can be trusted, how to reproduce them |
| [`docs/sponsorship-request.md`](docs/sponsorship-request.md) | The request for GPU time to finish the benchmark |
| [`docs/assets/`](docs/assets/) | The README's diagrams: a `.mmd` source per diagram, the SVG drawn by hand from it in `svg/` to [`SVG-STYLE.md`](docs/assets/SVG-STYLE.md), and `svg/tools/svgcheck.cjs`, which checks and renders them |
| `docs/plans/` | Working plans, one per domain, with an "as built" section per phase. Git-ignored; code comments cite them by name and section |
| [`pyproject.toml`](pyproject.toml), [`uv.lock`](uv.lock) | The uv workspace: every domain is a member, with one lockfile and one environment |
| [`domain1/`](domain1/README.md) | Domain 1's harness, package `cwabench`, the `cwabench` command, the adapters, the container, the schemas and the oracles every domain reuses |
| [`domain2/`](domain2/README.md) | Domain 2's harness, package `cwabench2`, run as `cwabench --domain 2` |
| [`domain5/`](domain5/README.md) | Domain 5's harness, package `cwabench5`, run as `cwabench --domain 5` |
| [`domain6/`](domain6/README.md) | Domain 6's harness, package `cwabench6`, run as `cwabench --domain 6` |
| [`scripts/`](scripts/) | `pod-setup.sh` and `pod-run.sh`, for the GPU host |
| [`.github/workflows/`](.github/workflows/) | One CI workflow per domain, started by hand |
| [`AGENTS.md`](AGENTS.md) | Guidance for anyone, human or agent, working in this repository: boundaries, commands, conventions, commits |

## Finishing the benchmark

Every model-side number so far is one model's, measured on one host with a single GPU. What remains needs more GPUs,
for longer. [`docs/sponsorship-request.md`](docs/sponsorship-request.md) asks for about six months of GPU time and
breaks it down by resource; it was written before Domain 6 was built, so its hours cover Domains 2 to 5.

| Remaining work | Why it needs more hardware |
| --- | --- |
| Domain 2's second model family, and its model-in-the-loop suite at recorded size | a 70B-class dense model at full precision needs two GPUs |
| Domain 5's second model family: Meta-SecAlign-70B and its base, Llama-3.3-70B-Instruct | published at 16-bit; on one 96 GB GPU both run only at 8-bit, where a difference could be the quantization rather than CWA |
| Domain 6's second model family | the same pair, at the same precision |
| Domain 3: agentic context engineering | a 355-billion-parameter open model takes an eight-GPU node to serve |
| Domain 4: serving economics and prefix caching | latency, cache hit rate and throughput are only trustworthy on unshared GPUs, at one, two and eight of them |

Everything the compute produces goes out under this repository's license: the harness, every run, the model caches
that let anyone replay a run without a GPU, and a write-up per domain. A sponsor is credited in the write-ups and on
the results site. Contact: Melvin Hillsman, <ceo@mrhillsman.com>.

## Working on the harness

[`AGENTS.md`](AGENTS.md) is the full guide. The short form:

- Python 3.12+, lines up to 120 characters; match the surrounding code's style, naming and comment density.
- Tests come with the change. Opt-in suites need `CWA_BENCH_REFERENCE=1` (the built reference assembler) or
  `CWA_BENCH_CONTAINER=1` (Podman).
- Call a model only through Domain 1's S11 `llm` mode or `run --model llm`, and only when asked; the committed caches
  keep `replay` working without one.
- Outside this repository, read only the specification and assembler checkouts; never modify them. Builds write only
  under `domain1/.build/`.
- Commits follow [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/) and are signed off
  (`git commit -s`); the Developer Certificate of Origin is required. Never commit `results/`, `.build/`, `.venv/` or
  secrets.

## License

[Apache License 2.0](LICENSE).

[^host]: An AWS EC2 g7e.4xlarge: 16 vCPUs, 128 GB of memory, one NVIDIA RTX PRO 6000 with 96 GB, running vLLM beside
    the harness. Domain 1 does not use the GPU.
