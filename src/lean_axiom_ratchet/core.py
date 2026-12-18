"""Parse upstream audit reports and enforce monotone, named proof debt.

This is a policy engine, not a Lean proof checker. Its inputs must come from a
trusted audit of the intended build and scope.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

STANDARD = frozenset({"propext", "Classical.choice", "Quot.sound"})
SORRY = "sorryAx"
SCHEMA = "lean-axiom-ratchet/v1"


class InputError(ValueError):
    """Unusable or internally inconsistent input."""


def _unique_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise InputError(f"Duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_constant(value: str) -> Any:
    raise InputError(f"Invalid JSON constant: {value}")


def load_json(path: str | Path) -> Any:
    try:
        with Path(path).open(encoding="utf-8") as stream:
            return json.load(stream, object_pairs_hook=_unique_pairs,
                             parse_constant=_reject_constant)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise InputError(f"Cannot read {path}: {exc}") from exc


def _obj(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InputError(f"{field} must be a JSON object")
    return value


def _name(value: Any, field: str) -> str:
    # Lean quoted identifiers may contain spaces or punctuation. Do not try
    # to reimplement Lean Name syntax; reject empty/control-only text.
    if (not isinstance(value, str) or not value.strip()
            or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise InputError(f"{field} must be a nonempty name without control characters")
    return value


def _names(value: Any, field: str) -> frozenset[str]:
    if not isinstance(value, list):
        raise InputError(f"{field} must be an array")
    names = [_name(item, field) for item in value]
    if len(set(names)) != len(names):
        raise InputError(f"{field} contains duplicate names")
    return frozenset(names)


def _positive_int(value: Any, field: str) -> int:
    if type(value) is not int or value <= 0:
        raise InputError(f"{field} must be a positive integer")
    return value


@dataclass(frozen=True)
class Audit:
    root: str
    audited: int
    violations: dict[str, frozenset[str]]

    @property
    def debt(self) -> frozenset[str]:
        return frozenset(name for name, axioms in self.violations.items() if SORRY in axioms)

    @property
    def forbidden(self) -> dict[str, frozenset[str]]:
        return {name: axioms - {SORRY} for name, axioms in self.violations.items()
                if axioms - {SORRY}}


def parse_audit(data: Any) -> Audit:
    data = _obj(data, "audit")
    if "error" in data:
        raise InputError("upstream axiom-audit reported an error")
    root = _name(data.get("root"), "audit.root")
    audited = _positive_int(data.get("audited"), "audit.audited")
    if _names(data.get("allowed"), "audit.allowed") != STANDARD:
        raise InputError("audit.allowed must be exactly the three standard axioms; "
                         "do not allow sorryAx or native/custom axioms upstream")
    used = _names(data.get("axiomsUsed"), "audit.axiomsUsed")
    rows = data.get("violations")
    if not isinstance(rows, list) or len(rows) > audited:
        raise InputError("audit.violations must be an array no longer than audited")
    violations: dict[str, frozenset[str]] = {}
    for row in rows:
        row = _obj(row, "audit violation")
        name = _name(row.get("decl"), "violation.decl")
        axioms = _names(row.get("axioms"), "violation.axioms")
        if name in violations:
            raise InputError(f"Duplicate declaration in violations: {name}")
        if not axioms or axioms & STANDARD:
            raise InputError(f"Invalid disallowed-axiom set for {name}")
        violations[name] = axioms
    reported_bad = frozenset(ax for axs in violations.values() for ax in axs)
    if reported_bad != used - STANDARD:
        raise InputError("audit.axiomsUsed and violations disagree")
    if type(data.get("ok")) is not bool or data["ok"] != (not violations):
        raise InputError("audit.ok is inconsistent with the violation list")
    return Audit(root, audited, violations)


@dataclass(frozen=True)
class Baseline:
    root: str
    min_audited: int
    pending: frozenset[str]

    def as_json(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "root": self.root,
                "min_audited": self.min_audited, "pending": sorted(self.pending)}


def parse_baseline(data: Any) -> Baseline:
    data = _obj(data, "baseline")
    if set(data) != {"schema", "root", "min_audited", "pending"} or data["schema"] != SCHEMA:
        raise InputError("invalid baseline schema (expected lean-axiom-ratchet/v1)")
    return Baseline(_name(data["root"], "baseline.root"),
                    _positive_int(data["min_audited"], "baseline.min_audited"),
                    _names(data["pending"], "baseline.pending"))


def initial_baseline(audit: Audit, min_audited: int | None = None) -> Baseline:
    floor = audit.audited if min_audited is None else _positive_int(min_audited, "min_audited")
    if floor > audit.audited:
        raise InputError("min_audited exceeds the reported audit count")
    if audit.forbidden:
        raise InputError("cannot initialize: non-sorry axioms violate the zero-debt policy: "
                         + ", ".join(sorted(audit.forbidden)))
    return Baseline(audit.root, floor, audit.debt)


@dataclass(frozen=True)
class Verdict:
    root: str
    audited: int
    new: tuple[str, ...]
    untracked: tuple[str, ...]
    resolved: tuple[str, ...]
    remaining: tuple[str, ...]
    stale: tuple[str, ...]
    forbidden: dict[str, tuple[str, ...]]
    policy_errors: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return not (self.new or self.untracked or self.stale or self.forbidden or self.policy_errors)

    def as_json(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "passed": self.passed,
                "root": self.root, "audited": self.audited,
                "new": list(self.new), "untracked": list(self.untracked),
                "resolved": list(self.resolved),
                "remaining": list(self.remaining), "stale": list(self.stale),
                "forbidden": {k: list(v) for k, v in self.forbidden.items()},
                "policy_errors": list(self.policy_errors)}


def evaluate(base: Baseline, audit: Audit, candidate: Baseline | None = None) -> Verdict:
    """Require an exact current debt set, plus a non-widening baseline edit.

    base must be trusted (e.g. reviewed baseline from the target branch).
    Without a candidate, a resolution triggers stale debt until tightened.
    """
    candidate = base if candidate is None else candidate
    errors: list[str] = []
    if audit.root != base.root or candidate.root != base.root:
        errors.append("audit and both baselines must cover the same root")
    if candidate.min_audited < base.min_audited:
        errors.append("candidate lowers the trusted minimum audit count")
    if audit.audited < max(base.min_audited, candidate.min_audited):
        errors.append("audit count is below the minimum (possible incomplete scope)")
    widened = candidate.pending - base.pending
    if widened:
        errors.append("candidate adds debt not in the trusted baseline: "
                      + ", ".join(sorted(widened)))
    # Distinguish truly new debt from a candidate that drops unresolved debt.
    return Verdict(audit.root, audit.audited,
                   tuple(sorted(audit.debt - base.pending)),
                   tuple(sorted(audit.debt - candidate.pending)),
                   tuple(sorted(base.pending - audit.debt)),
                   tuple(sorted(audit.debt)),
                   tuple(sorted(candidate.pending - audit.debt)),
                   {n: tuple(sorted(audit.forbidden[n])) for n in sorted(audit.forbidden)},
                   tuple(errors))


def tightened(base: Baseline, audit: Audit) -> Baseline:
    candidate = Baseline(base.root, base.min_audited, audit.debt)
    result = evaluate(base, audit, candidate)
    if not result.passed:
        raise InputError("cannot tighten: audit contains a regression, "
                         "forbidden axiom or scope/policy mismatch")
    return candidate
