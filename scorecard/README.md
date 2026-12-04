# Scorecard

`make scorecard` runs every row in `scorecard/rows/*.toml` and prints them section by section, green or red. It works on main and in any lab workspace: a red row for a section the workspace has not reached yet is the expected state. `docs/facilitator_guide.md`, part 6, lists the rows and the section that turns each one green.

```bash
make scorecard                       # every row
make scorecard SCORECARD_ARGS="--block B3"
uv run --frozen python scripts/scorecard.py --list   # the rows and their commands, without running them
```

The runner writes each row's full output to `var/scorecard/logs/<row>.log` and a summary to `var/scorecard/result.json`. It exits 0 whatever the rows say; `--strict` makes it exit 1 unless every row is green.

## Row format

Each area owns one file, `scorecard/rows/<area>.toml`, with one `[[row]]` table per row:

```toml
[[row]]
name = "Faithfulness"            # printed as is; keep the existing row names
block = "B3"                     # the section that turns it green (B3 is Section 3); "B1, B2" when shared
command = "uv run --frozen python -m evals.gate faithfulness"
pass_when = "exit code 0"
needs_key = "OPENAI_API_KEY|ANTHROPIC_API_KEY"  # optional: a name or a list; A|B means either
timeout = 1200                   # optional, seconds (default 1200)
```

The command runs with bash from the repository root, the same way make runs a recipe, so `make <target>`, environment prefixes such as `HYPOTHESIS_PROFILE=ci uv run ...` and pipes all work. Rows are ordered by block, then by file name, then by their order in the file.

## `pass_when` rules

Join clauses with `and`. Every clause must hold for the row to be green.

| Clause | Green when |
|---|---|
| `exit code 0` | The command exits with that code (`exit status N` also works). |
| `no test skipped` | The output reports no skipped tests. A skipped test means the feature is not built yet, so the row stays red. |
| `no test failed` | The output reports no failed tests or errors. |
| `output contains "text"` | The text appears in the output. |
| `output does not contain "text"` | The text does not appear. |
| `output matches "regex"` | The regular expression matches a line of the output. |

A clause the runner cannot read makes the row red and names the clause, so a typo never shows as green.

## Rows that need a key

A row with `needs_key` is not run when a requirement is unset. Each requirement is a variable name, or alternatives joined by `|` (`OPENAI_API_KEY|ANTHROPIC_API_KEY` is met by either key). An unmet row shows as `needs key` with the variables to set, and counts as neither green nor red. The Faithfulness row (an LLM judge) is like this: without a model key the lab runs offline, and an offline number is never reported as the live one.

## Thresholds

Rows that compare a metric with a threshold (retrieval, faithfulness, mutation score, injection rate) take the threshold from the area's own files, written from the dry-run baseline. The runner only reads the exit code and output, so a threshold is changed in one place and never in the row definition.
