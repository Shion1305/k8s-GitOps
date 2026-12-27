#!/usr/bin/env python3
"""Exercise the deployed wrapper with a fake clock and GitHub/Renovate boundary.

Requires bash, jq, openssl, and yq. No credentials or network access are used.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


CONFIG_MAP = Path(__file__).resolve().parents[1] / "scripts-configmap.yaml"
FAKE_COMMAND = r'''#!/usr/bin/env python3
import base64
import json
import os
from pathlib import Path
import sys
import uuid

root = Path(os.environ["WRAPPER_TEST_DIR"])
state_path = root / "state.json"
state = json.loads(state_path.read_text())
command = Path(sys.argv[0]).name

if command == "date":
    print(state["now"])
elif command == "curl":
    url = sys.argv[-1]
    if url.endswith("/app/installations"):
        if state.get("discovery_failure"):
            print(json.dumps({"message": "Service unavailable"}))
            sys.exit(22 if any("-f" in arg or "--fail" in arg for arg in sys.argv) else 0)
        accounts = ["example", "YNUFes-Tech", "ynufes-tech-other"]
        print(json.dumps([{"id": i, "account": {"login": name}}
                          for i, name in enumerate(accounts, 1)]))
    else:
        installation = int(url.split("/")[-2])
        auth = next(arg for arg in sys.argv if arg.startswith("Authorization: Bearer "))
        payload = auth.split()[-1].split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if claims["exp"] <= state["now"] or installation == state.get("token_failure"):
            print(json.dumps({"message": "Bad credentials", "status": "401"}))
            sys.exit(22 if any("-f" in arg or "--fail" in arg for arg in sys.argv) else 0)
        token = str(uuid.uuid4())
        state["tokens"][token] = installation
        print(json.dumps({"token": token}))
elif command == "renovate":
    installation = state["tokens"][os.environ["RENOVATE_TOKEN"]]
    state.setdefault("configs", []).append(os.getenv("RENOVATE_CONFIG"))
    state["processed"].append(installation)
    state["arguments"].append(sys.argv[1:])
    state["now"] += state["duration"]
    state_path.write_text(json.dumps(state))
    sys.exit(1 if installation == state.get("renovate_failure") else 0)
state_path.write_text(json.dumps(state))
'''


class WrapperTests(unittest.TestCase):
    def test_configs_leave_commit_author_to_the_github_app(self):
        shared = subprocess.check_output(
            ["yq", "-r", ".renovate.config", str(CONFIG_MAP.with_name("values.yaml"))],
            text=True,
        )
        config = json.loads(shared)
        self.assertEqual(config["username"], "renovate-by-shion1305[bot]")
        self.assertNotIn("gitAuthor", config)
        repository = json.loads((CONFIG_MAP.parents[1] / "renovate.json").read_text())
        self.assertNotIn("gitAuthor", repository)

    def run_wrapper(self, **scenario):
        with tempfile.TemporaryDirectory(prefix="renovate-wrapper-") as directory:
            root = Path(directory)
            state = {
                "now": 1_800_000_000,
                "duration": 1_200,
                "tokens": {},
                "processed": [],
                "arguments": [],
                **scenario,
            }
            (root / "state.json").write_text(json.dumps(state))
            script = subprocess.check_output(
                ["yq", "-r", '.data."run-renovate-core.sh"', str(CONFIG_MAP)],
                text=True,
            )
            wrapper = root / "wrapper.sh"
            wrapper.write_text(script)
            configs = subprocess.check_output(
                ["yq", "-r", '.data."organization-configs.json"', str(CONFIG_MAP)],
                text=True,
            )
            (root / "organization-configs.json").write_text(configs)
            key = subprocess.check_output(
                ["openssl", "genrsa", "2048"], stderr=subprocess.DEVNULL, text=True
            )
            for name in ["curl", "date", "renovate"]:
                executable = root / name
                executable.write_text(FAKE_COMMAND)
                executable.chmod(0o755)
            result = subprocess.run(
                ["bash", str(wrapper), "--dry-run=full"],
                env={
                    **os.environ,
                    "PATH": f"{root}{os.pathsep}{os.environ['PATH']}",
                    "WRAPPER_TEST_DIR": str(root),
                    "RENOVATE_CONFIG": '{"timezone":"UTC"}',
                    "RENOVATE_APP_ID": "1",
                    "RENOVATE_APP_PRIVATE_KEY": key,
                },
                capture_output=True,
                text=True,
                timeout=15,
            )
            state = json.loads((root / "state.json").read_text())
            for token in state["tokens"]:
                self.assertNotIn(token, result.stdout + result.stderr)
            self.assertNotIn(key, result.stdout + result.stderr)
            return result, state

    def test_later_installations_run_after_first_exceeds_jwt_lifetime(self):
        result, state = self.run_wrapper()
        self.assertEqual(state["processed"], [1, 2, 3], result.stdout + result.stderr)
        self.assertEqual(state["arguments"], [["--dry-run=full"]] * 3)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_organization_config_is_scoped_to_exact_installation(self):
        result, state = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        before, override, after = map(json.loads, state["configs"])
        self.assertEqual(before, {"timezone": "UTC"})
        self.assertEqual(after, before)
        self.assertEqual(override["timezone"], "UTC")
        self.assertEqual(override["extends"], [])
        self.assertEqual(override["requireConfig"], "required")
        self.assertFalse(override["onboarding"])
        self.assertNotIn("gitAuthor", override)
        self.assertNotIn("username", override)
        self.assertEqual(override["force"]["groupSlug"], "security")
        security = override["vulnerabilityAlerts"]
        self.assertTrue(security["enabled"])
        self.assertEqual(security["groupSlug"], "security")
        self.assertEqual(security["vulnerabilityFixStrategy"], "lowest")
        rules = override["packageRules"]
        self.assertEqual(rules[0]["matchPackageNames"], ["*"])
        self.assertFalse(rules[0]["enabled"])
        automerge_rules = rules[1:]
        self.assertEqual(len(automerge_rules), 6)
        pub_npm, pub_pin, pub_docker, priv_npm, priv_pin, priv_docker = automerge_rules
        for rule in automerge_rules:
            self.assertTrue(all(repo.startswith("ynufes-tech/") for repo in rule["matchRepositories"]))
            self.assertEqual(rule["matchUpdateTypes"], ["patch", "minor"])
            self.assertIn("isVulnerabilityAlert = true", rule["matchJsonata"][0])
            self.assertIn("isBreaking = false", rule["matchJsonata"][0])
            self.assertTrue(rule["automerge"])
            self.assertEqual(rule["automergeStrategy"], "squash")
            self.assertFalse(rule["ignoreTests"])
        for rule in (pub_npm, pub_pin, pub_docker):
            self.assertTrue(rule["platformAutomerge"])
        for rule in (priv_npm, priv_pin, priv_docker):
            self.assertFalse(rule["platformAutomerge"])
        self.assertEqual(pub_npm["matchManagers"], ["npm"])
        self.assertEqual(priv_npm["matchManagers"], ["npm"])
        self.assertEqual(pub_docker["matchManagers"], ["dockerfile"])
        self.assertEqual(priv_docker["matchManagers"], ["dockerfile"])
        for pin in (pub_pin, priv_pin):
            self.assertEqual(pin["matchManagers"], ["github-actions"])
            self.assertEqual(pin["matchDepTypes"], ["uses-with"])
            self.assertEqual(pin["matchDepNames"], ["pnpm"])
            self.assertEqual(pin["matchFileNames"], [".github/workflows/security.yaml", ".github/workflows/security.yml"])
        all_repos = set().union(*(r["matchRepositories"] for r in automerge_rules))
        self.assertEqual(len(all_repos), 20)
        self.assertFalse(override["force"]["separateMajorMinor"])
        self.assertFalse(override["force"]["separateMinorPatch"])
        self.assertEqual(override["forkProcessing"], "enabled")

    def test_token_failure_marks_job_failed_but_continues_other_installations(self):
        result, state = self.run_wrapper(duration=0, token_failure=2)
        self.assertEqual(state["processed"], [1, 3], result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_renovate_failure_marks_job_failed_but_continues_other_installations(self):
        result, state = self.run_wrapper(duration=0, renovate_failure=2)
        self.assertEqual(state["processed"], [1, 2, 3], result.stdout + result.stderr)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_discovery_failure_does_not_run_renovate(self):
        result, state = self.run_wrapper(discovery_failure=True)
        self.assertEqual(state["processed"], [])
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
