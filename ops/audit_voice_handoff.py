"""Offline acceptance audit for the separate experimental voice training handoff.

Never imports the training/service code, loads a pickle, opens a network
connection, processes real audio, prints samples, or grants deployment authority.
File presence and synthetic diagnostics do not establish model quality.
"""

import argparse
import ast
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re


LABELS = (
    "neutral",
    "joy",
    "sadness",
    "anger",
    "fear",
    "surprise",
    "disgust",
    "contempt",
    "trust",
    "anticipation",
)
BRANCHES = {
    "prosody": ("wav2vec2_prosody", "wav2vec2.yaml"),
    "lexical": ("bert_lexical", "bert.yaml"),
    "fusion": ("fusion", "fusion.yaml"),
}
REQUIRED_ROUTES = {
    ("GET", "/health"),
    ("POST", "/infer/audio"),
    ("POST", "/infer/text"),
    ("POST", "/infer/multimodal"),
}


def tree(path):
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=path.name)


def training_mapping(path):
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Attribute) and t.attr == "emotion_to_idx" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    return None


def routes(path):
    values = Counter()
    fusion_run = False
    for node in ast.walk(tree(path)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and isinstance(decorator.func.value, ast.Name)
                    and decorator.func.value.id == "app"
                    and decorator.func.attr in {"get", "post"}
                    and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)
                ):
                    values[(decorator.func.attr.upper(), decorator.args[0].value)] += 1
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
            and isinstance(node.func.value, ast.Attribute)
            and node.func.value.attr == "fusion_session"
        ):
            fusion_run = True
    return {
        "registered_routes": sum(values.values()),
        "unique_routes": len(values),
        "duplicate_routes": {f"{method} {path}": n for (method, path), n in sorted(values.items()) if n > 1},
        "missing_routes": [f"{method} {path}" for method, path in sorted(REQUIRED_ROUTES - values.keys())],
        "learned_fusion_called": fusion_run,
    }


def artifact(path):
    if not path.is_file():
        return {"present": False}
    result = {"present": True, "bytes": path.stat().st_size}
    if path.suffix == ".safetensors":
        try:
            with path.open("rb") as stream:
                prefix = stream.read(8)
                size = int.from_bytes(prefix, "little")
                if len(prefix) != 8 or not 2 <= size <= min(8 * 1024 * 1024, result["bytes"] - 8):
                    raise ValueError("invalid header size")
                header = json.loads(stream.read(size))
                if not isinstance(header, dict):
                    raise ValueError("invalid header")
                tensors = [item for k, item in header.items() if k != "__metadata__"]
                if not tensors or any(
                    not isinstance(t, dict)
                    or not isinstance(t.get("shape"), list)
                    or not isinstance(t.get("data_offsets"), list)
                    or len(t["data_offsets"]) != 2
                    or not all(type(i) is int for i in t["data_offsets"])
                    or not 0 <= t["data_offsets"][0] <= t["data_offsets"][1] <= result["bytes"] - 8 - size
                    for t in tensors
                ):
                    raise ValueError("invalid tensor bounds")
                result["basic_header_valid"] = True
                result["tensor_count"] = len(tensors)
        except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
            result["basic_header_valid"] = False
    return result


def majority_macro_f1(train, evaluation):
    """Fixed 10-label majority baseline, including classes with no support."""
    if not sum(train.values()) or not sum(evaluation.values()):
        return None
    majority = max(LABELS, key=lambda name: train[name])
    tp = evaluation[majority]
    n = sum(evaluation.values())
    return {"label": majority, "accuracy": tp / n, "macro_f1": (2 * tp / (n + tp)) / len(LABELS)}


def dataset_audit(directory):
    counters, identities, speakers, issues = {}, {}, {}, Counter()
    for split in ("train", "val", "test"):
        path = directory / f"{split}.jsonl"
        counters[split], identities[split], speakers[split] = Counter(), set(), set()
        if not path.is_file():
            issues[f"missing_{split}"] += 1
            continue
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict) or row.get("emotion") not in LABELS:
                        raise ValueError("invalid label")
                    counters[split][row["emotion"]] += 1
                    for field, minimum in (("valence", -1), ("arousal", 0)):
                        value = row.get(field)
                        if (
                            type(value) not in (int, float)
                            or not math.isfinite(value)
                            or not minimum <= value <= 1
                        ):
                            issues[f"invalid_{field}"] += 1
                    if not isinstance(row.get("transcript"), str) or not row["transcript"].strip():
                        issues[f"missing_transcript_{split}"] += 1
                    identity = row.get("id")
                    if not isinstance(identity, str) or not identity:
                        issues[f"missing_id_{split}"] += 1
                    else:
                        value = hashlib.sha256(identity.encode()).digest()
                        if value in identities[split]:
                            issues[f"duplicate_id_{split}"] += 1
                        identities[split].add(value)
                    speaker = row.get("speaker")
                    if isinstance(speaker, str) and speaker:
                        speakers[split].add(
                            hashlib.sha256((str(row.get("dataset", "")) + ":" + speaker).encode()).digest()
                        )
                    else:
                        issues[f"missing_speaker_{split}"] += 1
                except (ValueError, TypeError, UnicodeError, RecursionError):
                    issues[f"malformed_{split}"] += 1
    pairs = [("train", "val"), ("train", "test"), ("val", "test")]
    return {
        "support": {s: {label: counters[s][label] for label in LABELS} for s in counters},
        "issues": dict(issues),
        "cross_split_id_overlap": {f"{a}/{b}": len(identities[a] & identities[b]) for a, b in pairs},
        "cross_split_speaker_overlap": {f"{a}/{b}": len(speakers[a] & speakers[b]) for a, b in pairs},
        "majority_baseline_val": majority_macro_f1(counters["train"], counters["val"]),
        "majority_baseline_test": majority_macro_f1(counters["train"], counters["test"]),
    }


def audit(root, dataset=None):
    training = root / "voice/training"
    models = training / "models"
    branches = {}
    for name, (folder, config_name) in BRANCHES.items():
        mapping = training_mapping(training / f"train_{name}.py")
        config = (training / "configs" / config_name).read_text(encoding="utf-8-sig")
        match = re.search(r"(?m)^\s*(?:num_emotion_classes|emotion_classes):\s*(\d+)", config)
        classes = int(match[1]) if match else None
        branches[name] = {
            "configured_classes": classes,
            "mapped_labels": len(mapping or {}),
            "mapping_matches_contract": mapping == dict(zip(LABELS, range(len(LABELS)))),
            "class_count_matches": classes == len(LABELS),
            "safetensors": artifact(models / folder / "best/model.safetensors"),
            "service_onnx": artifact(models / folder / "onnx/model.onnx"),
            "exporter_onnx": artifact(models / "onnx" / folder / "model.onnx"),
        }
    if dataset is None:
        dataset = next(
            (
                p
                for p in (training / "data/emotion", root / "voice/data/emotion", root / "data/emotion")
                if p.is_dir()
            ),
            training / "data/emotion",
        )
    return {
        "admitted": False,
        "decision": "research-only; independent quality and serving review required",
        "model_directory_present": models.is_dir(),
        "branches": branches,
        "service": routes(root / "inference_service/main.py"),
        "dataset": dataset_audit(dataset),
        "inference_executed": False,
        "provider_requests": 0,
        "spend": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = json.dumps(audit(args.workspace, args.dataset_dir), indent=2, allow_nan=False)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(result + "\n")
    print(result)


if __name__ == "__main__":
    main()
