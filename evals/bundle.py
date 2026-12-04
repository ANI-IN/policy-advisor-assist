"""Build the section 3 data bundle for the Colab lab (``make bundle``).

    uv run --frozen python -m evals.bundle --out var/bundle

Writes ``rag_lab_bundle.zip``, one folder ``rag_lab/`` inside:

- ``corpus/``: the synthetic wordings, policies and the three question sets;
- ``chunks/``: both chunkings of every wording, one JSON line per chunk with its payload;
- ``cache/``: the embedding and reranker-score caches, so the lab embeds nothing;
- ``wheel/``: the ``policy_advisor`` package for the lab, with the four exercise functions
  stubbed (``evals/stubs.py``) and without the HTTP service modules;
- ``requirements.txt``: the pinned packages the install cell installs;
- ``thresholds.toml`` and ``MANIFEST.json``.

The zip is deterministic: entries sorted, fixed timestamps, so a rebuild of the same inputs
gives the same bytes.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import zipfile
from collections.abc import Iterable
from pathlib import Path

from evals.stubs import EXERCISES, stub_module
from policy_advisor.retrieval.chunking import build_chunks
from policy_advisor.retrieval.corpus import Corpus

ROOT = Path(".")
NAME = "rag_lab_bundle.zip"
WHEEL_VERSION = "1.0.0+lab"
WHEEL_NAME = f"policy_advisor_assist-{WHEEL_VERSION}-py3-none-any.whl"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)
SYNTHETIC = (
    "Synthetic data for the acceler training lab. Fictitious insurers, plans, policies and "
    "people; not real insurance terms; not for use with real customer data."
)

#: Pinned to uv.lock. Colab already has numpy; fastembed brings onnxruntime and tokenizers.
REQUIREMENTS = (
    "fastembed==0.9.1",
    "qdrant-client==1.20.0",
    "rank-bm25==0.2.2",
    "pydantic==2.14.4",
    "pydantic-settings==2.16.4",
)

WHEEL_PACKAGES = ("domain", "resolve", "retrieval", "advisor")
WHEEL_MODULES = ("__init__.py", "settings.py", "logging.py")
#: The HTTP service modules: they need FastAPI and the database, which the lab does not use.
WHEEL_EXCLUDE = ("advisor/api.py", "advisor/service.py", "advisor/schemas.py")
CORPUS_FILES = ("insurers.json", "plans.json", "policies.json", "manifest.json")


def _info(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name, FIXED_TIME)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    return info


def _zip(entries: Iterable[tuple[str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(entries):
            archive.writestr(_info(name), data)
    return buffer.getvalue()


def lab_wheel(root: Path = ROOT) -> bytes:
    """The package with the exercises stubbed, as a wheel built without a build backend."""
    package = root / "src" / "policy_advisor"
    stubbed = {
        str(e.path.relative_to(Path("src") / "policy_advisor")).replace("\\", "/"): e
        for e in EXERCISES
    }
    files: dict[str, bytes] = {}
    paths = [package / m for m in WHEEL_MODULES]
    for name in WHEEL_PACKAGES:
        paths += sorted((package / name).rglob("*.py"))
    for path in paths:
        relative = path.relative_to(package).as_posix()
        if relative in WHEEL_EXCLUDE:
            continue
        if relative in stubbed:
            data = stub_module(root, stubbed[relative]).encode("utf-8")
        else:
            data = path.read_bytes()
        files[f"policy_advisor/{relative}"] = data
    dist = f"policy_advisor_assist-{WHEEL_VERSION}.dist-info"
    files[f"{dist}/METADATA"] = (
        "Metadata-Version: 2.1\n"
        "Name: policy-advisor-assist\n"
        f"Version: {WHEEL_VERSION}\n"
        "Summary: Lab build of policy_advisor for the acceler RAG lab (synthetic data only)\n"
        "Requires-Python: >=3.12\n"
    ).encode()
    files[f"{dist}/WHEEL"] = (
        b"Wheel-Version: 1.0\nGenerator: evals.bundle\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    )
    record = []
    for name, data in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        record.append(f"{name},sha256={digest},{len(data)}")
    record.append(f"{dist}/RECORD,,")
    files[f"{dist}/RECORD"] = ("\n".join(record) + "\n").encode()
    return _zip(files.items())


def chunk_lines(corpus: Corpus, chunker: str) -> bytes:
    rows = []
    for chunk in build_chunks(corpus.all_versions(), chunker):
        rows.append(
            json.dumps(
                {
                    **chunk.payload(),
                    "title": chunk.title,
                    "plan_name": chunk.plan_name,
                    "holds": sorted([list(k) for k in chunk.holds], key=str),
                    "segments": [[*s.key, s.start, s.end, s.fraction] for s in chunk.segments],
                    "text": chunk.text,
                },
                ensure_ascii=False,
            )
        )
    return ("\n".join(rows) + "\n").encode("utf-8")


def build(root: Path = ROOT) -> tuple[bytes, dict[str, int]]:
    corpus_dir = root / "corpus" / "out"
    corpus = Corpus.load(corpus_dir)
    entries: dict[str, bytes] = {}
    for name in CORPUS_FILES:
        entries[f"rag_lab/corpus/{name}"] = (corpus_dir / name).read_bytes()
    for folder in ("wordings", "questions"):
        for path in sorted((corpus_dir / folder).glob("*.json")):
            entries[f"rag_lab/corpus/{folder}/{path.name}"] = path.read_bytes()
    for chunker in ("clause-aware", "fixed-500"):
        entries[f"rag_lab/chunks/{chunker}.jsonl"] = chunk_lines(corpus, chunker)
    for path in sorted((root / "evals" / "cache").glob("*.npz")):
        entries[f"rag_lab/cache/{path.name}"] = path.read_bytes()
    entries[f"rag_lab/wheel/{WHEEL_NAME}"] = lab_wheel(root)
    entries["rag_lab/requirements.txt"] = ("\n".join(REQUIREMENTS) + "\n").encode()
    entries["rag_lab/thresholds.toml"] = (root / "evals" / "thresholds.toml").read_bytes()
    sizes = {name: len(data) for name, data in sorted(entries.items())}
    manifest = {
        "_synthetic": SYNTHETIC,
        "bundle": "acceler Day 1, Section 3 RAG lab",
        "wheel": WHEEL_NAME,
        "requirements": list(REQUIREMENTS),
        "exercises": [
            {"step": e.step, "module": e.module, "function": e.function} for e in EXERCISES
        ],
        "files": sizes,
    }
    entries["rag_lab/MANIFEST.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    return _zip(entries.items()), sizes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("var/bundle"))
    args = parser.parse_args(argv)
    data, sizes = build()
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / NAME
    target.write_bytes(data)
    print(f"wrote {target} ({len(data):,} bytes, {len(sizes) + 1} files)")
    for name, size in sizes.items():
        print(f"  {size:>10,}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
