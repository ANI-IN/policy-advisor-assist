# Checklists: spec quality and plan review

Use the first list before you hand a spec to an agent, and the second before you approve the
agent's plan.

## A. Spec quality

### Structure

- [ ] The slice fits on one page.
- [ ] Context, scope, acceptance criteria, constraints, non-goals and definition of done are all present.
- [ ] It links to the PRD and ADRs instead of repeating them.

### Acceptance criteria

- [ ] Every criterion has an ID and you can picture its test without asking anyone.
- [ ] Every criterion names something observable: a status code, a field value, a problem type, a log line.
- [ ] At least one criterion covers a failure path and names the problem type returned.
- [ ] Dates are explicit. For any rule that depends on time, the spec says *which* date: issue date, term start, admission date, effective date or today.
- [ ] Versions are explicit. For any clause the spec uses, it says which wording version governs and how endorsements combine with it.
- [ ] Amounts are explicit. For any money rule, the spec says which lines it touches, which it never touches, and how it rounds.

### Constraints and non-goals

- [ ] Numbers carry units (days, months, rupees, percent, milliseconds).
- [ ] Defaults are named: what happens when the caller leaves a field out.
- [ ] At least two non-goals, including one a reasonable reader would assume is in scope.

### The agent test

- [ ] Could an agent build this slice without asking a single question?
- [ ] If the agent built it wrong, would a test written from this spec fail?

## B. Plan review (before you approve an agent's plan)

- [ ] Every step of the plan traces to an acceptance criterion ID. Steps with no ID are out of scope or the spec has a gap.
- [ ] The plan says which date selects the wording version, and it matches the spec. "Latest version" or "version in force today" is a red flag.
- [ ] The plan says when an endorsement starts to apply, and it matches the spec. "Sort endorsements by date" is not an answer to *when*.
- [ ] The plan does not edit stored clauses in place. Versions and endorsements are appended.
- [ ] The plan does not read clause text to decide money.
- [ ] The plan names the tests it will add and the IDs they carry, including at least one property test.
- [ ] The plan names the files it will touch, and none of them belongs to another ticket.
- [ ] Anything the plan assumes that the spec does not say is listed as a question, not decided silently.
