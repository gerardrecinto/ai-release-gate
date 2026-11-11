# ai-release-gate

[![CI](https://github.com/gerardrecinto/ai-release-gate/actions/workflows/ci.yml/badge.svg)](https://github.com/gerardrecinto/ai-release-gate/actions/workflows/ci.yml)

A small command-line tool that looks at a model-serving release and says promote, hold or roll back. It reads a release manifest and two measurements (the current version and the canary), and prints each check with its numbers. Page: https://gerardrecinto.github.io/ai-release-gate/

New here? It is the decision step you put between "the canary is running" and "send it to everyone".

## Try it in 60 seconds

You need Git and Python 3.10 or newer, available as `python3`.

```
git clone https://github.com/gerardrecinto/ai-release-gate && cd ai-release-gate
python3 -m venv .venv && . .venv/bin/activate
pip install .
ai-release-gate check --manifest examples/manifest.json --baseline examples/baseline.json \
  --canary examples/canary_regressed.json --lineage lineage.json
```

Output (trimmed):

```
ok    model revision pinned: revision='0e9e39f249a16976918f6564b8830bc894c89659'
FAIL  p95 latency: 820ms -> 1150ms (+40.2%, limit +10.0%)
FAIL  eval score: 0.91 -> 0.86 (drop 0.050, limit 0.02)

decision: rollback
```

Exit codes: 0 promote, 3 hold, 2 roll back, 64 a metric is missing from the input. Swap in `canary_good.json` (promote) or `canary_costly.json` (hold: cost per 1k tokens up 30%, one tenant row with no `tenant_id`).

## What it checks

Hard failures roll back. Soft failures hold for a person to look.

| Check | Result when it fails |
|-------|----------------------|
| Model revision is a full 40-character commit | roll back |
| Image reference ends in `@sha256:<digest>` | roll back |
| No critical CVEs in the scan summary (a missing scan counts as a failure) | roll back |
| Model license is on the allow list | roll back |
| p95 latency regression against the baseline, default +10% | roll back |
| Error rate, default 1% | roll back |
| Eval score drop against the baseline, default 0.02 | roll back |
| SBOM path present in the manifest | hold |
| Cost per 1k tokens increase, default +15% | hold |
| Every tenant row in the canary has a `tenant_id` | hold |

Override the limits with `--limits limits.json`, for example `{"p95_latency_regression_pct": 5, "licenses_allowed": ["apache-2.0"]}`.

`--lineage out.json` writes an OpenLineage RunEvent: the model (name and revision) as the input, the image as the output, and the decision and failed checks in a run facet. The event from the examples was validated against the published OpenLineage 2-0-2 `RunEvent` schema.

## What it does not do

- It does not run the canary, shift traffic or call Kubernetes. It reads numbers you give it and returns a decision. Wire the exit code into Argo Rollouts, a Jenkins stage or a GitHub Actions job.
- It does not produce the numbers. Export p95 latency, error rate, eval score and cost per 1k tokens from your own Prometheus, evaluation run and cost tool (OpenCost, Kubecost).
- It does not scan images or verify an SBOM. It reads the scan summary and the SBOM path that Trivy and Syft already produced, so a manifest can claim a clean scan that never ran.
- The default limits are starting points, not tuned values. Set them from your own baseline noise.
- No real deployment or customer data is behind the examples.

## Development

```
pip install -e '.[dev]' && python -m pytest -q
```
