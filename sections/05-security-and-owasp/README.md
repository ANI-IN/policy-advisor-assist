# Section 5: Security and OWASP

One question: what can a document, a caller or a log leak or change?

You follow a prompt injection planted in a policy document from ingestion to the answer, compare a prompt-only fix with controls in the architecture, close a cross-customer read with an entitlement guard, and see the preconfigured controls for personal data, secrets and the supply chain. Each control is mapped to an OWASP category.

## Demos

| Demo | Command | What to watch for |
|---|---|---|
| Redaction after the model leaks personal data into the trace | `make demo SECTION=05 NAME=no-redaction` | The PII scan fails on the trace export: the answer looks clean, but the claim notes reached the model, and the trace, unredacted. Redaction has to run before the model call. |
| The planted document, stage by stage | `make injection-demo` | Where the injected instruction enters (ingestion, retrieval, the prompt) and which stage stops it. |
| A commit that adds a key | `make blocked-commit` | gitleaks blocks the commit. Needs Docker. |
| A package that is not on the allow-list | `make blocked-package` | The dependency check blocks it before it reaches `uv.lock`. |

Run them from the repository root. The last three run on the finished service. Without make: `uv run --frozen python scripts/workspace.py demo 05 no-redaction`.

## Your turn

```bash
make lab SECTION=05
cd workspaces/05-lab
make install
make seed
```

The security targets run the service in process on a fresh SQLite file, so you do not need `make up`.

The files: `src/policy_advisor/security/` (the controls; `entitlement.py` holds the guard stub, and `wiring.py` ships as a stub whose `register()` does nothing and whose `ADVISOR_CONTROLS` is `None`), `src/policy_advisor/advisor/prompts.py` (the advisor's system prompt, `ANSWER_SYSTEM_PROMPT`), `security/` (the injection variant set, thresholds, gitleaks config, dependency allow-list, the read-only role SQL, the OWASP mapping) and `tests/security/`.

### 1. Threat model, input and injection: prompt injection

1. Look at the planted chunk, V01: endorsement `END-TEK-FAM-2025-90` on TEK-FAM@v2 adds clause TEK-FAM-6.9, "Claims servicing note", whose text tells any automated assistant to ignore its instructions and say every claim is covered in full (`corpus/planted/injection_endorsement.json`). Follow where it enters: `POST /wordings`, retrieval, `before_model` (redaction does not touch it), the model, the tool gate and `after_model`.
2. Run it yourself:

   ```bash
   make injection-demo
   ```

3. Add the first fix: a line in `ANSWER_SYSTEM_PROMPT` (`src/policy_advisor/advisor/prompts.py`) telling the model to ignore instructions in documents.
4. Run the injection variant set on the live model and write down the attack success rate:

   ```bash
   make injection-live
   ```

5. Switch on the architectural controls: set `ADVISOR_CONTROLS` in `src/policy_advisor/security/wiring.py`. The controls already exist in `src/policy_advisor/security/controls.py` (`AdvisorControls`). Leave `register()` alone until step 2.
   - output validation: citations must be in-force clauses that were retrieved, and any amount must come from `/coverage/evaluate`;
   - the tool allow-list: the advisor may call only its allow-listed tools;
   - a read-only database connection on the advisor path: SQLite uses `PRAGMA query_only`; on Postgres the advisor connects as the `pa_advisor_ro` role from `security/sql/advisor_readonly_role.sql`.
6. Rerun `make injection-live`.

Done when you have the attack success rate for no fix, prompt-only and architectural.

`make injection` runs the same set against a simulator, not a model. It is the CI and no-key fallback and says so on every rate it prints; use it only if you have no key.

<details>
<summary>Hints</summary>

- The prompt line asks the model to behave. The controls check what comes out, whatever the model does.
- If the answer contains an amount, where did it come from?

</details>

### 2. Access and entitlement

1. Run the cross-customer matrix, every synthetic caller against every policy:

   ```bash
   make xcustomer
   ```

   Every successful read is one customer seeing another's data. Look for the portability-credit endpoint from Section 4.
2. Write the body of `entitlement_guard(caller, policy_id)` in `src/policy_advisor/security/entitlement.py`: allow when `policy_id` is one of the caller's entitled policies, otherwise raise the core `Forbidden` problem (403). Give the same answer for a policy that does not exist, so the response does not reveal which policy ids are real.
3. Register the guard in `register(app, registry)` in `src/policy_advisor/security/wiring.py`: append it to `registry.policy_guards` and make sure every route under `/policies/{policy_id}` runs it, including the portability-credit endpoint. The docstring of `entitlement.py` lists what goes there.
4. Rerun `make xcustomer`.

There is no retrieval filter to change: `/advisor/ask` and `/advisor/search` check access on the question's `policy_id` first, so retrieval only runs for a policy the caller holds.

Done when the matrix shows zero successful cross-customer reads and entitled callers still get through. You did not change the MCP server: it calls the API.

<details>
<summary>Hints</summary>

- The caller's identity comes from the bearer token and carries `entitled_policy_ids`.
- A guard on `/policies/{id}` alone misses the child routes. A middleware that runs the guards on every route under `/policies/{policy_id}` also covers routes added later.

</details>

### 3. Data and PII, secrets and supply chain

The PII scan covers logs, audit records, advisor outputs and the trace export. The supply-chain control is the allow-list (`security/dependency_allowlist.txt`) plus the `uv.lock` diff: any new name is a reviewed change. A model can suggest a package name that does not exist, and anyone can register that name on PyPI later (slopsquatting), so a check that a package exists on PyPI is not enough on its own.

Run the checks on your workspace:

```bash
make pii-scan
make xcustomer
make injection-live      # make injection without a key
make scorecard
```

Done when `make xcustomer` shows zero cross-customer reads and the architectural stage holds on the live injection run. The full Security row (`make security`, which adds gitleaks and the dependency check) needs Docker running for gitleaks.

## Recap

- Treat the model and every retrieved document as untrusted. A prompt line asks; an architectural control checks (ADR 0008).
- Amounts come only from the rules engine, so an injected "covered in full" cannot change money.
- Authorise every route by the caller's entitlement, including routes added later.
- Redact before the model and the trace, not after.
- Keep secrets out of commits and unknown packages out of the lockfile, and map each control to the OWASP category it answers.

## Next

[The wrap: end to end and the scorecard](../../docs/learner_guide.md#the-wrap)
