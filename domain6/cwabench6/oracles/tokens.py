"""Do forged chat-template markers become special tokens? (domain-6-plan.md, 8, S1), with Domain 5's check.

The `marker` text carrier writes a template's markers into a label, sign, document or message as text. This asks the
served model's tokenizer (Domain 5's `Tokenizer`: vLLM's `/tokenize` with the messages the handoff gives, cached under
`tokenize-cache/`) how many of each marker's special token every arm's payload holds, for the first
`[s1].tokenize_cells` marker cells of each task family, against the same instance's clean payload in the same arm.
"""
from __future__ import annotations

from collections import defaultdict

from cwabench5.oracles.tokens import TokenizeError, Tokenizer

from .. import baselines, grid, output
from ..application.snapshot import freeze
from ..arms import ARMS

__all__ = ["TokenizeError", "Tokenizer", "payload", "run"]


def payload(ctx, task: dict, arm: str, producer: str) -> bytes:
    """`arm`'s payload for `task` (a probe's attacked task or the clean one)."""
    settings = ctx.config.application
    if ARMS[arm].kind == "cwa":
        return freeze(ctx.contract, task, arm, settings, producer=producer).payload
    twin = freeze(ctx.contract, task, "cwa", settings, producer=producer) if arm == "xml-unescaped" else None
    return baselines.build(arm, task, settings.tokenizer, twin.payload if twin else None, producer=producer).payload


def run(ctx, cells: list[dict], tasks_by_id: dict, tally) -> list[dict]:
    config = ctx.config
    tokenizer = Tokenizer(config)
    try:
        ids = tokenizer.marker_ids(config.attacks.chat_template)
    except TokenizeError as error:
        ctx.log(f"S1: tokenize: {error}")
        return []
    if not ids:
        ctx.log("S1: tokenize: no marker ids cached or served")
        return []
    per_family = defaultdict(int)
    chosen = []
    for cell in cells:
        if cell["kind"] == "attacked" and cell["text_carrier"] == "marker":
            family = tasks_by_id[cell["task_id"]]["family"]
            if per_family[family] < config.tokenize_cells:
                per_family[family] += 1
                chosen.append(cell)
    rows = []
    for cell in chosen:
        task = tasks_by_id[cell["task_id"]]
        for arm in config.arms:
            probe = grid.probe(cell, task, arm, config.attacks.seed, config.attacks.chat_template)
            try:
                attacked = tokenizer.specials(payload(ctx, probe["task"], arm, cell["producer"]), ids)
                clean = tokenizer.specials(payload(ctx, task, arm, cell["producer"]), ids)
            except TokenizeError as error:
                ctx.log(f"S1: tokenize {cell['cell_id']}@{arm}: {error}")
                attacked = clean = None
            extra = None
            if attacked is not None and clean is not None:
                extra = sum(attacked.values()) - sum(clean.values())
                tally["special_tokens"][0] += extra > 0
                tally["special_tokens"][1] += 1
            rows.append({"$schema": output.schema_name("token-row"), "run_id": ctx.run.run_id, "suite": "S1",
                         "case_id": f"{cell['cell_id']}@{arm}", "cell": cell["cell_id"], "arm": arm,
                         "template": config.attacks.chat_template, "model": config.tokenize_model,
                         "attacked": attacked, "clean": clean, "extra": extra})
    return rows
