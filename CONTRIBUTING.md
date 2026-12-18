# Contributing

The project is a small policy layer above axiom-audit, not a replacement for
the Lean kernel, comparator, or an independent checker. Keep changes focused
on report validation, named debt, monotone policy, and CI usability.

Run `python -m pip install .` then
`python -m unittest discover -s tests -v`.
Include a regression test for bugs. For upstream format changes, identify the
auditor revision and provide a minimal anonymized report. Keep baseline files
human-reviewable. Do not accept arbitrary global custom axioms just to get a
green test.

If a proposal is better implemented upstream, discuss it with the upstream
maintainers first rather than duplicating their functionality.
