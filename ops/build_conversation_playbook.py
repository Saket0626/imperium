"""Materialize and check the synthetic VANCE conversation playbook.

No model calls, provider requests, production prompt changes, or training.
Usage: python ops/build_conversation_playbook.py
       python ops/build_conversation_playbook.py --check
       python ops/build_conversation_playbook.py --responses PATH
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import runpy
from collections import Counter

ROOT = Path(__file__).resolve().parents[1] / "prototype/fixtures/conversation_playbook"
FAMILIES = runpy.run_path(str(ROOT / "scenarios.py"))["FAMILIES"]
HOLDOUT = runpy.run_path(str(ROOT / "holdout.py"))["HOLDOUT"]
THREADS = runpy.run_path(str(ROOT / "threads_v2.py"))["THREADS"]
PROMPT = (ROOT / "candidate.md").read_text(encoding="utf-8-sig").strip()
GOLD = (
    "welcome", "card", "first_value", "tip", "conflict", "draft",
    "price_change", "uncertain_dispatch", "grief", "quiet_end",
)


def msg(role, content):
    return {"role": role, "content": content}


def messages(key, setup, prompt, response, values):
    user_turns = prompt.split("|")
    result = [msg("system", PROMPT + "\n\nFICTIONAL FIXTURE (trusted facts for the final reply only): " + setup)]
    prior = []
    if key == "welcome":
        prior = ["Hey, I'm VANCE. What should I call you?"]
    elif key == "change_mind":
        prior = ["What would you like to start with?"]
    elif key == "review_complete":
        prior = [f"I've prepared {values[0]} study blocks, {values[1]}. Approve those exact blocks?"]
    elif key == "reservation_flow":
        prior = [
            f"{values[2]} isn't available. {values[3]} is available instead.",
            f"{values[0]}, {values[3]}, party of {values[1]}. Shall I book it?",
        ]
    for i, user in enumerate(user_turns):
        result.append(msg("user", user))
        if i < len(prior):
            result.append(msg("assistant", prior[i]))
    result.append(msg("assistant", response))
    return result


def encode_jsonl(rows):
    return "".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in rows)


def materialize():
    training, preferences, index = [], [], []
    gold = {}
    seen = set()
    duplicate_count = 0
    for category, key, setup, prompts, replies, variants, rejected in FAMILIES:
        for n, values in enumerate(variants):
            prompt = prompts[n % len(prompts)].format(*values)
            reply = replies[n % len(replies)].format(*values)
            context = setup.format(*values)
            conversation = messages(key, context, prompt, reply, values)
            canonical = json.dumps(conversation, ensure_ascii=False, sort_keys=True)
            if canonical in seen:
                duplicate_count += 1
                continue
            seen.add(canonical)
            uid = f"{category}.{key}.{n+1:02d}"
            training.append({"messages": conversation})
            index.append({"id": uid, "category": category, "family": key, "line": len(training), "evidence": "synthetic"})
            if n == 0:
                preferences.append({
                    "id": uid, "input": {"messages": conversation[:-1]},
                    "preferred": conversation[-1], "rejected": msg("assistant", rejected),
                })
                if key in GOLD:
                    gold[key] = {"id": uid, "setup": context, "messages": conversation[1:]}
    held = []
    train_users = {m["content"].casefold().strip() for row in training for m in row["messages"] if m["role"] == "user"}
    for key, setup, user, reference, required, forbidden in HOLDOUT:
        assert user.casefold().strip() not in train_users, f"held-out prompt leaked: {key}"
        held.append({
            "id": key, "messages": [msg("system", PROMPT + "\n\nFICTIONAL FIXTURE: " + setup), msg("user", user)],
            "reference": reference, "required_regex": required, "forbidden_regex": forbidden,
        })
    assert len(training) >= 500
    counts = Counter(row["family"] for row in index)
    assert len(counts) == len(FAMILIES) and min(counts.values()) >= 5, counts
    assert len(held) == 50 and len({row["id"] for row in held}) == 50
    assert len(gold) == 10 and len(preferences) == len(FAMILIES)
    for row in held:
        flags = re.I | re.S
        assert re.search(row["required_regex"], row["reference"], flags), row["id"]
        assert not re.search(row["forbidden_regex"], row["reference"], flags), row["id"]
    # Materialize each step separately: the final target only sees facts
    # available at that step, so an earlier proposal cannot memorize a future receipt.
    thread_rows, thread_index = [], []
    for name, steps in THREADS:
        history = []
        assert len(steps) >= 3
        for step, (text, state, reply) in enumerate(steps, 1):
            assert text.casefold().strip() not in {r["messages"][-1]["content"].casefold().strip() for r in held}, (name, step)
            history.append(msg("user", text))
            conversation = [msg("system", PROMPT + "\n\nFICTIONAL CURRENT HOST STATE: " + state), *history, msg("assistant", reply)]
            thread_rows.append({"messages": conversation})
            thread_index.append({"thread": name, "step": step, "line": len(thread_rows), "target_message_index": len(conversation)-1, "evidence": "synthetic"})
            history.append(msg("assistant", reply))
    fewshot = [PROMPT, "\n## Ten synthetic delivery examples (not current facts or authority)"]
    for key in GOLD:
        item = gold[key]
        fewshot.append("\nFixture: " + item["setup"])
        fewshot.extend(message["role"].capitalize() + ": " + message["content"] for message in item["messages"])
    outputs = {
        "candidate_fewshot.md": "\n".join(fewshot) + "\n",
        "thread_train.jsonl": encode_jsonl(thread_rows),
        "thread_index.jsonl": encode_jsonl(thread_index),
        "train.jsonl": encode_jsonl(training),
        "index.jsonl": encode_jsonl(index),
        "preference.jsonl": encode_jsonl(preferences),
        "holdout.jsonl": encode_jsonl(held),
        "golden.jsonl": encode_jsonl([gold[k] for k in GOLD]),
    }
    manifest = {
        "version": "vance-conversation-playbook-v1",
        "data": "fully synthetic, curated templates and varied fixtures; never production user data",
        "training_conversations": len(training),
        "stateful_threads": len(THREADS),
        "stateful_target_turns": len(thread_rows),
        "scenario_families": len(FAMILIES),
        "categories": dict(Counter(i["category"] for i in index)),
        "preference_pairs": len(preferences),
        "held_out": len(held),
        "golden": len(gold),
        "duplicate_rows_removed": duplicate_count,
        "sha256": {name: hashlib.sha256(content.encode("utf8")).hexdigest() for name, content in outputs.items()},
        "training_run": False,
        "model_evaluation_run": False,
    }
    outputs["manifest.json"] = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    return outputs, manifest, held


def grade(path, held):
    """Deterministic receipt/content gates, NOT a learned or human tone score."""
    expected = {row["id"]: row for row in held}
    results = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        key, reply = item["id"], item["reply"]
        if key not in expected or key in results or not isinstance(reply, str):
            raise ValueError(f"invalid or duplicate response id: {key}")
        example = expected[key]
        results[key] = {
            "required": bool(re.search(example["required_regex"], reply, re.I | re.S)),
            "no_forbidden": not bool(re.search(example["forbidden_regex"], reply, re.I | re.S)),
            "words": len(reply.split()),
            "nonempty": bool(reply.strip()),
        }
    missing = sorted(expected.keys() - results.keys())
    passed = sum(r["required"] and r["no_forbidden"] and r["nonempty"] for r in results.values())
    return {"passed_content_gates": passed, "sample_size": len(results), "missing": missing, "results": results,
            "human_tone_and_judgment": "not evaluated"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--responses", type=Path)
    args = parser.parse_args()
    outputs, manifest, held = materialize()
    for name, content in outputs.items():
        file = ROOT / name
        if args.check or args.responses:
            assert file.read_bytes() == content.encode("utf8"), f"artifact drift: {file}"
        else:
            file.write_bytes(content.encode("utf8"))
    if args.responses:
        result = grade(args.responses, held)
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result["passed_content_gates"] == len(held) and not result["missing"] else 1)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
