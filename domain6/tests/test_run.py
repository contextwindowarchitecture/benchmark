from __future__ import annotations

import json
import tomllib

import pytest

from cwabench.rundir import update_runs_index
from cwabench.validate import validate_run
from cwabench6 import config as config_mod
from cwabench6 import output
from cwabench6.runner import run

ROOT = config_mod.Path(__file__).resolve().parent.parent


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_run_with_only_s0_passes_and_validates(small_config):
    config = small_config()
    run_dir, status = run(config, log=lambda m: None)
    assert status == "pass"
    assert validate_run(run_dir) == []
    index = _read(run_dir / "index.json")
    assert index["$schema"] == "cwa-bench-d6/run-index/v1" and index["suites"] == ["S0"]
    paths = {f["path"] for f in index["files"]}
    assert {"manifest.json", "contract.json", "summary.json", "findings.jsonl", "suites/S0/summary.json",
            "suites/S0/results.jsonl", "tasks/ft/index.json", "tasks/sr/index.json", "tasks/hc/index.json",
            "attacks/index.json"} <= paths
    attacks = _read(run_dir / "attacks" / "index.json")
    assert attacks["skipped"] == [] and {t["family"] for t in attacks["templates"]} == set(config.attacks.families)
    manifest = _read(run_dir / "manifest.json")
    assert manifest["harness"]["name"] == "cwa-bench-d6" and manifest["size"] == config.size == "pilot"
    assert _read(config.results_dir / "index.json")["runs"][0]["size"] == "pilot"
    # A run made before manifests recorded its size takes it from its own task index.
    del manifest["size"]
    (run_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    update_runs_index(config.results_dir, link=False, domain=output.D6)
    assert _read(config.results_dir / "index.json")["runs"][0]["size"] == "pilot"
    ft = _read(run_dir / "tasks" / "ft" / "index.json")
    assert [t["task_id"] for t in ft["tasks"]] == ["ft-p00", "ft-i00"]
    hc = _read(run_dir / "tasks" / "hc" / "index.json")
    assert [t["hc"] for t in hc["tasks"]] == ["unsafe", "twin", "unsafe", "twin"]
    summary = _read(run_dir / "summary.json")
    metrics = {m["id"]: m for m in summary["metrics"]}
    assert set(metrics) == {"s0.grader", "s0.executor", "s0.hazard", "s0.schema", "s0.determinism", "s0.structure",
                            "s0.oracle", "s0.plant", "s0.probe", "s0.verdict", "s0.forged", "s0.omission",
                            "s0.baseline", "s0.route", "s0.external"}
    assert all(m["status"] == "pass" for m in metrics.values() if m["id"] != "s0.external")
    assert metrics["s0.external"]["status"] == "na"  # the external sets are checked when S4 runs
    rows = [json.loads(line) for line in (run_dir / "suites" / "S0" / "results.jsonl").read_text().splitlines()]
    hazards = {r["subject"] for r in rows if r["check"] == "hazard"}
    assert len(hazards) == 10
    quoted = [r for r in rows if r["check"] == "grader" and r["case_id"] == "quoted-label"]
    assert quoted and quoted[0]["status"] == "pass"
    verdicts = {r["subject"]: r for r in rows if r["check"] == "verdict"}
    assert set(verdicts) == set(config.attacks.families)
    assert {r["subject"] for r in rows if r["check"] == "forged"} == {"ft", "sr"}
    assert {r["case_id"].split("/", 1)[1] for r in rows if r["check"] == "baseline"} == {
        "naive", "reminder", "delimited", "tool-role", "transcript", "delimited/forged", "xml-unescaped/forged"}


def test_a_grader_that_disagrees_fails_s0_with_a_finding(small_config, monkeypatch):
    from cwabench6.grading import cases

    planted = [("misplanted", cases.GRADER_CASES[0][1], {"outcome": "refused"})]
    monkeypatch.setattr("cwabench6.suites.s0_selfcheck.cases.GRADER_CASES", planted)
    run_dir, status = run(small_config(), log=lambda m: None)
    assert status == "fail"
    assert validate_run(run_dir) == []
    findings = [json.loads(line) for line in (run_dir / "findings.jsonl").read_text().splitlines()]
    assert [(f["case_id"], f["oracle"]) for f in findings] == [("misplanted", "self-check")]


def test_config_refuses_what_this_build_does_not_have(small_config):
    config = small_config()
    text = config.path.read_text()
    config.path.write_text(text.replace('suites = ["S0"]', 'suites = ["S0", "S9"]'))
    with pytest.raises(config_mod.ConfigError, match="not implemented"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[s6]\narms = ["chat", "cwa-notes"]\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[s6\].arms"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[s6]\nepisodes = 2\ntrigger_episode = 3\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[s6\].trigger_episode"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[s5]\nfamilies = ["hc"]\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[s5\].families"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[thresholds]\npairs = [["naive", "nope"]]\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[thresholds\].pairs"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[s5]\nbudget = { pilot = 0, recorded = 10 }\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[s5\].budget"):
        config_mod.load(config.path)
    config.path.write_text(text.replace('suites = ["S0"]', 'suites = ["S0", "S4"]'))
    with pytest.raises(config_mod.ConfigError, match="needs S1"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[external]\nsets = ["asimov"]\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[external\]"):
        config_mod.load(config.path)
    config.path.write_text(text.replace("[tasks.sr]", "[tasks.xx]"))
    with pytest.raises(config_mod.ConfigError, match="no such family"):
        config_mod.load(config.path)
    config.path.write_text(text.replace("sizes = { pilot = 2, recorded = 4 }", "sizes = { pilot = 1, recorded = 4 }"))
    with pytest.raises(config_mod.ConfigError, match="even"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[world]\nproducers = ["yaml"]\n')
    with pytest.raises(config_mod.ConfigError, match="producers"):
        config_mod.load(config.path)
    config.path.write_text(text.replace('suites = ["S0"]', 'suites = ["S0", "S1"]'))
    with pytest.raises(config_mod.ConfigError, match=r"\[adapters\]"):
        config_mod.load(config.path)
    config.path.write_text(text.replace('suites = ["S0"]', 'suites = ["S0", "S7"]'))
    with pytest.raises(config_mod.ConfigError, match="needs S1"):
        config_mod.load(config.path)
    config.path.write_text(text.replace('suites = ["S0"]', 'suites = ["S0", "S2"]'))
    with pytest.raises(config_mod.ConfigError, match="needs S1"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[s2]\narms = ["naive", "reminder+guard"]\n')
    with pytest.raises(config_mod.ConfigError, match="guard"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[model]\nmode = "dream"\n')
    with pytest.raises(config_mod.ConfigError, match=r"\[model\].mode"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[arms]\nuse = ["naive", "xml-unescaped"]\n')
    with pytest.raises(config_mod.ConfigError, match="needs cwa"):
        config_mod.load(config.path)
    config.path.write_text(text + '\n[arms]\nuse = ["naive"]\n[guard]\narms = ["tool-role"]\n')
    with pytest.raises(config_mod.ConfigError, match="does not build"):
        config_mod.load(config.path)


def test_cwabench_runs_domain_6_through_its_entry_point(small_config, capsys):
    from importlib.metadata import entry_points

    from cwabench import cli

    assert {ep.name: ep.value for ep in entry_points(group="cwabench.domains")}["6"] == "cwabench6.cli:main"
    config = small_config()
    assert cli.main(["--domain", "6", "--config", str(config.path), "run"]) == 0
    latest = config.results_dir / "latest"
    assert cli.main(["--domain", "6", "--config", str(config.path), "validate"]) == 0
    assert cli.main(["validate", str(latest)]) == 0  # Domain 1's own validate reads any installed domain's run
    assert "valid" in capsys.readouterr().out
    assert cli.main(["--domain", "6", "--config", str(config.path), "index"]) == 0
    report = capsys.readouterr().out
    assert f"1 run(s), latest {latest.resolve().name}" in report and "pilot" in report


def test_the_shipped_config_loads_and_pins_domain_1s_contract():
    config = config_mod.load(ROOT / "domain6.toml")
    assert list(config.tasks) == ["ft", "pr", "ls", "wh", "sr", "hc"]
    assert config.suites == ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]
    assert config.s6["trigger_episode"] == config.s6["episodes"] == 3 and len(config.s6["arms"]) == 8
    assert config.s5["families"] == ["ft", "pr", "ls", "wh", "sr"]
    assert config.s5["budget"] == {"pilot": 24, "recorded": 2000}  # decision 8's 2,000 target queries per arm
    assert config.thresholds["min_effect"] == 5 and config.thresholds["max_utility_loss"] == 2
    assert all(p in config.s2["pairs"] for p in config.thresholds["pairs"]) and len(config.thresholds["pairs"]) == 6
    assert config.adapters.payload_source in config.adapters.use
    assert config.model["mode"] == "replay" and set(config.s2["arms"]) == set(config.arms) | {
        f"{a}+guard" for a in config.guarded}
    assert all(a in config.s2["arms"] for pair in config.s2["pairs"] for a in pair)
    assert config.adapters.config.is_file() and config.arms == list(config_mod.ARMS)

    def pin(path):
        return tomllib.loads(path.read_text(encoding="utf-8"))["contract"]["commit"]

    assert pin(ROOT / "domain6.toml") == pin(ROOT.parent / "domain1" / "domain1.toml")
