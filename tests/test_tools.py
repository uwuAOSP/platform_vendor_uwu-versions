#!/usr/bin/env python3

from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

from tools import archive_refs
from tools.manifest_lib import (
    make_frozen,
    normalize_tree,
    repository_url,
    resolve_ref,
    write_tree_immutable,
)
from tools.version_lib import Version, parse_revision, parse_version, read_version_mk


class ArchiveRefsTest(unittest.TestCase):
    @patch.dict(os.environ, {"UWU_RELEASE_TOKEN": "test-token"})
    @patch("tools.archive_refs._create_or_verify", return_value="verified")
    def test_shared_repository_archives_each_distinct_sha(self, archive) -> None:
        first, second = "a" * 40, "b" * 40
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "manifest.xml"
            manifest.write_text(
                f"""<manifest>
                  <remote name="uwuAOSP-external" fetch="https://github.com/uwuAOSP-external/" />
                  <default remote="uwuAOSP-external" />
                  <project name="wlan" path="hardware/qcom/wlan" revision="{first}" />
                  <project name="wlan" path="hardware/qcom-caf/wlan" revision="{second}" />
                  <project name="wlan" path="duplicate" revision="{first}" />
                  <project name="single" path="single" revision="{first}" />
                </manifest>""",
                encoding="utf-8",
            )
            with patch.object(sys, "argv", [
                "archive_refs.py", "--manifest", str(manifest),
                "--version", "17.2.001", "--controlled-remote", "uwuAOSP-external",
            ]):
                self.assertEqual(archive_refs.main(), 0)

        base = "refs/uwu/archive/17.2.001"
        url = "https://github.com/uwuAOSP-external"
        self.assertEqual(
            [call.args for call in archive.call_args_list],
            [
                (f"{url}/single", first, base),
                (f"{url}/wlan", first, f"{base}-{first}"),
                (f"{url}/wlan", second, f"{base}-{second}"),
            ],
        )


class VersionTest(unittest.TestCase):
    def test_revision_display_is_not_limited_to_three_digits(self) -> None:
        self.assertEqual(Version(17, 0, 1).text, "17.0.001")
        self.assertEqual(Version(17, 0, 37).text, "17.0.037")
        self.assertEqual(Version(17, 0, 100).text, "17.0.100")
        self.assertEqual(Version(17, 1, 1200).text, "17.1.1200")

    def test_revision_input_is_decimal(self) -> None:
        self.assertEqual(parse_revision("078"), 78)
        self.assertEqual(parse_revision("1200"), 1200)

    def test_version_mk_is_split_into_integer_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.mk"
            path.write_text(
                "UWU_VERSION_MAJOR := 17\n"
                "UWU_VERSION_QPR := 1\n"
                "UWU_VERSION_REVISION := 1200\n",
                encoding="utf-8",
            )
            self.assertEqual(read_version_mk(path), Version(17, 1, 1200))

    def test_parse_version(self) -> None:
        self.assertEqual(parse_version("17.0.078"), Version(17, 0, 78))

    def test_version_cli_accepts_a_future_revision(self) -> None:
        current = read_version_mk(Path("versions/17.0.mk"))
        future_revision = current.revision + 1
        result = subprocess.run(
            [
                sys.executable,
                "tools/version_cli.py",
                "--version-file",
                "versions/17.0.mk",
                "--revision",
                str(future_revision),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            Version(current.major, current.qpr, future_revision).text,
        )

    def test_version_cli_accepts_first_release_from_zero(self) -> None:
        self._check_version_cli(0, "001")

    def test_version_cli_allows_current_revision_for_retry(self) -> None:
        self._check_version_cli(1, "001", "--allow-current")

    def _check_version_cli(self, stored: int, requested: str, *flags: str) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.mk"
            path.write_text(
                "UWU_VERSION_MAJOR := 17\n"
                "UWU_VERSION_QPR := 2\n"
                f"UWU_VERSION_REVISION := {stored}\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable, "tools/version_cli.py",
                    "--version-file", str(path), "--revision", requested, *flags,
                ],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "17.2.001")

    def test_bump_cli_records_requested_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.mk"
            path.write_text(
                "UWU_VERSION_MAJOR := 17\n"
                "UWU_VERSION_QPR := 0\n"
                "UWU_VERSION_REVISION := 80\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "tools/bump_version.py",
                    "--version-file",
                    str(path),
                    "--released-revision",
                    "081",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("UWU_VERSION_REVISION := 81", path.read_text(encoding="utf-8"))

    def test_bump_cli_is_idempotent_for_current_revision(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.mk"
            original = (
                "UWU_VERSION_MAJOR := 17\n"
                "UWU_VERSION_QPR := 0\n"
                "UWU_VERSION_REVISION := 81\n"
            )
            path.write_text(original, encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    "tools/bump_version.py",
                    "--version-file",
                    str(path),
                    "--released-revision",
                    "081",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(path.read_text(encoding="utf-8"), original)


class ManifestTest(unittest.TestCase):
    def test_relative_remote_and_revision_inheritance(self) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                """<manifest>
                  <remote name="aosp" fetch="https://android.googlesource.com" />
                  <remote name="lineageos" fetch=".." revision="refs/heads/lineage-24.0" />
                  <default remote="aosp" revision="refs/tags/android-17.0.0_r1" />
                  <project name="platform/frameworks/base" />
                  <project name="LineageOS/android_bionic" remote="lineageos" />
                  <project name="LineageOS/android_external_dng_sdk"
                           remote="lineageos" revision="refs/changes/72/490572/1" />
                </manifest>"""
            )
        )
        projects = normalize_tree(
            tree,
            manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            lineage_revision="refs/heads/lineage-24.0",
        )
        self.assertEqual(projects[0].revision, "refs/tags/android-17.0.0_r1")
        self.assertEqual(projects[1].revision, "refs/heads/lineage-24.0")
        self.assertEqual(projects[1].url, "https://github.com/LineageOS/android_bionic")
        self.assertEqual(projects[2].revision, "refs/changes/72/490572/1")

    def test_absolute_remote_url(self) -> None:
        self.assertEqual(
            repository_url(
                "https://github.com/uwuAOSP",
                "platform_frameworks_base",
                manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            ),
            "https://github.com/uwuAOSP/platform_frameworks_base",
        )

    @patch("tools.manifest_lib.subprocess.run")
    def test_branch_resolution_uses_heads(self, run) -> None:
        run.return_value = type("Result", (), {
            "returncode": 0,
            "stdout": "a" * 40 + " refs/heads/uwu-17.0\n",
            "stderr": "",
        })()
        self.assertEqual(
            resolve_ref("https://github.com/uwuAOSP/example", "uwu-17.0"),
            "a" * 40,
        )
        self.assertEqual(run.call_args.args[0][-1], "refs/heads/uwu-17.0")

    def test_frozen_tree_rejects_unresolved_revision(self) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                '<manifest><project name="example" revision="main" /></manifest>'
            )
        )
        with self.assertRaises(ValueError):
            projects = normalize_tree(
                tree,
                manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
                lineage_revision="refs/heads/lineage-24.0",
            )
            make_frozen(tree, projects)

    def test_aosp_revision_is_not_sha_pinned(self) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                """<manifest>
                  <remote name="aosp" fetch="https://android.googlesource.com" />
                  <default remote="aosp" revision="refs/tags/android-17.0.0_r1" />
                  <project name="platform/frameworks/base" />
                </manifest>"""
            )
        )
        projects = normalize_tree(
            tree,
            manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            lineage_revision="refs/heads/lineage-24.0",
        )
        make_frozen(tree, projects)
        self.assertEqual(
            tree.getroot().find("project").get("revision"),
            "refs/tags/android-17.0.0_r1",
        )

    @patch("tools.manifest_lib.resolve_ref")
    def test_aosp_projects_are_not_resolved(self, resolve_ref_mock) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                """<manifest>
                  <remote name="aosp" fetch="https://android.googlesource.com" />
                  <remote name="uwuAOSP" fetch="https://github.com/uwuAOSP" />
                  <default remote="aosp" revision="refs/tags/android-17.0.0_r1" />
                  <project name="platform/frameworks/base" />
                  <project name="platform_vendor_test" remote="uwuAOSP" revision="refs/heads/uwu-17.0" />
                </manifest>"""
            )
        )
        projects = normalize_tree(
            tree,
            manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            lineage_revision="refs/heads/lineage-24.0",
        )
        resolve_ref_mock.return_value = "b" * 40
        from tools.manifest_lib import resolve_projects

        resolve_projects(projects, jobs=1)
        make_frozen(tree, projects)
        self.assertEqual(resolve_ref_mock.call_count, 1)
        self.assertEqual(projects[0].project.get("revision"), "refs/tags/android-17.0.0_r1")
        self.assertEqual(projects[1].project.get("revision"), "b" * 40)
        self.assertIsNone(projects[0].project.get("upstream"))
        self.assertEqual(
            projects[1].project.get("upstream"), "refs/heads/uwu-17.0"
        )

    @patch("tools.manifest_lib.resolve_ref")
    def test_frozen_tree_keeps_explicit_tag_out_of_upstream(self, resolve_ref_mock) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                """<manifest>
                  <remote name="uwuAOSP" fetch="https://github.com/uwuAOSP" />
                  <project name="platform_vendor_test" remote="uwuAOSP"
                           revision="refs/tags/v1" />
                </manifest>"""
            )
        )
        projects = normalize_tree(
            tree,
            manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            lineage_revision="refs/heads/lineage-24.0",
        )
        resolve_ref_mock.return_value = "c" * 40
        from tools.manifest_lib import resolve_projects

        resolve_projects(projects, jobs=1)
        make_frozen(tree, projects)
        project = tree.getroot().find("project")
        self.assertEqual(project.get("revision"), "c" * 40)
        self.assertIsNone(project.get("upstream"))

    @patch("tools.manifest_lib.sys.stdin.isatty", return_value=True)
    @patch("tools.manifest_lib.input", create=True)
    @patch("tools.manifest_lib.resolve_ref")
    def test_resolution_failures_are_summarized_before_declining_retry(
        self, resolve_ref_mock, input_mock, _isatty_mock
    ) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                """<manifest>
                  <remote name="uwuAOSP" fetch="https://github.com/uwuAOSP" />
                  <default remote="uwuAOSP" revision="refs/heads/uwu-17.0" />
                  <project name="platform_vendor_test" />
                </manifest>"""
            )
        )
        projects = normalize_tree(
            tree,
            manifest_url="https://github.com/uwuAOSP/platform_manifests.git",
            lineage_revision="refs/heads/lineage-24.0",
        )
        resolve_ref_mock.side_effect = RuntimeError("temporary failure")
        input_mock.return_value = "n"
        from tools.manifest_lib import resolve_projects

        with self.assertRaisesRegex(RuntimeError, "1 SHA1 resolution"):
            resolve_projects(projects, jobs=1)
        self.assertEqual(input_mock.call_count, 1)

    def test_artifact_is_immutable(self) -> None:
        tree = ET.ElementTree(
            ET.fromstring(
                '<manifest><project name="example" revision="' + "a" * 40 + '" /></manifest>'
            )
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "artifact.xml"
            write_tree_immutable(tree, path)
            write_tree_immutable(tree, path)
            path.write_text(path.read_text(encoding="utf-8").replace("example", "changed"), encoding="utf-8")
            with self.assertRaises(FileExistsError):
                write_tree_immutable(tree, path)


if __name__ == "__main__":
    unittest.main()
