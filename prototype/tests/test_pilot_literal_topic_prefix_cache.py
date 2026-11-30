"""Runtime wire must be the exact proven topic-only candidate, not a new draft strategy."""

import unittest
from unittest.mock import patch

from imperium.pilot import literal_composition, reasoning
from imperium.pilot.local_voice import _studio_reasoner
from test_pilot_literal_composition import LEE, LEE_DRAFT, SAM, SAM_BODY, request_context
from test_pilot_reasoning import Response

import benchmark_chat_compose_prefix as benchmark


CONFIG = {
    "endpoint": "http://127.0.0.1:1/v1/chat/completions",
    "model": "vance-local",
    "max_tokens": 384,
    "local_runtime": {
        "model_sha256": literal_composition.MODEL_SHA256,
        "context_size": 4096,
        "vulkan": {"device": "Vulkan0"},
    },
}
HISTORY = [
    {"role": "user", "content": "Use Cedar Finch for the paper archive."},
    {"role": "assistant", "content": "Cedar Finch it is."},
]
MIRA = "Draft an email to Mira about tomorrow's orchestra rehearsal. Just compose the wording; don't send it."
MIRA_BODY = "How's tomorrow's orchestra rehearsal going?"


class LiteralTopicPrefixCacheTests(unittest.TestCase):
    def model(self, config=CONFIG, *, offline=False, crew=None, local=True):
        model = _studio_reasoner(
            config, "fixture-key", None, owner_local_review=local, owner_offline=offline, crew_timezone=crew
        )
        self.addCleanup(model.close)
        return model

    def observe(self, model, context, reply):
        metrics = {}
        with patch.object(
            reasoning, "_stream_local", return_value=Response({"reply": reply, "action": None})
        ) as stream:
            result, _ = model.respond(**context, metrics=metrics)
        self.assertEqual(stream.call_count, 1)
        return stream.call_args.args[1], result, metrics

    def test_actual_runtime_wire_identical_to_two_matched_native_topic_candidates(self):
        baseline, candidate = self.model(), self.model()
        baseline._literal_topic_prefix_cache = False
        self.assertTrue(candidate._literal_topic_prefix_cache)
        for text, reply in ((SAM, SAM_BODY), (MIRA, MIRA_BODY)):
            context = request_context(text, history=HISTORY)
            old, old_reply, _ = self.observe(baseline, context, reply)
            new, new_reply, metrics = self.observe(candidate, context, reply)
            self.assertEqual(new, benchmark.prefix_payload(old))
            self.assertEqual(new_reply, old_reply)
            self.assertEqual(metrics["literal_topic_prefix_cache"], "native-neutral-v1")
            self.assertEqual(new["response_format"]["json_schema"]["schema"], reasoning._plan_schema({}))
            self.assertEqual(len(new["messages"]), 2)
            self.assertNotIn("Cedar Finch", str(new))

    def test_opening_fact_draft_and_unvalidated_response_do_not_gain_new_authority(self):
        baseline, candidate = self.model(), self.model()
        baseline._literal_topic_prefix_cache = False
        # Isolate the original prefix-only comparison from the independently
        # measured factual-body lane. Its admission and wire have separate tests.
        baseline._literal_fact_body = candidate._literal_fact_body = False
        for context, reply in (
            (request_context(SAM), SAM_BODY),
            (request_context(LEE, history=HISTORY), LEE_DRAFT),
        ):
            old, old_reply, _ = self.observe(baseline, context, reply)
            new, new_reply, metrics = self.observe(candidate, context, reply)
            self.assertEqual(new, old)
            self.assertEqual(new_reply, old_reply)
            self.assertNotIn("literal_topic_prefix_cache", metrics)
        _, bad, _ = self.observe(
            candidate, request_context(SAM, history=HISTORY), "The workshop is confirmed for 9 AM."
        )
        self.assertEqual(bad["reply"], literal_composition.rejected_reply("friend"))
        self.assertIsNone(bad["action"])

    def test_only_pinned_normal_vulkan_owner_recipe_is_admitted(self):
        self.assertTrue(self.model()._literal_topic_prefix_cache)
        self.assertFalse(self.model(offline=True)._literal_topic_prefix_cache)
        self.assertFalse(self.model(crew="UTC")._literal_topic_prefix_cache)
        self.assertFalse(self.model(local=False)._literal_topic_prefix_cache)
        for config in (
            CONFIG | {"local_runtime": {**CONFIG["local_runtime"], "context_size": 2048}},
            CONFIG
            | {"local_runtime": {"model_sha256": literal_composition.MODEL_SHA256, "context_size": 4096}},
            CONFIG | {"max_tokens": 600},
        ):
            self.assertFalse(self.model(config)._literal_topic_prefix_cache)

    def test_broad_research_arms_explicitly_disable_production_topic_selector(self):
        for arm in ("baseline", "candidate"):
            model = self.model()
            self.assertTrue(model._literal_topic_prefix_cache)
            benchmark.Observer(model, arm)
            self.assertFalse(model._literal_topic_prefix_cache)
            self.assertFalse(model._literal_fact_body)
