"""Private website projects in the authenticated owner's typed Studio conversation."""

from datetime import date, datetime, timedelta
from hashlib import sha256
import hmac
import json
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from .site_author import author
from .site_studio_design import brief_theme, fetch_palette
from .site_studio_project import validate
from .site_studio_render import render

CREATE = re.compile(
    r"^(?:please\s+)?(?:(?:can|could) you\s+)?(?:make|build|create|design|draft)\s+(?:me\s+)?"
    r"(?:an?\s+|the\s+|my\s+)?(?:[\w-]+\s+){0,4}(?:website|web\s?page|site|"
    r"page(?=\s*(?:$|[.,:;!?]|for\b|about\b|named\b|called\b|that\b|with\b|to\b)))\b",
    re.I,
)
OPEN = re.compile(r"^(?:open|show|reopen|preview)(?: me)?\s+(.+?)(?:[.!?])?$", re.I)
EDIT = re.compile(
    r"^(?:move|change|switch|add|put|remove|rename|update|replace|revise|rewrite|use|make)\s+"
    r"(?:it\b|this\b|that page\b|to (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b|"
    r"(?:(?:the|a|an|my|our)\s+)?(?:site|page|section|paragraph|heading|title|budget|theme|palette|"
    r"layout|intro|wording|checklist|faq|schedule|parking|venue|location|start time|date|color)s?\b|https://21st\.dev/)",
    re.I,
)
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b")
MONTH_DATE = re.compile(r"\b([A-Za-z]{3,9})\s+(\d{1,2})(?:st|nd|rd|th)?[,]?\s+(20\d\d)\b", re.I)
TIME = re.compile(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\b", re.I)
EVENT = re.compile(
    r"\b(?:meetup|car meet|meet-up|concert|workshop|birthday party|open house|launch party)\b", re.I
)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

SCHEMA = """CREATE TABLE IF NOT EXISTS chat_site_versions(
 account TEXT NOT NULL REFERENCES accounts(id), epoch INTEGER NOT NULL, project TEXT NOT NULL,
 rev INTEGER NOT NULL, previous INTEGER, title TEXT NOT NULL, body TEXT NOT NULL,
 PRIMARY KEY(account,epoch,project,rev))"""


def words(name):
    return [
        w
        for w in re.findall(r"\w+", name.lower())
        if w not in {"the", "a", "my", "our", "website", "site", "page"}
    ]


def event_parts(text):
    found = {}
    day, clock = DATE.search(text), TIME.search(text)
    if day:
        found["date"] = date.fromisoformat(day[0]).isoformat()
    elif named := MONTH_DATE.search(text):
        try:
            found["date"] = (
                datetime.strptime(f"{named[1][:3]} {named[2]} {named[3]}", "%b %d %Y").date().isoformat()
            )
        except ValueError:
            raise ValueError("Use a valid date, such as June 12, 2027.") from None
    if clock:
        found["time"] = f"{int(clock[1])}:{clock[2] or '00'} {clock[3].upper()}"
    venue_text = re.split(r"\bparking(?: directions)?\s*:|https://", text, 1, flags=re.I)[0]
    venue = re.search(
        r"(?:\b(?:venue|location)\s*(?:[:=]|to)\s*|\bat\s+)(?!\d+\s*(?::|\b[ap]m\b))([^,\n.;]{2,100})",
        venue_text,
        re.I,
    )
    if venue:
        found["venue"] = re.split(
            r"\s+and\s+(?:put|change|move|use)\b|\s+on\s+20\d\d-", venue[1], 1, flags=re.I
        )[0].strip()
    parking = re.search(r"\bparking(?: directions)?\s*:\s*([^\n;]{1,240})", text, re.I)
    if parking:
        found["parking"] = parking[1].strip().rstrip(".")
    return found


def event_doc(title, fields, order):
    day = date.fromisoformat(fields["date"])
    when = day.strftime("%A, %B ") + str(day.day) + f", {day.year}"
    sections = {
        "schedule": {
            "kind": "guide",
            "title": "Schedule",
            "items": [{"title": when, "body": fields["time"] + " local time"}],
        },
        "parking": {
            "kind": "guide",
            "title": "Parking directions",
            "items": [
                {
                    "title": fields["venue"],
                    "body": fields.get("parking", "Parking details have not been announced."),
                }
            ],
        },
    }
    return {
        "title": title,
        "intro": f"{when} at {fields['time']} local time · {fields['venue']}",
        "theme": "paper",
        "budget": 0,
        "design": {"layout": "Index", "palette": None},
        "sections": [sections[k] for k in order],
    }


def render_body(body):
    return render(body["doc"], [], None, event=body.get("event"))


def edit_event(body, title, phrase):
    fields, order = body["event"], body["order"]
    changes = event_parts(phrase)
    day = re.search(r"\bto (?:this |next )?(" + "|".join(WEEKDAYS) + r")\b", phrase, re.I)
    if day:
        old = date.fromisoformat(fields["date"])
        delta = (WEEKDAYS.index(day[1].lower()) - old.weekday()) % 7
        if not delta and "next " in day[0].lower():
            delta = 7
        changes["date"] = (old + timedelta(days=delta)).isoformat()
    rearrange = re.search(
        r"parking(?: directions)? (above|before|after|below) (?:the )?schedule", phrase, re.I
    )
    if rearrange:
        order = (
            ["parking", "schedule"]
            if rearrange[1].lower() in ("above", "before")
            else ["schedule", "parking"]
        )
    body["order"] = order
    if not changes and not rearrange and not brief_theme(phrase):
        raise ValueError("Specify the date, start time, venue, parking directions, or section order.")
    fields.update(changes)
    design = body["doc"]["design"]
    body["doc"] = event_doc(title, fields, order)
    body["doc"]["design"] = design


class SiteChat:
    def __init__(self, session):
        self.s = session
        self.binding = None
        self.secret = secrets.token_bytes(32)
        self.focus = self.question = self.review = None

    def allowed(self, db, scope):
        s = self.s
        state = db.execute(
            "SELECT enabled,muted,generation FROM company_state WHERE account_id=?", (s.account_id,)
        ).fetchone()
        return (
            s.local_review_enabled
            and not s.crew_profile
            and not s.owner_offline
            and s._valid(db)
            and s.context_generation(db) == scope
            and (not state or not (state[0] or state[1]))
        )

    def rows(self, db):
        return db.execute(
            """SELECT v.* FROM chat_site_versions v WHERE account=? AND epoch=? AND rev=(
            SELECT max(rev) FROM chat_site_versions WHERE account=v.account AND epoch=v.epoch AND project=v.project)
            ORDER BY rowid DESC""",
            (self.s.account_id, self.s.epoch),
        ).fetchall()

    def path(self, project, scope):
        mac = hmac.new(self.secret, f"{scope}/{project}".encode(), sha256).hexdigest()
        return f"/site-preview/{scope}/{project}/{mac}"

    def preview(self, path):
        base, _, draft = path.partition("/draft/")
        m = re.fullmatch(r"/site-preview/([0-9]{1,12})/([a-f0-9]{32})/[a-f0-9]{64}", base)
        if not m or not hmac.compare_digest(base, self.path(m[2], int(m[1]))):
            return None
        with self.s.store.read_db() as db:
            if not self.allowed(db, int(m[1])):
                return None
            row = db.execute(
                "SELECT body,rev FROM chat_site_versions WHERE account=? AND epoch=? AND project=? ORDER BY rev DESC LIMIT 1",
                (self.s.account_id, self.s.epoch, m[2]),
            ).fetchone()
            if base != path:
                review = self.review
                if (
                    not re.fullmatch("[a-f0-9]{32}", draft)
                    or not row
                    or not review
                    or self.focus != (m[2], row[1])
                    or not hmac.compare_digest(draft, review[0])
                ):
                    return None
                return render_body(review[1])
            return render_body(json.loads(row[0])) if row else None

    def clear(self):
        self.focus = self.review = self.question = None

    def handle(self, text, generation, scope):
        if self.binding != scope:
            self.clear()
            self.binding = scope
        phrase = text.strip().rstrip(".!?").strip()
        create = CREATE.match(phrase)
        opened = OPEN.fullmatch(phrase)
        open_site = opened and re.search(r"\b(?:website|page|site)\b", opened[1], re.I)
        undo = phrase.lower() in (
            "undo that",
            "undo last edit",
            "undo that last change",
            "undo the last change",
            "undo last change",
        )
        save = phrase.lower() in ("save site edit", "save the site edit", "apply site edit")
        discard = phrase.lower() in ("discard site edit", "never mind", "cancel", "drop it")
        phone_on = phrase.lower() in ("share this page with my phone", "enable phone edits for this page")
        phone_off = phrase.lower() in ("unshare this page", "turn off phone access to this page")
        venue_only = (
            self.question
            and set(self.question[1]) >= {"date", "time"}
            and "venue" not in self.question[1]
            and re.fullmatch(r"[\w][\w '&-]{1,79}", phrase)
            and not re.match(
                r"^(?:check|what|when|who|read|send|write|open|tell|make|do|i |please|can|actually|set|remind|call|book|schedule)\b",
                phrase,
                re.I,
            )
        )
        if not (
            create
            or open_site
            or (
                self.question
                and (
                    venue_only
                    or MONTH_DATE.search(phrase)
                    or DATE.search(phrase)
                    or TIME.search(phrase)
                    or re.match(r"^(?:at |venue:|location:|parking:)", phrase, re.I)
                )
            )
            or ((self.focus or self.question) and discard)
            or (self.focus and (phone_on or phone_off or undo or save or EDIT.match(phrase)))
        ):
            self.clear()
            return None
        s = self.s
        with s.store.db() as db:
            if not self.allowed(db, scope):
                self.clear()
                return None
            db.execute(SCHEMA)
            rows = self.rows(db)

        def result(message, project=None):
            return message, self.path(project, scope) if project else None

        if discard:
            self.clear()
            return result("Dropped the site request.")
        if open_site and not create:
            self.clear()
            names = words(opened[1])
            matches = [r for r in rows if names and all(w in words(r["title"]) for w in names)]
            if len(matches) != 1:
                return result(
                    "Which saved page? " + ", ".join(r["title"] for r in (matches or rows)[:6])
                    if rows
                    else "You haven’t saved a chat site yet."
                )
            row = matches[0]
            self.focus = (row["project"], row["rev"])
            return result(f"{row['title']} is on version {row['rev']}.", row["project"])
        if create:
            self.clear()
        row = next((r for r in rows if self.focus and r["project"] == self.focus[0]), None)
        if self.focus and (not row or self.focus[1] != row["rev"]):
            self.clear()
            return result("The page changed elsewhere. Reopen it by name before editing.")
        body = json.loads(row["body"]) if row else None
        previous = row["rev"] if row else None
        project = row["project"] if row else secrets.token_hex(16)
        try:
            if (phone_on or phone_off) and row:
                from .site_phone import share

                return result(share(s, scope, project, row["title"], phone_on, generation), project)
            if undo and row:
                if not row["previous"]:
                    return result("This is the first version.", project)
                with s.store.read_db() as db:
                    former = db.execute(
                        "SELECT previous,body FROM chat_site_versions WHERE account=? AND epoch=? AND project=? AND rev=?",
                        (s.account_id, s.epoch, project, row["previous"]),
                    ).fetchone()
                body, previous = json.loads(former[1]), former[0]
            elif save:
                if not self.review or not row:
                    return result("There’s no site edit waiting to be saved.")
                body = self.review[1]
            elif self.question or (create and EVENT.search(phrase)):
                if create:
                    title = re.split(
                        r"[.;,\n]| https?://",
                        re.sub(
                            r"^\s*(?:for\s+)?(?:our |a |the |my )?", "", phrase[create.end() :], flags=re.I
                        ),
                    )[0]
                    title = re.split(
                        r"\s+(?:on 20\d\d|at \d|venue:|parking:|using |with a theme)", title, flags=re.I
                    )[0].strip()
                    title = re.split(r"\s+on\s+[a-z]+\s+\d{1,2}\b", title, flags=re.I)[0]
                    title = re.sub(r"^(?:" + "|".join(WEEKDAYS) + r")\s+", "", title, flags=re.I)
                    self.question = (title[:100] or EVENT.search(phrase)[0], {}, phrase)
                title, fields, brief = self.question
                fields.update(event_parts(phrase))
                if venue_only and not fields.get("venue"):
                    fields["venue"] = phrase
                missing = [
                    label
                    for key, label in (
                        ("date", "the date (YYYY-MM-DD)"),
                        ("time", "the local start time with AM or PM"),
                        ("venue", "the venue (e.g. “at East Hall”)"),
                    )
                    if not fields.get(key)
                ]
                if missing:
                    return result(f"For {title}, what should I use for " + ", ".join(missing) + "?")
                order = ["schedule", "parking"]
                doc = event_doc(title, fields, order)
                body = {"doc": doc, "event": fields, "order": order}
                self.apply_palette(doc, brief)
            elif row and "event" in body:
                edit_event(body, row["title"], phrase)
                self.apply_palette(body["doc"], phrase)
                if body == json.loads(row["body"]):
                    return result("That edit left the page unchanged.", project)
            else:
                current = body["doc"] if body else None
                theme = brief_theme(phrase)
                base = {k: v for k, v in current.items() if k != "design"} if current else None
                if base:
                    base["layout"] = current.get("design", {}).get("layout", "Editorial")
                change = {} if current and theme and theme[2] else self.author(phrase, base)
                design = dict((current or {}).get("design", {"layout": "Editorial", "palette": None}))
                design["layout"] = change.pop("layout", design["layout"])
                doc = validate({**(current or {}), **change, "design": design})
                self.apply_palette(doc, phrase)
                body = {"doc": doc}
                if row:
                    if doc == current:
                        return result("That edit left the page unchanged.", project)
                    self.review = (secrets.token_hex(16), body)
                    changed = [k for k in doc if doc[k] != current.get(k)]
                    return (
                        "Drafted changes to "
                        + ", ".join(changed)
                        + ". Preview them, then type “save site edit” or “discard site edit”.",
                        self.path(project, scope) + "/draft/" + self.review[0],
                    )
            doc = validate(body["doc"])
            version = (row["rev"] if row else 0) + 1
            with s.lock, s.store.db() as db:
                db.execute("BEGIN IMMEDIATE")
                if not self.allowed(db, scope) or not s.current(generation):
                    return result("The session changed before the site was saved.")
                latest = db.execute(
                    "SELECT max(rev) FROM chat_site_versions WHERE account=? AND epoch=? AND project=?",
                    (s.account_id, s.epoch, project),
                ).fetchone()[0]
                if latest != (row["rev"] if row else None):
                    self.clear()
                    return result("A newer version exists. Reopen the page before editing.")
                db.execute(
                    "INSERT INTO chat_site_versions VALUES(?,?,?,?,?,?,?)",
                    (s.account_id, s.epoch, project, version, previous, doc["title"], json.dumps(body)),
                )
            self.focus = project, version
            self.question = self.review = None
            message = ("Restored " if undo else "Saved ") + f"{doc['title']}, version {version}."
            if "event" in body:
                message += " " + doc["intro"] + "."
            return result(message, project)
        except (ValueError, OSError, RuntimeError, sqlite3.Error) as error:
            return result("I couldn’t finish the page. " + str(error)[:180])

    @staticmethod
    def apply_palette(doc, brief):
        theme = brief_theme(brief)
        if theme:
            doc["design"]["palette"] = fetch_palette(theme[0], theme[1])

    def author(self, text, current):
        from .reasoning import ChatReasoner

        model = self.s.pilot.reasoner
        if not isinstance(model, ChatReasoner) or not model.owns_session:
            raise ValueError("The local Studio authoring model is unavailable.")
        url = urlsplit(model.endpoint)
        if (
            url.scheme != "http"
            or url.hostname != "127.0.0.1"
            or not url.port
            or model.model != "vance-local"
            or not model.ready()
        ):
            raise ValueError("The local Studio authoring model is unavailable.")
        if not self.s.store.reserve_reasoning(
            self.s.account_id, "site-" + secrets.token_hex(16), self.s.pilot.daily_model_calls
        ):
            raise ValueError("The Studio model has reached its daily allowance.")
        return author(url.port, model.api_key, text, current, cancellation=self.s.token)
