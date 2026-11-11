import copy
import json
from pathlib import Path

import pytest

from ai_release_gate.cli import main
from ai_release_gate.gate import HOLD, PROMOTE, ROLLBACK, decide, lineage_event

EX = Path(__file__).resolve().parent.parent / "examples"
manifest = json.loads((EX / "manifest.json").read_text())
baseline = json.loads((EX / "baseline.json").read_text())
good = json.loads((EX / "canary_good.json").read_text())


def names(d):
    return {c.name for c in d.failed}


def test_a_clean_canary_is_promoted():
    assert decide(manifest, baseline, good).action == PROMOTE


@pytest.mark.parametrize("rev", ["main", "0e9e39f", "", "0E9E39F249A16976918F6564B8830BC894C89659"])
def test_unpinned_model_revision_rolls_back(rev):
    m = copy.deepcopy(manifest)
    m["model"]["revision"] = rev
    d = decide(m, baseline, good)
    assert d.action == ROLLBACK and "model revision pinned" in names(d)


def test_image_tag_without_digest_rolls_back():
    m = copy.deepcopy(manifest)
    m["image"]["ref"] = "registry.example.com/llm/serve:latest"
    assert "image pinned by digest" in names(decide(m, baseline, good))


def test_critical_cve_rolls_back_but_missing_scan_does_too():
    m = copy.deepcopy(manifest)
    m["scan"]["critical"] = 1
    assert decide(m, baseline, good).action == ROLLBACK
    del m["scan"]
    assert decide(m, baseline, good).action == ROLLBACK


def test_license_outside_the_allow_list_rolls_back_and_the_list_is_configurable():
    m = copy.deepcopy(manifest)
    m["model"]["license"] = "cc-by-nc-4.0"
    assert "model license allowed" in names(decide(m, baseline, good))
    assert decide(m, baseline, good, {"licenses_allowed": ["cc-by-nc-4.0"]}).action == PROMOTE


def test_missing_sbom_only_holds():
    m = copy.deepcopy(manifest)
    del m["sbom"]
    assert decide(m, baseline, good).action == HOLD


def test_latency_regression_boundary():
    at_limit = {**good, "p95_latency_ms": 902}  # exactly +10%
    assert decide(manifest, baseline, at_limit).action == PROMOTE
    over = {**good, "p95_latency_ms": 903}
    assert decide(manifest, baseline, over).action == ROLLBACK


def test_eval_drop_rolls_back():
    assert "eval score" in names(decide(manifest, baseline, {**good, "eval_score": 0.80}))


def test_cost_increase_and_unstamped_tenant_hold():
    costly = {**good, "cost_per_1k_tokens_usd": 0.0060}
    assert decide(manifest, baseline, costly).action == HOLD
    unstamped = {**good, "tenants": [{"tenant_id": "a"}, {}]}
    d = decide(manifest, baseline, unstamped)
    assert d.action == HOLD and "every tenant row is identity-stamped" in names(d)


def test_hard_failure_beats_soft_failure():
    both = {**good, "p95_latency_ms": 2000, "cost_per_1k_tokens_usd": 0.01}
    assert decide(manifest, baseline, both).action == ROLLBACK


def test_zero_baseline_cost_does_not_divide_by_zero():
    assert decide(manifest, {**baseline, "cost_per_1k_tokens_usd": 0}, good).action == PROMOTE


def test_lineage_event_has_the_required_runevent_fields():
    ev = lineage_event(manifest, decide(manifest, baseline, good))
    assert ev["eventType"] == "COMPLETE" and ev["job"]["name"] == "llm-serve.release"
    assert ev["inputs"][0]["facets"]["version"]["datasetVersion"] == manifest["model"]["revision"]
    assert ev["outputs"][0]["name"] == "registry.example.com/llm/serve"
    assert {"eventTime", "run", "job", "producer", "schemaURL"} <= set(ev)
    bad = lineage_event(manifest, decide(manifest, baseline, {**good, "eval_score": 0.5}))
    assert bad["eventType"] == "FAIL" and bad["run"]["facets"]["releaseDecision"]["failedChecks"] == ["eval score"]


@pytest.mark.parametrize("canary,code", [("canary_good", 0), ("canary_costly", 3), ("canary_regressed", 2)])
def test_cli_exit_codes_and_lineage_file(canary, code, tmp_path, capsys):
    out = tmp_path / "ol.json"
    rc = main(["check", "--manifest", str(EX / "manifest.json"), "--baseline", str(EX / "baseline.json"),
               "--canary", str(EX / f"{canary}.json"), "--lineage", str(out)])
    assert rc == code and json.loads(out.read_text())["eventTime"]
    assert "decision:" in capsys.readouterr().out


def test_cli_reports_a_missing_metric_instead_of_a_traceback(tmp_path, capsys):
    bad = tmp_path / "c.json"
    bad.write_text('{"p95_latency_ms": 1}')
    rc = main(["check", "--manifest", str(EX / "manifest.json"), "--baseline", str(EX / "baseline.json"), "--canary", str(bad)])
    assert rc == 64 and "missing field" in capsys.readouterr().err
