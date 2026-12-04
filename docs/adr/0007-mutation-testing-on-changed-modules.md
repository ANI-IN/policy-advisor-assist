# ADR 0007: Mutation testing runs in CI only on modules changed by a PR

- Status: accepted
- Section: 4, AI-written code evaluation
- Code: `mutation/`, `make mutate`, `make mutate-changed`, the `block-checks` job in `.github/workflows/ci.yml`

## Context

Line coverage shows which lines ran, not whether any test would notice if they were wrong. Mutation testing (mutmut) changes the code in small ways and counts how many changes the tests catch. It answers the better question, and it is slow: every mutant runs the tests again. The lab's runner, `mutation/runner.py`, runs mutmut only on Linux (the lab VM, WSL 2 or Colab); anywhere else it starts a `python:3.12-slim` container with Docker.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| Never | No CI time. | Tests that execute code without checking it pass review, which is exactly what the Section 4 PR does. |
| Nightly on everything | A full score every day. | Reports the morning after the merge, to someone other than the author; the full run is too slow to repeat for every change. |
| Per PR, on the changed modules | Feedback on the PR, to its author, about the code it changed, in minutes. | Untouched modules are not re-measured; a test deleted elsewhere is not noticed until that module changes. |

## Decision

On every pull request, CI runs `make mutate-changed`, which mutates only the modules the PR changes. A full `make mutate` on the rules package is run by hand when the thresholds are set or reviewed.

## Consequences

- The mutation-score threshold applies to changed modules; the dry-run sets it from the hardened tests.
- A PR that touches many modules runs longer; the dry-run gate asks for a changed-module run under 3 minutes on the VM.

## Evidence in the lab

Wall-clock time and mutation score for a full run on the rules package against a run on one changed module, measured on the lab VM at the dry-run. In a Windows rehearsal with Docker, the changed-module run on the Section 4 pull request's `portability/credit.py` scored 78.8% (156 of 198 mutants killed) in 19.5 s of mutmut (`docs/local_setup_windows.md`, section 7.8).
