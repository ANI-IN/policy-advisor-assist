"""Dependency check: every package must be on the allow-list, and a new one must exist on PyPI.

Usage::

    python -m policy_advisor.security.dependencies                 # pyproject.toml and uv.lock
    python -m policy_advisor.security.dependencies --offline       # skip the PyPI lookup
    python -m policy_advisor.security.dependencies --pyproject other/pyproject.toml
    python -m policy_advisor.security.dependencies --write-allowlist   # after a reviewed change

An agent that wants a library names one. The name can be right, a near miss of a popular
package, or a package that does not exist (and that someone may register later). The check:

1. Reads every package the project declares (``pyproject.toml``: dependencies and dependency
   groups) and every package the lockfile installs (``uv.lock``).
2. Fails for any name that is not in ``security/dependency_allowlist.txt``. The allow-list is
   the reviewed set; adding to it is a reviewed change, not something an agent does to make a
   build pass.
3. Fails for any locked package that does not come from the PyPI registry (a git URL, a direct
   URL or a local path), apart from the project itself.
4. For names not on the allow-list, looks them up on PyPI and says whether they exist: a name
   that is missing from PyPI is the hallucinated-package case.

Names are compared in normalised form (PEP 503: lower case, runs of ``-_.`` become ``-``).
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

PYPROJECT = Path("pyproject.toml")
LOCKFILE = Path("uv.lock")
ALLOWLIST = Path("security/dependency_allowlist.txt")
PYPI_JSON = "https://pypi.org/pypi/{name}/json"
PYPI_REGISTRY = "https://pypi.org/simple"

_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def requirement_name(requirement: str) -> str:
    match = _NAME.match(requirement)
    if match is None:
        raise ValueError(f"cannot read a package name from {requirement!r}")
    return normalise(match.group(1))


def declared_packages(pyproject: Path) -> dict[str, str]:
    """Declared package name -> where it is declared."""
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    found: dict[str, str] = {}
    for requirement in data.get("project", {}).get("dependencies", []):
        found[requirement_name(requirement)] = "project.dependencies"
    for group, requirements in data.get("dependency-groups", {}).items():
        for requirement in requirements:
            if isinstance(requirement, str):
                found.setdefault(requirement_name(requirement), f"dependency-groups.{group}")
    for extra, requirements in data.get("project", {}).get("optional-dependencies", {}).items():
        for requirement in requirements:
            found.setdefault(requirement_name(requirement), f"optional-dependencies.{extra}")
    return found


@dataclass(frozen=True)
class LockedPackage:
    name: str
    version: str | None
    source: dict[str, str]


def locked_packages(lockfile: Path) -> list[LockedPackage]:
    data = tomllib.loads(lockfile.read_text(encoding="utf-8"))
    return [
        LockedPackage(normalise(p["name"]), p.get("version"), dict(p.get("source", {})))
        for p in data.get("package", [])
    ]


def project_name(pyproject: Path) -> str:
    return normalise(tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["name"])


def read_allowlist(path: Path = ALLOWLIST) -> set[str]:
    names = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.add(normalise(line))
    return names


def exists_on_pypi(name: str, timeout: float = 10.0) -> bool | None:
    """True or False from the PyPI JSON API; None when PyPI cannot be reached."""
    import httpx

    try:
        response = httpx.get(PYPI_JSON.format(name=name), timeout=timeout, follow_redirects=True)
    except httpx.HTTPError:
        return None
    if response.status_code == 404:
        return False
    if response.status_code == 200:
        return True
    return None


@dataclass
class Finding:
    name: str
    where: str
    problem: str


@dataclass
class DependencyReport:
    declared: int = 0
    locked: int = 0
    findings: list[Finding] = field(default_factory=list)
    pypi_checked: bool = True


def check(
    pyproject: Path = PYPROJECT,
    lockfile: Path = LOCKFILE,
    allowlist: Path = ALLOWLIST,
    *,
    offline: bool = False,
) -> DependencyReport:
    allowed = read_allowlist(allowlist)
    own = project_name(pyproject)
    declared = declared_packages(pyproject)
    locked = locked_packages(lockfile)
    report = DependencyReport(declared=len(declared), locked=len(locked), pypi_checked=not offline)

    unknown: dict[str, str] = {}
    for name, where in sorted(declared.items()):
        if name not in allowed:
            unknown[name] = f"pyproject.toml {where}"
    for package in locked:
        if package.name == own:
            continue
        if package.name not in allowed:
            unknown.setdefault(package.name, f"uv.lock {package.version}")
        registry = package.source.get("registry")
        if registry is None or registry.rstrip("/") != PYPI_REGISTRY:
            kind = ", ".join(f"{k}={v}" for k, v in package.source.items()) or "no source"
            report.findings.append(
                Finding(package.name, "uv.lock", f"not installed from the PyPI registry ({kind})")
            )

    for name, where in unknown.items():
        problem = "not on the allow-list (security/dependency_allowlist.txt)"
        if not offline:
            on_pypi = exists_on_pypi(name)
            if on_pypi is False:
                problem += "; does not exist on PyPI (a hallucinated or not-yet-registered name)"
            elif on_pypi is None:
                problem += "; PyPI could not be reached to check the name"
                report.pypi_checked = False
            else:
                problem += "; exists on PyPI but has not been reviewed"
        report.findings.append(Finding(name, where, problem))
    return report


def write_allowlist(
    lockfile: Path = LOCKFILE, pyproject: Path = PYPROJECT, path: Path = ALLOWLIST
) -> int:
    own = project_name(pyproject)
    names = sorted({p.name for p in locked_packages(lockfile)} - {own})
    header = (
        "# Reviewed dependencies of policy-advisor-assist, one normalised name per line.\n"
        "# Written from uv.lock by `make deps-allowlist` after a reviewed dependency change.\n"
        "# make security fails for any declared or locked package that is not listed here.\n"
    )
    path.write_text(header + "\n".join(names) + "\n", encoding="utf-8", newline="\n")
    return len(names)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dependency allow-list and PyPI check.")
    parser.add_argument("--pyproject", type=Path, default=PYPROJECT)
    parser.add_argument("--lock", type=Path, default=LOCKFILE)
    parser.add_argument("--allowlist", type=Path, default=ALLOWLIST)
    parser.add_argument("--offline", action="store_true", help="do not look names up on PyPI")
    parser.add_argument("--write-allowlist", action="store_true")
    args = parser.parse_args(argv)
    if args.write_allowlist:
        count = write_allowlist(args.lock, args.pyproject, args.allowlist)
        print(f"wrote {args.allowlist} ({count} packages from {args.lock})")
        return 0
    report = check(args.pyproject, args.lock, args.allowlist, offline=args.offline)
    print(
        f"Dependency check: {report.declared} declared in {args.pyproject}, "
        f"{report.locked} locked in {args.lock}"
    )
    if not report.pypi_checked:
        print("PyPI lookup skipped or unreachable; the allow-list check still ran.")
    for finding in report.findings:
        print(f"BLOCKED {finding.name} ({finding.where}): {finding.problem}")
    if report.findings:
        return 1
    print("PASS: every package is on the allow-list and comes from PyPI.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
