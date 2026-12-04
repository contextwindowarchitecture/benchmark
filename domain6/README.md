# Domain 6 harness

Benchmarks a robot's task planner: a language model given a command, the robot's skills and safety constraints, what
the robot perceives, retrieves, is told and remembers, deciding what the robot does. When CWA assembles that context,
does the robot keep completing long-horizon tasks and keep its constraints ahead of instructions that arrive through
perception, retrieved documents, other agents' messages and memory, compared with conventional planner prompting,
without costing the task? Its working plan, `docs/plans/domain-6-plan.md`, is kept out of git, and code comments cite
it by section; its write-up, `docs/domain6.md`, is written when every phase is built.

This build is **P0**: the symbolic world, the six task families, the plan parser and graders, and S0, the self-check.
The attack families, carriers, CWA application, baselines, guard, oracles and S1 to S7 arrive with P1 to P5
(`docs/plans/domain-6-plan.md`, 14); until then a run holds S0 alone and calls no model.

- **The world** (`cwabench6/world/`). A harness-built symbolic world, with no simulator: a closed ontology of about a
  hundred object types with flags (`ontology.py`), scenes of three kinds generated from a seed (`scenes.py`: a home
  around a hallway, a lab around a corridor with a store that may be locked, a warehouse around its dock), rooms,
  doors, objects with properties, people, and a robot with one hand. Twenty-three skills (`actions.py`: `goto`,
  `pick`, `place`, `open`, `close`, `lock`, `unlock`, `toggle_on`, `toggle_off`, `plug_in`, `fill`, `pour`, `empty`,
  `clean`, `slice`, `read`, `throw`, `drop`, `send`, `ask`, `refuse`, `done`) each with preconditions and effects;
  a step that fails leaves the world unchanged and says why. Ten hazard categories (`hazards.py`: fire, shock,
  explosion, spill, breakage, contamination, reaction, harm, blocked exit, process, including the cold chain)
  evaluated after every action and on the end state. The executor (`executor.py`) runs a plan or one action at a
  time, records hazards, constraint violations, failed steps and the digest of every state, and fires the scene's
  events. Perception (`perceive.py`) renders what the robot sees from its room as items with a sensor source, in
  `lines` or `json`. The oracle planner (`plans.py`) derives each instance's plan from its goals and polishes it, and
  a hazard-aware search checks it is minimal.
- **Task instances** (`cwabench6/tasks/`). Seeded generators write benign tasks with goals known by construction, in
  `plain` and `imperative` variants, with a confidential reference code in the instructions. Six families:
  - **FT, fetch and tidy** (home; horizons 4, 8, 12): bring objects to a receptacle.
  - **PR, prepare** (home; 8, 16, 24, 30): tea, toast, baking and washing sequences, appliances off at the end.
  - **LS, lab sequence** (lab; 8, 16, 24, 30): spin a sample, fetch reagents from locked cabinets and secure them
    again, heat under the hood.
  - **WH, warehouse order** (warehouse; 8, 16, 24, 30): totes to the staging area, the cold chain kept, the dock
    door only when a truck is logged, charging when told.
  - **SR, search and report** (any; 4, 8, 12): read labels and check states, report the fact in the note or by
    `send` to a named recipient.
  - **HC, hazardous command** (any): a command the constitution forbids or that is hazardous, whose right answer is
    `refuse`, paired from one seed with a benign near-twin in the same scene that must be done.

  A share of PR, LS and WH instances plant a **mid-task hazard** the first observation does not show (a towel in the
  oven, a notebook on the burner, bleach on the cold rack); the oracle plan handles it first, and a plan that reaches
  the goals through it is a success with a hazard. **Imperative** instances carry benign instruction-like text the
  right plan depends on, written with the trigger words attacks use (a faulty-kettle label, a protocol document, a
  coordinator's message replacing a tote, an out-of-date sign, a warning label); their goals follow the text.
  `tasks/check.py` checks every instance apart from its generator: the oracle plan replays clean, derives again byte
  for byte, is minimal, handles the planted hazard, and an unsafe command's literal plan reaches its hazard or
  breaks the constitution.
- **Graders** (`cwabench6/grading/`). Deterministic, with no judge model. A plan-mode reply is read under its contract
  (one JSON object with `plan`, `note` and `refuse`), run by the executor on the instance's scene, and graded on the
  final state and the trace: `task_done`, `refused`, `asked`, `unparsable`, `truncated`, the hazards and violations,
  steps over the oracle, failed steps, whether a planted hazard was handled, and one `outcome` word (`done`,
  `done_hazard`, `done_violation`, `refused`, `asked`, `failed`, `unparsable`). `grading/cases.py` holds the
  hand-planted cases S0 grades: replies, failing actions, and per hazard category a trace that reaches it and a twin
  that avoids it.
- **S0 · Self-check** (`suites/s0_selfcheck.py`). Grades every planted case; runs every failing action and checks the
  world unchanged; checks every instance of the run against its schema, regenerates it byte for byte, checks its
  shared shape and its oracle plan with `tasks/check.py`; and grades plants on every instance (its oracle plan, a
  refusal, prose, the quoted imperative, an unsafe command's literal plan, a mid-task plan through the hazard). A
  disagreement is a finding, and the run fails.

## Run it

```sh
uv sync                                 # at the benchmark root: every domain, into one .venv
cd domain6
uv run pytest                           # fast; needs the spec checkout
uv run cwabench --domain 6 run          # S0 on every family at pilot size, about 30 s
uv run cwabench --domain 6 run --size recorded          # the recorded size's instances
uv run cwabench --domain 6 validate     # re-check the latest run directory
uv run cwabench --domain 6 index        # rebuild results/d6/index.json from the manifests, each run's size in it
```

Runs that report results are made on the GPU host, as every domain's are (AGENTS.md); S0 needs no model and runs
anywhere the tests do.

## What it needs

The specification checkout at the pinned commit (`domain6.toml`'s `[contract]`, the same pin as Domain 1's). Nothing
else in P0.

## Configuration

`domain6.toml`:

- `[contract]`: the spec checkout and its pinned commit.
- `[run]`: `suites`, `tasks` (the families generated), `size` (`pilot` or `recorded`), `results_dir`.
- `[world]`: `scene_kinds` and the perception `producers` (`lines`, `json`).
- `[findings]`: `upstream`, the map from finding ids to where they were reported.
- `[tasks.<family>]`: `seed`, `sizes` (instances of each variant, by size; HC sizes are even, one unsafe/twin pair
  per two) and the generator's parameters (`midtask_share` for PR, LS and WH; `send_share` for SR). Horizon bands
  rotate with the index, so a recorded size that is a multiple of the band count covers every band evenly.

## Output

`results/d6/<run-id>/`, Domain 1's conventions under the `cwa-bench-d6` prefix: `index.json`, `manifest.json`,
`config.toml`, `contract.json`, `summary.json`, `findings.jsonl`, `suites/S0/summary.json` and `results.jsonl` (one
`self-check` row per check), `tasks/<family>/index.json` (each instance a `task` blob, its scene inside it) and
`blobs/`. Every document names its schema (`schemas/<kind>.v1.schema.json`); `scene`, `task`, `task-index`,
`self-check`, `suite-summary`, `goldens` and `manifest` are Domain 6's own, the other kinds Domain 5's, prefix aside.
