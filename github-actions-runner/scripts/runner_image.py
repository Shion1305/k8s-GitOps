"""Derive the public test base and Harbor tag from the generic runner Dockerfile."""

import argparse
from pathlib import Path
import re

DOCKERFILE = Path(__file__).resolve().parents[1] / "runner-image" / "Dockerfile"


def references(dockerfile: str) -> tuple[str, str]:
    stages = [
        line.strip() for line in dockerfile.splitlines() if re.match(r"^\s*from\s", line, re.I)
    ]
    if len(stages) != 1:
        raise ValueError("expected a single runner base")
    match = re.fullmatch(
        r"FROM\s+(ghcr\.io/actions/actions-runner:([0-9]+\.[0-9]+\.[0-9]+)"
        r"(?:@sha256:[0-9a-f]{64})?)",
        stages[0],
    )
    if match is None:
        raise ValueError("expected a versioned official GitHub runner")
    return match[1], f"{match[2]}-ubuntu24.04"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("field", choices=("base", "tag", "image"))
    base, tag = references(DOCKERFILE.read_text())
    print(
        {
            "base": base,
            "tag": tag,
            "image": f"harbor.shion1305.com/shion1305/garm-runner:{tag}",
        }[parser.parse_args().field]
    )
