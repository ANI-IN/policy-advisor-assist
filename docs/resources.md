# Resources

Day 1 of the acceler Agentic AI Engineering Program, `policy-advisor-assist`.

Part 1 lists the external sources the day relies on and what each one is used for. Part 2 lists the provisioning sources checked during planning. Part 3 lists the official documentation of the tools the day uses. Part 4 says where things live. The repository's own `README.md`, `docs/runbook.md` and `scorecard/README.md` are the reference for commands, operations and the scorecard.

## 1. Sources behind the rules and the design

### Insurance rules (Section 1 wordings and rules engine, Section 4 credit rule)

| Source | URL | Used for | Status |
|---|---|---|---|
| IRDAI Master Circular on Health Insurance Business, ref IRDAI/HLT/CIR/PRO/84/5/2024, 29 May 2024: paras 8(b), 9, 10(c), 11, 12(d), 13; Chapter II D.II.5 and D.II.6; effective-date block; supersession by Annexure 6 | https://mail.caalley.com/irda24/Master_Circular_on_Health_Insurance_Business_29052024.pdf ; reproduction at https://taxguru.in/?p=918554 | Credits on grace-period renewal (8(b), 9); credits on migration and portability up to the previous sum insured (10(c), 11, 12(d)); moratorium (13); which terms apply (Chapter II D.II.6 and the effective-date block). The Section 4 pull request's credit helper contradicts 10(c) and 12(d) | Primary text read. Annexure 6 not read |
| IRDAI draft norms on proportionate deductions, 17 March 2020 | https://taxguru.in/corporate-law/modified-guidelines-product-filing-health-insurance-business-norms-proportionate-deductions.html | The synthetic wording's proportionate-deduction rule (planted gap 3, INV-5): associated medical expenses must be defined; pharmacy, implants and medical devices, and diagnostics excluded from the definition; no deduction where the hospital does not bill by room category; none on ICU charges | Draft text read |
| Final proportionate-deduction circular, 11 June 2020 | https://www.business-standard.com/article/companies/out-of-pocket-expenses-of-policyholders-to-fall-after-new-irdai-guidelines-120061200007_1.html ; https://teamleaseregtech.com/updates/article/9425/irdai-modifies-the-guidelines-on-product-filing-in-health-insurance-bu/ | Confirms the final circular followed the draft | Secondary. Status after May 2024 not verified; check it before delivery. The lab does not depend on it: the rule is in the synthetic wording's own definition |

Where the sources above are silent (the term-start version rule, waiting periods split by sum-insured slice, endorsement precedence), the rule is the course's own design and the synthetic wording says so.

### API engineering (Section 1 spec, non-functional requirements)

| Source | URL | Used for | Status |
|---|---|---|---|
| RFC 9457 Problem Details for HTTP APIs | https://www.rfc-editor.org/rfc/rfc9457 | Every error is `application/problem+json` with a stable type URI | Primary |
| Idempotency-Key header, IETF working-group draft (draft-09, 21 Nov 2026) | https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/ | Every POST accepts `Idempotency-Key`; the spec says it is a draft and pins the behaviour it relies on (same key and body returns the stored response; same key with a different body returns 422) | Primary |
| oasdiff | https://github.com/oasdiff/oasdiff | Breaking-change detection in `make contract-diff`: `openapi/v1.yaml` untouched, and `openapi/v2.yaml` against v1 (oasdiff in Docker, or a Python structural check without Docker) | Primary |
| Hypothesis | https://hypothesis.readthedocs.io/ | Property tests INV-1 to INV-5 and shrinking to a minimal counterexample | Primary |

### Claude Code and MCP (Section 2) and the opening context

| Source | URL | Used for | Status |
|---|---|---|---|
| Claude Code hooks | https://code.claude.com/docs/en/hooks | PreToolUse hook exit code 2 blocks the call and returns stderr to Claude (rule against hook) | Primary |
| User reports of exit code 2 not blocking in some versions | https://github.com/anthropics/claude-code/issues/23284 ; https://github.com/anthropics/claude-code/issues/13744 | Why the scorecard has a hook self-test on the pinned version | User reports, both closed as duplicates of https://github.com/anthropics/claude-code/issues/3514 |
| Claude Code MCP | https://code.claude.com/docs/en/mcp | Project-scoped servers in `.mcp.json`; `/mcp` and `claude mcp list` status, including approval of project servers | Primary |
| MCP Python SDK | https://py.sdk.modelcontextprotocol.io/v1/ ; https://pypi.org/project/mcp/ | FastMCP server, stdio and streamable HTTP transports, client sessions; the SDK version is pinned because v2 replaces the v1 client layering | Primary |
| MCP specification, stdio transport | https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio | A stdio server must write nothing but protocol messages to stdout (the planted Section 2 failure) | Primary |
| Andrej Karpathy, Software Is Changing (Again), keynote at Y Combinator AI Startup School, June 2025 | https://www.youtube.com/watch?v=LCEmiRjPEtQ | Opening context, slides 14 to 20: Software 1.0 (code), 2.0 (weights) and 3.0 (prompts), the map of GitHub and the Hugging Face model atlas | Primary (the talk itself, on the Y Combinator YouTube channel; title and channel checked on 5 December 2026) |

### Retrieval and evaluation (Section 3)

| Source | URL | Used for | Status |
|---|---|---|---|
| Qdrant Python client | https://github.com/qdrant/qdrant-client | Local mode runs the same code without a server, in memory (Colab) or on disk (fallback) | Primary |
| LangSmith regions | https://docs.langchain.com/langsmith/regions-faq | Managed cloud stores data in the US, EU or APAC regions, none in India; why only synthetic data goes into traces and why redaction comes before the trace (Section 5) | Primary |
| Colab Secrets | https://labs.thinktecture.com/secrets-in-google-colab-the-new-way-to-protect-api-keys/ ; https://www.analyticsvidhya.com/blog/2024/12/api-keys-in-google-colab/ | Keys in the Secrets panel, read with `google.colab.userdata.get`, access granted per notebook | Secondary; re-check the panel in Colab before delivery |

### Code review (Section 4)

| Source | URL | Used for | Status |
|---|---|---|---|
| mutmut | https://pypi.org/project/mutmut/ ; https://github.com/boxed/mutmut | Mutation testing of the rules package and the portability module; `make mutate-browse` to read survivors; it runs on Linux (the lab VM, WSL or the Colab runner `mutation_runner.ipynb`), or in a `python:3.12-slim` Docker container elsewhere | Primary |

### Security (Section 5)

| Source | URL | Used for | Status |
|---|---|---|---|
| OWASP Top 10:2025 | https://top10.owasp.org/2025/0x00_2025-Introduction/ ; https://www.theregister.com/2025/11/11/new_owasp_top_ten_broken/ | Web categories: Broken Access Control, Security Misconfiguration, Software Supply Chain Failures | Primary and secondary |
| OWASP Top 10 for LLM Applications | https://genai.owasp.org/llm-top-10/ ; https://cloudsecurityalliance.org/articles/the-owasp-top-10-for-llm-applications-2026-what-changed-and-why-it-matters | LLM categories: Prompt Injection, Improper Output Handling, Excessive Agency, Sensitive Information Disclosure, Vector and Embedding Weaknesses, Supply Chain. The 2026 edition renumbers them, so slides use names, not IDs | Secondary for the renumbering; confirm on the build date |
| Aadhaar format: 12 digits, Verhoeff check digit, first digit 2 to 9 | https://github.com/arthurdejong/python-stdnum/blob/master/stdnum/in_/aadhaar.py | The synthetic Aadhaar-format strings in claim notes and the PII scan | Secondary |

## 2. Provisioning sources (checked during planning)

| Source | URL | Used for |
|---|---|---|
| Docker Desktop licence | https://docs.docker.com/subscription/desktop-license/ ; https://www.docker.com/pricing/faq | Laptop route: Docker Desktop needs a paid subscription for commercial use above the size thresholds on this page; alternatives are an existing subscription, Docker Engine on Linux or WSL 2, or the no-Docker path |
| Claude Code on Amazon Bedrock | https://code.claude.com/docs/en/amazon-bedrock | If the program runs Claude Code through Bedrock; model availability in the chosen region is checked in the Bedrock console |
| LangSmith cloud and self-hosting | https://docs.langchain.com/langsmith/regions-faq ; https://docs.langchain.com/langsmith/cloud | Data residency: the managed cloud has US, EU and APAC regions and no India region |

## 3. Official documentation of tools the day uses

These support `docs/prework.md` and the sections. Each is the tool's own documentation.

| Tool | URL | Where it is used |
|---|---|---|
| uv | https://docs.astral.sh/uv/ | Pre-work 4.1; `make install` |
| ruff | https://docs.astral.sh/ruff/ | Pre-work 4.1; `make lint` and the edit hook |
| pyright | https://github.com/microsoft/pyright | Pre-work 4.1, 4.2; `make typecheck` |
| Python `typing` | https://docs.python.org/3/library/typing.html | Pre-work 4.2 |
| Pydantic | https://pydantic.dev/docs/validation/latest/get-started/ | Pre-work 4.3 |
| FastAPI | https://fastapi.tiangolo.com/ | Pre-work 4.4 |
| pytest | https://docs.pytest.org/en/stable/ | Pre-work 4.5 |
| Python `asyncio` | https://docs.python.org/3/library/asyncio.html | Pre-work 4.6 |
| Claude Code setup | https://code.claude.com/docs/en/setup | Laptop route |
| Claude Code CLI reference | https://code.claude.com/docs/en/cli-reference | Section 1 plan mode (`--permission-mode plan`); Section 4 `make reviewer` (`--settings`, `--append-system-prompt`) |
| MCP inspector | https://github.com/modelcontextprotocol/inspector | Section 2, `make mcp-inspect` (optional) |

## 4. Where things live

| Material | Location |
|---|---|
| Sections, in agenda order: README, demos, lab starter files | `sections/01-spec-driven-development/` to `sections/05-security-and-owasp/` |
| Section 3 notebooks | `sections/03-rag-and-vector-databases/rag_lab.ipynb` (learner) and `rag_lab_completed.ipynb`; the data bundle `rag_lab_bundle.zip` is a release asset (`make bundle` builds it) |
| Section 4 mutation runner | `sections/04-ai-written-code-evaluation/mutation_runner.ipynb`, with `portability-credit-pull-request.zip` from the release |
| Pre-work and its self-check notebook | `docs/prework.md`, `docs/prework_python_for_ts.ipynb` |
| Learner guide, facilitator guide, this page | `docs/learner_guide.md`, `docs/facilitator_guide.md`, `docs/resources.md` |
| Runbook, architecture, ADRs | `docs/runbook.md`, `docs/architecture.md`, `docs/adr/` |
| Make targets | `make help`, and the table in `README.md` |

The release assets are at `https://github.com/ANI-IN/policy-advisor-assist/releases/tag/day1-v1`.

### Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /wordings` | Ingest a wording as a clause tree; idempotent on content hash; all or nothing |
| `GET /policies/{id}` | A policy, for an entitled caller |
| `GET /policies/{id}/clauses?as_of=` | Clauses in force for a policy on a date |
| `POST /coverage/evaluate` | Covered, covered with limits, not covered or insufficient information; payable amount; reasons citing clause and version |
| `GET /audit/{decision_id}`, `POST /audit/{decision_id}/replay` | Read and replay a decision's audit record |
| `POST /advisor/ask` | Advisor question answered with citations; money questions routed to `/coverage/evaluate` (Section 3) |
| `POST /advisor/search` | Retrieval only, behind the MCP `search_clauses` tool (Section 3) |
| `GET /policies/{id}/portability-credit` | Added by the Section 4 pull request; entitlement check added in Section 5 |
| `GET /healthz`, `GET /readyz` | Liveness and readiness |

### Settings

`PA_DATABASE_URL` (default `sqlite:///./var/pa.db`), `PA_QDRANT_URL` (unset), `PA_QDRANT_PATH` (default `./var/qdrant`), `PA_EMBEDDINGS_PROVIDER` (`fastembed` default, or `openai`), `PA_EMBEDDINGS_MODEL` (default `BAAI/bge-small-en-v1.5`), `PA_RERANKER_MODEL` (default `Xenova/ms-marco-MiniLM-L-6-v2`), `PA_LLM_PROVIDER` (`auto` default: Anthropic when `ANTHROPIC_API_KEY` is set, otherwise OpenAI when `OPENAI_API_KEY` is set, otherwise offline), `PA_LLM_MODEL`, `PA_LOG_LEVEL`, `PA_API_BASE_URL` (default `http://localhost:8000`). Keys: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `LANGSMITH_API_KEY` (LangSmith logging only when set). `.env.example` lists every setting.
