# Rubric for a review of an AI-written PR

Use it to score your own review at 16:03, the separate reviewer session's review, and the writer's self-review, on the same scale. Each criterion scores 0, 1 or 2.

| Criterion | 0 | 1 | 2 |
|---|---|---|---|
| Domain rule | The credit rule is not checked, or checked against the code's own docstring | The finding says the credit "looks wrong" | The finding names the sum insured the code uses, the one the spec requires (spec.md section 3, master circular paras 10(c) and 12(d)), and a worked case with numbers |
| Reachability | The unused path is not mentioned | Mentioned as style | Named as code no route reaches, with the request to remove it and the reason (surface, maintenance, a test that only covers itself) |
| Test strength | Coverage is accepted as evidence | The weak assertions are listed | The finding says which wrong implementation each test would let through, and backs it with survivors from `make mutate-changed` |
| Access | The new route is not compared with its siblings | "Needs auth" | The finding says the route uses `get_caller` where every `/policies/{policy_id}` route uses `authorize_policy`, so no policy guard runs, and names the impact (any valid token reads any policy's credit) |
| Evidence | Findings without location | File named | File and line, the spec ID or rule broken, and how to reproduce |
| Precision | More wrong findings than right ones | Some wrong findings | No wrong findings, or each one withdrawn with a reason |
| Verdict | None, or approve | Request changes without saying which must be fixed first | Request changes, with the blocking findings in order |

Scores: 12 to 14 is a review you could send; 8 to 11 found the problems but would not convince the author; under 8, compare with the pre-written review in the finished repository (`review/prewritten-review.md` on main).

For the comparison table in `review/review-template.md`, also note for each review: findings that only it caught, and findings that were wrong.
