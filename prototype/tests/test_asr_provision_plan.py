"""Plan text only. No download, extract, build, network, or microphone."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from provision_asr import (  # noqa: E402
    CMAKE_SHA256,
    CMAKE_URL,
    SOURCE_COMMIT,
    WEIGHT_BYTES,
    WEIGHT_SHA1,
    WEIGHT_SHA256,
    WEIGHT_URL,
    PlanError,
    build_plan,
    main,
)


ROOT = "/tmp/imperium-asr-plan-job"


def _flags(plan):
    configure = next(item for item in plan["commands"] if item["id"] == "configure")
    return [item for item in configure["argv"] if item.startswith("-D")]


class ProvisionPlanTests(unittest.TestCase):
    def test_plan_keeps_pins_and_does_not_claim_provisioning(self):
        plan = build_plan(ROOT)
        self.assertEqual(plan["status"], "plan")
        self.assertFalse(plan["provisioned"])
        self.assertFalse(plan["executed"])
        self.assertFalse(plan["digests_verified_on_local_bytes"])
        self.assertFalse(plan["cmake_signature_checked"])
        self.assertFalse(plan["archive_internal_layout_observed"])
        self.assertEqual(plan["pins"]["source_commit"], SOURCE_COMMIT)
        self.assertEqual(plan["pins"]["cmake_url"], CMAKE_URL)
        self.assertEqual(plan["pins"]["cmake_sha256"], CMAKE_SHA256)
        self.assertEqual(
            CMAKE_SHA256,
            "4b7b73704b1db9b374e5c9ab8e17ac6148b817b6396ee75cd94a852cbac9d305",
        )
        self.assertEqual(plan["pins"]["weight_url"], WEIGHT_URL)
        self.assertEqual(plan["pins"]["weight_sha1"], WEIGHT_SHA1)
        self.assertEqual(plan["pins"]["weight_sha256"], WEIGHT_SHA256)
        self.assertEqual(plan["pins"]["weight_bytes"], WEIGHT_BYTES)
        self.assertEqual(plan["pins"]["weight_bytes_source"], "expected-pin")
        self.assertFalse(plan["pins"]["weight_bytes_measured"])
        self.assertEqual(WEIGHT_BYTES, 77704715)
        self.assertFalse(plan["pins"]["weight_lfs_pointer_is_content_digest"])
        self.assertNotIn("resolve/main", WEIGHT_URL)
        self.assertNotIn(".dmg", CMAKE_URL)
        self.assertNotIn("macos10.10", CMAKE_URL)

    def test_commands_stay_inside_the_job_and_are_not_executed(self):
        plan = build_plan(ROOT)
        allowed = {
            "/usr/bin/git",
            "/usr/bin/curl",
            "/usr/bin/shasum",
            "/usr/bin/tar",
            "/usr/bin/stat",
            "/bin/mv",
        }
        self.assertTrue(plan["commands"])
        for command in plan["commands"]:
            self.assertFalse(command["executed"])
            for item in command.get("argv", []):
                if item.startswith("/"):
                    self.assertTrue(
                        item in allowed or item.startswith(ROOT + "/"),
                        item,
                    )
        relatives = list(plan["artifacts"].values())
        self.assertEqual(
            relatives,
            [
                "cmake/cmake-4.4.4-macos-universal.tar.gz.partial",
                "cmake/unpack",
                "src",
                "src/build/bin/whisper-cli",
                "weights/ggml-tiny.en.bin.partial",
                "weights/ggml-tiny.en.bin",
            ],
        )
        for relative in relatives:
            self.assertNotIn("..", relative.split("/"))
        for name, relative in plan["artifacts"].items():
            self.assertEqual(plan["paths"][name], ROOT + "/" + relative)
        build = next(item for item in plan["commands"] if item["id"] == "build")
        self.assertEqual(build["argv0"]["must_stay_under_relative"], "cmake/unpack")
        self.assertNotIn("server", build["argv"])
        self.assertNotIn("--install", build["argv"])
        self.assertNotIn("nproc", build["argv"])
        by_id = {item["id"]: item for item in plan["commands"]}
        self.assertEqual(
            by_id["publish-weight"]["requires"],
            ["shasum-weight-sha1", "shasum-weight-sha256", "measure-weight-bytes"],
        )
        self.assertEqual(by_id["unpack-cmake"]["requires"], ["inspect-cmake-archive"])
        self.assertFalse(by_id["inspect-cmake-archive"]["expect"]["extracts"])
        self.assertEqual(by_id["build"]["requires"], ["verify-cache"])
        self.assertIn("review-cmake-notices", by_id["configure"]["requires"])
        self.assertFalse(by_id["review-cmake-notices"]["satisfied"])
        self.assertFalse(by_id["verify-cache"]["satisfied"])
        self.assertNotIn("bytes", by_id["shasum-weight-sha256"]["expect"])
        self.assertFalse(by_id["measure-weight-bytes"]["expect"]["measured"])
        self.assertTrue(by_id["measure-weight-bytes"]["expect"]["independent_of_shasum"])

    def test_cache_rules_do_not_treat_unused_or_missing_names_as_one_failure(self):
        plan = build_plan(ROOT)
        flags = _flags(plan)
        self.assertIn("-DCMAKE_BUILD_TYPE=Release", flags)
        self.assertIn("-DGGML_METAL=OFF", flags)
        self.assertNotIn("-DWHISPER_COMMON_FFMPEG=OFF", flags)
        self.assertFalse(any(item.startswith("-DGGML_BLAS=") for item in flags))
        self.assertFalse(any(item.startswith("-DGGML_ACCELERATE=") for item in flags))
        cache = plan["cache"]
        self.assertEqual(cache["required_present_and_off"], "GGML_METAL")
        self.assertEqual(cache["missing_required_means"], "stop-unproven")
        self.assertFalse(cache["missing_default_off_is_failure"])
        self.assertEqual(
            cache["not_passed_because_unused_on_darwin"],
            ["WHISPER_COMMON_FFMPEG"],
        )
        self.assertTrue(cache["unused_absence_is_expected"])
        self.assertIn("GGML_CUDA", cache["stop_if_on"])
        meanings = {item["id"]: item["means"] for item in plan["stops"] if "means" in item}
        self.assertEqual(meanings["default-off-missing"], "continue")
        self.assertEqual(meanings["ffmpeg-absent"], "continue")
        self.assertEqual(meanings["ffmpeg-defined"], "stop")
        self.assertEqual(meanings["other-path-binary"], "continue")
        self.assertEqual(meanings["owned-binary"], "stop")
        self.assertFalse(plan["binary_ownership"]["other_whisper_cli_on_path_stops"])
        self.assertTrue(plan["binary_ownership"]["spawn_uses_owned_absolute_path"])
        self.assertFalse(plan["cleanup"]["deletes_other_path_binaries"])
        self.assertFalse(plan["cleanup"]["deletes_unowned_or_preexisting_root"])
        self.assertFalse(plan["cleanup"]["lexical_prefix_is_containment"])
        self.assertTrue(plan["cleanup"]["requires_ownership_receipt"])
        self.assertFalse(plan["cleanup"]["install"])
        preconditions = plan["execution_preconditions"]
        self.assertEqual(preconditions["job_directory"], "fresh-empty-dedicated")
        self.assertFalse(preconditions["ownership_receipt_present"])
        self.assertFalse(preconditions["lexical_prefix_is_containment"])
        self.assertFalse(preconditions["planner_path_join_is_containment"])
        self.assertFalse(preconditions["preconditions_satisfied"])
        self.assertEqual(
            plan["environment"]["GIT_CONFIG_GLOBAL"],
            "/dev/null",
        )
        self.assertEqual(plan["environment"]["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(plan["environment"]["GIT_TERMINAL_PROMPT"], "0")
        curl = next(item for item in plan["commands"] if item["id"] == "curl-weight")
        self.assertEqual(
            curl["argv"][1:6],
            ["-q", "--proto", "=https", "--proto-redir", "=https"],
        )
        self.assertIn("--connect-timeout", curl["argv"])
        self.assertIn("--max-time", curl["argv"])
        self.assertFalse(curl["expect"]["curlrc"])

    def test_rejects_roots_that_are_not_an_explicit_job_directory(self):
        with tempfile.TemporaryDirectory(prefix="imperium-asr-plan-") as directory:
            nested = os.path.join(directory, "job")
            self.assertFalse(build_plan(nested)["provisioned"])
        for value in ("", "job", "/", "/tmp", "/tmp/../etc", "/tmp/job/../../etc", "job/../../etc", "/tmp/job/", "/tmp//job"):
            with self.assertRaises(PlanError) as caught:
                build_plan(value)
            self.assertEqual(caught.exception.reason, "job-root")
            self.assertEqual(str(caught.exception), "job-root")
        for value in ("/tmp/job\nbad", "/tmp/job\x7f", "/tmp/job\ud800"):
            with self.assertRaises(PlanError) as caught:
                build_plan(value)
            self.assertEqual(caught.exception.reason, "job-root")
        self.assertFalse(build_plan("/tmp/imperium-asr-jőb")["provisioned"])

    def test_cli_prints_json_without_running_a_command(self):
        source = Path(__file__).resolve().parents[1].joinpath("tools", "provision_asr.py").read_text()
        imports = [
            line
            for line in source.splitlines()
            if line.startswith("import ") or line.startswith("from ")
        ]
        for banned in ("subprocess", "urllib", "socket", "tarfile", "shutil", "urlopen"):
            self.assertFalse(any(banned in line for line in imports))
        stdout = io.StringIO()
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory(prefix="imperium-asr-plan-") as directory:
            job = os.path.join(directory, "job")
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = main(["--job-root", job])
        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue(), "")
        plan = json.loads(stdout.getvalue())
        self.assertEqual(plan["status"], "plan")
        self.assertFalse(plan["provisioned"])
        self.assertTrue(all(item["executed"] is False for item in plan["commands"]))
        argv_text = "\n".join(" ".join(item.get("argv", [])) for item in plan["commands"])
        self.assertNotIn("HF_TOKEN", argv_text)
        self.assertNotIn("resolve/main", argv_text)
        self.assertNotIn("download-ggml-model.sh", argv_text)
        self.assertIn("resolve/main", plan["forbidden"])

    def test_cli_rejects_a_bad_root_without_a_plan(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["--job-root", "relative/job"])
        self.assertEqual(code, 2)
        self.assertEqual(stderr.getvalue(), "job-root\n")
        self.assertEqual(stdout.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
