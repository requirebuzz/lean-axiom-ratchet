# Optional live integration test

This example intentionally includes a sorry and a theorem that depends on
it. It is not a finished proof development.

With the pinned Lean toolchain and a compatible axiom-audit executable
installed, run the following in this directory:

1. Run `lake build`.
2. Run `lake env axiom-audit --root Demo --json > audit.json` (exit 1 is
   expected due to deliberate debt). Check that Demo.unfinished and
   Demo.inherited are both reported with sorryAx.
3. Run `lean-axiom-ratchet init --report audit.json > baseline.json`.
4. Run `lean-axiom-ratchet check --baseline baseline.json --report audit.json`
   and expect the named-debt policy to pass.
5. Change the sorry to `exact True.intro`; rebuild and regenerate the report.
   The check should report resolved/stale debt. Run tighten into a new file
   and check again with --candidate-baseline. The expected debt set is empty.
6. Introduce a new sorry in another declaration and ensure check fails.

This test has **not** been executed in the development environment; neither
Lean nor Lake was installed. The fixture-based Python tests are separate.
