import hashlib
import json
import unittest

from imperium.conversation_export import ExportFormatError, parse_conversation_export


def conversation():
    def node(parent, role, parts):
        return {"parent": parent, "message": {"author": {"role": role}, "create_time": 1700000001.5,
                                              "content": {"content_type": "text", "parts": parts}}}

    return {"id": "thread", "title": "Local history", "create_time": 1700000000,
            "current_node": "answer", "mapping": {
                "root": {"parent": None, "message": None},
                "prompt": node("root", "user", ["My question", {"asset_pointer": "private-asset"}]),
                "answer": node("prompt", "assistant", ["An answer"]),
                "abandoned": node("prompt", "assistant", ["An abandoned answer"]),
            }}


class ConversationExportTests(unittest.TestCase):
    def parse(self, *rows):
        return parse_conversation_export(json.dumps(rows).encode())

    def test_active_branch_preserves_origin_role_and_time(self):
        thread, = self.parse(conversation())
        self.assertEqual((thread.source_id, thread.title, thread.created_at),
                         ("thread", "Local history", 1700000000))
        self.assertEqual([(m.source_id, m.role, m.created_at, m.text) for m in thread.messages], [
            ("prompt", "user", 1700000001.5, "My question"),
            ("answer", "assistant", 1700000001.5, "An answer"),
        ])

    def test_cycle_missing_parent_and_duplicate_id_are_rejected(self):
        for parent in ("answer", "missing"):
            with self.subTest(parent=parent):
                row = conversation()
                row["mapping"]["prompt"]["parent"] = parent
                with self.assertRaises(ExportFormatError):
                    self.parse(row)
        with self.assertRaises(ExportFormatError):
            self.parse(conversation(), conversation())

    def test_malformed_inputs_are_rejected(self):
        for raw in (b"\xff", b"{", b"{}", b'[{"id":"a","id":"b"}]', b"[NaN]",
                    b"[" * 2000 + b"]" * 2000):
            with self.subTest(raw=raw[:20]), self.assertRaises(ExportFormatError):
                parse_conversation_export(raw)

    def test_oversized_input_is_rejected_before_decoding(self):
        with self.assertRaises(ExportFormatError):
            parse_conversation_export(b" " * (16 * 1024 * 1024 + 1))

    def test_retention_requires_exact_approval_and_exclusion_survives_reopen(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from imperium.broker import Broker, database
        from imperium.conversation_export import (
            ConversationRetentionError, RetainedConversations, reviewed_conversation_bytes,
        )

        thread, = self.parse(conversation())
        digest = hashlib.sha256(reviewed_conversation_bytes(thread)).hexdigest()
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = RetainedConversations(Broker(root / "first"))
            with self.assertRaises(ConversationRetentionError):
                store.retain(thread, reviewed_digest=digest, human_confirmed=False)
            with self.assertRaises(ConversationRetentionError):
                store.retain(thread, reviewed_digest="0" * 64, human_confirmed=True)
            self.assertFalse(store.path.exists())
            self.assertEqual(store.retain(thread, reviewed_digest=digest, human_confirmed=True), "retained")
            reopened = RetainedConversations(Broker(root / "first"))
            self.assertEqual(reopened.retain(thread, reviewed_digest=digest, human_confirmed=True), "already-retained")
            retained = reopened.read("thread")
            self.assertEqual([message["role"] for message in retained["messages"]], ["user", "assistant"])
            self.assertNotIn("private-asset", json.dumps(retained))
            with self.assertRaises(ConversationRetentionError):
                RetainedConversations(Broker(root / "second")).read("thread")
            with self.assertRaises(ConversationRetentionError):
                reopened.exclude("thread", reviewed_digest="0" * 64, human_confirmed=True)
            reopened.exclude("thread", reviewed_digest=digest, human_confirmed=True)
            with database(reopened.path) as db:
                self.assertIsNone(db.execute("SELECT content FROM conversation_history").fetchone()[0])
            with self.assertRaises(ConversationRetentionError):
                reopened.read("thread")
            with self.assertRaises(ConversationRetentionError):
                reopened.retain(thread, reviewed_digest=digest, human_confirmed=True)

    def test_incremental_retention_requires_current_prefix_and_keeps_exclusion(self):
        from dataclasses import replace
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from imperium.broker import Broker
        from imperium.conversation_export import ConversationRetentionError, RetainedConversations

        saved, = self.parse(conversation())
        extra = replace(saved.messages[-1], source_id="new", text="A newer message")
        newer = replace(saved, messages=(*saved.messages, extra))
        changed = replace(newer, messages=(replace(saved.messages[0], text="Changed"), *newer.messages[1:]))
        with TemporaryDirectory() as directory:
            store = RetainedConversations(Broker(Path(directory)))
            _, _, first = store.retention_review(saved)
            self.assertEqual(store.retain(saved, reviewed_digest=first, human_confirmed=True), "retained")
            kind, previous, digest = store.retention_review(newer)
            self.assertEqual((kind, previous), ("extended", first))
            self.assertEqual(store.retention_review(changed)[:2], ("conflict", None))
            with self.assertRaises(ConversationRetentionError):
                store.retain(newer, reviewed_digest=digest, human_confirmed=True)
            self.assertEqual(store.retain(newer, reviewed_digest=digest, previous_digest=previous,
                                          human_confirmed=True), "extended")
            self.assertEqual([m["source_id"] for m in store.read("thread")["messages"]],
                             ["prompt", "answer", "new"])
            with self.assertRaises(ConversationRetentionError):
                store.read("thread", expected_digest=first)
            self.assertEqual(store.retention_review(saved)[:2], ("conflict", None))
            store.exclude("thread", reviewed_digest=digest, human_confirmed=True)
            self.assertEqual(store.retention_review(newer)[:2], ("excluded", None))

    def test_preference_candidates_require_explicit_user_wording(self):
        from imperium.conversation_export import historical_preference_candidate

        self.assertTrue(historical_preference_candidate({"role": "user", "text": "I prefer morning meetings."}))
        self.assertTrue(historical_preference_candidate({"role": "user", "text": "My preference is mornings."}))
        for role, text in (("assistant", "I prefer morning meetings."),
                           ("user", "Do I prefer mornings?"), ("user", "I prefer mornings?"),
                           ("user", "I prefer mornings.\nQuoted material"), ("user", "I prefer " + "x" * 512)):
            with self.subTest(role=role, text=text):
                self.assertFalse(historical_preference_candidate({"role": role, "text": text}))

    def test_retention_refuses_clipped_text(self):
        from imperium.conversation_export import ConversationRetentionError, reviewed_conversation_bytes

        row = conversation()
        row["mapping"]["prompt"]["message"]["content"]["parts"] = ["a" * 2001]
        thread, = self.parse(row)
        with self.assertRaises(ConversationRetentionError):
            reviewed_conversation_bytes(thread)

    def test_imperium_transcript_persists_across_service_restart_and_stays_profile_bound(self):
        from contextlib import closing, contextmanager
        from http.client import HTTPConnection
        from pathlib import Path
        import re
        import select
        import subprocess
        import sys
        from tempfile import TemporaryDirectory

        from imperium.source_release import build_source_release

        fixture = """
import sys
from imperium.local_model import FixtureCompletion
from imperium.web import create_server, service_url
with create_server(sys.argv[1]) as server:
    server.agent.runtime.complete = lambda *args, **kwargs: FixtureCompletion(
        '{"tool":"none","reply":"Synthetic local reply."}', .01)
    print(service_url(server), flush=True)
    server.serve_forever()
"""
        @contextmanager
        def service(state, release, *, synthetic_model=False, theme="dark"):
            if synthetic_model:
                args = [sys.executable, "-B", "-c", fixture, str(state)]
            else:
                args = [str(release / "bundle/start-imperium"), str(state)]
            with subprocess.Popen(args, cwd=release / "payload", stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE) as child:
                try:
                    self.assertTrue(select.select([child.stdout], [], [], 5)[0], "service startup timed out")
                    url = child.stdout.readline().decode().strip()
                    self.assertRegex(url, r"^http://127\.0\.0\.1:[0-9]+/$",
                                     child.stderr.read().decode() if not url and child.poll() is not None else None)
                    origin = url.rstrip("/")
                    port = int(origin.rsplit(":", 1)[1])
                    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as http:
                        http.request("GET", "/")
                        response = http.getresponse()
                        self.assertEqual(response.status, 200)
                        page = response.read().decode()
                        token = re.search(r'name="imperium-session" content="([^"]+)"', page)[1]
                        self.assertIn('id="chat-history"', page)
                        self.assertIn(f'data-chat-theme="{theme}"', page)
                        http.request("GET", "/app.js")
                        response = http.getresponse()
                        self.assertEqual(response.status, 200)
                        self.assertEqual(hashlib.sha256(response.read()).hexdigest(),
                                         built["payload_sha256"]["ui/app.js"])

                    def command(cmd, **fields):
                        with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as http:
                            http.request("POST", "/api", json.dumps(dict(cmd=cmd, **fields)), {
                                "Origin": origin, "Sec-Fetch-Site": "same-origin",
                                "Content-Type": "application/json", "X-Imperium-Session": token,
                            })
                            response = http.getresponse()
                            self.assertEqual(response.status, 200)
                            return json.loads(response.read())

                    yield command
                finally:
                    if child.poll() is None:
                        child.terminate()
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=5)

        def selection(history):
            row, = history["entries"]
            return dict(epoch=history["epoch"], **{
                key: row[key] for key in ("source_id", "digest", "selection_proof")
            })

        unavailable = {"status": "conversation-history-unavailable"}
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            owner, other, release = (root / name for name in ("owner", "other", "release"))
            built = build_source_release(release, root / "config", "https://school.example.test")
            self.assertFalse(built["installation_performed"])
            other_release = root / "other-release"
            other_build = build_source_release(other_release, root / "other-config", "https://school.example.test")
            self.assertEqual(other_build["payload_sha256"]["ui/app.js"], built["payload_sha256"]["ui/app.js"])
            with service(owner, release, synthetic_model=True) as command:
                self.assertEqual(command("chat-appearance-set", theme="light"),
                                 {"status": "saved", "theme": "light"})
                self.assertEqual(command("chat-appearance-set", theme="invalid")["status"], "rejected")
                command("agent-chat", text="First retained turn")
                turn = command("agent-chat", text="Second retained turn")
                token = turn["save_token"]
                self.assertEqual(command("agent-chat-save-preview", token=token)["status"], "chat-save-preview")
                self.assertEqual(command("agent-chat-save", token=token, human_confirmed=True)["save_kind"], "retained")
                old = selection(command("conversation-history-list"))
            with service(owner, release, theme="light") as command:
                self.assertEqual(command("conversation-history-transcript", **old), unavailable)
                history = command("conversation-history-search", query="second retained turn")
                current = selection(history)
                self.assertEqual({k:v for k,v in old.items() if k != "selection_proof"},
                                 {k:v for k,v in current.items() if k != "selection_proof"})
                match, = history["entries"]
                self.assertEqual(match["matching_index"], 2)
                message = command("conversation-history-review", **current, index=match["matching_index"])
                self.assertEqual(message["message"]["text"], "Second retained turn")
                transcript = command("conversation-history-transcript", **current)
                self.assertEqual([(row["role"], row["text"]) for row in transcript["messages"]], [
                    ("user", "First retained turn"), ("assistant", "Synthetic local reply."),
                    ("user", "Second retained turn"), ("assistant", "Synthetic local reply."),
                ])
                with service(other, other_release) as other_command:
                    self.assertEqual(other_command("conversation-history-search", query="retained turn")["entries"], [])
                    self.assertEqual(other_command("conversation-history-transcript", **current), unavailable)
                self.assertEqual(command("conversation-history-exclude", **current, human_confirmed=True),
                                 {"status": "conversation-excluded"})
            with service(owner, release, theme="light") as command:
                self.assertEqual(command("conversation-history-list")["entries"], [])
                self.assertEqual(command("conversation-history-transcript", **current), unavailable)

    def test_local_preview_returns_only_metadata_to_bound_session(self):
        from contextlib import closing
        from http.client import HTTPConnection
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from threading import Thread
        from unittest.mock import patch

        from imperium.web import create_server

        with TemporaryDirectory() as directory:
            with create_server(Path(directory)) as server:
                worker = Thread(target=server.serve_forever)
                worker.start()
                try:
                    origin = f"http://127.0.0.1:{server.bound_port}"

                    def request(raw, token, target="/api/conversation-preview", **headers):
                        with closing(HTTPConnection("127.0.0.1", server.bound_port)) as http:
                            http.request("POST", target, raw, {
                                "Origin": origin, "Sec-Fetch-Site": "same-origin",
                                "Content-Type": "application/json", "X-Imperium-Session": token, **headers,
                            })
                            response = http.getresponse()
                            return response.status, json.loads(response.read())

                    raw = json.dumps([conversation()]).encode()
                    with patch("imperium.web.parse_conversation_export", side_effect=AssertionError("unauthorized parse")):
                        self.assertEqual(request(raw, "wrong")[0], 403)
                    self.assertEqual(request(raw, server.token), (200, {
                        "status": "conversation-preview", "digest": hashlib.sha256(raw).hexdigest(),
                        "count": 1, "conversations": [
                            {"title": "Local history", "created_at": 1700000000, "message_count": 2},
                        ],
                    }))
                    self.assertEqual(request(b"{", server.token),
                                     (400, {"status": "refused", "reason": "conversation-format"}))
                    selection = {"X-Imperium-Conversation-Index": "0",
                                 "X-Imperium-Conversation-Digest": hashlib.sha256(raw).hexdigest()}
                    code, result = request(raw, server.token, **selection)
                    self.assertEqual((code, result["status"], result["message_count"]), (200, "conversation-review", 2))
                    self.assertEqual([message["role"] for message in result["messages"]], ["user", "assistant"])
                    self.assertEqual(request(raw + b" ", server.token, **selection),
                                     (400, {"status": "refused", "reason": "conversation-selection"}))
                    from imperium.conversation_export import RetainedConversations
                    self.assertEqual(request(raw, server.token, **selection, **{
                        "X-Imperium-Conversation-Save": "0" * 64,
                    })[0], 409)
                    store = RetainedConversations(server.broker)
                    self.assertFalse(store.path.exists())
                    self.check_renderer_preview(origin, server.token, raw, save=True)
                    self.assertEqual(store.read("thread")["messages"][0]["text"], "My question")
                    self.assertEqual(request(raw, server.token, **selection, **{
                        "X-Imperium-Conversation-Save": result["save_proof"],
                    })[0], 409)

                    row = conversation()
                    for i in range(50):
                        node = f"extra-{i}"
                        row["mapping"][node] = {
                            **row["mapping"]["answer"], "parent": row["current_node"],
                            "message": {**row["mapping"]["answer"]["message"], "content": {
                                "content_type": "text", "parts": [f"Page item {i:02}"],
                            }},
                        }
                        row["current_node"] = node
                    extended = json.dumps([row]).encode()
                    selection["X-Imperium-Conversation-Digest"] = hashlib.sha256(extended).hexdigest()
                    self.assertEqual(request(extended, server.token, **selection, **{
                        "X-Imperium-Conversation-Offset": "51",
                    })[0], 400)
                    self.assertEqual(request(extended, server.token, **selection, **{
                        "X-Imperium-Conversation-Offset": "100",
                    })[0], 400)
                    self.check_renderer_preview(origin, server.token, extended, paginated=True)
                    def command(cmd, **fields):
                        return request(json.dumps(dict(cmd=cmd, **fields)).encode(), server.token, target="/api")[1]
                    self.assertEqual(command("conversation-history-search", query=" " * 3),
                                     {"status": "conversation-history-unavailable"})
                    self.assertEqual(command("conversation-history-search", query="private-asset")["entries"], [])
                    body_match, = command("conversation-history-search", query="AN ANSWER")["entries"]
                    self.assertEqual(body_match["matching_index"], 1)
                    self.assertNotIn("An answer", json.dumps(body_match))
                    title_match, = command("conversation-history-search", query="LOCAL HISTORY")["entries"]
                    self.assertIsNone(title_match["matching_index"])
                    history = command("conversation-history-list")
                    entry, = history["entries"]
                    exclusion = {key: entry[key] for key in ("source_id", "digest", "selection_proof")}
                    exclusion["epoch"] = history["epoch"]
                    transcript = command("conversation-history-transcript", **exclusion)
                    self.assertEqual(transcript["status"], "conversation-history-transcript")
                    self.assertEqual([(row["role"], row["text"]) for row in transcript["messages"]],
                                     [("user", "My question"), ("assistant", "An answer")])
                    wrong_proof = {**exclusion, "selection_proof": "0" * 64}
                    self.assertEqual(command("conversation-history-transcript", **wrong_proof),
                                     {"status": "conversation-history-unavailable"})
                    excerpt = command("conversation-history-review", **exclusion, index=1)
                    self.assertEqual(excerpt["message"]["text"], "An answer")
                    self.assertEqual(excerpt["message"]["source_id"], "answer")
                    self.assertEqual(command("conversation-history-review", **exclusion, index=2),
                                     {"status": "conversation-history-unavailable"})
                    from imperium.local_model import FixtureCompletion
                    approved = dict(exclusion, index=1, human_confirmed=True,
                                    message_proof=excerpt["message_proof"], question="What was said?")
                    unavailable = {"status": "conversation-history-unavailable"}
                    completion = FixtureCompletion('{"answer":"It was answered.","quote":"An answer"}', 0.1)
                    with patch.object(server.runtime, "complete", return_value=completion) as model:
                        self.assertEqual(command("conversation-history-answer", **dict(approved, index=0)), unavailable)
                        self.assertEqual(command("conversation-history-answer", **dict(approved, human_confirmed=False)), unavailable)
                        model.assert_not_called()
                        self.assertEqual(command("conversation-history-answer", **approved), {
                            "status": "historical-message-answer", "source_id": "thread", "index": 1,
                            "answer": "It was answered.", "quote": "An answer",
                        })
                        prompt, = model.call_args.args
                        self.assertEqual(json.loads(prompt.split("\n", 1)[1]), {
                            "question": "What was said?", "source": "An answer",
                        })
                    with patch.object(server.runtime, "complete",
                                      return_value=FixtureCompletion('{"answer":"Wrong","quote":"My question"}', 0.1)):
                        self.assertEqual(command("conversation-history-answer", **approved), unavailable)
                    reviewed_selection = exclusion.copy()
                    self.assertEqual(command("conversation-history-exclude", **exclusion, human_confirmed=False),
                                     {"status": "conversation-history-unavailable"})
                    exclusion["selection_proof"] = "0" * 64
                    self.assertEqual(command("conversation-history-exclude", **exclusion, human_confirmed=True),
                                     {"status": "conversation-history-unavailable"})
                    with patch.object(server.runtime, "complete", return_value=completion):
                        self.check_renderer_preview(origin, server.token, raw, answer=True)

                    # Keep the approved digest in the row while altering its bytes.
                    # The reread must recompute the digest before publishing.
                    import sqlite3
                    from contextlib import closing

                    def replace_saved_bytes(transform):
                        with closing(sqlite3.connect(store.path)) as db, db:
                            content, = db.execute(
                                "SELECT content FROM conversation_history WHERE source_id=?", ("thread",)
                            ).fetchone()
                            db.execute("UPDATE conversation_history SET content=? WHERE source_id=?",
                                       (transform(content), "thread"))

                    def change_during_answer(prompt):
                        replace_saved_bytes(lambda data: data.replace(b"An answer", b"Changed answer"))
                        return completion

                    try:
                        with patch.object(server.runtime, "complete", side_effect=change_during_answer):
                            self.assertEqual(command("conversation-history-answer", **approved), unavailable)
                    finally:
                        replace_saved_bytes(lambda data: data.replace(b"Changed answer", b"An answer"))

                    def exclude_during_answer(prompt):
                        self.check_renderer_preview(origin, server.token, raw, exclude=True)
                        return completion

                    with patch.object(server.runtime, "complete", side_effect=exclude_during_answer):
                        self.assertEqual(command("conversation-history-answer", **approved), unavailable)
                    with patch.object(server.runtime, "complete") as model:
                        self.assertEqual(command("conversation-history-answer", **approved), unavailable)
                        model.assert_not_called()
                    self.assertEqual(command("conversation-history-review", **reviewed_selection, index=0),
                                     {"status": "conversation-history-unavailable"})
                    from imperium.conversation_export import ConversationRetentionError
                    with self.assertRaises(ConversationRetentionError):
                        RetainedConversations(server.broker).read("thread")

                    appended = conversation()
                    appended["id"] = "updated-thread"
                    self.check_renderer_preview(origin, server.token, json.dumps([appended]).encode(), save=True)
                    message = appended["mapping"]["answer"]["message"]
                    appended["mapping"]["new"] = {
                        "parent": "answer", "message": {**message, "author": {"role": "user"}, "content": {
                            "content_type": "text", "parts": ["I prefer morning meetings."],
                        }},
                    }
                    appended["current_node"] = "new"
                    updated_raw = json.dumps([appended]).encode()
                    import uuid
                    from imperium.reviewed_obligations import ReviewedObligations
                    from tests.test_local_work_exclusion import HUMAN, T

                    server.agent.clock = lambda: T(9)
                    quote = "Synthetic reviewed work due at noon."
                    server.broker.grant("course", "source-fixture")
                    server.broker.register_source("fixture:history-window", quote.encode(), "v1", "course")
                    source = server.broker.source_snapshot("fixture:history-window")
                    citation = dict(source_id=source.source_id, revision=source.revision, sha256=source.sha256,
                                    grant_generation=source.generation, start=0, end=len(source.content),
                                    offset_basis="utf8-bytes")
                    reviewed = dict(HUMAN, title="Synthetic reviewed work", earliest="2030-12-03T09:00:00Z",
                                    deadline="2030-12-03T13:00:00Z", minutes=120)
                    ReviewedObligations(server.broker).admit(str(uuid.uuid4()), citation, quote, reviewed)
                    self.check_renderer_preview(origin, server.token, updated_raw, extend=True)
                    self.assertEqual([m["text"] for m in store.read("updated-thread")["messages"]],
                                     ["My question", "An answer", "I prefer morning meetings."])

                    history = command("conversation-history-list")
                    entry, = history["entries"]
                    selected = {key: entry[key] for key in ("source_id", "digest", "selection_proof")}
                    selected["epoch"] = history["epoch"]
                    review = command("conversation-history-review", **selected, index=2)
                    self.assertTrue(review["preference_candidate"])
                    reaffirm = "conversation-history-reaffirm-preference"
                    approval = {**selected, "index": 2, "message_proof": review["message_proof"],
                                "human_confirmed": True}
                    self.assertEqual(command(reaffirm, **{**approval, "human_confirmed": False})["status"],
                                     "conversation-history-unavailable")
                    self.assertEqual(command(reaffirm, **{**approval, "index": 1})["status"],
                                     "conversation-history-unavailable")
                    self.assertEqual(command(reaffirm, **approval)["status"], "local-memory-already-saved")
                    records = command("local-memory-list")["records"]
                    self.assertEqual([(r["kind"], r["text"]) for r in records],
                                     [("preference", "I prefer morning meetings.")])
                    self.assertFalse(command("conversation-history-review", **selected, index=1)["preference_candidate"])
                    def review_packet(raw):
                        headers = {"X-Imperium-Conversation-Index": "0",
                                   "X-Imperium-Conversation-Digest": hashlib.sha256(raw).hexdigest()}
                        code, packet = request(raw, server.token, **headers)
                        self.assertEqual(code, 200)
                        return headers, packet

                    def save_packet(raw, headers, packet):
                        return request(raw, server.token, **headers, **{
                            "X-Imperium-Conversation-Save": packet["save_proof"],
                        })

                    appended["mapping"]["next"] = {
                        "parent": "new", "message": {**message, "content": {
                            "content_type": "text", "parts": ["First candidate"],
                        }},
                    }
                    appended["current_node"] = "next"
                    first_candidate = json.dumps([appended]).encode()
                    first_headers, first_review = review_packet(first_candidate)
                    appended["mapping"]["next"]["message"]["content"]["parts"] = ["Second candidate"]
                    second_candidate = json.dumps([appended]).encode()
                    second_headers, second_review = review_packet(second_candidate)
                    self.assertEqual(save_packet(second_candidate, second_headers, second_review),
                                     (200, {"status": "extended"}))
                    self.assertEqual(save_packet(first_candidate, first_headers, first_review)[0], 409)
                    self.assertEqual(store.read("updated-thread")["messages"][-1]["text"], "Second candidate")
                    _, conflict = review_packet(first_candidate)
                    self.assertEqual((conflict["save_kind"], conflict["save_proof"]), ("conflict", None))
                    self.assertNotIn("Second candidate", json.dumps(conflict))
                    self.check_renderer_preview(origin, server.token, first_candidate, blocked="conflict")
                    self.assertEqual(command(reaffirm, **approval)["status"], "conversation-history-unavailable")
                    history = command("conversation-history-list")
                    entry, = history["entries"]
                    current = {key: entry[key] for key in ("source_id", "digest", "selection_proof")}
                    current["epoch"] = history["epoch"]
                    review = command("conversation-history-review", **current, index=2)
                    self.assertEqual(command("conversation-history-exclude", **current, human_confirmed=True)["status"],
                                     "conversation-excluded")
                    self.assertEqual(command(reaffirm, **current, index=2, message_proof=review["message_proof"],
                                             human_confirmed=True)["status"], "conversation-history-unavailable")
                    self.assertEqual(command("local-memory-list")["records"], records)
                    memory = command("local-memory-list")
                    plan_selection = {**memory["records"][0], "store_epoch": memory["store_epoch"]}
                    response = command("local-memory-plan", **plan_selection)
                    self.assertEqual(response["status"], "local-memory-plan")
                    self.assertEqual(response["statement"]["records"], records)
                    self.assertFalse(response["allocation_uses_statement"])
                    self.assertFalse(response["model_use"])
                    self.assertEqual(response["effects"], [])
                    self.assertNotIn(records[0]["text"], json.dumps(response["plan"]))
                    saved_windows = command("planning-preference-list")["records"]
                    window, = saved_windows
                    self.assertEqual(window["note_id"], plan_selection["id"])
                    self.assertEqual(window["text"], records[0]["text"])
                    proposal = command("planning-preference-plan", **window)
                    self.assertEqual(proposal["status"], "saved-work-exclusion-plan")
                    self.assertEqual(proposal["proposal"]["work_exclusion"],
                                     {key: window[key] for key in ("start", "end")})
                    self.assertFalse(proposal["proposal"]["allocation_uses_statement"])
                    blocks = proposal["proposal"]["plan"]["data"]["proposal"]["blocks"]
                    self.assertEqual([(block["start"], block["end"]) for block in blocks if block["kind"] == "work"],
                                     [("2030-12-03T09:00:00Z", "2030-12-03T10:00:00Z"),
                                      ("2030-12-03T11:00:00Z", "2030-12-03T12:00:00Z")])
                    correction = "I prefer afternoon meetings."
                    self.check_renderer_preview(origin, server.token, raw, correction=correction)
                    corrected = command("local-memory-list")
                    replacement, = corrected["records"]
                    self.assertNotEqual(replacement["id"], plan_selection["id"])
                    self.assertEqual((replacement["kind"], replacement["text"]), ("preference", correction))
                    corrected_selection = {**replacement, "store_epoch": corrected["store_epoch"]}
                    self.assertEqual(command("local-memory-plan", **corrected_selection)["status"], "local-memory-plan")
                    history_command = "local-memory-preference-history"
                    self.assertEqual(command(history_command, **corrected_selection),
                                     {"status": history_command, "revision_count": 2})
                    for stale in (plan_selection, {**corrected_selection, "selection_proof": "0" * 64}):
                        self.assertEqual(command(history_command, **stale)["status"], "rejected")
                    self.assertEqual(command("local-memory-plan", **plan_selection),
                                     {"status": "rejected", "reason": "local-memory-plan-unavailable-or-changed",
                                      "authority": "text-only"})
                    self.assertEqual(command("planning-preference-list")["records"], [])
                    self.assertEqual(command("planning-preference-plan", **window)["status"], "rejected")
                    self.assertEqual(command("local-memory-forget", **corrected_selection)["status"],
                                     "local-memory-forgotten")
                    self.assertEqual(command(history_command, **corrected_selection)["status"], "rejected")
                    self.assertEqual(command("local-memory-list")["records"], [])
                    self.check_renderer_preview(origin, server.token, raw, blocked="excluded")

                    from imperium.local_model import FixtureCompletion
                    with patch.object(server.agent.runtime, 'complete', return_value=FixtureCompletion(
                            '{"tool":"none","reply":"Local synthetic answer."}', .01)):
                        exchange = command("agent-chat", text="Find this native exchange")
                    self.assertEqual(command("conversation-history-search", query="native exchange")["entries"], [])
                    token = exchange["save_token"]
                    self.assertEqual(command("agent-chat-save", token=token, human_confirmed=False)["status"], "rejected")
                    self.assertEqual(command("agent-chat-save", token=token, human_confirmed=True)["status"], "rejected")
                    self.assertEqual(command("agent-chat-save-preview", token=token)["messages"], [
                        {"role":"user", "text":"Find this native exchange"},
                        {"role":"assistant", "text":"Local synthetic answer."},
                    ])
                    self.assertEqual(command("agent-chat-save", token=token, human_confirmed=True),
                                     {"status": "chat-turn-saved", "save_kind": "retained"})
                    history = command("conversation-history-search", query="native exchange")
                    entry, = history["entries"]
                    self.assertNotIn("Find this native exchange", entry["title"])
                    selection = {key: entry[key] for key in ("source_id", "digest", "selection_proof")}
                    review = command("conversation-history-review", **selection, epoch=history["epoch"], index=1)
                    self.assertEqual(review["message"]["text"], "Local synthetic answer.")
                    selection["epoch"] = history["epoch"]
                    saved_transcript = command("conversation-history-transcript", **selection)
                    self.assertEqual([message["text"] for message in saved_transcript["messages"]],
                                     ["Find this native exchange", "Local synthetic answer."])
                    self.assertEqual(command("conversation-history-exclude", **selection, human_confirmed=True),
                                     {"status": "conversation-excluded"})
                    self.assertEqual(command("conversation-history-transcript", **selection),
                                     {"status": "conversation-history-unavailable"})




                finally:
                    server.shutdown()
                    worker.join(timeout=5)
                    self.assertFalse(worker.is_alive())

    @staticmethod
    def check_renderer_preview(origin, token, raw, *, paginated=False, save=False, exclude=False, answer=False, extend=False, blocked=None, correction=None):
        from pathlib import Path
        import subprocess

        from tests.test_chat_start import _DRIVER

        driver = _DRIVER.split("(async()=>{")[0].replace(
            'fetch:async (url,o)=>{', 'fetch:async (url,o)=>{'
            'if(url==="/api/conversation-preview")return previewFetch(url,o);'
            'if(url==="/api"&&["chat-clear","conversation-history-list","conversation-history-search","conversation-history-transcript","conversation-history-review","conversation-history-answer","conversation-history-reaffirm-preference","conversation-history-exclude","local-memory-list","local-memory-plan","local-memory-replace","local-memory-preference-history","planning-preference-save","planning-preference-plan"].includes(JSON.parse(o.body).cmd))return localFetch(url,o);')
        driver += r"""
const assert=require("node:assert/strict");
const fixture=JSON.parse(fs.readFileSync(0,"utf8"));
const requests=[];
let holdAnswer, holdTranscript;
const reaffirmations=[];
const windowWrites=[];
const localFetch=async (url, options)=>{
  if(url==="/api"&&JSON.parse(options.body).cmd==="conversation-history-reaffirm-preference"){
    reaffirmations.push(JSON.parse(options.body));
  }
  if(url==="/api"&&JSON.parse(options.body).cmd==="planning-preference-save")windowWrites.push(JSON.parse(options.body));
  const result=await fetch(fixture.origin+url,{...options,headers:{...options.headers,
    "Origin":fixture.origin,"Sec-Fetch-Site":"same-origin","X-Imperium-Session":fixture.token}});
  if(url==="/api"&&JSON.parse(options.body).cmd==="conversation-history-answer"&&holdAnswer)await holdAnswer;
  if(url==="/api"&&JSON.parse(options.body).cmd==="conversation-history-transcript"&&holdTranscript)await holdTranscript;
  return result;
};
const previewFetch=(url, options)=>{
  assert.equal(url,"/api/conversation-preview");
  requests.push(url);
  return localFetch(url,options);
};
(async()=>{
  const page=await boot();
  if(fixture.correction){
    const transcript=page.get("chat-transcript");
    const input=page.get("chat-text");
    const send=()=>page.run("sendChat({preventDefault(){}})");
    const walk=node=>[node,...node.children.flatMap(walk)];
    input.value="show local memory";
    await send();
    await walk(transcript).find(node=>node.textContent==="Replace this local statement").listeners.click();
    assert.match(transcript.textContent,/Replacing this statement will exclude its saved work windows/);
    assert.equal(input.value,"replace local note:");
    input.value+=fixture.correction;
    await send();
    assert.match(transcript.textContent,/Replaced your local statement.*Any saved work windows tied to the earlier statement are excluded/);
    assert.match(transcript.textContent,/I prefer afternoon meetings/);
    const replacementCard=transcript.children.at(-1);
    await walk(replacementCard).find(node=>node.textContent==="Show preference revision history").listeners.click();
    assert.match(replacementCard.textContent,/Earlier revisions excluded from use: 1/);
    assert.doesNotMatch(replacementCard.textContent,/I prefer morning meetings/);
    return;
  }
  const input=page.get("conversation-preview-file");
  const bytes=Uint8Array.from(fixture.raw);
  input.files=[{size:bytes.byteLength,arrayBuffer:async()=>bytes.buffer}];
  input.listeners.change();
  assert.deepEqual(requests,[]);
  await page.get("conversation-preview-start").listeners.click();
  const list=page.get("conversation-preview-list");
  assert.equal(list.children.length,1);
  assert.ok(list.textContent.includes(fixture.paginated ? "52 messages" : fixture.extend ? "3 messages" : fixture.blocked==="conflict" ? "4 messages" : "2 messages"));
  assert.doesNotMatch(list.textContent,/My question|An answer/);
  assert.equal(requests.length,1);
  const review=list.children[0].children[0];
  await review.listeners.click();
  assert.equal(requests.length,2);
  assert.match(list.textContent,/User.*My question.*Assistant.*An answer/);
  assert.doesNotMatch(list.textContent,/An abandoned answer|private-asset/);
  const details=list.children[0].children[1];
  const save=details.children.find(node=>node.textContent==="Save conversation locally");
  if(fixture.blocked){
    assert.equal(save,undefined);
    assert.equal(details.children.some(node=>node.textContent==="Update saved conversation"),false);
    assert.match(details.textContent,fixture.blocked==="excluded"?/excluded from saved history/:/conflicts with the saved conversation/);
    assert.doesNotMatch(details.textContent,/Second candidate/);
  }
  if(fixture.extend){
    assert.equal(save,undefined);
    const update=details.children.find(node=>node.textContent==="Update saved conversation");
    assert.ok(update);
    assert.match(details.textContent,/I prefer morning meetings/);
    await update.listeners.click();
    assert.equal(requests.length,2);
    assert.equal(update.textContent,"Confirm local update");
    await update.listeners.click();
    assert.equal(requests.length,3);
    assert.match(details.textContent,/Saved conversation updated/);
  }
  if(fixture.save){
    assert.ok(save);
    await save.listeners.click();
    assert.equal(requests.length,2);
    assert.equal(save.textContent,"Confirm local save");
    await save.listeners.click();
    assert.equal(requests.length,3);
    assert.match(details.textContent,/Conversation saved locally/);
  }
  if(fixture.paginated){
    assert.equal(save,undefined);
    assert.match(details.textContent,/Messages 1–50 of 52/);
    assert.doesNotMatch(details.textContent,/Page item 49/);
    const next=details.children.find(node=>node.textContent==="Next messages");
    await next.listeners.click();
    assert.match(details.textContent,/Messages 51–52 of 52.*Page item 49/);
    assert.doesNotMatch(details.textContent,/My question/);
    const previous=details.children.find(node=>node.textContent==="Previous messages");
    await previous.listeners.click();
    assert.match(details.textContent,/Messages 1–50 of 52.*My question/);
  }
  await review.listeners.click();
  assert.doesNotMatch(list.textContent,/My question|An answer/);
  assert.equal(requests.length,fixture.paginated?4:fixture.save||fixture.extend?3:2);
  if(fixture.extend){
    const saved=page.get("conversation-history-rows");
    await page.get("conversation-history-list").listeners.click();
    const row=saved.children[0];
    await row.children.find(node=>node.textContent==="Review saved messages").listeners.click();
    const details=row.children.at(-1);
    for(let index=0;index<2;index++){
      assert.doesNotMatch(details.textContent,/Possible historical preference/);
      await details.children.find(node=>node.textContent==="Next saved message").listeners.click();
    }
    assert.match(details.textContent,/Historical message 3 of 3.*User.*I prefer morning meetings.*Possible historical preference/);
    const preference=details.children.find(node=>node.textContent==="Use as current preference");
    await preference.listeners.click();
    assert.equal(reaffirmations.length,0);
    assert.match(details.textContent,/Save this wording to Local memory: I prefer morning meetings.*Excluding this conversation later leaves/);
    assert.equal(preference.textContent,"Confirm current preference");
    await preference.listeners.click();
    assert.equal(reaffirmations.length,1);
    assert.equal(reaffirmations[0].index,2);
    assert.equal(reaffirmations[0].human_confirmed,true);
    assert.match(details.textContent,/Current preference saved in Local memory/);
    const walk=node=>[node,...node.children.flatMap(walk)];
    const transcript=page.get("chat-transcript");
    assert.doesNotMatch(transcript.textContent,/I prefer morning meetings/);
    await details.children.find(node=>node.textContent==="Review saved preferences in chat").listeners.click();
    assert.match(transcript.textContent,/Saved local preferences.*I prefer morning meetings/);
    await walk(transcript).find(node=>node.textContent==="Show reviewed plan with this statement").listeners.click();
    assert.match(transcript.textContent,/Reviewed plan · Selected statement shown separately/);
    await details.children.find(node=>node.textContent==="Review saved preferences in chat").listeners.click();
    await walk(transcript).filter(node=>node.textContent==="Review one-time work exclusion").at(-1).listeners.click();
    const form=transcript.children.at(-1);
    const [start,end]=walk(form).filter(node=>node.placeholder==="YYYY-MM-DDTHH:MM:00Z");
    assert.deepEqual([start.value,end.value],["",""]);
    const saveWindow=walk(form).find(node=>node.textContent==="Save window for later today");
    start.value="tomorrow";
    const intendedEnd="2030-12-03T11:00:00Z";
    end.value=intendedEnd;
    await saveWindow.listeners.click();
    assert.deepEqual(windowWrites,[]);
    assert.equal(end.value,intendedEnd);
    assert.match(form.textContent,/The end must be after the start/);
    start.value="2030-12-03T10:00:00Z";
    await saveWindow.listeners.click();
    assert.equal(windowWrites.length,1);
    assert.match(transcript.textContent,/Saved this absolute UTC window/);
    await walk(transcript).find(node=>node.textContent==="Use this saved window for one proposal").listeners.click();
    assert.match(transcript.textContent,/Explicit saved window · One proposal only/);


  }
  if(fixture.exclude||fixture.answer){
    const saved=page.get("conversation-history-rows");
    assert.equal(saved.children.length,0);
    const drawer=page.get("chat-history");
    drawer.open=true;
    await drawer.listeners.toggle();
    assert.match(saved.textContent,/Local history/);
    assert.doesNotMatch(saved.textContent,/My question|An answer/);
    const search=page.get("conversation-history-search");
    const query=page.get("conversation-history-query");
    query.value="AN ANSWER";
    await search.listeners.submit({preventDefault(){}});
    const matched=saved.children[0];
    assert.doesNotMatch(matched.textContent,/My question|An answer/);
    await matched.children.find(node=>node.textContent==="Review matching message").listeners.click();
    assert.match(matched.textContent,/Historical message 2 of 2.*Assistant.*An answer/);
    query.value="MY QUESTION";
    await search.listeners.submit({preventDefault(){}});
    assert.match(saved.textContent,/Local history/);
    assert.doesNotMatch(saved.textContent,/My question|An answer/);
    const row=saved.children[0];
    const open=row.children.find(node=>node.textContent==="Review matching message");
    const transcriptButton=row.children.find(node=>node.textContent==="Open transcript");
    const details=row.children.at(-1);
    await transcriptButton.listeners.click();
    assert.match(details.textContent,/User.*My question.*Assistant.*An answer/);
    await transcriptButton.listeners.click();
    assert.equal(details.textContent,"");
    let releaseTranscript;
    holdTranscript=new Promise(resolve=>{releaseTranscript=resolve;});
    const lateTranscript=transcriptButton.listeners.click();
    await transcriptButton.listeners.click();
    releaseTranscript();
    await lateTranscript;
    assert.equal(details.textContent,"");
    await open.listeners.click();
    assert.match(details.textContent,/Historical message 1 of 2.*User.*My question/);
    assert.doesNotMatch(details.textContent,/An answer/);
    const next=details.children.find(node=>node.textContent==="Next saved message");
    await next.listeners.click();
    assert.match(details.textContent,/Historical message 2 of 2.*Assistant.*An answer/);
    assert.doesNotMatch(details.textContent,/My question/);
    if(fixture.answer){
      const input=details.children.find(node=>node.type==="text");
      const ask=details.children.find(node=>node.textContent==="Ask locally using this message");
      input.value="What was said?";
      let release;
      holdAnswer=new Promise(resolve=>{release=resolve;});
      const pending=ask.listeners.click();
      assert.equal(input.disabled,true);
      release();
      await pending;
      assert.equal(input.disabled,false);
      const result=details.children.find(node=>node.textContent.startsWith("It was answered."));
      assert.match(result.children[0].textContent,/Historical message 2.*Assistant/);
      assert.equal(result.children[1].textContent,"An answer");
      input.value="A different question";
      input.listeners.input();
      assert.doesNotMatch(details.textContent,/It was answered/);

      holdAnswer=new Promise(resolve=>{release=resolve;});
      const stale=ask.listeners.click();
      await open.listeners.click();
      release();
      await stale;
      assert.doesNotMatch(row.textContent,/An answer|It was answered/);

      drawer.open=false;
      drawer.listeners.toggle();
      assert.equal(saved.children.length,0);
      assert.equal(query.value,"");
      drawer.open=true;
      await drawer.listeners.toggle();
      assert.match(saved.textContent,/Local history/);
      assert.doesNotMatch(saved.textContent,/My question|An answer|It was answered/);
      return;
    }
    await open.listeners.click();
    assert.doesNotMatch(row.textContent,/An answer|My question/);
    if(!fixture.exclude)return;
    const exclude=saved.children[0].children[0];
    await exclude.listeners.click();
    assert.equal(exclude.textContent,"Confirm exclusion");
    assert.equal(saved.children.length,1);
    await exclude.listeners.click();
    assert.equal(saved.children.length,0);
    await transcriptButton.listeners.click();
    assert.equal(details.textContent,"");
    await search.listeners.submit({preventDefault(){}});
    assert.match(page.get("conversation-history-status").textContent,/No matching saved conversations/);
    await page.get("conversation-history-list").listeners.click();
    assert.match(page.get("conversation-history-status").textContent,/No saved conversations/);
  }
  await page.run("clearChat()");
  assert.equal(list.children.length,0);
  assert.equal(input.value,"");
})().catch(error=>{process.stderr.write(error.stack);process.exitCode=1;});
"""
        app = Path(__file__).resolve().parents[1] / "ui/app.js"
        result = subprocess.run(["node", "-e", driver, str(app)], text=True, capture_output=True,
                                input=json.dumps(dict(origin=origin, token=token, raw=list(raw), paginated=paginated, save=save, exclude=exclude, answer=answer, extend=extend, blocked=blocked, correction=correction)), timeout=10)
        if result.returncode:
            raise AssertionError(result.stderr)
