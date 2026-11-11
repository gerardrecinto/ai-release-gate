from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .gate import PROMOTE, ROLLBACK, decide, lineage_event

EXIT = {PROMOTE: 0, "hold": 3, ROLLBACK: 2}


def _load(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ai-release-gate", description="Promote, hold or roll back an AI release.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="evaluate a release")
    c.add_argument("--manifest", required=True)
    c.add_argument("--baseline", required=True)
    c.add_argument("--canary", required=True)
    c.add_argument("--limits", help="JSON file that overrides the default limits")
    c.add_argument("--lineage", help="write an OpenLineage RunEvent to this path")
    args = p.parse_args(argv)

    manifest, baseline, canary = _load(args.manifest), _load(args.baseline), _load(args.canary)
    limits = _load(args.limits) if args.limits else None
    try:
        decision = decide(manifest, baseline, canary, limits)
    except KeyError as e:
        print(f"missing field in baseline or canary: {e}", file=sys.stderr)
        return 64

    for chk in decision.checks:
        mark = "ok  " if chk.ok else ("FAIL" if chk.severity == "hard" else "WARN")
        print(f"{mark}  {chk.name}: {chk.detail}")
    print(f"\ndecision: {decision.action}")
    if args.lineage:
        with open(args.lineage, "w") as f:
            json.dump(lineage_event(manifest, decision), f, indent=2)
        print(f"wrote {args.lineage}")
    return EXIT[decision.action]


if __name__ == "__main__":
    sys.exit(main())
