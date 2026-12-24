"""Check or apply one Git-managed runner image through the operator's GARM CLI."""

import argparse
import json
from pathlib import Path
import re
import subprocess
from uuid import UUID

RELEASES = Path(__file__).resolve().parents[1] / "releases"
GENERIC = "harbor.shion1305.com/shion1305/garm-runner"
TARGETS = {
    "ubuntu-2605": ("kubernetes_amd64_rust_2605", "amd64", GENERIC + "-rust", "ubuntu-2605.txt"),
    "amd64": ("kubernetes_amd64", "amd64", GENERIC, "generic.txt"),
    "arm64": ("kubernetes_arm64", "arm64", GENERIC, "generic.txt"),
}


def digest(text: str, target: str = "ubuntu-2605") -> str:
    if target not in TARGETS:
        raise ValueError("unknown runner target")
    ref = text.removesuffix("\n")
    if not re.fullmatch(re.escape(TARGETS[target][2]) + r"@sha256:[0-9a-f]{64}", ref):
        raise ValueError("require a single image digest for this runner target")
    return ref


def reconcile(
    cli, repo: str, pool: str, desired: str, *, apply: bool = False, target: str = "ubuntu-2605"
) -> bool:
    """Never enumerate or mutate other pools. Return false only for read-only drift."""
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", repo) or str(UUID(pool)) != pool:
        raise ValueError("expected owner/repo and a canonical pool UUID")
    desired = digest(desired, target)
    provider, arch, image, _ = TARGETS[target]
    expected = {
        "repo_name": repo,
        "id": pool,
        "provider_name": provider,
        "flavor": "default",
        "os_arch": arch,
        "os_type": "linux",
    }
    before = cli("show", pool)
    if any(before.get(key) != value for key, value in expected.items()):
        raise ValueError("repository or runner pool identity mismatch")
    current = before.get("image", "")
    # Only generic pools used version tags. Never adopt a custom or ambiguous image.
    if image != GENERIC or not re.fullmatch(
        re.escape(GENERIC) + r":[0-9]+\.[0-9]+\.[0-9]+-ubuntu24\.04", current
    ):
        if digest(current, target) != current:
            raise ValueError("invalid current image")
    if current == desired:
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
    parser.add_argument(
        "--generic-arch", dest="target", choices=("amd64", "arm64"), default="ubuntu-2605"
    )
    args = parser.parse_args()
    image = digest((RELEASES / TARGETS[args.target][3]).read_text(), args.target)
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

    if not reconcile(
        cli, args.repo, args.pool, image, target=args.target, apply=args.mode == "apply"
    ):
        print(f"Image differs from {image}. No changes made.")
        return 1
    print(f"Pool configuration matches {image}. Verify the next Pod separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
