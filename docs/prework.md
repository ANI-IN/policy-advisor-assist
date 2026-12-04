# Pre-work

Day 1 of the acceler Agentic AI Engineering Program, `policy-advisor-assist`.

Finish this the day before Day 1. It takes about 90 minutes: 15 for the environment check, 10 for the Colab check, 20 for the reading, and 45 for the self-check notebook. There is no Python refresher in class; this pre-work replaces it.

## Checklist

- [ ] Lab VM: signed in, `make precheck` green (section 1).
- [ ] Colab: notebook opens, runs, and the Secrets panel is available (section 3).
- [ ] Read "Python for TypeScript engineers" (section 4).
- [ ] Self-check notebook `prework_python_for_ts.ipynb`: 8 of 8 checks pass (section 5).
- [ ] Send the program team your `make precheck` result and your self-check total.

## 1. The lab VM and `make precheck`

The program runs on hosted Linux VMs built from one pre-baked image. Your VM already has the toolchain, the repository `policy-advisor-assist`, the Docker images and the models. You install nothing on it.

1. Sign in to your VM with the access details the program team sends you.
2. Open a terminal and go to the repository:

   ```bash
   cd policy-advisor-assist
   ```

3. Run the environment check:

   ```bash
   make precheck
   ```

`make precheck` runs the real toolchain rather than printing versions, because endpoint security policies can block a tool that is installed but not allowed to run. It checks that git, make, uv, Python 3.12, the project environment, the test runners (pytest, ruff and pyright, started as `python -m` modules), the pre-downloaded models, Docker and the service images, the ports, Claude Code and the free disk space all start and do their job on this machine. Each check prints one line marked PASS, FAIL, WARN, SKIP or OPT (an optional key that is not set), with a fix under every FAIL and WARN. The last line reads `precheck: green` when nothing failed; warnings do not make it red.

A common warning is `localhost`: on some machines a connection to `localhost` tries IPv6 first and stalls. The run stays green; use `127.0.0.1` instead of `localhost` in any URL you set, as the fix line says.

**If it fails**, copy the whole output and send it to the program team the same day. Do not try to fix a VM yourself; the team will repair it or give you a spare.

The repository's `README.md` lists every make target, and `docs/runbook.md` covers starting, resetting and re-seeding the stack. You do not need to read them before the day.

## 2. Laptop route (only if the program team asks you to use it)

The default is the VM. If you are told to work on your own laptop instead, install the following, then run `make precheck` as above.

| Tool | Why | Notes |
|---|---|---|
| Git | The repository | Any recent version |
| Python 3.12 | The service and tests | uv can install it for you |
| uv | Packages and environments (pnpm for Python) | See section 4.1 |
| make | Every lab command is a make target | GNU make. On plain Windows `make precheck` cannot run and the make check fails; use WSL 2 |
| Docker engine | Postgres 16 and Qdrant through Docker Compose | See the licence note below |
| Claude Code | Sections 1, 2, 4 and 5 | Install from the Claude Code setup page; the program team tells you which sign-in route to use |

**Windows.** Work inside WSL 2 (Ubuntu), where `sudo apt install make` adds GNU make. WSL 2 also gives you a Linux Docker engine, and Linux for the mutation-testing step in Section 4, which the lab runs on Linux. Some Windows machines block programs inside `.venv` (an Application Control message); the lab runs tests as `uv run --frozen python -m pytest` for that reason, and if precheck still reports the test runners blocked, use the lab VM. A presenter who runs the demo on Windows without WSL or a VM follows `docs/local_setup_windows.md`.

**Docker licence.** Docker Desktop needs a paid subscription for commercial use at larger organisations; the employee and revenue thresholds are on Docker's licence page (see `docs/resources.md`). On a company laptop use your organisation's existing Docker subscription, or Docker Engine inside WSL 2 or Linux. Most of the lab does not need Docker: by default the service uses SQLite (`PA_DATABASE_URL`) and Qdrant local mode on disk (`PA_QDRANT_PATH`). Docker is needed for the Compose stack (`make up`, with Postgres 16 and Qdrant), the gitleaks check in Section 5, and mutation testing on a machine that is not Linux.

After installing, in the repository folder:

```bash
make install        # uv sync --frozen from the committed lockfile
make models         # downloads the embedding and reranker models into ./var/models
make seed           # migrates the database and loads the synthetic corpus
make precheck
```

## 3. Colab account check

Section 3 runs in Google Colab, and so does the self-check notebook in section 5.

1. Go to `https://colab.research.google.com` and sign in with the Google account you will use on the day.
2. Open the self-check notebook: File, then Upload notebook, and choose `docs/prework_python_for_ts.ipynb` from the repository. Or open it straight from GitHub: `https://colab.research.google.com/github/ANI-IN/policy-advisor-assist/blob/main/docs/prework_python_for_ts.ipynb`.
3. Run the install cell and the setup cell, the first two code cells. The setup cell prints the Python and Pydantic versions and `Setup done.`
4. Find the Secrets panel: the key icon in the left sidebar. On the day you will choose **Add new secret** there and add `OPENAI_API_KEY` (or `ANTHROPIC_API_KEY`) and, for traces, `LANGSMITH_API_KEY`, then switch on **Notebook access** for each. If your key cannot use the default model, you also add `PA_LLM_MODEL`; the notebook lists the models your key can use. Code reads secrets with `google.colab.userdata.get`. Never type a key into a cell. You do not need a key for the pre-work.

**If Colab is blocked** on your network, or your account cannot open it, tell the program team. Section 3 then runs locally from the repository with the same notebook.

## 4. Python for TypeScript engineers

Day 1 is in Python. You already know the ideas; this section maps the tools and the syntax. Each part has a side-by-side example. The self-check notebook in section 5 has runnable versions and exercises.

### 4.1 uv is pnpm

| pnpm | uv |
|---|---|
| `package.json` | `pyproject.toml` |
| `pnpm-lock.yaml` | `uv.lock` (committed in the course repository) |
| `node_modules/` | `.venv/`, one virtual environment per project |
| `pnpm install` | `uv sync` |
| `pnpm add zod` | `uv add pydantic` |
| `pnpm add -D vitest` | `uv add --dev pytest` |
| `pnpm exec vitest` | `uv run python -m pytest` |
| `pnpm dlx some-tool` | `uvx some-tool` |
| `.nvmrc` | `.python-version` |

```bash
# TypeScript project                 # Python project
pnpm install                         uv sync
pnpm exec vitest run                 uv run python -m pytest
pnpm exec tsc --noEmit               uv run python -m pyright
```

`uv run` checks that the environment matches the lockfile, then runs the command inside it, so you rarely activate the virtual environment yourself. The `python -m` form runs a tool as a module of the project's Python rather than through its own launcher program, which some endpoint policies block. On Day 1 you mostly type `make` targets (`make install`, `make test`, `make scorecard`), which call `uv run --frozen python -m ...` for you.

Two more tools you will see: ruff is the linter and formatter (ESLint and Prettier in one), and pyright is the type checker (`tsc --noEmit`). The repository runs them as `make lint` and `make typecheck`, and a Claude Code hook runs ruff and the fast tests on every Python file Claude edits.

### 4.2 Type hints are TypeScript types that do not run

```ts
// TypeScript
type LineKind = "room" | "icu" | "diagnostics";
interface LineItem { kind: LineKind; amount: number }

function total(lines: LineItem[], kind?: LineKind): number {
  return lines.filter(l => !kind || l.kind === kind)
              .reduce((s, l) => s + l.amount, 0);
}
```

```python
# Python
from typing import Literal, TypedDict

LineKind = Literal["room", "icu", "diagnostics"]


class LineItem(TypedDict):
    kind: LineKind
    amount: int


def total(lines: list[LineItem], kind: LineKind | None = None) -> int:
    return sum(l["amount"] for l in lines if kind is None or l["kind"] == kind)
```

| TypeScript | Python |
|---|---|
| `string \| null` | `str \| None` |
| `undefined` | no equivalent; a missing dict key raises `KeyError`, `d.get(k)` returns `None` |
| `number[]` | `list[int]` |
| `Record<string, number>` | `dict[str, int]` |
| `"a" \| "b"` | `Literal["a", "b"]` |
| `interface` (structural) | `TypedDict` for dict shapes, `Protocol` for structural method types |
| `x ?? y` | `x if x is not None else y` |
| `===` | `==`; use `is` only to compare with `None` |

The difference that matters: TypeScript refuses to compile when types are wrong; Python runs the code anyway. Hints are checked by pyright, and libraries such as Pydantic and FastAPI read them at runtime to validate data. A function annotated `(a: int, b: int) -> int` called with two strings concatenates them without complaint.

### 4.3 Pydantic is Zod

```ts
// Zod
const Claim = z.object({
  policyId: z.string().regex(/^P-\d{4}$/),
  admissionDate: z.coerce.date(),
  days: z.number().int().min(1),
});
type Claim = z.infer<typeof Claim>;
const claim = Claim.parse(body);          // throws ZodError
```

```python
# Pydantic v2
from datetime import date
from pydantic import BaseModel, Field


class Claim(BaseModel):
    policy_id: str = Field(pattern=r"^P-\d{4}$")
    admission_date: date
    days: int = Field(ge=1)


claim = Claim.model_validate(body)  # raises ValidationError
```

| Zod | Pydantic v2 |
|---|---|
| `z.object({...})` plus `z.infer` | one `BaseModel` class is both the schema and the type |
| `.parse(obj)` | `Model.model_validate(obj)` |
| parse a JSON string | `Model.model_validate_json(text)` |
| `.safeParse` | `try` / `except ValidationError` |
| `z.number().min(1)` | `Field(ge=1)` |
| `z.enum([...])` | `Literal[...]` |
| to JSON Schema | `Model.model_json_schema()` |
| plain object out | `m.model_dump()` |

By default Pydantic converts compatible input: the string `"3"` becomes the integer `3` and `"2026-03-10"` becomes a `date`. Zod rejects `"3"` for `z.number()` unless you use `z.coerce`.

On Day 1 the service's request and response models are Pydantic models, and the committed OpenAPI contract `openapi/v1.yaml` is generated from them and checked in CI.

### 4.4 FastAPI is Express or Nest with validation built in

```ts
// Express
app.get("/policies/:id/clauses", (req, res) => {
  const asOf = req.query.as_of as string;
  res.json(resolveClauses(req.params.id, asOf));
});

app.post("/coverage/evaluate", (req, res) => {
  const parsed = Claim.safeParse(req.body);
  if (!parsed.success) return res.status(422).json(parsed.error);
  res.json(evaluate(parsed.data));
});
```

```python
# FastAPI
@app.get("/policies/{policy_id}/clauses")
def get_clauses(policy_id: str, as_of: date) -> list[Clause]:
    return resolve_clauses(policy_id, as_of)


@app.post("/coverage/evaluate")
def evaluate_coverage(claim: Claim) -> Decision:
    return evaluate(claim)
```

| Express or Nest | FastAPI |
|---|---|
| `app.get(path, handler)` or `@Get()` | `@app.get(path)` on a function |
| `req.params.id` | a parameter whose name matches `{policy_id}` in the path |
| `req.query.as_of` | any other simple parameter, here `as_of: date`, parsed and validated |
| validation middleware or `ValidationPipe` | automatic: a Pydantic-typed parameter is the JSON body |
| Nest providers and dependency injection | `Depends(...)` |
| Swagger setup | generated: `/openapi.json` and interactive docs at `/docs` |

FastAPI answers 422 when validation fails, before your function runs. The Day 1 service turns every error into an RFC 9457 problem details response (`application/problem+json`) with a stable type URI per error; the spec defines the shapes.

### 4.5 pytest is Jest or Vitest

```ts
// Vitest
import { describe, it, expect } from "vitest";

it.each([[100_000, 2_000], [1_000_000, 5_000]])(
  "room rent limit for %i", (si, expected) => {
    expect(roomRentLimit(si)).toBe(expected);
  });

it("rejects zero days", () => {
  expect(() => Claim.parse({ ...good, days: 0 })).toThrow();
});
```

```python
# pytest
import pytest
from pydantic import ValidationError


@pytest.mark.parametrize("si, expected", [(100_000, 2_000), (1_000_000, 5_000)])
def test_room_rent_limit(si, expected):
    assert room_rent_limit(si) == expected


def test_rejects_zero_days():
    with pytest.raises(ValidationError):
        Claim.model_validate({**GOOD, "days": 0})
```

| Jest or Vitest | pytest |
|---|---|
| `*.test.ts` | files named `test_*.py`, functions named `test_*` |
| `expect(a).toBe(b)` | `assert a == b`; pytest shows both sides on failure |
| `toThrow` | `with pytest.raises(Error):` |
| `test.each` | `@pytest.mark.parametrize` |
| `beforeEach`, shared setup | fixtures: `@pytest.fixture` functions, requested by parameter name |
| `-t "name"` | `-k name` |
| fast-check (property tests) | Hypothesis |

On Day 1 you will meet two pytest features that have no everyday Jest equivalent. Acceptance tests carry a marker naming the spec line they prove, such as `@pytest.mark.spec("AC-RES-03")`. Invariants are Hypothesis property tests: Hypothesis generates many inputs and, when one fails, shrinks it to a minimal counterexample before reporting it.

### 4.6 async and await

```ts
// TypeScript
async function fetchPolicies(ids: string[]) {
  return Promise.all(ids.map(id => fetchPolicy(id)));
}
```

```python
# Python
import asyncio


async def fetch_policies(ids: list[str]) -> list[dict]:
    return list(await asyncio.gather(*(fetch_policy(i) for i in ids)))


asyncio.run(main())  # a script starts its own event loop
```

| TypeScript | Python |
|---|---|
| `async function` | `async def` |
| `Promise.all` | `asyncio.gather` |
| promisified `setTimeout` | `await asyncio.sleep(seconds)` |
| the event loop always runs | a script starts one with `asyncio.run(...)` |

Calling an `async def` function creates a coroutine and runs nothing until it is awaited. Notebooks (Colab, Jupyter) already run an event loop, so there you `await` at the top level of a cell and `asyncio.run` fails. A blocking call inside an `async def` stalls every other task, as a long synchronous loop does in Node. FastAPI accepts both `async def` and plain `def` handlers and runs plain `def` handlers in a thread pool.

### 4.7 Money is never a float

JavaScript's `number` and Python's `float` are the same binary floating point, with the same `0.1 + 0.2` result. The Day 1 service keeps amounts in whole rupees as integers and rounds every division down with `//`, so a float never touches money. When you need decimal fractions in your own code, use `decimal.Decimal`, built from strings or integers and rounded explicitly.

```python
payable = pre_copay_payable * (100 - copay_percent) // 100  # whole rupees, rounded down
```

## 5. Self-check notebook

Open `prework_python_for_ts.ipynb` in Colab (section 3, step 2). It needs no key and no repository access. It has eight short exercises, each with a check cell that prints `PASS` or `FAIL` and a reason:

1. Type hints: the synthetic Alder Basic room-rent limit.
2. Dicts and comprehensions: totals by line kind and the exempt total.
3. Pydantic: a `Claim` model with validation rules.
4. What FastAPI does with a request body: 200 or 422.
5. Tests that fail on deliberately broken code, a small preview of mutation testing.
6. A property checked over many generated inputs: payable never exceeds billed.
7. `asyncio.gather` for concurrent calls.
8. uv commands for pnpm users.

The last cell prints your total. Aim for 8 of 8, and send the total to the program team with your `make precheck` result. Reference solutions are at the end of the notebook; try each exercise first.
