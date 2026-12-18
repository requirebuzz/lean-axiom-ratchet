# lean-axiom-ratchet

**Allow existing proof debt without allowing new proof debt.**

A small, offline policy engine for Lean 4 projects in progress. It consumes
the JSON report of
[leanprover-community/axiom-audit](https://github.com/leanprover-community/axiom-audit)
instead of scanning Lean source or implementing another proof checker.

An unfinished formalization can already have many declarations that depend
on `sorryAx`. Globally disallowing it prevents gradual development; globally
allowing it hides new regressions. A ratchet records the *names* of the
currently tainted declarations, and insists that the set can only shrink.

**Status:** 0.1.0rc1 release candidate. Python policy and CLI tested locally;
live Lean/axiom-audit integration still needs a toolchain-enabled test.
No external runtime Python dependencies.

## What it does

- Compares the *sets of declaration names* affected by `sorryAx`, not counts
  of source tokens. Transitive uses reported by the auditor are included.
- Rejects newly tainted declarations, even if an old one was fixed in the
  same change and the total count stayed unchanged.
- Never grandfathers another nonstandard axiom: native-evaluation axioms
  and custom axioms fail even in a declaration already listed in the baseline.
- Requires a baseline to be tightened when debt is resolved, so a completed
  declaration cannot silently regress in a subsequent PR.
- Checks a proposed baseline edit against a separate **trusted** baseline.
- Fails closed on empty audits, widened upstream allowlists, inconsistent
  report fields, duplicate JSON keys, and an audit count below a reviewed
  floor.
- Produces deterministic JSON suitable for CI and a readable terminal report.

This is **not** theorem verification, a count of individual sorry holes,
statement comparison, or a security sandbox. See [trust and scope](#trust-and-scope).

## Install & quick start

Python 3.10 or newer. From this repository:

```sh
python -m pip install .
lean-axiom-ratchet --version
```

An offline demonstration needs no Lean installation:

```sh
lean-axiom-ratchet init --report examples/before.json > baseline.json
lean-axiom-ratchet check --baseline baseline.json --report examples/before.json
# PASS: existing tracked debt remains visible.

lean-axiom-ratchet check --baseline baseline.json --report examples/regression.json
# Exit 1: a new tainted declaration even though the count is unchanged.

lean-axiom-ratchet tighten --baseline baseline.json --report examples/improved.json > proposed.json
lean-axiom-ratchet check --baseline baseline.json --candidate-baseline proposed.json --report examples/improved.json
# PASS: the proposed baseline is strictly smaller.
```

The JSON examples above are **synthetic fixtures**, matching the documented
upstream axiom-audit report format; they are not reports of real Lean builds.
A tiny Lean example and instructions for a real test are in
[examples/minimal-lean](examples/minimal-lean/README.md).

## Use with Lean

Install/build a version-compatible copy of the upstream `axiom-audit`
executable according to its instructions and run the following from your
Lean project root, in a trusted environment. Pin the auditor revision and
toolchain for reproducibility. The default allowlist must be used:
`propext`, `Classical.choice`, `Quot.sound`.

Example for a project with an audited namespace `MyLib`:

```sh
lake build
rc=0
lake env axiom-audit --root MyLib --json > audit.json || rc=$?
if [ "$rc" -ne 0 ] && [ "$rc" -ne 1 ]; then
  echo "axiom-audit did not return a usable report" >&2
  exit 2
fi

# First use only: review and commit this baseline.
lean-axiom-ratchet init --report audit.json > proposed-baseline.json
# Review root, floor, and each debt name; then rename to axiom-baseline.json.
```

The executable must be discoverable in the project's Lake environment.
If your root module does not import the full library, choose an explicit
auditor module selection (e.g. `--modules-from MyLib`) and keep it consistent.
Audit every relevant root separately for multi-root projects.

Do not add `sorryAx` to axiom-audit's allowlist: the ratchet needs the
individual disallowed-axiom records. An upstream exit 1 can be normal for an
unfinished library, but an invalid or zero-declaration report is never accepted.

### When you fix a lemma

Generate a new proposed baseline **without overwriting the trusted input**:

```sh
lean-axiom-ratchet tighten --baseline axiom-baseline.json --report audit.json > proposed-baseline.json
lean-axiom-ratchet check --baseline axiom-baseline.json --candidate-baseline proposed-baseline.json --report audit.json
```

If the check passes, review and replace the committed baseline. Neither
`init` nor `tighten` modifies any files itself. Do not redirect output to the
same input pathname (the shell would truncate it).

### Pull request workflow

For a PR, retrieve the baseline from the **trusted target-branch commit**,
and supply the PR's version separately. Example shell fragment after
building and auditing the proposed project:

```sh
# BASE_SHA is the trusted PR base commit, passed as an environment variable.
git show "${BASE_SHA}:axiom-baseline.json" > base-baseline.json
lean-axiom-ratchet check \
  --baseline base-baseline.json \
  --candidate-baseline axiom-baseline.json \
  --report audit.json --json
```

See [examples/ci.md](examples/ci.md) for integration details, including which
inputs must be protected. Never rely on only the PR's baseline for a PR gate.

### Policy

Let B be the reviewed set of tainted declaration names, C the proposed
baseline, and D the current report's set of declarations depending on
`sorryAx`.

The set rule is **C = D and C ⊆ B**. Every other nonstandard axiom must
be absent. The root must match, and the report count must be at least the
reviewed minimum; a proposed baseline cannot lower the minimum.

Without an explicit candidate, C is B. A successfully resolved lemma
therefore prompts a baseline cleanup before the gate becomes green, rather
than leaving a stale name that could reappear unnoticed.

This is intentionally conservative. The default count floor equals the
initial audit count; simplification/removal of declarations can trigger it.
Choose a lower reviewed floor at initial setup if appropriate. Later scope
or floor changes require explicit maintainer review outside the normal
ratchet, not an unreviewed PR edit.

### Exit codes

| Code | Meaning for check |
| --- | --- |
| 0 | Debt policy satisfied; tracked debt may remain |
| 1 | Policy violation (regression, stale debt, foreign axiom, scope or widened policy) |
| 2 | Invalid input or usage error |

`init` and `tighten` return 2 if a safe baseline cannot be generated.
They write a baseline only to stdout on success.
Use `check --json` for automation. Its verdict has separate `new`,
`untracked`, `resolved`, `remaining`, `stale`, `forbidden` and
`policy_errors` fields. A malformed input produces an `input_error` field.

## Trust and scope

This tool trusts the supplied audit report and baseline. It never executes
Lean code or verifies a proof. A malicious producer can fabricate a report;
a declaration count cannot prove module coverage, nor can it detect a
scope change with an equal or larger number of declarations. Run the
upstream auditor after a fresh, correctly configured build, select a fixed
scope, protect the workflow/report producer and pin its version, and review
scope changes. A report's root is a **module** namespace, not necessarily a
prefix of every declaration name, so names are not filtered by prefix here.

An existing tainted declaration may acquire additional sorry holes without
changing its name, and theorem statements can change. Renames/removals may
require a maintainer-approved baseline migration. The ratchet never asserts
that retained debt has the same meaning or number of holes; it does not
replace theorem-statement comparison or independent kernel replay.

For genuinely untrusted submitted proofs, follow the
[Lean proof validation guidance](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)
and use its sandboxed/external checkers as appropriate. Never run
untrusted builds with secrets or privileged permissions.

## Related work and design choice

- [axiom-audit](https://github.com/leanprover-community/axiom-audit) computes
  transitive axiom dependencies from the compiled Lean environment. Reused
  here as a report producer, not duplicated.
- [lean-action](https://github.com/leanprover/lean-action) can run the upstream
  audit in CI, including a configurable global allowlist. The ratchet adds
  named, reviewed exceptions and a monotone baseline policy over its output.
- [Leaff](https://github.com/alexjbest/leaff) compares Lean environments;
  theorem/type difference analysis is deliberately outside this tool.
- [VCVio](https://github.com/Verified-zkEVM/VCVio/blob/main/AGENTS.md) documents
  a project-specific axiom baseline and a zero-native-debt policy. That is
  evidence that the workflow is useful in practice, not a claim that VCVio
  uses or endorses this package. The idea of baselining proof debt is not new;
  this small implementation aims for a general, report-driven CLI.

No upstream source code has been copied into the project.
The report parser targets the public JSON schema in `axiom-audit`'s README
and `Report.toJson` implementation; the fixtures and policy are independent.

## Test

```sh
python -m pip install .
python -m unittest discover -s tests -v
```

Tests include 512 exhaustive triples of small debt sets against the exact
set rule, malformed input, new native/custom axioms, baseline widening,
scope mismatch and CLI integration. See [validation](docs/VALIDATION.md).

## Contributing

Bug reports, real-world report samples with appropriate sharing permission,
and ideas from maintainers of incomplete Lean formalizations are welcome.
Include the upstream auditor revision, Lean version, and a minimal
reproduction. Do not submit private proof files or secrets.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

MIT license.
