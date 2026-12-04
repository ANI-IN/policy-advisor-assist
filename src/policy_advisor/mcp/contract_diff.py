"""Compare the v2 contract with the published v1 contract.

``python -m policy_advisor.mcp.contract_diff [--engine auto|docker|python]``

Two checks, in order:

1. v1 is untouched. ``openapi/v2.yaml`` records the SHA-256 of the v1 file it extends in
   ``info.x-v1-sha256``. If v1 no longer matches, someone changed the published contract.
2. No unannounced breaking change. A breaking change from v1 to v2 is allowed only when the
   major number of ``info.version`` goes up.

The breaking-change check runs oasdiff (https://github.com/oasdiff/oasdiff) in Docker with
``--fail-on MISSING-VERSION-BUMP``. When Docker is not available, ``--engine auto`` falls back
to a structural check in Python that covers the common cases (removed paths, operations,
response codes, properties and enum values; changed types; new required request fields). It
says which engine ran. The Python check is an approximation of oasdiff, not a replacement.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

OASDIFF_IMAGE = (
    "tufin/oasdiff@sha256:d1341d031b06bd11913432e1634d5572f845e3888d4fc507d799e48ec3477e3d"
)
V1 = Path("openapi/v1.yaml")
V2 = Path("openapi/v2.yaml")
METHODS = ("get", "put", "post", "delete", "patch", "head", "options")


def file_sha256(path: Path) -> str:
    """SHA-256 of the text with line endings normalised, so a CRLF checkout matches."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def major(version: str) -> int:
    head = str(version).lstrip("v").split(".", 1)[0]
    return int(head) if head.isdigit() else 0


@dataclass
class Report:
    breaking: list[str] = field(default_factory=list)
    added: list[str] = field(default_factory=list)


def _resolve(spec: dict[str, Any], schema: Any) -> dict[str, Any]:
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < 20:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = spec.get("components", {}).get("schemas", {}).get(name, {})
        seen += 1
    return schema if isinstance(schema, dict) else {}


def _types(schema: dict[str, Any]) -> set[str]:
    if "type" in schema:
        value = schema["type"]
        return set(value) if isinstance(value, list) else {value}
    for key in ("anyOf", "oneOf"):
        if key in schema:
            found: set[str] = set()
            for option in schema[key]:
                found |= _types(option) or {"ref"}
            return found
    return set()


def _compare_schema(
    where: str,
    old_spec: dict[str, Any],
    new_spec: dict[str, Any],
    old: Any,
    new: Any,
    depth: int = 0,
) -> Iterator[str]:
    if depth > 6:
        return
    old_schema, new_schema = _resolve(old_spec, old), _resolve(new_spec, new)
    old_types, new_types = _types(old_schema), _types(new_schema)
    if old_types and new_types and not old_types <= new_types:
        yield f"{where}: type changed from {sorted(old_types)} to {sorted(new_types)}"
    old_enum, new_enum = old_schema.get("enum"), new_schema.get("enum")
    if old_enum and new_enum is not None:
        for value in old_enum:
            if value not in new_enum:
                yield f"{where}: enum value {value!r} removed"
    old_props = old_schema.get("properties", {})
    new_props = new_schema.get("properties", {})
    for name, old_prop in old_props.items():
        if name not in new_props:
            yield f"{where}.{name}: property removed"
        else:
            yield from _compare_schema(
                f"{where}.{name}", old_spec, new_spec, old_prop, new_props[name], depth + 1
            )
    newly_required = set(new_schema.get("required", [])) - set(old_schema.get("required", []))
    for name in sorted(newly_required):
        if name not in old_props:
            yield f"{where}.{name}: new required property"
    if "items" in old_schema and "items" in new_schema:
        yield from _compare_schema(
            f"{where}[]", old_spec, new_spec, old_schema["items"], new_schema["items"], depth + 1
        )


def structural_diff(old: dict[str, Any], new: dict[str, Any]) -> Report:
    """Breaking changes and additions from ``old`` to ``new``, without oasdiff."""
    report = Report()
    old_paths, new_paths = old.get("paths", {}), new.get("paths", {})
    for path, old_item in old_paths.items():
        if path not in new_paths:
            report.breaking.append(f"{path}: path removed")
            continue
        for method in METHODS:
            if method not in old_item:
                continue
            where = f"{method.upper()} {path}"
            new_op = new_paths[path].get(method)
            if new_op is None:
                report.breaking.append(f"{where}: operation removed")
                continue
            old_op = old_item[method]
            old_params = {(p["name"], p["in"]): p for p in old_op.get("parameters", [])}
            for param in new_op.get("parameters", []):
                key = (param["name"], param["in"])
                was_required = old_params.get(key, {}).get("required", False)
                if param.get("required") and not was_required:
                    report.breaking.append(f"{where}: parameter {param['name']} now required")
            old_body = old_op.get("requestBody", {}).get("content", {})
            new_body = new_op.get("requestBody", {}).get("content", {})
            for media, content in old_body.items():
                if media in new_body:
                    report.breaking.extend(
                        _compare_schema(
                            f"{where} request",
                            old,
                            new,
                            content.get("schema"),
                            new_body[media].get("schema"),
                        )
                    )
            for status, response in old_op.get("responses", {}).items():
                new_response = new_op.get("responses", {}).get(status)
                if new_response is None:
                    if str(status).startswith("2"):
                        report.breaking.append(f"{where}: response {status} removed")
                    continue
                for media, content in response.get("content", {}).items():
                    new_content = new_response.get("content", {}).get(media)
                    if new_content is None:
                        report.breaking.append(f"{where} {status}: media type {media} removed")
                        continue
                    report.breaking.extend(
                        _compare_schema(
                            f"{where} {status}",
                            old,
                            new,
                            content.get("schema"),
                            new_content.get("schema"),
                        )
                    )
    for path, new_item in new_paths.items():
        for method in METHODS:
            if method in new_item and method not in old_paths.get(path, {}):
                report.added.append(f"{method.upper()} {path}: endpoint added")
    old_schemas = old.get("components", {}).get("schemas", {})
    for name, schema in new.get("components", {}).get("schemas", {}).items():
        before = old_schemas.get(name, {})
        for prop in schema.get("properties", {}):
            if prop not in before.get("properties", {}):
                report.added.append(f"schema {name}: property {prop} added")
    report.breaking = sorted(set(report.breaking))
    return report


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        probe = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def _host_dir(path: Path) -> str:
    """The directory as Docker Desktop on Windows and Docker on Linux both accept it."""
    return path.resolve().as_posix()


def run_oasdiff(base: Path, revision: Path) -> int:
    """oasdiff changelog, then breaking with --fail-on MISSING-VERSION-BUMP. Returns its code."""
    if base.parent.resolve() != revision.parent.resolve():
        raise SystemExit("oasdiff engine expects both files in one folder")
    mount = f"{_host_dir(base.parent)}:/specs:ro"
    prefix = ["docker", "run", "--rm", "-v", mount, OASDIFF_IMAGE]
    files = [f"/specs/{base.name}", f"/specs/{revision.name}"]
    subprocess.run([*prefix, "changelog", *files], check=False)  # noqa: S603
    breaking = [*prefix, "breaking", *files, "--fail-on", "MISSING-VERSION-BUMP"]
    return subprocess.run(breaking, check=False).returncode  # noqa: S603


def check(base: Path, revision: Path, engine: str) -> int:
    old = yaml.safe_load(base.read_text(encoding="utf-8"))
    new = yaml.safe_load(revision.read_text(encoding="utf-8"))
    recorded = new.get("info", {}).get("x-v1-sha256")
    if recorded is not None and recorded != file_sha256(base):
        print(
            f"{base} differs from the published v1 recorded in {revision} (info.x-v1-sha256). "
            "v1 never changes: restore it and put the change in v2.",
            file=sys.stderr,
        )
        return 1
    print(f"{base.as_posix()} is unchanged.", flush=True)
    old_version, new_version = old["info"]["version"], new["info"]["version"]
    if engine == "auto":
        engine = "docker" if docker_available() else "python"
        if engine == "python":
            print(
                "Docker is not available: using the Python structural check, not oasdiff.",
                flush=True,
            )
    if engine == "docker":
        print(f"oasdiff ({OASDIFF_IMAGE}) {base.as_posix()} -> {revision.as_posix()}", flush=True)
        return run_oasdiff(base, revision)
    report = structural_diff(old, new)
    print(
        f"Python structural check {base.as_posix()} ({old_version}) -> "
        f"{revision.as_posix()} ({new_version})"
    )
    for line in report.added:
        print(f"  added: {line}")
    for line in report.breaking:
        print(f"  BREAKING: {line}")
    if report.breaking and major(new_version) <= major(old_version):
        print(
            f"{len(report.breaking)} breaking change(s) without a new major version: bump "
            f"info.version above {old_version} or make the change additive.",
            file=sys.stderr,
        )
        return 1
    if report.breaking:
        print(
            f"Breaking changes allowed: the major version went from {old_version} to {new_version}."
        )
    else:
        print("No breaking changes.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=V1)
    parser.add_argument("--revision", type=Path, default=V2)
    parser.add_argument("--engine", choices=("auto", "docker", "python"), default="auto")
    args = parser.parse_args(argv)
    return check(args.base, args.revision, args.engine)


if __name__ == "__main__":
    raise SystemExit(main())
