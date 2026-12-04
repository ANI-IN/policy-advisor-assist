# ADR 0003: Rules that must hold are enforced by hooks, permissions and CI; CLAUDE.md is guidance

- Status: accepted
- Section: 2, CLAUDE.md, skills, hooks and MCP
- Code: `CLAUDE.md`, `.claude/settings.json`, `.claude/hooks/`, `.github/workflows/ci.yml`

## Context

Several people and several agent sessions change this repository. Some rules are preferences (naming, test style). Others must hold every time: the published contract `openapi/v1.yaml` is never edited in place, `.env` is never read, no package is added outside the lockfile. An agent reads CLAUDE.md as context, and context can lose to the shortest path to a passing test.

## Options

| Option | What it gives | What it costs |
|---|---|---|
| Instructions only (CLAUDE.md) | Cheap; explains the why; covers rules that need judgment. | Nothing stops a run that ignores it. |
| Hooks | A PreToolUse hook sees the tool call before it runs and can block it with exit code 2, returning the reason to the agent. | Only covers tool calls the hook matches; the hook itself must be tested on the pinned Claude Code version. |
| Permissions | Allow, ask or deny tool calls by pattern in `.claude/settings.json`. | Prefix matching; a layer, not a sandbox. |
| CI gates | Runs for everyone on every push, whatever tool made the change. | Feedback arrives after the change is pushed. |
| All four, layered | Guidance for judgment; hooks and permissions for the agent session; CI for everything else. | Four places to keep consistent. |

## Decision

All four, layered. CLAUDE.md explains each rule and marks the ones that are enforced. A PreToolUse hook blocks writes to `openapi/v1.yaml` and reads of `.env`. Permissions deny `.env`, `uv.lock`, `git push`, network fetches and package installs. CI runs the contract check, gitleaks and the tests on every push.

## Consequences

- A rule that matters is written in two places: CLAUDE.md for the reason, and an enforcing check.
- Public reports describe exit code 2 not blocking in some Claude Code versions, so the scorecard's Hooks row runs a hook self-test on the pinned version.

## Evidence in the lab

The same task is run five times with the rule in CLAUDE.md only and five times with the hook in place, counting the runs that edited `openapi/v1.yaml`. The counts come from live runs on the pinned Claude Code version at the dry-run.
