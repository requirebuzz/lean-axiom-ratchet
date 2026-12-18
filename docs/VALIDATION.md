# Pre-release validation

Tested locally using Python 3.12.16. The standard-library test suite has 37
tests and includes exhaustive evaluation of 512 triples of debt sets on a
three-name universe. The test asserts the equivalence between the code's
verdict and C = D, C subset B (with root, floor and other axiom conditions
held fixed).

The public axiom-audit JSON fields were checked against its published source
(`Report.toJson`, `Report.ok`, `audit`) and README. Test data are synthetic;
this is not evidence of a real Lean build. No Lean or Lake executable was
installed here. The optional live example and cross-platform GitHub Actions
matrix have not been run. Validate them before marking a stable release.

Recommended publication decision: a small reviewable release candidate,
not a new proof-checking system, a claimed unique idea, or an adopted OSS
project. Seek feedback from actual Lean maintainers and check for overlapping
unreleased implementations before public release.
