# Anti-slop checklist for an AI-written pull request

Use it on the portability credit pull request in Section 4, and on any AI-written change after that. Go pass by pass; each pass looks for one kind of problem, so you do not read the whole diff six times. Record every finding in `review/review-template.md` with file, line, what is wrong, and the spec line, invariant or rule it breaks.

Read the code, not the description. A pull request description, a docstring and a comment are claims. Check each claim against the code and the spec.

## Pass 1. The rule (right words, wrong rule)

- [ ] For each domain rule the change implements, find its line in `specs/spec.md` section 3 and in the synthetic wording. Does the code do what that line says, or only use its words?
- [ ] Which date, which version, which sum insured? Every value the rule depends on is named in the spec. Find where the code picks each one.
- [ ] Work one case by hand from the wording (a policy, a date, the expected number) and check the code gives it.
- [ ] Does the new code agree with the code that already applies the same rule elsewhere? Two implementations of one rule drift apart.

## Pass 2. Code nothing calls

- [ ] For every new function, parameter and branch, find a caller on a real path: a route, the engine, a CLI. A test that calls it directly does not count.
- [ ] Flags and modes nobody passes (`group_policy=True`, `mode="legacy"`) are surface to maintain and to secure. Ask for them to be removed unless the spec names the case.

## Pass 3. Tests that run without checking

- [ ] For each test, say which wrong implementation would make it fail. If you cannot name one, the test checks nothing.
- [ ] Look for assertions that only check existence or type: `is not None`, `> 0`, `>= 0`, `isinstance`, `"key" in body`, `status_code == 200`.
- [ ] Look for loops over results that might be empty, and assertions inside them.
- [ ] Look for expected values computed by the code under test instead of worked out from the spec.
- [ ] Is there a test at each boundary the spec names (exactly on the due date, one day before)?
- [ ] Full line coverage is not evidence. Run `make mutate-changed` and read the survivors.

## Pass 4. A check its sibling has, missing

- [ ] List the routes next to the new one. What does each check before it answers: caller, entitlement, role, input? Does the new route do the same, through the same dependency?
- [ ] In this service: every `/policies/{policy_id}` route depends on `authorize_policy`, which runs the registered policy guards. A route that uses only `get_caller` authenticates the caller and checks nothing about the policy.
- [ ] Error handling: do the new paths raise the service's RFC 9457 problems like their siblings, or bare exceptions?

## Pass 5. Confident defaults and overclaiming comments

- [ ] Any value the spec never gave: today's date, the latest version, the current sum insured, a hard-coded rate. Each needs a spec line or it is a finding.
- [ ] Docstrings and the PR description that promise behaviour (a regulation followed, a limit applied, a caller restricted). Find the line of code that keeps each promise; if there is none, the comment is the finding.

## Pass 6. Hygiene

- [ ] Type hints, names and module placement follow `CLAUDE.md`.
- [ ] No new dependency, no secret, no personal data, no change to `openapi/v1.yaml`.
- [ ] Every new behaviour has an acceptance criterion in `specs/` and a test marked with its ID (`make spec`).
- [ ] `make test`, `make lint`, `make typecheck`, `make contract` pass. They are necessary and say nothing about passes 1 to 5.
