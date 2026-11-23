"""Replaceable local inference proof; no owner data, tool executor or provider grant."""

import hashlib
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any

from .contracts import ProviderError
from .reasoning import STARTUP_PROBE_SECONDS, Cancellation, ChatReasoner


TTL = 10
SLOT_WAIT_SECONDS = 15
RETRY_SLOT_WAIT_SECONDS = 75
WAIT_REPLY = "The local model is still starting. This request hasn't started any new work."
STARTUP_PROMPT = "Reply with a brief acknowledgment; propose no action."


def available(reasoner):
    ready = getattr(reasoner, "ready", None)
    try:
        return ready() is True if callable(ready) else ready is None or ready is True
    except Exception:
        return False


def guard(config, key):
    """Only supervised children require a current proof; manual adapters stay explicit."""
    instance = os.environ.get("VANCE_MANAGED_MODEL_INSTANCE")
    if instance is None:
        return None
    path = Path(config["state_directory"]) / "runtime" / "model-ready.json"
    return ManagedReadiness(path, instance, key)


class ManagedReadiness:
    def __init__(self, path, instance, key):
        self.path = path
        self.instance = instance
        self.key_digest = hashlib.sha256(key.encode()).hexdigest() if key else None

    def __call__(self):
        return self.generation() is not None

    def generation(self) -> int | None:
        """Read a fresh proof and return the generation shared by its heartbeats."""
        try:
            if not re.fullmatch(r"[a-f0-9]{32}", self.instance) or not self.key_digest:
                return None
            with self.path.open("rb") as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                return None
            proof = json.loads(raw)
            if type(proof) is not dict:
                return None
            now = time.time()
            generation = proof.get("generation")
            if (
                proof.get("instance") == self.instance
                and proof.get("key_digest") == self.key_digest
                and proof.get("ready") is True
                and type(generation) is int
                and generation > 0
                and type(proof.get("updated_at")) in (int, float)
                and 0 <= now - proof["updated_at"] <= TTL
                and proof.get("expires_at") == proof["updated_at"] + TTL
            ):
                return generation
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            pass
        return None


def startup_capabilities(config):
    from .engine import LOCAL_CAPABILITIES, INTERNAL_READ_CAPABILITIES
    from .config import configured_provider_capabilities
    from .calendar_plan import model_capabilities

    return model_capabilities(
        configured_provider_capabilities(config) | LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES
    )


def synthetic_probe(config, key, cancellation):
    """A validated no-action plan proves one inference, never future task success."""
    reasoning = config["reasoning"]
    reasoner = ChatReasoner(
        reasoning["endpoint"],
        reasoning["model"],
        api_key=key,
        timeout=STARTUP_PROBE_SECONDS,
        max_tokens=128,
        system_message_mode=reasoning.get("system_message_mode", "separate"),
        local_thinking=reasoning.get("local_thinking"),
        _startup_probe=True,
    )
    metrics: dict[str, Any] = {}
    try:
        plan, usage = reasoner.respond(
            history=[{"role": "user", "content": STARTUP_PROMPT}],
            memories=[],
            capabilities=startup_capabilities(config),
            now=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            timezone="UTC",
            cancellation=cancellation,
            metrics=metrics,
        )
        if plan["action"] is not None:
            raise ProviderError("readiness-probe-proposed-action")
        return {
            "latency_ms": metrics.get("elapsed_ms"),
            "prompt_ms": metrics.get("provider_prompt_ms"),
            "generation_ms": metrics.get("provider_output_ms"),
            "prompt_tokens": metrics.get("provider_prompt_tokens"),
            "cached_tokens": metrics.get("provider_cached_tokens"),
            "tokens": usage.get("total_tokens"),
        }
    finally:
        reasoner.close()


class InferenceReadiness:
    """One bounded probe worker. Generation/identity fences reject late old proofs."""

    def __init__(self, probe, *, slot_idle=None, clock=time.monotonic, wall=time.time):
        self.probe, self.clock, self.wall = probe, clock, wall
        self.slot_idle = slot_idle
        self.lock = threading.Lock()
        self.identity = None
        self.needs_idle = False
        self.generation = 0
        self.thread = None
        self.token = Cancellation()
        self.closed = False
        self.last_tick = None
        self.last_wall = None
        self.result = {"ready": False, "state": "waiting-for-transport", "attempts": 0}

    def _invalidate(self, state):
        self.token.cancel()
        self.generation += 1
        self.result = {"ready": False, "state": state, "attempts": 0}

    def _snapshot(self):
        return dict(self.result, generation=self.generation)

    def tick(self, identity, healthy):
        with self.lock:
            now, wall = self.clock(), self.wall()
            resumed = (
                self.last_tick is not None
                and self.last_wall is not None
                and (now - self.last_tick > 15 or wall - self.last_wall > 15)
            )
            self.last_tick, self.last_wall = now, wall
            if self.closed:
                return self._snapshot()
            if (
                identity is not self.identity
                or resumed
                or not healthy
                and self.result["state"] != "waiting-for-transport"
            ):
                self.needs_idle = identity is self.identity and (
                    self.needs_idle or self.result["attempts"] == 1
                )
                self._invalidate("waiting-for-transport")
                self.identity = identity
            if not healthy or identity is None or self.result["ready"] or self.result["state"] == "failed":
                return self._snapshot()
            if self.thread is None or not self.thread.is_alive():
                self.token = Cancellation()
                generation, token = self.generation, self.token
                wait_for_slot = self.needs_idle and self.slot_idle is not None
                self.result["state"] = "waiting-for-model-slot" if wait_for_slot else "checking-inference"
                self.thread = threading.Thread(
                    target=self._run, args=(generation, token, wait_for_slot), daemon=True
                )
                self.thread.start()
            return self._snapshot()

    def _run(self, generation, token, wait_for_slot):
        try:
            if wait_for_slot:
                self._wait_for_slot(token)
            with self.lock:
                if self.closed or generation != self.generation:
                    return
                self.result.update(attempts=1, state="checking-inference")
            token.check()
            result = self.probe(token)
            token.check()
            with self.lock:
                if not self.closed and generation == self.generation:
                    self.result.update(ready=True, state="inference-verified", **result)
        except Exception as error:
            with self.lock:
                if not self.closed and generation == self.generation:
                    code = error.code if isinstance(error, ProviderError) else "readiness-probe-failed"
                    safe_code = (
                        code
                        if type(code) is str and re.fullmatch(r"[a-z0-9-]{1,100}", code)
                        else "readiness-probe-failed"
                    )
                    self.result.update(ready=False, state="failed", error=safe_code)

    def _wait_for_slot(self, token):
        deadline = self.clock() + SLOT_WAIT_SECONDS
        while self.clock() < deadline:
            token.check()
            if self.slot_idle() is True and self.clock() < deadline:
                return
            token.event.wait(max(0, min(0.5, deadline - self.clock())))
        raise ProviderError("readiness-slot-unverified")

    def proof(self, instance, key, snapshot):
        now = self.wall()
        return dict(
            snapshot,
            instance=instance,
            key_digest=hashlib.sha256(key.encode()).hexdigest(),
            updated_at=now,
            expires_at=now + TTL,
        )

    def close(self):
        with self.lock:
            self.closed = True
            self._invalidate("stopped")
