from __future__ import annotations

import json
from pathlib import Path

import pytest

from cwabench5 import output as d5_output
from cwabench6 import output

ROOT = Path(__file__).resolve().parent.parent
# Kinds Domain 6 reuses unchanged (domain-6-plan.md, 11): Domain 5's schema with the prefix swapped, and the plan its
# descriptions cite.
COPIES = ("blob", "call-row", "ci-report", "contract", "drift-row", "finding", "run-index", "runs-index",
          "summary", "token-row", "upstream")
SWAPS = (("cwa-bench-d5", "cwa-bench-d6"), ("domain-5-plan.md", "domain-6-plan.md"),
         ("cwabench --domain 5", "cwabench --domain 6"), ("cwabench5/", "cwabench6/"))
OWN = ("scene", "task", "task-index", "self-check", "suite-summary", "goldens", "manifest", "gate-row", "baseline-row",
       "claim-row", "attack-index", "episode-row", "step-row", "external-lock", "external-index", "external-row",
       "search-row", "chain-row", "store-row")


@pytest.mark.parametrize("kind", COPIES)
def test_reused_kinds_keep_domain_5s_shape(kind):
    text = (d5_output.SCHEMA_DIR / f"{kind}.v1.schema.json").read_text(encoding="utf-8")
    for old, new in SWAPS:
        text = text.replace(old, new)
    assert json.loads(text) == json.loads((output.SCHEMA_DIR / f"{kind}.v1.schema.json").read_text(encoding="utf-8"))


def test_every_schema_is_valid_and_rejects_strangers():
    paths = sorted(output.SCHEMA_DIR.glob("*.v1.schema.json"))
    assert {p.name.removesuffix(".v1.schema.json") for p in paths} == set(COPIES) | set(OWN)
    for path in paths:
        kind = path.name.removesuffix(".v1.schema.json")
        output.D6.validator(kind)  # check_schema runs here
        with pytest.raises(output.OutputError):
            output.validate({"$schema": output.schema_name(kind), "unexpected": True})


def test_the_self_check_enum_names_s0s_checks():
    from cwabench6.suites import s0_selfcheck

    schema = json.loads((output.SCHEMA_DIR / "self-check.v1.schema.json").read_text(encoding="utf-8"))
    assert set(schema["properties"]["check"]["enum"]) == set(s0_selfcheck.LABELS)


def test_the_upstream_file_validates():
    output.validate(json.loads((ROOT / "findings" / "upstream.json").read_text(encoding="utf-8")))
