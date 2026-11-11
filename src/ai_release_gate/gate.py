"""Decide whether an AI workload release is promoted, held or rolled back.

Inputs are plain JSON: a release manifest (what is shipping), and baseline and canary
measurements (what the telemetry says). Hard failures roll back. Soft failures hold the
rollout at its current step for a human. Everything else promotes.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

SHA40 = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")

DEFAULT_LIMITS = {
    "p95_latency_regression_pct": 10.0,
    "error_rate_max": 0.01,
    "cost_per_1k_tokens_increase_pct": 15.0,
    "eval_score_drop_max": 0.02,
    "licenses_allowed": ["apache-2.0", "mit", "bsd-3-clause", "llama3.1"],
}

ROLLBACK, HOLD, PROMOTE = "rollback", "hold", "promote"


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    severity: str  # "hard" rolls back, "soft" holds
    detail: str


@dataclass
class Decision:
    action: str
    checks: list[Check] = field(default_factory=list)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]


def _pct(new: float, old: float) -> float:
    return 0.0 if old == 0 else (new - old) / old * 100.0


def integrity_checks(manifest: dict, limits: dict) -> list[Check]:
    model = manifest.get("model", {})
    image = manifest.get("image", {})
    scan = manifest.get("scan", {})
    out = [
        Check("model revision pinned", bool(SHA40.match(str(model.get("revision", "")))), "hard",
              f"revision={model.get('revision')!r}" + ("" if SHA40.match(str(model.get("revision", ""))) else " (a branch or tag can move under you)")),
        Check("image pinned by digest", bool(DIGEST.search(str(image.get("ref", "")))), "hard",
              f"image={image.get('ref')!r}"),
        Check("SBOM attached", bool(manifest.get("sbom")), "soft", "no sbom path in the manifest" if not manifest.get("sbom") else "present"),
        Check("no critical CVEs", scan.get("critical", None) == 0, "hard", f"critical={scan.get('critical')!r} high={scan.get('high')!r}"),
    ]
    lic = str(model.get("license", "")).lower()
    allowed = [x.lower() for x in limits["licenses_allowed"]]
    out.append(Check("model license allowed", lic in allowed, "hard", f"license={model.get('license')!r}"))
    return out


def telemetry_checks(baseline: dict, canary: dict, limits: dict) -> list[Check]:
    out = []
    lat = _pct(canary["p95_latency_ms"], baseline["p95_latency_ms"])
    out.append(Check("p95 latency", lat <= limits["p95_latency_regression_pct"], "hard",
                     f"{baseline['p95_latency_ms']}ms -> {canary['p95_latency_ms']}ms ({lat:+.1f}%, limit +{limits['p95_latency_regression_pct']}%)"))
    out.append(Check("error rate", canary["error_rate"] <= limits["error_rate_max"], "hard",
                     f"{canary['error_rate']:.4f} (limit {limits['error_rate_max']})"))
    drop = baseline["eval_score"] - canary["eval_score"]
    out.append(Check("eval score", drop <= limits["eval_score_drop_max"], "hard",
                     f"{baseline['eval_score']} -> {canary['eval_score']} (drop {drop:.3f}, limit {limits['eval_score_drop_max']})"))
    base_cost = baseline["cost_per_1k_tokens_usd"]
    can_cost = canary["cost_per_1k_tokens_usd"]
    inc = _pct(can_cost, base_cost)
    out.append(Check("cost per 1k tokens", inc <= limits["cost_per_1k_tokens_increase_pct"], "soft",
                     f"${base_cost} -> ${can_cost} ({inc:+.1f}%, limit +{limits['cost_per_1k_tokens_increase_pct']}%)"))
    unstamped = [t for t in canary.get("tenants", []) if not t.get("tenant_id")]
    out.append(Check("every tenant row is identity-stamped", not unstamped, "soft",
                     f"{len(unstamped)} of {len(canary.get('tenants', []))} rows have no tenant_id"))
    return out


def decide(manifest: dict, baseline: dict, canary: dict, limits: dict | None = None) -> Decision:
    merged = {**DEFAULT_LIMITS, **(limits or {})}
    checks = integrity_checks(manifest, merged) + telemetry_checks(baseline, canary, merged)
    failed = [c for c in checks if not c.ok]
    if any(c.severity == "hard" for c in failed):
        return Decision(ROLLBACK, checks)
    if failed:
        return Decision(HOLD, checks)
    return Decision(PROMOTE, checks)


def lineage_event(manifest: dict, decision: Decision, namespace: str = "ai-release-gate") -> dict:
    """An OpenLineage RunEvent for the promotion decision, with the model as input and the image as output."""
    model = manifest.get("model", {})
    image = manifest.get("image", {})
    return {
        "eventType": "COMPLETE" if decision.action == PROMOTE else "FAIL",
        "eventTime": datetime.now(timezone.utc).isoformat(),
        "run": {
            "runId": str(uuid.uuid4()),
            "facets": {"releaseDecision": {"_producer": "https://github.com/gerardrecinto/ai-release-gate", "_schemaURL": "https://github.com/gerardrecinto/ai-release-gate", "action": decision.action,
                                          "failedChecks": [c.name for c in decision.failed]}},
        },
        "job": {"namespace": namespace, "name": manifest.get("service", "unnamed-service") + ".release"},
        "inputs": [{"namespace": "huggingface", "name": model.get("name", "unknown"),
                    "facets": {"version": {"_producer": "https://github.com/gerardrecinto/ai-release-gate", "_schemaURL": "https://openlineage.io/spec/facets/1-0-1/DatasetVersionDatasetFacet.json", "datasetVersion": model.get("revision", "")}}}],
        "outputs": [{"namespace": "registry", "name": str(image.get("ref", "")).split("@")[0]}],
        "producer": "https://github.com/gerardrecinto/ai-release-gate",
        "schemaURL": "https://openlineage.io/spec/2-0-2/OpenLineage.json#/$defs/RunEvent",
    }
