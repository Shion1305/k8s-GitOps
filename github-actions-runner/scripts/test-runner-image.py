"""Keep the build tag, pool default and public PR base consistent."""

from pathlib import Path
import subprocess
import sys
import unittest

import runner_image


class VersionTest(unittest.TestCase):
    def test_derive_version_from_one_official_base(self):
        version = "2.123.4"
        parent = f"ghcr.io/actions/actions-runner:{version}"
        self.assertEqual(
            runner_image.references(f"# syntax=docker/dockerfile:1\nFROM {parent}\nUSER root"),
            (parent, version + "-ubuntu24.04"),
        )
        digest = "@sha256:" + "a" * 64
        self.assertEqual(runner_image.references("FROM " + parent + digest)[0], parent + digest)

    def test_fail_closed_for_extra_stages_or_ambiguous_tags(self):
        valid = "FROM ghcr.io/actions/actions-runner:2.123.4"
        for text in (
            "",
            "FROM busybox",
            "FROM ghcr.io/actions/actions-runner:latest",
            "FROM ghcr.io/actions/actions-runner:2.123.4-rc",
            valid + ",latest",
            valid + "@sha256:abcd",
            valid + "\nfrom busybox",
            valid + "\n" + valid,
            "# " + valid,
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                runner_image.references(text)

    def test_commands_use_the_tracked_dockerfile_from_any_directory(self):
        script = Path(__file__).with_name("runner_image.py").resolve()

        def invoke(field):
            return subprocess.check_output(
                [sys.executable, str(script), field], cwd=script.parent, text=True
            ).strip()

        base = invoke("base")
        version = base.split("@")[0].split(":")[-1]
        self.assertEqual(invoke("tag"), version + "-ubuntu24.04")
        self.assertEqual(
            invoke("image"), "harbor.shion1305.com/shion1305/garm-runner:" + invoke("tag")
        )


if __name__ == "__main__":
    unittest.main()
