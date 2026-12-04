"""Write or check the committed v1 contract: ``python -m policy_advisor.api.openapi [--check]``.

``openapi/v1.yaml`` is the core service's contract with no extensions loaded. Later sections
may add paths and schemas but must leave every v1 path and schema unchanged; the contract
tests enforce both rules.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

from policy_advisor.api.app import create_app
from policy_advisor.settings import Settings

CONTRACT_PATH = Path("openapi/v1.yaml")


def build_spec(extensions: tuple[str, ...] | None = ()) -> dict[str, Any]:
    """The OpenAPI document of the app; core only unless ``extensions`` says otherwise."""
    settings = Settings(database_url="sqlite://", callers_path=Path("corpus/out/callers.json"))
    return create_app(settings, extensions=extensions).openapi()


def render(spec: dict[str, Any]) -> str:
    return yaml.safe_dump(spec, sort_keys=False, allow_unicode=True, width=100)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check the committed v1 contract.")
    parser.add_argument("--check", action="store_true", help="fail if the file is out of date")
    parser.add_argument("--out", type=Path, default=CONTRACT_PATH)
    args = parser.parse_args(argv)
    text = render(build_spec())
    if args.check:
        current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
        if current != text:
            print(f"{args.out} is out of date; run make contract-update", file=sys.stderr)
            return 1
        print(f"{args.out} matches the code")
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
