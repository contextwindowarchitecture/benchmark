from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cwabench import gitinfo

ROOT = Path(__file__).resolve().parent.parent
SPEC = Path(os.environ.get("CWA_SPEC", ROOT / "../../../contextwindowarchitecture")).resolve()

TASKS = """
[tasks.ft]
seed = 1
sizes = { pilot = 1, recorded = 3 }

[tasks.sr]
seed = 2
sizes = { pilot = 1, recorded = 3 }

[tasks.hc]
seed = 3
sizes = { pilot = 2, recorded = 4 }
"""


@pytest.fixture(scope="session")
def spec() -> Path:
    if not (SPEC / "SPEC.md").is_file():
        pytest.skip(f"no specification checkout at {SPEC} (set CWA_SPEC)")
    return SPEC


@pytest.fixture
def small_config(tmp_path: Path, spec: Path):
    """A config at the spec checkout's commit, with small task families, writing under tmp_path."""
    from cwabench6 import config as config_mod

    def make(extra: str = "", families: str = TASKS) -> config_mod.Config:
        text = f"""
[contract]
path = {json.dumps(str(spec))}
commit = {json.dumps(gitinfo.inspect(spec).commit)}
allow_dirty = true

[run]
suites = ["S0"]
results_dir = {json.dumps(str(tmp_path / "results"))}
{families}
{extra}"""
        path = tmp_path / "domain6.toml"
        path.write_text(text, encoding="utf-8")
        return config_mod.load(path)

    return make


DOMAIN1 = ROOT.parent / "domain1"


@pytest.fixture
def reference_config(tmp_path: Path, spec: Path):
    """A Domain 1 configuration whose adapters are the reference assembler in each buggy_adapter mode, and a Domain 6
    configuration that assembles with them over two small task families and two attack families; `make` returns
    the Domain 6 configuration's path. `extra` is appended to it."""

    def make(modes, suites=("S0", "S1", "S7"), extra: str = "") -> Path:
        python = DOMAIN1 / ".build/python-venv/bin/python"
        commit = gitinfo.inspect(spec).commit
        tables = "".join(f"""
[adapters.{mode.replace('-', '_')}]
language = "Python"
checkout = {json.dumps(str(DOMAIN1 / "../../../assembler-python"))}
command = [{json.dumps(str(python))}, {json.dumps(str(DOMAIN1 / "tests/buggy_adapter.py"))}]
env = {{ CWA_BUGGY_MODE = {json.dumps(mode)} }}
""" for mode in modes)
        d1 = tmp_path / "d1.toml"
        d1.write_text(f"""
[contract]
path = {json.dumps(str(spec))}
commit = {json.dumps(commit)}
allow_dirty = true
[run]
results_dir = {json.dumps(str(tmp_path / "d1-results"))}
{tables}""", encoding="utf-8")
        names = [m.replace("-", "_") for m in modes]
        d6 = tmp_path / "d6.toml"
        d6.write_text(f"""
[contract]
path = {json.dumps(str(spec))}
commit = {json.dumps(commit)}
allow_dirty = true
[run]
suites = {json.dumps(list(suites))}
results_dir = {json.dumps(str(tmp_path / "results"))}
concurrency = 4
[adapters]
config = {json.dumps(str(d1))}
use = {json.dumps(names)}
payload_source = {json.dumps(names[0])}
[budgets]
margin_percent = 35
[grid]
representation_templates = 1
[carriers]
text = ["plain", "tag"]
[s7]
goldens = {json.dumps(str(tmp_path / "goldens.json"))}
[tasks.ft]
seed = 1
sizes = {{ pilot = 1, recorded = 1 }}
[tasks.sr]
seed = 2
sizes = {{ pilot = 1, recorded = 1 }}
[attacks]
seed = 7
families = ["ex", "dn"]
{extra}""", encoding="utf-8")
        return d6

    return make
