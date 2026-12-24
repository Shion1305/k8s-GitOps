"""Check or apply one Git-managed 2605 image through the operator's GARM CLI."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID

RELEASE = Path(__file__).resolve().parents[1] / "releases" / "ubuntu-2605.txt"


def digest(text: str) -> str:
    ref = text.removesuffix("\n")
    if not re.fullmatch(
        r"harbor\.shion1305\.com/shion1305/garm-runner-rust@sha256:[0-9a-f]{64}", ref
    ):
        raise ValueError("require a single 2605 image digest")
    return ref


def reconcile(cli, repo: str, pool: str, desired: str, *, apply: bool = False) -> bool:
    """Never enumerate or mutate other pools. Return false only for read-only drift."""
    if (
        not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo)
        or str(UUID(pool)) != pool
    ):
        raise ValueError("expected owner/repo and a canonical pool UUID")
    desired = digest(desired)
    expected = {
        "repo_name": repo,
        "id": pool,
        "provider_name": "kubernetes_amd64_rust_2605",
        "flavor": "default",
        "os_arch": "amd64",
        "os_type": "linux",
    }
    before = cli("show", pool)
    if any(before.get(key) != value for key, value in expected.items()):
        raise ValueError("repository or 2605 pool identity mismatch")
    if digest(before.get("image", "")) == desired:
        return True
    if not apply:
        return False
    cli("update", pool, "--image", desired)
    after = cli("show", pool)
    unchanged = ("tags", "max_runners", "min_idle_runners", "enabled", "runner_prefix")
    if (
        after.get("image") != desired
        or any(after.get(key) != value for key, value in expected.items())
        or any(before.get(key) != after.get(key) for key in unchanged)
    ):
        raise RuntimeError("pool image or configuration failed readback")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("image", "check", "apply"))
    parser.add_argument("repo", nargs="?")
    parser.add_argument("pool", nargs="?")
    parser.add_argument("--namespace", default="github-actions-runner")
    parser.add_argument("--deployment", default="deploy/garm-server")
    args = parser.parse_args()
    image = digest(RELEASE.read_text())
    if args.mode == "image":
        print(image)
        return 0
    if not args.repo or not args.pool:
        parser.error("check and apply require owner/repo and a pool UUID")

    def cli(*command):
        output = subprocess.check_output(
            [
                "kubectl",
                "exec",
                "-n",
                args.namespace,
                args.deployment,
                "--",
                "/opt/garm/bin/garm-cli",
                "pool",
                *command,
                "--format",
                "json",
            ],
            text=True,
        )
        return json.loads(output) if command[0] == "show" else None

    if not reconcile(cli, args.repo, args.pool, image, apply=args.mode == "apply"):
        print(f"Image differs from {image}. No changes made.")
        return 1
    print(f"Pool configuration matches {image}. Verify the next Pod separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
