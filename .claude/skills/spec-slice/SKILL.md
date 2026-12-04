---
name: spec-slice
description: Write one spec slice for policy-advisor-assist in the format of specs/spec-template.md, with acceptance criteria IDs, invariants, constraints, non-goals and a test plan, then check it against specs/checklist.md. Use when asked to specify a feature, endpoint, rule or ticket before code is written, or to turn a PRD line into testable criteria.
allowed-tools: Read, Grep, Glob
---

# Spec slice

Produce one spec slice that an agent could build without asking a question, and that a test
written from it would catch a wrong build. Write the slice; do not write code or tests.

## Read first

1. `specs/prd.md`: the PRD line this slice answers.
2. `specs/spec.md`: existing acceptance criteria, invariants and their ID prefixes. New IDs
   continue the numbering of their area (for example `AC-RES-10` after `AC-RES-09`); a new
   area gets a new prefix.
3. `specs/spec-template.md`: the section order to follow.
4. `specs/checklist.md`, section A: the quality bar.
5. The ADRs the slice touches, and `openapi/v2.yaml` if the slice changes the HTTP contract.

## Steps

1. State the context in one paragraph: what the slice builds, for whom, which PRD line.
2. List the scope as behaviour a caller can observe: endpoints, fields, outcomes, errors.
3. Write acceptance criteria. Each one has an ID, names an observable result (status code,
   field value, problem type, log line), and can be pictured as a test. At least one covers a
   failure path and names its problem type.
4. Name every date. For anything that depends on time, say which date decides it: issue
   date, term start, admission date, effective date or today. "The policy wording" without a
   date is a gap.
5. Name every version. For any clause the slice uses, say which wording version governs and
   how endorsements combine with it.
6. Name every amount. For money rules, say which bill lines are touched, which never are,
   and how amounts round (whole rupees, round down). Amounts come only from the rules engine.
7. Write invariants as properties Hypothesis can check, each with an `INV-` ID.
8. Add constraints with units, and at least two non-goals, one of which a reasonable reader
   would assume is in scope.
9. If the slice changes the HTTP contract, say what changes in `openapi/v2.yaml`. Never
   propose a change to `openapi/v1.yaml`.
10. Write the test plan: one line per ID, naming the test file and the test, which will carry
    `@pytest.mark.spec("<ID>")`.
11. Run the checklist in `specs/checklist.md` section A and answer each item.

## Output

Return exactly these parts, in this order:

1. The slice as Markdown, ready to paste into `specs/` (one page; split the slice if it needs
   more).
2. **Checklist**: each item of section A with yes or no and one line of evidence.
3. **Open questions**: anything the PRD leaves undecided, each with the option you assumed.
4. **Verdict**: `ready for an agent` or `not ready`, with the reason.
