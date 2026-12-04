"""Domain 6's documents (domain-6-plan.md, 11): Domain 1's conventions under the prefix cwa-bench-d6.

Every document carries "$schema": "cwa-bench-d6/<kind>/v1" and is validated against schemas/<kind>.v1.schema.json
before it is written, with Domain 1's writer (cwabench.output), which reads the prefix. Kinds Domain 6 reuses keep
Domain 5's shapes; tests/test_schemas.py holds the copies to Domain 5's, prefix aside.
"""
from __future__ import annotations

from pathlib import Path

from cwabench.output import Domain, OutputError, dumps, register, validate, write_json, write_jsonl

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"
D6 = register(Domain("cwa-bench-d6", SCHEMA_DIR, size_from=("task-index",)))

__all__ = ["D6", "SCHEMA_DIR", "OutputError", "dumps", "schema_name", "validate", "write_json", "write_jsonl"]


def schema_name(kind: str, version: int = 1) -> str:
    return D6.schema_name(kind, version)
