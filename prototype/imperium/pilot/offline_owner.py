"""Credential-free owner session, separate from connected history and work.

Neither the offline corpus nor the offline review lane may resolve imported
provider content, historical actions, drafts, or status. The shared account
and its explicit local facts/reminder journal remain the same. A real owner
epoch change expires the session; entering offline mode does not change it.
"""

from hashlib import sha256
import hmac
import math
import re
import time
from urllib.parse import urlsplit

from .contracts import ProviderError
from .read_providers import READ_PROVIDERS
from .store import encode, utc


SCHEMA = """CREATE TABLE IF NOT EXISTS offline_owner_sessions (
 session_id TEXT PRIMARY KEY REFERENCES local_voice_sessions(id) ON DELETE CASCADE,
 account_id TEXT NOT NULL REFERENCES accounts(id), epoch INTEGER NOT NULL
)"""
_LOCAL_OPERATIONS = frozenset({"reminder.create"})
_EXTERNAL_SOURCES = {"google", "gmail", "calendar"} | {
    name for spec in READ_PROVIDERS for name in (*spec.sources, *(app for app, _ in spec.apps))
}
_STUDIO_SOURCE = re.compile(r"studio-local-memory:([a-f0-9]{24})\Z")
_REMEMBER = re.compile(r"remember\s+([^:]{1,80}):\s*(.{1,2000})\Z", re.I | re.S)
_LOCAL_BRIEFING = re.compile(
    r"(?:brief me|(?:give me |show me |read )?(?:my |a |the )?(?:local |morning |daily )?briefing)"
)
_STATUS_UNAVAILABLE = "Earlier connected work and provider results aren't available in this offline session. Reconnect in normal Studio to review them."
_CONNECTED_UNAVAILABLE = "I'm offline. I can talk and help with local reminders, but I can't access connected apps or send anything."
_REMINDER_INTENT = re.compile(
    r"\b(?:remind me|(?:set|create|make|add)(?: me)? (?:a |my |the )?(?:local )?reminder)\b", re.I
)


def runtime_current(pilot):
    from .reasoning import ChatReasoner

    if isinstance(pilot.reasoner, ChatReasoner):
        endpoint = urlsplit(pilot.reasoner.endpoint)
        if endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost", "::1"}:
            return False
    return (
        getattr(pilot, "owner_offline", False) is True
        and pilot.connector is None
        and pilot.sms_adapter is None
        and pilot.local_token_store is None
        and not pilot.messages
        and not pilot.has_external_read_service
        and pilot.canvas_manager is None
        and not pilot.external_read_managers
        and not pilot.external_capabilities
        and getattr(pilot, "tasks_create_manager", None) is None
        and getattr(pilot, "todo_create_manager", None) is None
        and getattr(pilot, "todo_create_journal", None) is None
        and getattr(pilot, "tasks_create_journal", None) is None
        and set(pilot.capabilities) <= _LOCAL_OPERATIONS
    )


def mark_session(pilot, db, session_id, account_id, epoch):
    if not runtime_current(pilot):
        raise ValueError("offline-owner-runtime-unavailable")
    db.execute(SCHEMA)
    db.execute("INSERT INTO offline_owner_sessions VALUES(?,?,?)", (session_id, account_id, epoch))


def session_current(pilot, db, session_id, account_id, epoch):
    if (
        not runtime_current(pilot)
        or db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='offline_owner_sessions'"
        ).fetchone()
        is None
    ):
        return False
    return (
        db.execute(
            "SELECT 1 FROM offline_owner_sessions o JOIN local_voice_sessions s ON s.id=o.session_id "
            "AND s.account_id=o.account_id AND s.epoch=o.epoch JOIN accounts a ON a.id=o.account_id AND a.epoch=o.epoch "
            "WHERE o.session_id=? AND o.account_id=? AND o.epoch=? AND s.expires>? "
            "AND a.enabled=1 AND a.provisioned=1 AND a.sms_provider!='local'",
            (session_id, account_id, epoch, pilot.store.clock()),
        ).fetchone()
        is not None
    )


def review_task_current(pilot, db, task):
    """Only an exact reminder reviewed by an active offline session qualifies."""
    args = task.get("args", {})
    if not isinstance(args, dict):
        return False
    marker = args.get("local_review")
    if (
        task.get("kind") != "action"
        or args.get("name") != "reminder.create"
        or not isinstance(marker, dict)
        or set(marker) != {"session_id", "generation", "event_id"}
        or not session_current(pilot, db, marker["session_id"], task["account_id"], task["epoch"])
    ):
        return False
    from .presence import current_db

    return (
        current_db(db, task["account_id"], marker["event_id"])
        and db.execute(
            "SELECT 1 FROM local_voice_turns t JOIN normal_turns n ON n.account_id=t.account_id AND n.event_id=t.event_id "
            "WHERE t.session_id=? AND t.account_id=? AND t.event_id=? AND t.generation=? AND t.action_id=? "
            "AND NOT EXISTS(SELECT 1 FROM company_state c WHERE c.account_id=t.account_id AND (c.enabled OR c.muted))",
            (marker["session_id"], task["account_id"], marker["event_id"], marker["generation"], task["id"]),
        ).fetchone()
        is not None
    )


def bind_turn(store, db, account_id, event_id, text):
    """Never run ordinary revision/status/contact/home intake in offline mode."""
    from .presence import _COMPANY_ON, bind_turn as bind_company
    from .company_controls import bind_recall

    command = text.strip().casefold().rstrip(".! ")
    if (
        _COMPANY_ON.fullmatch(command)
        or command in {"company off", "priority mute", "human channel", "resume company"}
        or re.fullmatch(r"company recall (?:on|facts|off)", command)
    ):
        # These exact local scope/mute/recall controls never queue a send.
        return bind_company(store, db, account_id, event_id, text, channel="voice")
    state = db.execute(
        "SELECT context,generation,enabled,muted FROM company_state WHERE account_id=?", (account_id,)
    ).fetchone()
    if state and (state["enabled"] or state["muted"]):
        db.execute(
            "INSERT INTO company_turns VALUES(?,?,?,?,NULL)",
            (account_id, event_id, state["context"], state["generation"]),
        )
        bind_recall(db, account_id, event_id, state["context"])
    else:
        inserted = (
            db.execute(
                "INSERT INTO normal_turns VALUES(?,?,?)",
                (account_id, event_id, state["generation"] if state else 0),
            ).rowcount
            == 1
        )
        from .studio_conversation_focus import bind_new_turn

        bind_new_turn(db, account_id, event_id, inserted=inserted)
    return None


def _explicit_message(db, account_id, row, context=None):
    from .privacy import blocked

    source = row["source"]
    if (
        not isinstance(source, str)
        or source.casefold().split(":", 1)[0] in _EXTERNAL_SOURCES
        or blocked(db, account_id, source)
    ):
        return False
    if context is None:
        proof = db.execute(
            "SELECT fingerprint FROM explicit_owner_memories WHERE account_id=? AND name=?",
            (account_id, row["name"]),
        ).fetchone()
        if proof:
            digest = sha256(encode([account_id, row["name"], row["content"], source]).encode()).hexdigest()
            return hmac.compare_digest(proof[0], digest)
        studio_source = _STUDIO_SOURCE.fullmatch(source)
        if studio_source:
            # Older Studio saves had the exact request proof but not the newer
            # value fingerprint. No arbitrary 'local-record' source is trusted.
            return (
                db.execute(
                    "SELECT 1 FROM activity WHERE account_id=? AND event='studio-memory-saved' "
                    "AND json_valid(detail) AND json_extract(detail,'$.request')=?",
                    (account_id, studio_source[1]),
                ).fetchone()
                is not None
            )
        source_row = db.execute(
            "SELECT m.content FROM messages m JOIN receipts r ON r.account_id=m.account_id AND r.event_id=m.event_id "
            "WHERE m.account_id=? AND m.event_id=? AND m.role='user'",
            (account_id, source),
        ).fetchone()
    else:
        # Company facts are written only by explicit private Remember. The
        # private source turn remains a scope proof even after conversation
        # copies were cleared; it must never be projected into normal mode.
        bound = db.execute(
            "SELECT 1 FROM company_turns WHERE account_id=? AND context=? AND event_id=?",
            (account_id, context, source),
        ).fetchone()
        if not bound:
            return False
        source_row = db.execute(
            "SELECT content FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (account_id, source),
        ).fetchone()
        if source_row is None:
            return True
    match = (
        _REMEMBER.fullmatch(source_row[0].strip()) if source_row and isinstance(source_row[0], str) else None
    )
    return bool(match and match[1].strip() == row["name"] and match[2].strip() == row["content"])


def memory_current(db, account_id, row, *, context=None):
    """Strict proven owner fact; used by model, inspection and exact edit."""
    return (
        isinstance(row["name"], str)
        and 1 <= len(row["name"]) <= 80
        and isinstance(row["content"], str)
        and 1 <= len(row["content"]) <= 2000
        and type(row["updated"]) in (int, float)
        and math.isfinite(row["updated"])
        and _explicit_message(db, account_id, row, context)
    )


def memory_rows(db, account_id, *, context=None, offset=0, limit=50):
    if context is None:
        rows = db.execute(
            "SELECT name,content,source,updated FROM memories WHERE account_id=? ORDER BY updated DESC,name ASC",
            (account_id,),
        )
    else:
        rows = db.execute(
            "SELECT name,content,source,updated FROM company_facts WHERE account_id=? AND context=? ORDER BY updated DESC,name ASC",
            (account_id, context),
        )
    result = []
    eligible = 0
    for row in rows:
        if not memory_current(db, account_id, row, context=context):
            continue
        if eligible >= offset:
            result.append(dict(row) | {"owner_command": 1})
        eligible += 1
        if len(result) >= limit:
            break
    return result


def _scoped_input(session, event_id):
    """One read snapshot, current offline session and current company scope."""
    from .company_controls import settings_db
    from .presence import current_db
    from .studio_conversation_focus import reasoning_serial
    from .studio_local_checklist import CHECKLIST_HISTORY_REFERENCE
    from .studio_reminders import SERIES_HISTORY_REFERENCE

    account = session.account_id
    with session.store.read_db() as db:
        if session._active_session(db) is None or not current_db(db, account, event_id):
            raise ProviderError("voice-turn-interrupted")
        private = db.execute(
            "SELECT context,generation,command FROM company_turns WHERE account_id=? AND event_id=?",
            (account, event_id),
        ).fetchone()
        state = db.execute(
            "SELECT muted,enabled,generation FROM company_state WHERE account_id=?", (account,)
        ).fetchone()
        context = private["context"] if private and state and (state["enabled"] or state["muted"]) else None
        scope = state["generation"] if state else 0
        source = db.execute(
            "SELECT id FROM messages WHERE account_id=? AND event_id=? AND role='user'", (account, event_id)
        ).fetchone()
        if source is None:
            raise ProviderError("voice-turn-interrupted")
        recall = settings_db(db, account, context)["recall"] if context else "on"
        # Only same-session, same-generation, same-context turns. No old online
        # transcripts, provider receipts, old offline sessions, or private bleed.
        join = (
            "JOIN company_turns c ON c.account_id=m.account_id AND c.event_id=m.event_id AND c.context=?"
            if context
            else "JOIN normal_turns c ON c.account_id=m.account_id AND c.event_id=m.event_id"
        )
        serial = 0 if context else reasoning_serial(db, account, event_id)
        params = ([context] if context else []) + [session.id, account, scope, source[0], serial, serial]
        rows = db.execute(
            "SELECT m.role,m.content,m.created,m.journal_reply,m.event_id FROM messages m JOIN local_voice_turns t "
            "ON t.account_id=m.account_id AND t.event_id=m.event_id "
            + join
            + " WHERE t.session_id=? AND m.account_id=? AND c.generation=? AND m.id<=? "
            "AND NOT EXISTS(SELECT 1 FROM privacy_items p WHERE p.account_id=m.account_id AND p.item_id=m.event_id) "
            "AND (?=0 OR EXISTS(SELECT 1 FROM normal_conversation_focus_turns f "
            "WHERE f.account_id=m.account_id AND f.event_id=m.event_id AND f.serial=?)) "
            "ORDER BY m.id DESC LIMIT 48",
            params,
        ).fetchall()
        history = []
        for row in reversed(rows):
            if row["event_id"] != event_id and (
                recall != "on"
                or (
                    context
                    and db.execute(
                        "SELECT 1 FROM company_recall_exclusions WHERE account_id=? AND event_id=?",
                        (account, row["event_id"]),
                    ).fetchone()
                )
            ):
                continue
            history.append(
                {
                    "role": row["role"],
                    "created": row["created"],
                    "content": (
                        row["content"]
                        if row["content"] in {CHECKLIST_HISTORY_REFERENCE, SERIES_HISTORY_REFERENCE}
                        else "Earlier local reminder update. Ask for the current local reminders."
                    )
                    if row["role"] == "assistant" and row["journal_reply"]
                    else row["content"],
                }
            )
        # The Company off/on control turn can retain its former context marker;
        # the control reply does not consult history. Ordinary current input
        # must be included exactly once, even after a scope transition.
        if not any(row["role"] == "user" and row["event_id"] == event_id for row in rows):
            current = db.execute(
                "SELECT role,content,created FROM messages WHERE account_id=? AND event_id=? AND role='user'",
                (account, event_id),
            ).fetchone()
            history.append(dict(current))
        memories = [] if recall == "off" else memory_rows(db, account, context=context)
        return (
            history,
            memories,
            context,
            bool(state and state["muted"]),
            private["command"] if private else None,
            recall,
        )


def respond(session, account, text, event_id, current, *, cancellation=None, timings=None):
    """Model-driven local conversation; only the local reminder executor can act."""
    from . import studio_reminders
    from .model_readiness import available, WAIT_REPLY
    from .profiles import (
        MODEL_FAILURE_EVENTS,
        effective_profile,
        is_ending,
        parse_preference_command,
        render_event,
    )
    from .reply_guard import present
    from .revisions import DROP_CONTROLS, control_name
    from .voice_conversation import _propose_review, control_reply
    from .engine import validate_arguments
    from .work_status import (
        explicit_task_id,
        home_recheck_id,
        is_followup,
        is_overview,
        is_recheck_followup,
        recheck_task_id,
    )

    pilot, store = session.pilot, session.store
    owner, prefs = session.account_id, account["preferences"]
    normalized = " ".join(text.casefold().split()).rstrip(".?! ")
    if not current() or not runtime_current(pilot):
        raise ProviderError("voice-turn-interrupted")
    history, memories, context, muted, command, recall = _scoped_input(session, event_id)
    if command == "off":
        return (
            "Company is off. You're back in your normal offline chat. Connected work is not available here.",
            None,
        )
    if command == "on":
        return f"Company is on in {context}. We can talk here privately and offline.", None
    if normalized in {"priority mute", "human channel"}:
        return "I'll pause for human communication. Pending work is separate.", None
    if normalized == "resume company":
        return "Media controls are available again. This session remains offline.", None
    if muted:
        return "I'm paused for human communication. Say Resume company when you're ready.", None
    if context:
        from .presence import human_contact_reply

        if contact := human_contact_reply(text, context):
            return contact, None
    from .studio_reminder_entry import respond_exact

    exact_reminder = respond_exact(session, account, text, event_id, current, timings=timings)
    if exact_reminder is not None:
        return exact_reminder
    if re.fullmatch(r"company recall (?:on|facts|off)", normalized) and context:
        return f"Recall in {context} is set to {recall}.", None
    if normalized == "company status":
        return (
            f"Context: {context or 'normal'}. This is a credential-free offline session. Connected work and saved provider results are unavailable.",
            None,
        )
    if (
        normalized.startswith("home ")
        or normalized.startswith("company ")
        and not normalized.startswith("company guide")
    ):
        return (
            "That Company or home-draft control isn't available in this offline owner session. Use normal Studio for connected work.",
            None,
        )
    if normalized.startswith("company guide") and context:
        from .company_guide import TOPICS

        topic = normalized.removeprefix("company guide").strip()
        # Local guide never claims current link or provider conditions.
        if topic in {"privacy", "human channel"}:
            return TOPICS[topic][0], None
        return (
            "This offline owner session supports the bundled privacy and human channel guides. Connected work and home delivery are unavailable.",
            None,
        )
    if context and (_REMEMBER.fullmatch(text) or normalized.startswith("forget ")):
        from .presence import respond as private_control

        # Narrow exact local memory controls only; never the private provider,
        # draft, status, check-in or general model branches of that responder.
        return private_control(
            pilot,
            account,
            text,
            event_id,
            current,
            channel="voice",
            cancellation=cancellation,
            timings=timings,
        )
    if normalized in {"short routine", "grounding routine"} and context:
        return (
            "If you'd like, rest your feet, notice three things around you, and take a comfortable breath. You can stop here.",
            None,
        )
    if normalized == "short game" and context:
        if getattr(session, "studio_word_game_enabled", False) is True:
            return (
                "The optional word chain is in Company & memory. Start it there; game words stay out of saved conversation history.",
                None,
            )
        return "Let's try a word chain. Start with moon; your next word begins with N.", None
    if is_ending(text) or normalized in {"thanks", "thank you"}:
        return render_event("ending", preferences=prefs, channel="voice"), None
    if normalized in {"wait", "hold on", "give me a second", "just listen"}:
        return render_event(
            "wait_for_change" if normalized == "wait" else "pause", preferences=prefs, channel="voice"
        ), None
    if control_name(text) in DROP_CONTROLS:
        # Match the normal voice control. The owner is leaving this topic,
        # not retracting, approving or cancelling any local reminder/work.
        return "I'll leave it there. Pending work hasn't been cancelled.", None
    presentation = parse_preference_command(text, prefs, channel="voice")
    if presentation is not None:
        if presentation["kind"] == "update":
            presentation = store.set_preferences(
                owner, command=text, channel="voice", source=event_id, expected_epoch=account["epoch"]
            )
        if timings is not None:
            if presentation.get("style_preview"):
                timings["style_preview"] = presentation["style_preview"]
            if presentation.get("pronunciation_preview"):
                timings["apply_pronunciations"] = True
        return presentation["reply"], None
    if normalized == "text me instead":
        return _CONNECTED_UNAVAILABLE, None
    if context and studio_reminders.reminder_request(text) is not None:
        return "Normal reminders stay outside this private Company context.", None
    if not context and session.local_reminders_enabled:
        reply = studio_reminders.status_reply(session, session.context_generation(), text, timings=timings)
        if reply is not None:
            if timings is not None:
                timings.update(local_reminder_status=True, tool_state="saved-local-reminder-status")
            return reply, None
        if _LOCAL_BRIEFING.fullmatch(normalized):
            reply = studio_reminders.status_reply(
                session, session.context_generation(), "List my active local reminders", timings=timings
            )
            if timings is not None:
                timings.update(local_reminder_status=True, tool_state="saved-local-briefing")
            return "Local-only briefing. " + (
                reply or "Reminder status is unavailable."
            ) + " Calendar, email, and connected provider results aren't included.", None
    if _LOCAL_BRIEFING.fullmatch(normalized) and context:
        return "Normal reminders and briefings stay outside this private Company context.", None
    if "briefing" in normalized and re.search(
        r"\b(?:schedule|scheduled|send|deliver|enable|disable|cancel|when|time)\b", normalized
    ):
        return (
            "Only an on-demand local briefing is available offline. The connected briefing schedule is not loaded or changed.",
            None,
        )
    if (
        explicit_task_id(text)
        or home_recheck_id(text)
        or is_followup(text)
        or is_overview(text)
        or is_recheck_followup(text)
        or recheck_task_id(text)
    ):
        return _STATUS_UNAVAILABLE, None
    control = control_reply(text, account, store.clock, local_memory=True)
    if control is not None:
        return control, None
    reminder_intent = bool(_REMINDER_INTENT.search(text))
    if context and not reminder_intent:
        from .company_work_boundary import boundary, record_timing as boundary_timing

        limitation = boundary(text, prefs, channel="voice", offline=True)
        if limitation is not None:
            if not current():
                raise ProviderError("voice-turn-interrupted")
            boundary_timing(timings, limitation)
            return limitation.text, None
    if not reminder_intent:
        from .capability_truth import record_timing, unavailable_reply

        limitation = unavailable_reply(text, prefs, local_only=runtime_current(pilot), offline=True)
        if limitation is not None:
            if not current():
                raise ProviderError("voice-turn-interrupted")
            record_timing(timings, text)
            return limitation, None
    from .quick_replies import answer, record_timing

    quick = answer(text, prefs, channel="voice", now=store.clock(), timezone_name=account["timezone"])
    if quick is None and context is None and not reminder_intent:
        from .calculation_followup import local_answer

        quick = local_answer(store, account, event_id, text)
    if quick is not None:
        record_timing(timings, quick)
        return quick.text, None
    # Only ordinary Offline owner and private personal/habitat turns admit
    # this local conversion contract. Existing control/permission and exact
    # arithmetic/duration paths retain precedence; no connected or crew route
    # is changed.
    if (context is None or context in {"personal", "habitat"}) and not reminder_intent:
        from .offline_timezone import answer as zone_answer, record_timing as zone_timing

        zone_conversion = zone_answer(text, prefs, channel="voice")
        if zone_conversion is not None:
            if not current() or not runtime_current(pilot):
                raise ProviderError("voice-turn-interrupted")
            zone_timing(timings, zone_conversion)
            return zone_conversion.text, None
        from .offline_units import answer as unit_answer, record_timing as unit_timing

        conversion = unit_answer(text, prefs, channel="voice")
        if conversion is not None:
            if not current() or not runtime_current(pilot):
                raise ProviderError("voice-turn-interrupted")
            unit_timing(timings, conversion)
            return conversion.text, None
    if not context and not reminder_intent:
        from .offline_reference_projection import answer as reference_answer

        reference = reference_answer(text, prefs, channel="voice", now=utc(store.clock()))
        if reference is not None:
            if not current() or not runtime_current(pilot):
                raise ProviderError("voice-turn-interrupted")
            record_timing(timings, reference)
            if timings is not None:
                timings.update(planning_path="offline-public-reference", tool_state="saved-local-reference")
            return reference.text, None
    if pilot.reasoner is None:
        # A deliberately model-free Offline session must not encourage an
        # owner to wait for a process that was never started.
        return "Open conversation needs the local model, which is not loaded in this session. Local controls remain available; no new work was started.", None
    if not available(pilot.reasoner):
        return WAIT_REPLY, None
    if not store.reserve_reasoning(owner, event_id, pilot.daily_model_calls):
        raise ProviderError("reasoning-usage-limit")
    capabilities = (
        {}
        if context or not session.local_reminders_enabled or not reminder_intent
        else pilot.model_capabilities(owner)
    )
    if not current():
        raise ProviderError("voice-turn-interrupted")
    started = time.monotonic()
    try:
        from .reply_wait import admitted_model_wait

        with admitted_model_wait(session, text, capabilities, context):
            plan, usage = pilot.reasoner.respond(
                history=history,
                memories=memories,
                capabilities=capabilities,
                now=utc(store.clock()),
                timezone=account["timezone"],
                wording_profile=effective_profile(prefs, "voice"),
                channel="voice",
                **({"conversation_mode": "company"} if context else {}),
                **({"cancellation": cancellation} if cancellation is not None else {}),
            )
    except ProviderError as error:
        if not current():
            raise ProviderError("voice-turn-interrupted") from None
        if error.code not in MODEL_FAILURE_EVENTS or error.uncertain:
            raise
        return render_event(MODEL_FAILURE_EVENTS[error.code], preferences=prefs, channel="voice"), None
    finally:
        if timings is not None:
            timings["model_ms"] = (time.monotonic() - started) * 1000
    if not current():
        raise ProviderError("voice-turn-interrupted")
    store.record_usage(
        {"account_id": owner, "id": event_id},
        "reasoning-tokens",
        units=usage.get("total_tokens"),
        unit="token",
        latency_ms=(time.monotonic() - started) * 1000,
        outcome="completed",
    )
    action = plan.get("action")
    if action is None:
        guarded = present(
            plan["reply"],
            prefs,
            channel="voice",
            user_text=text,
            company=bool(context),
            company_history=history if context else None,
            company_facts=memories if context else None,
        )
        if timings is not None:
            timings["planning_path"] = "offline-owner-dialogue"
            timings["model_guard"] = guarded.evidence
            if not context and not reminder_intent and plan.get("host_context_reduced") is not True:
                from .voice_repeat import ordinary_dialogue

                if ordinary_dialogue(text, guarded.text, guarded.reason):
                    timings["_repeat_eligible"] = True
        return guarded.text, None
    if (
        not isinstance(action, dict)
        or set(action) != {"name", "arguments"}
        or action.get("name") not in capabilities
        or action.get("name") != "reminder.create"
    ):
        return _CONNECTED_UNAVAILABLE, None
    from .studio_reminder_plan import bind, question

    args = action["arguments"]
    validate_arguments(capabilities["reminder.create"]["parameters"], args)
    with store.read_db() as db:
        source = db.execute(
            "SELECT created FROM messages WHERE account_id=? AND event_id=? AND role='user'",
            (owner, event_id),
        ).fetchone()
    if source is None or not current():
        raise ProviderError("voice-turn-interrupted")
    try:
        args = bind(text, args, arrival=source["created"], timezone_name=account["timezone"])
    except ProviderError as error:
        return question(error), None
    action_id, route = _propose_review(
        pilot, account, event_id, "reminder.create", args, current=current, local_review=True
    )
    if not action_id or route != "LOCAL":
        return "That local reminder review is no longer available.", None
    if timings is not None:
        timings["planning_path"] = "exact-offline-local-reminder"
    return "Review the exact local reminder in this window. It has not been scheduled.", action_id
