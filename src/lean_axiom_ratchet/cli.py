"""Command line interface. No subprocess or network access."""
from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from . import __version__
from .core import (InputError, Verdict, evaluate, initial_baseline, load_json,
                   parse_audit, parse_baseline, tightened)


def _dump(data: object) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=True, sort_keys=True))


def _text(v: Verdict) -> None:
    print("PASS: debt policy satisfied (NOT a proof-validity certificate)"
          if v.passed else "FAIL: proof-debt policy")
    print(f"Root: {v.root} | audited: {v.audited} | remaining sorry-tainted "
          f"declarations: {len(v.remaining)}")
    for title, names in (("NEW", v.new), ("UNTRACKED", v.untracked),
                         ("RESOLVED", v.resolved), ("STALE", v.stale)):
        for name in names:
            print(f"{title}: {name}")
    for name, axioms in v.forbidden.items():
        print(f"FORBIDDEN: {name}: {', '.join(axioms)}")
    for error in v.policy_errors:
        print(f"POLICY: {error}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lean-axiom-ratchet", description="Track existing sorry debt without permitting new debt")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="Generate a reviewable initial baseline to stdout")
    init.add_argument("--report", required=True)
    init.add_argument("--min-audited", type=int,
                      help="Minimum audited declaration count (default: current count)")
    check = sub.add_parser("check", help="Check current report against a trusted baseline")
    check.add_argument("--baseline", required=True, help="Trusted baseline, not an unreviewed PR file")
    check.add_argument("--candidate-baseline", help="PR baseline; may only tighten the trusted baseline")
    check.add_argument("--report", required=True)
    check.add_argument("--json", action="store_true", help="Emit a deterministic machine-readable verdict")
    tighten = sub.add_parser("tighten", help="Generate a smaller baseline to stdout; never widens debt")
    tighten.add_argument("--baseline", required=True)
    tighten.add_argument("--report", required=True)
    args = parser.parse_args(argv)
    try:
        audit = parse_audit(load_json(args.report))
        if args.command == "init":
            _dump(initial_baseline(audit, args.min_audited).as_json())
            return 0
        base = parse_baseline(load_json(args.baseline))
        if args.command == "tighten":
            _dump(tightened(base, audit).as_json())
            return 0
        candidate = (parse_baseline(load_json(args.candidate_baseline))
                     if args.candidate_baseline else None)
        verdict = evaluate(base, audit, candidate)
        if args.json:
            _dump(verdict.as_json())
        else:
            _text(verdict)
        return 0 if verdict.passed else 1
    except InputError as exc:
        if args.command == "check" and args.json:
            _dump({"passed": False, "input_error": str(exc)})
        else:
            print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
