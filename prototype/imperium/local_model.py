"""Prediction transport for one local fixture completion.

The host, path, model alias, and system instruction are fixed. There is no
configurable URL, redirect following, proxy, retry, or cloud fallback. The
session key is a locally generated 64-digit hex token, not a provider key.

The returned content is data. This module does not parse it into an action,
call the broker, or decide that a source grant is current. The socket timeout
bounds individual socket operations. It is not a total operating-system deadline.
"""

from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import math
import secrets
import socket
import time


MODEL_ALIAS = "imperium-fixture-qwen3-4b"
SYSTEM_INSTRUCTION = "Return JSON data only."
SELECTOR_SCHEMA = {'oneOf': [
    {'type':'object','properties':{'tool':{'const':'none'},
      'reply':{'type':'string','minLength':1,'maxLength':2048}},
     'required':['tool','reply'],'additionalProperties':False},
    {'type':'object','properties':{'tool':{'enum':['capabilities','context.reviewed','day.reviewed','profile.read']},
      'arguments':{'type':'object','properties':{},'additionalProperties':False}},
     'required':['tool','arguments'],'additionalProperties':False}
]}
HOST = "127.0.0.1"
PATH = "/v1/chat/completions"
TIMEOUT_SECONDS = 5
BODY_CAP = 65536
PROMPT_CAP = 8192
CONTENT_CAP = 8192
DEFAULT_MAX_TOKENS = 128
MAX_TOKENS = 512
_MAX_JSON_DEPTH = 8


class ModelError(Exception):
    """Bounded reason. The message never includes a prompt, key, or response."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class FixtureCompletion:
    content: str
    elapsed_seconds: float


def new_session_key():
    """Return a new local request token. This is not a provider credential."""
    return secrets.token_hex(32)


def complete_fixture(port, session_key, prompt, max_tokens=DEFAULT_MAX_TOKENS,
                     timeout_seconds=TIMEOUT_SECONDS, selector=False):
    """POST one non-streaming completion to the loopback fixture server."""
    _port(port)
    _session_key(session_key)
    text = _prompt(prompt)
    limit = _max_tokens(max_tokens)
    if type(selector) is not bool:
        raise ModelError("selector-mode")
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 30:
        raise ModelError("timeout-budget")
    payload = {
        "model": MODEL_ALIAS,
        "stream": False,
        "temperature": 0,
        "max_tokens": limit,
        "messages": [
            {"role": "system", "content": SYSTEM_INSTRUCTION},
            {"role": "user", "content": text},
        ],
    }
    if selector:
        # Host-owned grammar only; no model tool_calls, remote refs or new tools.
        # The application still independently validates every returned selection.
        payload['response_format'] = {'type':'json_object','schema':SELECTOR_SCHEMA}
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    started = time.monotonic()
    conn = http.client.HTTPConnection(HOST, port, timeout=timeout_seconds)
    try:
        try:
            conn.request(
                "POST",
                PATH,
                body=body,
                headers={
                    "Host": HOST + ":" + str(port),
                    "Authorization": "Bearer " + session_key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                    "Content-Length": str(len(body)),
                },
            )
            response = conn.getresponse()
        except (socket.timeout, TimeoutError):
            raise ModelError("timeout") from None
        except (ConnectionError, http.client.RemoteDisconnected):
            raise ModelError("disconnect") from None
        except http.client.HTTPException:
            raise ModelError("truncated") from None
        if 300 <= response.status < 400:
            raise ModelError("redirect")
        if response.status != 200:
            raise ModelError("status")
        raw = _read_body(response)
    finally:
        conn.close()
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ModelError("invalid-utf8") from None
    value = _parse_json(decoded)
    content = _completion(value)
    return FixtureCompletion(content=content, elapsed_seconds=time.monotonic() - started)


def _port(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ModelError("port")


def _session_key(session_key):
    if type(session_key) is not str or len(session_key) != 64:
        raise ModelError("session-key")
    for character in session_key:
        if character not in "0123456789abcdef":
            raise ModelError("session-key")


def _prompt(prompt):
    if type(prompt) is not str:
        raise ModelError("prompt")
    try:
        raw = prompt.encode("utf-8")
    except UnicodeEncodeError:
        raise ModelError("prompt") from None
    if not 1 <= len(raw) <= PROMPT_CAP:
        raise ModelError("prompt")
    return prompt


def _max_tokens(max_tokens):
    if type(max_tokens) is not int or not 1 <= max_tokens <= MAX_TOKENS:
        raise ModelError("max-tokens")
    return max_tokens


def _read_body(response):
    lengths = response.headers.get_all("Content-Length") or []
    encodings = response.headers.get_all("Transfer-Encoding") or []
    # http.client correctly decodes chunked bodies. A separate Content-Length
    # must never limit that decoded stream and admit an apparently valid prefix.
    # Our bounded profile rejects ambiguous framing instead of choosing a field.
    if len(lengths) > 1 or len(encodings) > 1 or (lengths and encodings):
        raise ModelError("malformed")
    if encodings and encodings[0].strip().lower() != "chunked":
        raise ModelError("malformed")
    declared = _declared_length(lengths[0] if lengths else None)
    try:
        if declared is None:
            chunks = []
            remaining = BODY_CAP + 1
            while remaining > 0:
                block = response.read(remaining)
                if not block:
                    break
                chunks.append(block)
                remaining -= len(block)
            raw = b"".join(chunks)
            if len(raw) > BODY_CAP:
                raise ModelError("oversize")
            return raw
        raw = response.read(declared)
    except http.client.IncompleteRead:
        raise ModelError("truncated") from None
    except (socket.timeout, TimeoutError):
        raise ModelError("timeout") from None
    except (ConnectionError, http.client.RemoteDisconnected):
        raise ModelError("disconnect") from None
    except http.client.HTTPException:
        raise ModelError("truncated") from None
    if declared is not None and len(raw) != declared:
        raise ModelError("truncated")
    return raw


def _declared_length(header):
    if header is None:
        return None
    if header.isascii() is False or header.isdigit() is False:
        raise ModelError("malformed")
    if len(header) > 1 and header.startswith("0"):
        raise ModelError("malformed")
    if len(header) > len(str(BODY_CAP)):
        raise ModelError("oversize")
    size = int(header)
    if size > BODY_CAP:
        raise ModelError("oversize")
    return size


def _parse_json(text):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ModelError("duplicate")
            obj[key] = value
        return obj

    def reject_constant(_name):
        raise ModelError("nonfinite")

    try:
        value = json.loads(text, object_pairs_hook=pairs, parse_constant=reject_constant)
    except ModelError:
        raise
    except RecursionError:
        raise ModelError("recursion") from None
    except (json.JSONDecodeError, ValueError, TypeError):
        raise ModelError("malformed") from None
    if type(value) is not dict:
        raise ModelError("malformed")
    _reject_shape(value, 0)
    return value


def _reject_shape(value, depth):
    if depth > _MAX_JSON_DEPTH:
        raise ModelError("recursion")
    if type(value) is float and not math.isfinite(value):
        raise ModelError("nonfinite")
    if type(value) is dict:
        for item in value.values():
            _reject_shape(item, depth + 1)
    elif type(value) is list:
        for item in value:
            _reject_shape(item, depth + 1)


def _completion(value):
    if value.get("model") != MODEL_ALIAS:
        raise ModelError("model")
    choices = value.get("choices")
    if type(choices) is not list or len(choices) != 1 or type(choices[0]) is not dict:
        raise ModelError("choice")
    choice = choices[0]
    if choice.get("finish_reason") != "stop":
        raise ModelError("finish")
    message = choice.get("message")
    if type(message) is not dict:
        raise ModelError("role")
    if message.get("role") != "assistant":
        raise ModelError("role")
    if _call_present(message.get("tool_calls")) or _call_present(message.get("function_call")):
        raise ModelError("tool-call")
    if _call_present(choice.get("tool_calls")) or _call_present(choice.get("function_call")):
        raise ModelError("tool-call")
    content = message.get("content")
    if type(content) is not str:
        raise ModelError("content")
    if content == "":
        raise ModelError("empty")
    try:
        size = len(content.encode("utf-8"))
    except UnicodeEncodeError:
        raise ModelError("invalid-utf8") from None
    if size > CONTENT_CAP:
        raise ModelError("content")
    return content


def _call_present(value):
    if value is None:
        return False
    if type(value) in {list, dict, str}:
        return len(value) > 0
    return True
