"""Run the lab notebooks top to bottom the way Colab would, outside the repository.

    <fresh venv>/python evals/execute_notebooks.py --workdir DIR --bundle ZIP NOTEBOOK...

Needs only ``nbclient``, ``nbformat`` and ``ipykernel`` in the venv it runs from; the
notebook's own install cell installs everything else from the bundle. Each notebook runs in
``--workdir`` (outside the repository, so the notebook takes the bundle path), with the bundle
copied next to it, and is written back with its outputs as ``<name>.executed.ipynb``. Exits 1
when a cell raises.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError


def run(notebook: Path, workdir: Path, timeout: int) -> dict[str, object]:
    nb = nbformat.read(str(notebook), as_version=4)
    started = time.perf_counter()
    client = NotebookClient(
        nb, timeout=timeout, kernel_name="python3", resources={"metadata": {"path": str(workdir)}}
    )
    error = None
    try:
        client.execute()
    except CellExecutionError as exc:
        error = str(exc).splitlines()[-1] if str(exc) else repr(exc)
    seconds = round(time.perf_counter() - started, 1)
    out = workdir / f"{notebook.stem}.executed.ipynb"
    nbformat.write(nb, str(out))
    code_cells = [c for c in nb.cells if c.cell_type == "code"]
    executed = sum(1 for c in code_cells if c.get("execution_count"))
    errors = sum(
        1 for c in code_cells for o in c.get("outputs", []) if o.get("output_type") == "error"
    )
    return {
        "notebook": notebook.name,
        "seconds": seconds,
        "code_cells": len(code_cells),
        "executed": executed,
        "errors": errors,
        "error": error,
        "output": str(out),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("notebooks", nargs="+", type=Path)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args(argv)
    results = []
    for notebook in args.notebooks:
        workdir = args.workdir / notebook.stem
        if workdir.exists():
            shutil.rmtree(workdir)
        workdir.mkdir(parents=True)
        shutil.copy(args.bundle, workdir / args.bundle.name)
        results.append(run(notebook.resolve(), workdir.resolve(), args.timeout))
        print(json.dumps(results[-1]), flush=True)
    return 0 if all(r["errors"] == 0 and r["error"] is None for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
