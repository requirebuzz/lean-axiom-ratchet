from __future__ import annotations

import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lean_axiom_ratchet.core import (
    Audit, Baseline, InputError, STANDARD, SORRY, SCHEMA,
    evaluate, initial_baseline, load_json, parse_audit, parse_baseline, tightened,
)


def report(violations=None, audited=100, root="Demo"):
    violations = {} if violations is None else violations
    return {
        "root": root,
        "allowed": sorted(STANDARD),
        "audited": audited,
        "ok": not violations and audited > 0,
        "axiomsUsed": sorted(STANDARD | {a for axs in violations.values() for a in axs}),
        "violations": [{"decl": n, "axioms": sorted(axs)} for n, axs in violations.items()],
    }


def audit(debt=(), others=None, audited=100, root="Demo"):
    rows = {n: {SORRY} for n in debt}
    for n, axs in (others or {}).items():
        rows.setdefault(n, set()).update(axs)
    return parse_audit(report(rows, audited, root))


def base(debt=(), floor=100, root="Demo"):
    return Baseline(root, floor, frozenset(debt))


class ReportTests(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(audit().debt, frozenset())
        self.assertEqual(audit().forbidden, {})

    def test_upstream_violation_schema(self):
        x = audit({"Demo.a"}, {"Demo.a": {"Demo.custom"}, "Demo.b": {"Lean.ofReduceBool"}})
        self.assertEqual(x.debt, {"Demo.a"})
        self.assertEqual(x.forbidden, {"Demo.a": {"Demo.custom"}, "Demo.b": {"Lean.ofReduceBool"}})

    def test_empty_audit_rejected(self):
        with self.assertRaises(InputError):
            parse_audit(report(audited=0))

    def test_upstream_error_rejected(self):
        with self.assertRaises(InputError):
            parse_audit({"ok": False, "audited": 0, "error": "import failed"})

    def test_widened_allowlist_rejected(self):
        x = report()
        x["allowed"].append(SORRY)
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_duplicated_allowlist_rejected(self):
        x = report()
        x["allowed"].append(x["allowed"][0])
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_missing_allowlist_rejected(self):
        x = report()
        x["allowed"].pop()
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_false_ok_rejected(self):
        x = report()
        x["ok"] = False
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_hidden_violation_rejected(self):
        x = report({"Demo.a": {SORRY}})
        x["violations"] = []
        x["ok"] = True
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_hidden_global_axiom_rejected(self):
        x = report({"Demo.a": {SORRY}})
        x["axiomsUsed"].remove(SORRY)
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_duplicate_declaration_rejected(self):
        x = report({"Demo.a": {SORRY}})
        x["violations"].append(x["violations"][0])
        with self.assertRaises(InputError):
            parse_audit(x)

    def test_empty_or_allowed_violation_rejected(self):
        for vals in ([], ["propext"]):
            with self.subTest(vals=vals):
                x = report({"Demo.a": {SORRY}})
                x["violations"][0]["axioms"] = vals
                with self.assertRaises(InputError):
                    parse_audit(x)

    def test_bad_field_types(self):
        for key, value in (("root", ""), ("audited", True), ("audited", 1.5),
                           ("violations", {}), ("axiomsUsed", None), ("ok", 1)):
            with self.subTest(key=key):
                x = report()
                x[key] = value
                with self.assertRaises(InputError):
                    parse_audit(x)

    def test_too_many_violations(self):
        with self.assertRaises(InputError):
            parse_audit(report({"Demo.a": {SORRY}, "Demo.b": {SORRY}}, audited=1))

    def test_unicode_quoted_names(self):
        self.assertEqual(audit({"Demo.«未証明 補題»"}).debt, {"Demo.«未証明 補題»"})

    def test_duplicate_json_keys_and_nonfinite_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "bad.json"
            for content in ('{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}', '{"a":', '"\ud800"'):
                f.write_text(content, encoding="utf-8", errors="backslashreplace")
                if content == '"\ud800"':
                    # A JSON string is not a report.
                    with self.assertRaises(InputError):
                        parse_audit(load_json(f))
                else:
                    with self.assertRaises(InputError):
                        load_json(f)

    def test_baseline_schema_strict(self):
        x = base({"Demo.a"}).as_json()
        self.assertEqual(parse_baseline(x), base({"Demo.a"}))
        for replacement in ({"schema": "bad"}, {"min_audited": 0}, {"pending": ["x", "x"]},
                            {"unexpected": True}, {"root": None}):
            with self.subTest(replacement=replacement):
                with self.assertRaises(InputError):
                    parse_baseline(x | replacement)


class PolicyTests(unittest.TestCase):
    def test_full_clean_passes(self):
        self.assertTrue(evaluate(base(), audit()).passed)

    def test_tracked_debt_passes_but_is_visible(self):
        v = evaluate(base({"Demo.a"}), audit({"Demo.a"}))
        self.assertTrue(v.passed)
        self.assertEqual(v.remaining, ("Demo.a",))

    def test_equal_count_swap_fails(self):
        v = evaluate(base({"Demo.a"}), audit({"Demo.b"}))
        self.assertFalse(v.passed)
        self.assertEqual(v.new, ("Demo.b",))
        self.assertEqual(v.resolved, ("Demo.a",))

    def test_new_transitive_debt_fails(self):
        v = evaluate(base({"Demo.a"}), audit({"Demo.a", "Demo.usesA"}))
        self.assertFalse(v.passed)
        self.assertEqual(v.new, ("Demo.usesA",))

    def test_resolved_debt_requires_tighten(self):
        b = base({"Demo.a", "Demo.b"})
        a = audit({"Demo.a"})
        v = evaluate(b, a)
        self.assertFalse(v.passed)
        self.assertEqual(v.stale, ("Demo.b",))
        c = tightened(b, a)
        self.assertEqual(c.pending, {"Demo.a"})
        self.assertTrue(evaluate(b, a, c).passed)

    def test_removed_debt_cannot_reappear(self):
        b = base({"Demo.a"})
        c = tightened(b, audit())
        self.assertFalse(evaluate(c, audit({"Demo.a"})).passed)

    def test_candidate_cannot_expand(self):
        b = base({"Demo.a"})
        a = audit({"Demo.a", "Demo.b"})
        v = evaluate(b, a, base({"Demo.a", "Demo.b"}))
        self.assertFalse(v.passed)
        self.assertIn("Demo.b", v.policy_errors[0])

    def test_candidate_cannot_remove_live_debt(self):
        v = evaluate(base({"Demo.a"}), audit({"Demo.a"}), base())
        self.assertFalse(v.passed)
        self.assertEqual(v.new, ())
        self.assertEqual(v.untracked, ("Demo.a",))

    def test_custom_axiom_never_grandfathered(self):
        v = evaluate(base({"Demo.a"}), audit({"Demo.a"}, {"Demo.a": {"Demo.custom"}}))
        self.assertFalse(v.passed)
        self.assertEqual(v.forbidden, {"Demo.a": ("Demo.custom",)})

    def test_native_axioms_never_grandfathered(self):
        for ax in ("Lean.ofReduceBool", "Demo.theorem._native.native_decide.ax_1"):
            with self.subTest(ax=ax):
                self.assertFalse(evaluate(base({"Demo.a"}),
                                          audit({"Demo.a"}, {"Demo.a": {ax}})).passed)

    def test_scope_floor_rejects_reduced_count(self):
        self.assertFalse(evaluate(base(), audit(audited=99)).passed)

    def test_scope_floor_cannot_be_lowered_in_candidate(self):
        self.assertFalse(evaluate(base(), audit(), base(floor=1)).passed)

    def test_scope_floor_can_rise(self):
        self.assertTrue(evaluate(base(), audit(audited=120), base(floor=110)).passed)
        self.assertFalse(evaluate(base(), audit(audited=120), base(floor=121)).passed)

    def test_root_mismatch(self):
        self.assertFalse(evaluate(base(), audit(root="Other")).passed)
        self.assertFalse(evaluate(base(), audit(), base(root="Other")).passed)

    def test_init(self):
        a = audit({"Demo.a"})
        self.assertEqual(initial_baseline(a), base({"Demo.a"}))
        self.assertEqual(initial_baseline(a, 20), base({"Demo.a"}, 20))
        with self.assertRaises(InputError):
            initial_baseline(a, 101)

    def test_init_refuses_native_or_custom(self):
        with self.assertRaises(InputError):
            initial_baseline(audit(others={"Demo.a": {"custom"}}))

    def test_tighten_refuses_regression(self):
        for a in (audit({"Demo.b"}), audit(others={"Demo.a": {"custom"}}),
                  audit(root="Other"), audit(audited=99)):
            with self.subTest(a=a):
                with self.assertRaises(InputError):
                    tightened(base({"Demo.a"}), a)

    def test_exhaustive_set_policy(self):
        # All 8^3 triples of subsets of a 3-declaration universe.
        universe = ("Demo.a", "Demo.b", "Demo.c")
        sets = [frozenset(x for x, keep in zip(universe, flags) if keep)
                for flags in itertools.product((False, True), repeat=len(universe))]
        for trusted, observed, candidate in itertools.product(sets, repeat=3):
            actual = evaluate(base(trusted), audit(observed), base(candidate)).passed
            expected = candidate == observed and candidate <= trusted
            self.assertEqual(actual, expected, (trusted, observed, candidate))


class CLITests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "lean_axiom_ratchet", *map(str, args)],
                              capture_output=True, text=True)

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            r, b, c = p/"audit.json", p/"base.json", p/"candidate.json"
            r.write_text(json.dumps(report({"Demo.a": {SORRY}})), encoding="utf-8")
            out = self.run_cli("init", "--report", r)
            self.assertEqual(out.returncode, 0, out.stderr)
            b.write_text(out.stdout, encoding="utf-8")
            args = ["check", "--baseline", b, "--report", r, "--json"]
            out = self.run_cli(*args)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertTrue(json.loads(out.stdout)["passed"])
            r.write_text(json.dumps(report()), encoding="utf-8")
            self.assertEqual(self.run_cli(*args).returncode, 1)
            out = self.run_cli("tighten", "--baseline", b, "--report", r)
            self.assertEqual(out.returncode, 0, out.stderr)
            c.write_text(out.stdout, encoding="utf-8")
            self.assertEqual(self.run_cli(*args, "--candidate-baseline", c).returncode, 0)
            r.write_text(json.dumps(report({"Demo.b": {SORRY}})), encoding="utf-8")
            self.assertEqual(self.run_cli(*args, "--candidate-baseline", c).returncode, 1)
            r.write_text("not json", encoding="utf-8")
            result = self.run_cli(*args)
            self.assertEqual(result.returncode, 2)
            self.assertIn("input_error", json.loads(result.stdout))

    def test_version(self):
        result = self.run_cli("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "0.1.0rc1")


if __name__ == "__main__":
    unittest.main()
