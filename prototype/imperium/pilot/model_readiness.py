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
from .reasoning import Cancellation, ChatReasoner


TTL = 10
WAIT_REPLY = "The local model is still starting. This request hasn't started any new work."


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
    digest = hashlib.sha256((key or "").encode()).hexdigest()

    def ready():
        try:
            if not re.fullmatch(r"[a-f0-9]{32}", instance) or not key:
                return False
            with path.open("rb") as stream:
                raw = stream.read(4097)
            if len(raw) > 4096:
                return False
            proof = json.loads(raw)
            if type(proof) is not dict:
                return False
            now = time.time()
            return (
                proof.get("instance") == instance
                and proof.get("key_digest") == digest
                and proof.get("ready") is True
                and type(proof.get("updated_at")) in (int, float)
                and 0 <= now - proof["updated_at"] <= TTL
                and proof.get("expires_at") == proof["updated_at"] + TTL
            )
        except (OSError, ValueError, KeyError, TypeError):
            return False

    return ready


def synthetic_probe(config, key, cancellation):
    """A validated no-action plan proves one inference, never future task success."""
    from .engine import LOCAL_CAPABILITIES, INTERNAL_READ_CAPABILITIES
    from .google import CAPABILITIES
    from .calendar_plan import model_capabilities

    reasoning = config["reasoning"]
    reasoner = ChatReasoner(
        reasoning["endpoint"],
        reasoning["model"],
        api_key=key,
        timeout=60,
        max_tokens=128,
        system_message_mode=reasoning.get("system_message_mode", "separate"),
        local_thinking=reasoning.get("local_thinking"),
    )
    metrics: dict[str, Any] = {}
    try:
        plan, usage = reasoner.respond(
            history=[{"role": "user", "content": "Reply with a brief acknowledgment; propose no action."}],
            memories=[],
            capabilities=model_capabilities(CAPABILITIES | LOCAL_CAPABILITIES | INTERNAL_READ_CAPABILITIES),
            now=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            timezone="UTC",
            cancellation=cancellation,
            metrics=metrics,
        )
        if plan["action"] is not None:
            raise ProviderError("readiness-probe-proposed-action")
        return {"latency_ms": metrics.get("elapsed_ms"), "tokens": usage.get("total_tokens")}
    finally:
        reasoner.close()


class InferenceReadiness:
    """One bounded probe worker. Generation/identity fences reject late old proofs."""

    def __init__(self, probe, *, clock=time.monotonic, wall=time.time):
        self.probe, self.clock, self.wall = probe, clock, wall
        self.lock = threading.Lock()
        self.identity = None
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
                return dict(self.result)
            if (
                identity is not self.identity
                or resumed
                or not healthy
                and self.result["state"] != "waiting-for-transport"
            ):
                self._invalidate("waiting-for-transport")
                self.identity = identity
            if not healthy or identity is None:
                return dict(self.result)
            if self.result["ready"] or self.result["state"] == "failed":
                return dict(self.result)
            if self.thread is None or not self.thread.is_alive():
                self.token = Cancellation()
                generation, token = self.generation, self.token
                self.result["state"] = "checking-inference"
                self.thread = threading.Thread(target=self._run, args=(generation, token), daemon=True)
                self.thread.start()
            return dict(self.result)

    def _run(self, generation, token):
        for attempt in range(1, 4):
            with self.lock:
                if self.closed or generation != self.generation:
                    return
                self.result["attempts"] = attempt
            try:
                token.check()
                result = self.probe(token)
                token.check()
                with self.lock:
                    if not self.closed and generation == self.generation:
                        if "error" in self.result:
                            self.result["last_error"] = self.result.pop("error")
                        self.result.update(ready=True, state="inference-verified", **result)
                return
            except Exception as error:
                with self.lock:
                    if self.closed or generation != self.generation:
                        return
                    code = error.code if isinstance(error, ProviderError) else "readiness-probe-failed"
                    self.result["error"] = (
                        code
                        if type(code) is str and re.fullmatch(r"[a-z0-9-]{1,100}", code)
                        else "readiness-probe-failed"
                    )
        with self.lock:
            if not self.closed and generation == self.generation:
                self.result.update(ready=False, state="failed")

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
