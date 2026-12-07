import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from collections import Counter

from audit_voice_handoff import artifact, dataset_audit, majority_macro_f1, routes


class HandoffAuditTests(unittest.TestCase):
    def test_missing_and_basic_safetensors_header_without_deserialization(self):
        with TemporaryDirectory() as temp:
            file = Path(temp) / "model.safetensors"
            self.assertEqual(artifact(file), {"present": False})
            file.write_bytes(b"invalid")
            self.assertFalse(artifact(file)["basic_header_valid"])
            header = json.dumps({"x": {"dtype": "F32", "shape": [1], "data_offsets": [0, 4]}}).encode()
            file.write_bytes(len(header).to_bytes(8, "little") + header + bytes(4))
            self.assertTrue(artifact(file)["basic_header_valid"])
            file.write_bytes(len(header).to_bytes(8, "little") + header)
            self.assertFalse(artifact(file)["basic_header_valid"])

    def test_static_route_detection_does_not_import_service(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "main.py"
            path.write_text(
                'raise RuntimeError("must not execute")\n@app.get("/health")\ndef health(): pass\n@app.get("/health")\ndef health(): pass\n',
                encoding="utf-8",
            )
            result = routes(path)
            self.assertEqual(result["duplicate_routes"], {"GET /health": 2})
            self.assertEqual(len(result["missing_routes"]), 3)
            self.assertFalse(result["learned_fusion_called"])

    def test_majority_baseline_can_look_like_reported_collapse(self):
        result = majority_macro_f1(Counter(neutral=10), Counter(neutral=4, joy=6))
        self.assertAlmostEqual(result["macro_f1"], 0.057142857)
        self.assertEqual(result["accuracy"], 0.4)
        self.assertIsNone(majority_macro_f1(Counter(), Counter(joy=80)))

    def test_aggregate_only_and_duplicate_cross_split_detection(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            example = {
                "id": "private-example",
                "transcript": "private words",
                "emotion": "neutral",
                "valence": 0,
                "arousal": 0.2,
                "speaker": "speaker-private",
                "dataset": "fixture",
            }
            for split in ("train", "val"):
                (directory / f"{split}.jsonl").write_text(json.dumps(example) + "\n", encoding="utf-8")
            (directory / "test.jsonl").write_text(
                json.dumps({**example, "emotion": "unlisted"}) + "\n", encoding="utf-8"
            )
            result = dataset_audit(directory)
            self.assertEqual(result["cross_split_id_overlap"]["train/val"], 1)
            self.assertEqual(result["cross_split_speaker_overlap"]["train/val"], 1)
            self.assertEqual(result["issues"]["malformed_test"], 1)
            self.assertNotIn("private", json.dumps(result))


if __name__ == "__main__":
    unittest.main()
