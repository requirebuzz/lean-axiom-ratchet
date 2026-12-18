# CI integration template (not a preconfigured GitHub Action)

Use a normal unprivileged `pull_request` workflow. Set up the project's
pinned Lean toolchain and fetch/build a pinned compatible axiom-audit
executable by its documented procedure. Use a clean build and a reviewed
module selection. The upstream auditor is intentionally an external tool.

After those setup steps, the following is a template for a typical
single-root repository. Replace MyLib with your actual namespace. Install
the ratchet from a **pinned, trusted checkout** separately, not the candidate's
editable copy. Ensure the base commit is present in the Git checkout
(e.g. checkout with suitable history). The workflow itself must be reviewed;
this snippet is not a security boundary for a malicious PR.

```yaml
permissions:
  contents: read
# Add these after setup, with the project root as the working directory.
steps:
  - name: Build
    run: lake build
  - name: Capture strict upstream audit
    shell: bash
    run: |
      rc=0
      lake env axiom-audit --root MyLib --json > audit.json || rc=$?
      if [ "$rc" -ne 0 ] && [ "$rc" -ne 1 ]; then exit 2; fi
  - name: Compare reviewed baseline with proposed changes
    shell: bash
    env:
      BASE_SHA: ${{ github.event.pull_request.base.sha }}
    run: |
      git show "${BASE_SHA}:axiom-baseline.json" > base-baseline.json
      lean-axiom-ratchet check \
        --baseline base-baseline.json \
        --candidate-baseline axiom-baseline.json \
        --report audit.json --json
```

The initial committed baseline is reviewed manually before installing the
gate. Use a protected branch and require review for CI configuration and
baseline changes. Keep the audit settings fixed. PRs which complete a lemma
must include the corresponding baseline deletion.

The example does not execute any untrusted code with secrets: do not adapt
it to `pull_request_target` with a PR checkout, privileged credentials, or
an untrusted self-hosted runner. Lean/Lake can execute code during build.
See Lean's official proof-validation guidance for hostile submissions.
