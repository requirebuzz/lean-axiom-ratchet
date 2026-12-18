# Security and limitations

This package analyzes local JSON; it does not authenticate producers, run
Lean, validate theorem semantics, sandbox arbitrary code, or verify proof
terms. A green policy result means only that the supplied data satisfies the
named-debt policy.

Trust the baseline from a reviewed revision, audit the intended compiled
environment with a pinned tool and configuration, and validate the actual
proofs with appropriate Lean tooling. Never give untrusted PR builds
privileged credentials or secrets. Do not treat a declaration-count floor as
proof of audit completeness.

Report security-relevant parser/policy bugs privately to the repository
maintainer via the repository's security reporting mechanism when enabled.
Do not include confidential proof or account data in public issues.
