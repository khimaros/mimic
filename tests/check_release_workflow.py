#!/usr/bin/env python3
"""static checks on .github/workflows/release.yml and scripts/bump.py precommit."""

import pathlib
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/release.yml"
RELEASE_NOTES = ROOT / ".github/release-notes.md"
MISE_TOML = ROOT / "mise.toml"
MAKEFILE = ROOT / "Makefile"
GRADLE = ROOT / "app/build.gradle.kts"
BUMP_SCRIPT = ROOT / "scripts/bump.py"

SHA_USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)")
FULL_SHA = re.compile(r"^[^@]+@[0-9a-f]{40}$")
BAD_TAG_GLOB = re.compile(r"v\[0-9\]\+")
STRICT_TAG_REGEX = r"^v[0-9]+\.[0-9]+\.[0-9]+$"
LOCAL_PATH = re.compile(r"(/home/|/Users/)")


class ReleaseWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = WORKFLOW.read_text(encoding="utf-8")

    def test_exists_and_ascii(self):
        self.assertTrue(WORKFLOW.is_file())
        self.assertTrue(self.text.isascii(), "workflow must be ASCII only")

    def test_tag_glob_and_strict_regex(self):
        top = self.text.split("\njobs:", 1)[0]
        self.assertIsNone(
            BAD_TAG_GLOB.search(top),
            "github actions tag filters use glob syntax, not regex '+'",
        )
        self.assertIn("v[0-9]*.[0-9]*.[0-9]*", top)
        self.assertIn(STRICT_TAG_REGEX, self.text)

    def test_check_job_validates_manifest_version(self):
        # the check job must fail fast when app/build.gradle.kts versionName != tag.
        after_check = self.text.split("\n  check:\n", 1)[1]
        check_job = after_check.split("\n  apk:\n", 1)[0]
        self.assertIn("actions/checkout@", check_job)
        self.assertIn("GITHUB_REF_NAME#v", check_job)
        self.assertIn("app/build.gradle.kts", check_job)
        self.assertIn("mimicVersionName", check_job)

    def test_actions_pinned_to_full_sha(self):
        uses = [
            m.group(1)
            for line in self.text.splitlines()
            if (m := SHA_USES.match(line))
        ]
        self.assertTrue(uses, "expected at least one uses: step")
        for ref in uses:
            self.assertRegex(ref, FULL_SHA, f"action not pinned to 40-char sha: {ref}")

    def test_concurrency_and_least_privilege(self):
        self.assertIn("group: release-${{ github.ref }}", self.text)
        self.assertIn("cancel-in-progress: false", self.text)
        # top-level permissions must be read-only (write belongs only on publish).
        top = self.text.split("\njobs:", 1)[0]
        self.assertIn("contents: read", top)
        self.assertNotIn("contents: write", top)

    def test_no_workflow_level_secrets_or_local_paths(self):
        top_code = "\n".join(
            line for line in self.text.split("\njobs:", 1)[0].splitlines()
            if not line.lstrip().startswith("#")
        )
        self.assertNotIn("secrets.", top_code, "scope secrets to individual steps, not workflow env")
        self.assertIsNone(LOCAL_PATH.search(self.text), "no local home paths in workflow")

    def test_uses_gh_release_verify_tag_and_checksums(self):
        self.assertNotIn("softprops/action-gh-release", self.text)
        self.assertIn("gh release create", self.text)
        self.assertIn("--verify-tag", self.text)
        self.assertIn("SHA256SUMS", self.text)

    def test_release_notes_and_obtainium_publish(self):
        self.assertTrue(RELEASE_NOTES.is_file(), ".github/release-notes.md missing")
        notes = RELEASE_NOTES.read_text(encoding="utf-8")
        self.assertTrue(notes.isascii(), ".github/release-notes.md must be ASCII only")
        self.assertIsNone(LOCAL_PATH.search(notes), "no local home paths in release notes")
        for token in (
            "## install",
            "## quick start",
            "Obtainium",
            "https://github.com/khimaros/mimic",
            ".apk",
            "SHA256SUMS",
        ):
            self.assertIn(token, notes)

        publish_job = self.text.split("\n  publish:\n", 1)[1]
        self.assertIn("actions/checkout@", publish_job)
        self.assertIn('--notes "$(cat .github/release-notes.md)"', publish_job)
        self.assertIn("--generate-notes", publish_job)
        self.assertIn("mimic-*.apk", publish_job)
        self.assertIn("SHA256SUMS", publish_job)

    def test_mise_and_makefile_contract(self):
        mise = MISE_TOML.read_text(encoding="utf-8")
        self.assertTrue(mise.isascii(), "mise.toml must be ASCII only")
        for tool in ("java =", "gradle =", "python =", "uv ="):
            self.assertIn(tool, mise, f"mise.toml must pin {tool}")

        mk = MAKEFILE.read_text(encoding="utf-8")
        for target in (
            "build:",
            "lint:",
            "test:",
            "test-e2e:",
            "precommit:",
            "bump:",
            "release:",
            "clean:",
            "clean-intermediates:",
        ):
            self.assertIn(target, mk, f"Makefile missing canonical target {target}")
        self.assertRegex(mk, r"(?m)^precommit:.*\blint\b.*\btest\b.*\bbuild\b.*\btest-e2e\b")
        self.assertRegex(mk, r"(?m)^test-e2e:.*\bbuild\b")
        self.assertIn("mise exec --", mk)

    def test_android_signing_verification_and_no_overwrite(self):
        # keep mimic's release-key signing, apk verification, and no-overwrite guard.
        self.assertIn("gh release view", self.text)
        self.assertIn("RUNNER_TEMP/release.jks", self.text)
        self.assertIn("if: always()", self.text)
        self.assertIn("aapt2", self.text)
        self.assertIn("dump badging", self.text)
        self.assertIn("apksigner", self.text)
        self.assertIn("CN=Android Debug", self.text)


class BumpScriptTest(unittest.TestCase):
    def _run_bump(self, initial_version: str, *args: str) -> tuple[subprocess.CompletedProcess, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            app_dir = root / "app"
            app_dir.mkdir()
            gradle_text = GRADLE.read_text(encoding="utf-8")
            gradle_text = re.sub(
                r'(val\s+mimicVersionName\s*=\s*")[^"]+(")',
                rf"\g<1>{initial_version}\g<2>",
                gradle_text,
                count=1,
            )
            gradle_path = app_dir / "build.gradle.kts"
            gradle_path.write_text(gradle_text, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(BUMP_SCRIPT), "--root", str(root), *args],
                capture_output=True,
                text=True,
                check=False,
            )
            return proc, gradle_path.read_text(encoding="utf-8")

    def test_bump_script_and_makefile_wired(self):
        self.assertTrue(BUMP_SCRIPT.is_file(), "scripts/bump.py missing")
        self.assertTrue(BUMP_SCRIPT.read_text(encoding="utf-8").isascii())
        mk = MAKEFILE.read_text(encoding="utf-8")
        self.assertIn("bump:", mk)
        self.assertIn("scripts/bump.py", mk)
        gradle = GRADLE.read_text(encoding="utf-8")
        self.assertIn("(major * 10_000 + minor * 100 + patch) * 10_000", gradle)
        self.assertIn("major in 0..20", gradle)

    def test_default_minor_bump_resets_patch(self):
        proc, updated = self._run_bump("0.9.6")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('val mimicVersionName = "0.10.0"', updated)
        self.assertIn("0.9.6 (9060000) -> 0.10.0 (10000000)", proc.stdout)
        self.assertIn('git commit -am "release v0.10.0" && git tag v0.10.0', proc.stdout)

    def test_patch_major_and_explicit_version(self):
        proc, updated = self._run_bump("0.6.0", "--level", "patch")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('val mimicVersionName = "0.6.1"', updated)
        self.assertIn("0.6.0 (6000000) -> 0.6.1 (6010000)", proc.stdout)

        proc, updated = self._run_bump("0.6.0", "--level", "major")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('val mimicVersionName = "1.0.0"', updated)
        self.assertIn("0.6.0 (6000000) -> 1.0.0 (100000000)", proc.stdout)

        proc, updated = self._run_bump("0.6.0", "--version", "v2.3.4")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('val mimicVersionName = "2.3.4"', updated)
        self.assertIn("0.6.0 (6000000) -> 2.3.4 (203040000)", proc.stdout)

    def test_rejects_invalid_version_and_build_override(self):
        proc, _ = self._run_bump("0.6.0", "--version", "0.100.0")
        self.assertNotEqual(proc.returncode, 0)

        proc, _ = self._run_bump("0.6.0", "--version", "21.0.0")
        self.assertNotEqual(proc.returncode, 0)

        proc, _ = self._run_bump("0.6.0", "--build", "7000000")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("derived", proc.stderr)


if __name__ == "__main__":
    unittest.main()
