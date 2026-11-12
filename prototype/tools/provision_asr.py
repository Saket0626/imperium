"""Print a reversible whisper.cpp provision plan. This does not provision.

No download, extract, configure, compile, install, weight fetch, microphone,
or subprocess happens here. Digests in the plan are expected pins, not hashes
of local files. A printed plan is not a completed build.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata


class PlanError(Exception):
    """Fixed reason. The message is the reason and does not include a path."""

    def __init__(self, reason):
        if reason not in {"job-root", "artifact"}:
            raise ValueError("unknown plan reason")
        self.reason = reason
        super().__init__(reason)


SOURCE_URL = "https://github.com/ggml-org/whisper.cpp"
SOURCE_COMMIT = "231638a0717b7822784297e5980965ffcec05810"

CMAKE_TAG = "v4.4.4"
CMAKE_ARCHIVE_NAME = "cmake-4.4.4-macos-universal.tar.gz"
CMAKE_URL = (
    "https://github.com/Kitware/CMake/releases/download/"
    + CMAKE_TAG
    + "/"
    + CMAKE_ARCHIVE_NAME
)
CMAKE_SHA256 = "4b7b73704b1db9b374e5c9ab8e17ac6148b817b6396ee75cd94a852cbac9d305"

WEIGHT_REVISION = "5359861c739e955e79d9a303bcbc70fb988958b1"
WEIGHT_URL = (
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/"
    + WEIGHT_REVISION
    + "/ggml-tiny.en.bin"
)
WEIGHT_SHA1 = "c78c86eb1a8faa21b369bcd33207cc90d64ae9df"
WEIGHT_SHA256 = "921e4cf8686fdd993dcd081a5da5b6c365bfde1162e72b08d75ac75289920b1f"
WEIGHT_BYTES = 77704715
WEIGHT_LFS_POINTER_OID = "17ad750438d1d42162fe06ab4b21aef2389d2137"

SYSTEM_ARGV0 = {
    "git": "/usr/bin/git",
    "curl": "/usr/bin/curl",
    "shasum": "/usr/bin/shasum",
    "tar": "/usr/bin/tar",
    "mv": "/bin/mv",
    "stat": "/usr/bin/stat",
}

# Real option() names forced OFF. WHISPER_COMMON_FFMPEG is Linux-only and is
# intentionally absent. GGML_BLAS and GGML_ACCELERATE stay at their CPU defaults.
CONFIGURE_OFF = (
    "GGML_METAL",
    "GGML_METAL_EMBED_LIBRARY",
    "GGML_CUDA",
    "GGML_VULKAN",
    "GGML_HIP",
    "GGML_MUSA",
    "GGML_SYCL",
    "GGML_OPENCL",
    "GGML_WEBGPU",
    "WHISPER_COREML",
    "WHISPER_OPENVINO",
    "WHISPER_CURL",
    "WHISPER_SDL2",
    "WHISPER_BUILD_TESTS",
    "WHISPER_BUILD_SERVER",
    "BUILD_SHARED_LIBS",
)
STOP_IF_ON = (
    "GGML_CUDA",
    "GGML_VULKAN",
    "GGML_HIP",
    "GGML_MUSA",
    "GGML_SYCL",
    "GGML_OPENCL",
    "GGML_WEBGPU",
)

ARTIFACTS = {
    "cmake_archive_partial": ("cmake", CMAKE_ARCHIVE_NAME + ".partial"),
    "cmake_unpack": ("cmake", "unpack"),
    "source": ("src",),
    "whisper_cli": ("src", "build", "bin", "whisper-cli"),
    "weight_partial": ("weights", "ggml-tiny.en.bin.partial"),
    "weight": ("weights", "ggml-tiny.en.bin"),
}


def _job_root(value):
    if type(value) is not str:
        raise PlanError("job-root")
    try:
        encoded = value.encode("utf-8")
    except UnicodeEncodeError:
        raise PlanError("job-root")
    if not encoded or any(unicodedata.category(char) == "Cc" for char in value):
        raise PlanError("job-root")
    if not value.startswith("/") or os.path.normpath(value) != value:
        raise PlanError("job-root")
    parts = value.split("/")
    if len(parts) < 3 or any(part in ("", ".", "..") for part in parts[1:]):
        raise PlanError("job-root")
    return value


def _under(root, parts):
    path = root
    for part in parts:
        if (
            type(part) is not str
            or not part
            or part in {".", ".."}
            or "/" in part
            or "\\" in part
            or "\x00" in part
        ):
            raise PlanError("artifact")
        path = path + "/" + part
    if not path.startswith(root + "/"):
        raise PlanError("artifact")
    return path


def _command(command_id, argv, expect=None, requires=None):
    command = {"id": command_id, "argv": list(argv), "executed": False}
    if expect is not None:
        command["expect"] = expect
    if requires is not None:
        command["requires"] = list(requires)
    return command


def _gate(command_id, rule, requires):
    return {
        "id": command_id,
        "kind": "gate",
        "executed": False,
        "satisfied": False,
        "rule": rule,
        "requires": list(requires),
    }


def _curl(command_id, output, url):
    if type(url) is not str or not url.startswith("https://"):
        raise PlanError("artifact")
    return _command(
        command_id,
        [
            SYSTEM_ARGV0["curl"],
            "-q",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "10",
            "--max-time",
            "180",
            "-fsSL",
            "--output",
            output,
            url,
        ],
        {"curlrc": False, "curl_transfer_deadline_seconds": 180},
    )


def build_plan(job_root):
    """Return the plan for one job directory. Does not touch that directory."""
    root = _job_root(job_root)
    paths = {name: _under(root, parts) for name, parts in ARTIFACTS.items()}
    source = paths["source"]
    build_dir = _under(root, ("src", "build"))
    configure = ["-S", source, "-B", build_dir, "-DCMAKE_BUILD_TYPE=Release"]
    configure.extend("-D" + name + "=OFF" for name in CONFIGURE_OFF)
    plan = {
        "status": "plan",
        "provisioned": False,
        "executed": False,
        "digests_verified_on_local_bytes": False,
        "cmake_signature_checked": False,
        "archive_internal_layout_observed": False,
        "job_root": root,
        "pins": {
            "source_url": SOURCE_URL,
            "source_commit": SOURCE_COMMIT,
            "cmake_tag": CMAKE_TAG,
            "cmake_url": CMAKE_URL,
            "cmake_sha256": CMAKE_SHA256,
            "weight_url": WEIGHT_URL,
            "weight_sha1": WEIGHT_SHA1,
            "weight_sha256": WEIGHT_SHA256,
            "weight_bytes": WEIGHT_BYTES,
            "weight_bytes_source": "expected-pin",
            "weight_bytes_measured": False,
            "weight_lfs_pointer_oid": WEIGHT_LFS_POINTER_OID,
            "weight_lfs_pointer_is_content_digest": False,
        },
        "artifacts": {
            name: "/".join(parts) for name, parts in ARTIFACTS.items()
        },
        "paths": paths,
        "environment": {
            "PATH": "/usr/bin:/bin",
            "CC": "/usr/bin/clang",
            "CXX": "/usr/bin/clang++",
            "LANG": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
        },
        "execution_preconditions": {
            "job_directory": "fresh-empty-dedicated",
            "ownership_receipt": "executor-must-create-and-record",
            "ownership_receipt_present": False,
            "lexical_prefix_is_containment": False,
            "planner_path_join_is_containment": False,
            "containment": "canonical-filesystem-path-after-symlink-resolution",
            "preconditions_satisfied": False,
        },
        "commands": [
            _command("git-init", [SYSTEM_ARGV0["git"], "init", source]),
            _command(
                "git-fetch",
                [
                    SYSTEM_ARGV0["git"],
                    "-C",
                    source,
                    "fetch",
                    "--depth",
                    "1",
                    SOURCE_URL,
                    SOURCE_COMMIT,
                ],
            ),
            _command(
                "git-checkout",
                [
                    SYSTEM_ARGV0["git"],
                    "-C",
                    source,
                    "checkout",
                    "--detach",
                    "FETCH_HEAD",
                ],
                requires=["git-fetch"],
            ),
            _command(
                "git-rev-parse",
                [SYSTEM_ARGV0["git"], "-C", source, "rev-parse", "HEAD"],
                {"stdout": SOURCE_COMMIT},
            ),
            _curl("curl-cmake", paths["cmake_archive_partial"], CMAKE_URL),
            _command(
                "shasum-cmake",
                [
                    SYSTEM_ARGV0["shasum"],
                    "-a",
                    "256",
                    paths["cmake_archive_partial"],
                ],
                {"sha256": CMAKE_SHA256},
            ),
            _command(
                "inspect-cmake-archive",
                [SYSTEM_ARGV0["tar"], "-tvf", paths["cmake_archive_partial"]],
                {
                    "extracts": False,
                    "reject": [
                        "absolute-member",
                        "dotdot",
                        "nul",
                        "link-target-outside-unpack",
                    ],
                },
                requires=["shasum-cmake"],
            ),
            _command(
                "unpack-cmake",
                [
                    SYSTEM_ARGV0["tar"],
                    "-xzf",
                    paths["cmake_archive_partial"],
                    "-C",
                    paths["cmake_unpack"],
                ],
                requires=["inspect-cmake-archive"],
            ),
            _gate(
                "review-cmake-notices",
                "review shipped third-party notices under cmake/unpack before configure",
                ["unpack-cmake"],
            ),
            {
                "id": "configure",
                "argv0": {
                    "source": "unpacked-cmake",
                    "must_stay_under_relative": "cmake/unpack",
                    "not_from_path": True,
                },
                "argv": configure,
                "executed": False,
                "requires": ["git-rev-parse", "review-cmake-notices"],
            },
            _gate(
                "verify-cache",
                "apply cache rules to the generated cache before build",
                ["configure"],
            ),
            {
                "id": "build",
                "argv0": {
                    "source": "unpacked-cmake",
                    "must_stay_under_relative": "cmake/unpack",
                    "not_from_path": True,
                },
                "argv": [
                    "--build",
                    build_dir,
                    "--target",
                    "whisper-cli",
                    "--config",
                    "Release",
                ],
                "executed": False,
                "requires": ["verify-cache"],
            },
            _curl("curl-weight", paths["weight_partial"], WEIGHT_URL),
            _command(
                "shasum-weight-sha1",
                [SYSTEM_ARGV0["shasum"], "-a", "1", paths["weight_partial"]],
                {"sha1": WEIGHT_SHA1, "shasum_outputs_byte_count": False},
            ),
            _command(
                "shasum-weight-sha256",
                [
                    SYSTEM_ARGV0["shasum"],
                    "-a",
                    "256",
                    paths["weight_partial"],
                ],
                {"sha256": WEIGHT_SHA256, "shasum_outputs_byte_count": False},
            ),
            _command(
                "measure-weight-bytes",
                [SYSTEM_ARGV0["stat"], "-f", "%z", paths["weight_partial"]],
                {
                    "bytes": WEIGHT_BYTES,
                    "bytes_are_expected_pin": True,
                    "measured": False,
                    "independent_of_shasum": True,
                },
                requires=["curl-weight"],
            ),
            _command(
                "publish-weight",
                [
                    SYSTEM_ARGV0["mv"],
                    paths["weight_partial"],
                    paths["weight"],
                ],
                requires=[
                    "shasum-weight-sha1",
                    "shasum-weight-sha256",
                    "measure-weight-bytes",
                ],
            ),
        ],
        "cache": {
            "required_present_and_off": "GGML_METAL",
            "missing_required_means": "stop-unproven",
            "stop_if_on": list(STOP_IF_ON),
            "missing_default_off_is_failure": False,
            "not_passed_because_unused_on_darwin": ["WHISPER_COMMON_FFMPEG"],
            "unused_absence_is_expected": True,
            "stop_if_whisper_common_ffmpeg_defined_or_found": True,
            "cpu_defaults_not_passed": ["GGML_BLAS", "GGML_ACCELERATE"],
            "embed_absence_is_not_a_separate_failure": True,
        },
        "binary_ownership": {
            "relative": "src/build/bin/whisper-cli",
            "spawn_uses_owned_absolute_path": True,
            "other_whisper_cli_on_path_stops": False,
            "documented_layout_observed": False,
        },
        "stops": [
            {"id": "revision", "when": "rev-parse-differs", "cleanup": "delete-source"},
            {"id": "cmake-digest", "when": "sha256-mismatch", "cleanup": "delete-cmake-partial"},
            {"id": "metal-on", "when": "GGML_METAL-on", "cleanup": "delete-build"},
            {"id": "metal-missing", "when": "GGML_METAL-absent", "cleanup": "delete-build", "means": "unproven"},
            {"id": "gpu-on", "when": "listed-default-off-option-on", "means": "stop"},
            {"id": "default-off-missing", "when": "listed-default-off-option-absent", "means": "continue"},
            {"id": "ffmpeg-defined", "when": "WHISPER_COMMON_FFMPEG-defined-or-found", "means": "stop"},
            {"id": "ffmpeg-absent", "when": "WHISPER_COMMON_FFMPEG-absent", "means": "continue"},
            {"id": "weight", "when": "length-or-digest-mismatch", "cleanup": "delete-weight-partial"},
            {"id": "owned-binary", "when": "missing-or-outside-job", "means": "stop"},
            {"id": "other-path-binary", "when": "different-whisper-cli-on-path", "means": "continue"},
        ],
        "cleanup": {
            "action": "delete-owned-created-job-root-only",
            "requires_ownership_receipt": True,
            "deletes_unowned_or_preexisting_root": False,
            "deletes_other_path_binaries": False,
            "lexical_prefix_is_containment": False,
            "install": False,
        },
        "forbidden": [
            "cmake --install",
            "make install",
            "PATH copy",
            "server target",
            "download-ggml-model.sh",
            "resolve/main",
            "HF token",
            "microphone",
            "dmg",
            "macos10.10 archive",
            "root Makefile build",
        ],
    }
    _check_plan(plan)
    return plan


def _check_plan(plan):
    root = plan["job_root"]
    allowed = set(SYSTEM_ARGV0.values())
    for command in plan["commands"]:
        if command["executed"] is not False:
            raise PlanError("artifact")
        if command.get("kind") == "gate":
            if command.get("satisfied") is not False or not command.get("rule"):
                raise PlanError("artifact")
            continue
        argv = command.get("argv", [])
        if type(argv) is not list or not argv:
            raise PlanError("artifact")
        if argv[0] == SYSTEM_ARGV0["curl"]:
            if argv[1:6] != ["-q", "--proto", "=https", "--proto-redir", "=https"]:
                raise PlanError("artifact")
            if "--connect-timeout" not in argv or "--max-time" not in argv:
                raise PlanError("artifact")
            if not argv[-1].startswith("https://"):
                raise PlanError("artifact")
        if argv[0] == SYSTEM_ARGV0["shasum"] and "bytes" in command.get("expect", {}):
            raise PlanError("artifact")
        for item in argv:
            if type(item) is not str or "\x00" in item:
                raise PlanError("artifact")
            if item.startswith("/"):
                if item not in allowed and not item.startswith(root + "/"):
                    raise PlanError("artifact")
        joined = " ".join(argv)
        if (
            "--install" in argv
            or "nproc" in argv
            or "download-ggml-model.sh" in joined
            or "resolve/main" in joined
            or "HF_TOKEN" in joined
            or "Authorization" in joined
            or ".dmg" in joined
            or "macos10.10" in joined
        ):
            raise PlanError("artifact")
        if command["id"] == "build" and "whisper-cli" not in argv:
            raise PlanError("artifact")
        if "server" in argv:
            raise PlanError("artifact")
    configure = next(item for item in plan["commands"] if item["id"] == "configure")
    flags = [item for item in configure["argv"] if item.startswith("-D")]
    if "-DCMAKE_BUILD_TYPE=Release" not in flags:
        raise PlanError("artifact")
    if "-DGGML_METAL=OFF" not in flags or "-DWHISPER_COMMON_FFMPEG=OFF" in flags:
        raise PlanError("artifact")
    environment = plan["environment"]
    if (
        environment.get("GIT_CONFIG_NOSYSTEM") != "1"
        or environment.get("GIT_CONFIG_GLOBAL") != "/dev/null"
        or environment.get("GIT_TERMINAL_PROMPT") != "0"
    ):
        raise PlanError("artifact")
    preconditions = plan["execution_preconditions"]
    if (
        preconditions["lexical_prefix_is_containment"] is not False
        or preconditions["planner_path_join_is_containment"] is not False
        or preconditions["ownership_receipt_present"] is not False
        or preconditions["preconditions_satisfied"] is not False
        or plan["cleanup"]["deletes_unowned_or_preexisting_root"] is not False
    ):
        raise PlanError("artifact")
    by_id = {item["id"]: item for item in plan["commands"]}
    if "inspect-cmake-archive" not in by_id["unpack-cmake"]["requires"]:
        raise PlanError("artifact")
    if "review-cmake-notices" not in configure["requires"]:
        raise PlanError("artifact")
    if by_id["build"]["requires"] != ["verify-cache"]:
        raise PlanError("artifact")
    if "measure-weight-bytes" not in by_id["publish-weight"]["requires"]:
        raise PlanError("artifact")
    if any(item.startswith("-DGGML_BLAS=") or item.startswith("-DGGML_ACCELERATE=") for item in flags):
        raise PlanError("artifact")
    if configure["argv0"]["not_from_path"] is not True:
        raise PlanError("artifact")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-root", required=True)
    args = parser.parse_args(argv)
    try:
        plan = build_plan(args.job_root)
    except PlanError as error:
        print(error.reason, file=sys.stderr)
        return 2
    json.dump(plan, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
