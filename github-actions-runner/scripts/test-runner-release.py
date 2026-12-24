"""Exercise digest adoption without connecting to a cluster or a registry."""

from pathlib import Path
import subprocess
import sys
from unittest import TestCase, main
from unittest.mock import Mock, call

from runner_release import digest, reconcile

IMAGE = "harbor.shion1305.com/shion1305/garm-runner-rust@sha256:"
DESIRED = IMAGE + "a" * 64
POOL = "00000000-0000-4000-8000-000000000001"
REPO = "example/example"
BEFORE = {
    "repo_name": REPO,
    "id": POOL,
    "provider_name": "kubernetes_amd64_rust_2605",
    "flavor": "default",
    "os_type": "linux",
    "os_arch": "amd64",
    "image": IMAGE + "b" * 64,
    "enabled": True,
    "max_runners": 1,
}
AFTER = dict(BEFORE, image=DESIRED)
GENERIC = "harbor.shion1305.com/shion1305/garm-runner"
GENERIC_REF = GENERIC + "@sha256:" + "c" * 64


class ReleaseTest(TestCase):
    def test_release_files_and_cli_keep_generic_and_2605_separate(self):
        script = Path(__file__).resolve().with_name("runner_release.py")

        def image(*args):
            return subprocess.check_output(
                [sys.executable, str(script), "image", *args], cwd=script.parent, text=True
            ).strip()

        linux = image("--generic-arch", "amd64")
        self.assertEqual(linux, image("--generic-arch", "arm64"))
        self.assertTrue(linux.startswith(GENERIC + "@sha256:"))
        self.assertTrue(image().startswith(IMAGE))

    def test_scope_generic_promotion_to_requested_provider_and_arch(self):
        for arch in ("amd64", "arm64"):
            with self.subTest(arch=arch):
                old = dict(
                    BEFORE,
                    os_arch=arch,
                    provider_name="kubernetes_" + arch,
                    image=GENERIC + ":2.123.4-ubuntu24.04",
                )
                new = dict(old, image=GENERIC_REF)
                cli = Mock(side_effect=[old, None, new])
                self.assertTrue(reconcile(cli, REPO, POOL, GENERIC_REF, target=arch, apply=True))
                self.assertEqual(
                    cli.call_args_list,
                    [
                        call("show", POOL),
                        call("update", POOL, "--image", GENERIC_REF),
                        call("show", POOL),
                    ],
                )
                cli = Mock(return_value=new)
                self.assertTrue(reconcile(cli, REPO, POOL, GENERIC_REF, target=arch, apply=True))
                cli.assert_called_once_with("show", POOL)
                cli = Mock(return_value=old)
                self.assertFalse(reconcile(cli, REPO, POOL, GENERIC_REF, target=arch))
                cli.assert_called_once_with("show", POOL)

    def test_reject_target_or_image_mixups_before_writing(self):
        amd = dict(BEFORE, provider_name="kubernetes_amd64", image=GENERIC_REF)
        for target, before, desired in (
            ("arm64", amd, GENERIC_REF),
            ("amd64", BEFORE, GENERIC_REF),
            ("amd64", dict(amd, os_arch="arm64"), GENERIC_REF),
            ("amd64", dict(amd, image=DESIRED), GENERIC_REF),
            ("amd64", dict(amd, image=GENERIC + ":latest"), GENERIC_REF),
            ("amd64", amd, GENERIC + ":2.123.4-ubuntu24.04"),
            ("amd64", amd, DESIRED),
            ("ubuntu-2605", BEFORE, GENERIC_REF),
            ("any", amd, GENERIC_REF),
        ):
            cli = Mock(return_value=before)
            with self.subTest(target=target, current=before), self.assertRaises(ValueError):
                reconcile(cli, REPO, POOL, desired, target=target, apply=True)
            self.assertTrue(all(c == call("show", POOL) for c in cli.call_args_list))

    def test_allow_only_one_pinned_runner(self):
        self.assertEqual(digest(DESIRED + "\n"), DESIRED)
        for ref in (
            "",
            IMAGE + "latest",
            IMAGE + "a" * 63,
            DESIRED + "\n" + DESIRED,
            "registry.example/" + DESIRED,
            DESIRED + ";",
            DESIRED + " ",
        ):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                digest(ref)

    def test_check_is_read_only_and_apply_is_idempotent(self):
        cli = Mock(return_value=BEFORE)
        self.assertFalse(reconcile(cli, REPO, POOL, DESIRED))
        cli.assert_called_once_with("show", POOL)
        cli = Mock(return_value=AFTER)
        self.assertTrue(reconcile(cli, REPO, POOL, DESIRED, apply=True))
        cli.assert_called_once_with("show", POOL)

    def test_scoped_update_only_changes_image_and_verifies_result(self):
        cli = Mock(side_effect=[BEFORE, None, AFTER])
        self.assertTrue(reconcile(cli, REPO, POOL, DESIRED, apply=True))
        self.assertEqual(
            cli.call_args_list,
            [
                call("show", POOL),
                call("update", POOL, "--image", DESIRED),
                call("show", POOL),
            ],
        )

    def test_reject_unrelated_pools_and_ambiguous_requests(self):
        for field in (
            "repo_name",
            "id",
            "provider_name",
            "flavor",
            "os_type",
            "os_arch",
            "image",
        ):
            cli = Mock(return_value={**BEFORE, field: "other"})
            with self.subTest(field=field), self.assertRaises(ValueError):
                reconcile(cli, REPO, POOL, DESIRED, apply=True)
            cli.assert_called_once_with("show", POOL)
        for args in (
            (REPO, "--help", DESIRED),
            ("example", POOL, DESIRED),
            (REPO, POOL, "tag"),
        ):
            cli = Mock()
            with self.assertRaises(ValueError):
                reconcile(cli, *args, apply=True)
            cli.assert_not_called()

    def test_report_failed_or_overbroad_updates(self):
        for result in (BEFORE, dict(AFTER, max_runners=5), dict(AFTER, enabled=False)):
            cli = Mock(side_effect=[BEFORE, None, result])
            with self.assertRaises(RuntimeError):
                reconcile(cli, REPO, POOL, DESIRED, apply=True)


if __name__ == "__main__":
    main()
