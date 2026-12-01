#!/usr/bin/env python3
"""Reject mutable production application image references before Compose runs."""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

DIGEST_REFERENCE = re.compile(r"^[^\s@]+@sha256:[0-9a-f]{64}$")
IMAGE_VARIABLES = ("API_IMAGE", "FRONTEND_IMAGE", "MOCK_FCC_IMAGE")


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), 1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"{path}:{line_number}: expected KEY=VALUE")
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key.strip()] = value
    return values


def validate(values: dict[str, str], include_mock: bool = False) -> list[str]:
    required = ["API_IMAGE", "FRONTEND_IMAGE"]
    if include_mock:
        required.append("MOCK_FCC_IMAGE")
    return [
        f"{name} must be a complete image reference ending in @sha256:<64 lowercase hex characters>"
        for name in required
        if not DIGEST_REFERENCE.fullmatch(values.get(name, ""))
    ]


def effective_values(path: Path) -> dict[str, str]:
    """Apply Compose's shell-over-env-file precedence for image variables."""
    values = read_env(path)
    for name in IMAGE_VARIABLES:
        if name in os.environ:
            values[name] = os.environ[name]
    return values


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("env_file", type=Path)
    parser.add_argument("--include-mock", action="store_true")
    args = parser.parse_args()
    try:
        errors = validate(effective_values(args.env_file), args.include_mock)
    except (OSError, UnicodeError, ValueError) as exc:
        parser.error(str(exc))
    if errors:
        parser.error("; ".join(errors))
    print("production image references are digest-pinned")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
