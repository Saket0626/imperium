"""Actual disposable HTTP for independent exact Google Slides reads."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from urllib.parse import quote, urlsplit

import requests

from imperium.pilot import google_slides_provider as p, google_slides_plan as plan
from imperium.pilot.contracts import ProviderError
from test_pilot_microsoft_todo_provider import FixtureServer, response

ACCOUNT = "owner-fixture"
SUBJECT = "synthetic-google-subject"
OTHER_SUBJECT = "synthetic-other-subject"
TOKEN = "synthetic-google-slides-token"
PRESENTATION = "DeckFixture_A123"
OTHER = "DeckFixture_B456"
PAGE = "page:Fixture_55"
SECOND = "page:Fixture_02"
SHAPE = "shape:Fixture_01"
NOW = 1795824000.0
IDENTITY_PATH = "/v1/userinfo"
META_PATH = "/v1/presentations/" + quote(PRESENTATION, safe="")
PAGE_PATH = META_PATH + "/pages/" + quote(PAGE, safe="")
META_ARGS = {"presentation_id": PRESENTATION}
PAGE_ARGS = META_ARGS | {"page_id": PAGE}
PRIVATE_TITLE = "Private class <img src=x> title"
PRIVATE_TEXT = "Assignment due Friday. <script>literal</script>\n"
REVISION = "opaque-revision-Fixture-1"


def identity(**changes):
    return response(
        IDENTITY_PATH,
        {
            "sub": SUBJECT,
            "email_verified": True,
            "email": "private-email@example.test",
            "name": "PRIVATE OWNER",
        }
        | changes,
        params={},
    )


def slide(identifier=PAGE, *, skipped=False):
    return {"objectId": identifier, **({"slideProperties": {"isSkipped": True}} if skipped else {})}


def metadata(*, slides=None, revision=REVISION, **changes):
    result = {
        "presentationId": PRESENTATION,
        "title": PRIVATE_TITLE,
        "slides": [slide()] if slides is None else slides,
    }
    if revision is not None:
        result["revisionId"] = revision
    return result | changes


def metadata_response(value=None, **kwargs):
    return response(
        META_PATH,
        metadata() if value is None else value,
        params={"fields": [p.METADATA_FIELDS], "commentsViewMode": [p.COMMENTS_MODE]},
        **kwargs,
    )


def literal(text, start=0, **changes):
    end = start + len(text.encode("utf-16-le")) // 2
    return {
        "endIndex": end,
        **({"startIndex": start} if start else {}),
        "textRun": {"content": text},
    } | changes


def shape(identifier=SHAPE, *parts):
    return {"objectId": identifier, "shape": {"text": {"textElements": list(parts)}}}


def page(*elements, revision=REVISION, page_type="SLIDE", skipped=False, **changes):
    result = {"objectId": PAGE, "pageElements": list(elements)}
    if revision is not None:
        result["revisionId"] = revision
    if page_type is not None:
        result["pageType"] = page_type
    if skipped:
        result["slideProperties"] = {"isSkipped": True}
    return result | changes


def page_response(value, **kwargs):
    return response(
        PAGE_PATH, value, params={"fields": [p.PAGE_FIELDS], "commentsViewMode": [p.COMMENTS_MODE]}, **kwargs
    )


def metadata_reads(value=None):
    return [identity(), metadata_response(value), identity()]


def page_reads(value, *, before=None, after=None):
    return [
        identity(),
        metadata_response(before),
        page_response(value),
        metadata_response(before if after is None else after),
        identity(),
    ]


class LocalSession(requests.Session):
    def __init__(self, fixture):
        super().__init__()
        self.fixture = fixture

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        if (
            method != "GET"
            or parsed.scheme != "https"
            or parsed.query
            or parsed.fragment
            or (parsed.netloc, parsed.path)
            not in {
                ("openidconnect.googleapis.com", IDENTITY_PATH),
                ("slides.googleapis.com", META_PATH),
                ("slides.googleapis.com", PAGE_PATH),
            }
            or self.trust_env
            or not self.verify
            or kwargs.get("stream") is not True
            or kwargs.get("allow_redirects") is not False
            or any(key in kwargs for key in ("data", "json", "files"))
        ):
            self.fixture.unexpected = True
            raise AssertionError("unexpected Slides destination")
        return super().request(
            method, f"http://127.0.0.1:{self.fixture.server.server_port}" + parsed.path, **kwargs
        )


class SlidesProviderTests(unittest.TestCase):
    def setUp(self):
        self.grant = p.GoogleSlidesGrant(
            p.NAMESPACE,
            ACCOUNT,
            SUBJECT,
            7,
            3,
            p.SCOPES,
            (
                p.SlidesPresentationBinding(PRESENTATION, (PAGE,)),
                p.SlidesPresentationBinding(OTHER, (SECOND,)),
            ),
            TOKEN,
            NOW + 600,
        )
        self.authorized = True
        self.now = NOW

    @contextmanager
    def fixture(self, responses):
        server = FixtureServer(responses)
        session = LocalSession(server)
        connector = p.GoogleSlidesConnector(
            ACCOUNT,
            SUBJECT,
            7,
            3,
            lambda _: self.grant,
            session=session,
            clock=lambda: self.now,
            monotonic=lambda: 10.0,
        )
        try:
            yield server, connector
        finally:
            connector.close()
            session.close()
            server.close()
            self.assertFalse(server.unexpected)
            self.assertEqual(server.responses, [])
            self.assertTrue(
                all(
                    call["auth"] == "Bearer " + TOKEN and call["method"] == "GET" and call["cookie"] is None
                    for call in server.calls
                )
            )

    def execute(self, connector, operation=p.PAGE_READ, args=PAGE_ARGS):
        return connector.execute(operation, args, "fixture-reviewed-id", lambda: self.authorized)

    def refused(self, responses, code, *, operation=p.PAGE_READ, args=PAGE_ARGS):
        with self.fixture(responses) as (_, connector):
            with self.assertRaisesRegex(ProviderError, code):
                self.execute(connector, operation, args)

    def test_bounded_presentation_metadata_viewer_revision_absent(self):
        slides = [slide(f"page:Metadata_{i:03d}", skipped=i == 5) for i in range(56)]
        title = PRIVATE_TITLE + "X" * 600
        with self.fixture(metadata_reads(metadata(slides=slides, revision=None, title=title))) as (
            server,
            connector,
        ):
            result = self.execute(connector, p.PRESENTATION_GET, META_ARGS)
            self.assertEqual(
                [call["path"] for call in server.calls], [IDENTITY_PATH, META_PATH, IDENTITY_PATH]
            )
            self.assertEqual(result.data["presentation"]["slide_count"], 56)
            self.assertEqual(len(result.data["slides"]), 50)
            self.assertEqual(result.data["coverage"]["omitted_slide_ids"], 6)
            self.assertTrue(result.data["slides"][5]["is_skipped"])
            self.assertIsNone(result.data["presentation"]["revision_id"])
            self.assertFalse(result.data["complete"])
            self.assertTrue(result.data["coverage"]["title_truncated"])
            serialized = json.dumps(result.as_dict())
            for private in (TOKEN, "private-email", "PRIVATE OWNER", "page:Metadata_055"):
                self.assertNotIn(private, serialized)
            reply = p.render_slides_receipt(p.PRESENTATION_GET, META_ARGS, result)
            self.assertIn("56 slides", reply)
            self.assertIn("6 additional slide IDs", reply)
            self.assertNotIn(PRIVATE_TITLE, reply)
            self.assertTrue(plan.receipt_matches(self.grant, META_ARGS, result.data))
            self.assertFalse(plan.matches_admitted(self.grant, META_ARGS | {"page_id": "page:Metadata_005"}))

    def test_empty_presentation_and_revision_are_honest_metadata_only(self):
        value = metadata(slides=[])
        del value["slides"]
        with self.fixture(metadata_reads(value)) as (_, connector):
            result = self.execute(connector, p.PRESENTATION_GET, META_ARGS)
            self.assertEqual(result.data["presentation"]["slide_count"], 0)
            self.assertEqual(result.data["presentation"]["revision_id"], REVISION)
            self.assertTrue(result.data["complete"])
            self.assertFalse(result.data["coverage"]["full_deck_claim"])
            self.assertIn("No slide text", p.render_slides_receipt(p.PRESENTATION_GET, META_ARGS, result))

    def test_exact_page_membership_beyond_metadata_preview_and_literal_utf16(self):
        slides = [slide(f"page:NotRetained_{i:03d}") for i in range(54)] + [slide(PAGE, skipped=True)]
        before = metadata(slides=slides, revision=None)
        parts = [{"endIndex": 4}, literal("A😀"), {"startIndex": 3, "endIndex": 4}, literal(PRIVATE_TEXT, 4)]
        value = page(
            {"objectId": "image:Fixture"},
            shape(SHAPE, *parts),
            {"objectId": "group:Fixture"},
            shape("shape:Second", literal("नमस्ते\n")),
            revision=None,
            page_type=None,
            skipped=True,
        )
        with self.fixture(page_reads(value, before=before)) as (server, connector):
            result = self.execute(connector)
            self.assertEqual(
                [call["path"] for call in server.calls],
                [IDENTITY_PATH, META_PATH, PAGE_PATH, META_PATH, IDENTITY_PATH],
            )
            self.assertEqual(result.data["membership"]["ordinal"], 55)
            self.assertTrue(result.data["membership"]["is_skipped"])
            self.assertIsNone(result.data["page"]["page_type_observed"])
            self.assertEqual(result.data["page"]["revision_state"], "not-provided")
            runs = result.data["page"]["runs"]
            self.assertEqual([row["element_ordinal"] for row in runs], [2, 2, 4])
            self.assertEqual(runs[0]["end_index"], 3)
            self.assertEqual(runs[1]["start_index"], 4)
            self.assertEqual(runs[1]["text"]["text"], PRIVATE_TEXT)
            cov = result.data["page"]["coverage"]
            self.assertEqual(cov["non_run_descriptors"], 2)
            self.assertEqual(cov["elements_without_literal_runs"], 2)
            self.assertFalse(cov["full_slide_text_claim"])
            self.assertFalse(cov["visual_order_claim"])
            serialized = json.dumps(result.as_dict())
            for private in (TOKEN, "page:NotRetained_053", "private-email", "image:Fixture", "group:Fixture"):
                self.assertNotIn(private, serialized)
            self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, result.data))
            reply = p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, result)
            self.assertIn("3 bounded direct text runs from slide 55 of 55", reply)
            self.assertIn("did not provide a revision ID", reply)
            self.assertNotIn(PRIVATE_TEXT, reply)

    def test_revision_consistency_and_empty_direct_page(self):
        with self.fixture(page_reads(page())) as (_, connector):
            result = self.execute(connector)
            self.assertEqual(result.data["page"]["revision_state"], "consistent-observation")
            self.assertEqual(result.data["page"]["runs"], [])
            self.assertFalse(result.data["complete"])
            self.assertIn(
                "0 bounded direct text runs", p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, result)
            )
        for revision in (None, "changed-revision"):
            self.refused(
                [identity(), metadata_response(), page_response(page(revision=revision))],
                "revision-changed-or-unverified",
            )

    def test_unadmitted_pair_wrong_page_or_not_member_never_reads_other_page(self):
        self.refused([], "item-not-admitted", args={"presentation_id": PRESENTATION, "page_id": SECOND})
        self.refused([], "item-not-admitted", args={"presentation_id": OTHER, "page_id": PAGE})
        self.refused(
            [],
            "invalid-arguments",
            args={"presentation_id": PRESENTATION, "page_id": "https://example.invalid"},
        )
        self.refused([identity(), metadata_response(metadata(slides=[slide(SECOND)]))], "page-not-member")
        for value in (
            page(page_type="NOTES"),
            page(page_type="MASTER"),
            page(objectId=SECOND),
            page(skipped=True),
        ):
            self.refused([identity(), metadata_response(), page_response(value)], "page-mismatch")

    def test_masked_out_notes_comments_images_style_groups_tables_fail_closed(self):
        malformed_pages = (
            page(notesProperties={"speakerNotesObjectId": "private"}),
            page(comments=[{"text": "PRIVATE"}]),
            page({"objectId": SHAPE, "image": {"contentUrl": "https://example.invalid/secret"}}),
            page({"objectId": SHAPE, "elementGroup": {"children": []}}),
            page({"objectId": SHAPE, "table": {"tableRows": []}}),
            page(
                shape(
                    SHAPE,
                    literal(
                        "abc",
                        textRun={"content": "abc", "style": {"link": {"url": "https://example.invalid"}}},
                    ),
                )
            ),
            page(shape(SHAPE, {"endIndex": 1, "autoText": {"content": "PRIVATE"}})),
        )
        for value in malformed_pages:
            with self.subTest(keys=list(value)):
                self.refused(
                    [identity(), metadata_response(), page_response(value)],
                    "(?:response-invalid|page-mismatch)",
                )
        self.refused(
            [identity(), metadata_response(metadata(masters=[{"objectId": "master1"}]))],
            "presentation-mismatch",
        )

    def test_text_range_shape_and_slide_identity_fail_on_corruption(self):
        malformed = (
            (page(shape(SHAPE, literal("😀", endIndex=1))), "text-range-invalid"),
            (page(shape(SHAPE, literal("abc"), literal("def", 1))), "text-range-invalid"),
            (page(shape(SHAPE, literal("x", startIndex=True))), "text-range-invalid"),
            (page(shape(SHAPE, literal("x")), shape(SHAPE, literal("y"))), "duplicate-element"),
            (page(shape(PAGE, literal("x"))), "duplicate-element"),
        )
        for value, code in malformed:
            with self.subTest(code=code):
                self.refused([identity(), metadata_response(), page_response(value)], code)
        before = metadata(slides=[slide(PAGE), slide(SECOND)])
        self.refused(
            [identity(), metadata_response(before), page_response(page(shape(SECOND, literal("x"))))],
            "duplicate-element",
        )
        self.refused([identity(), metadata_response(metadata(slides=[slide(), slide()]))], "duplicate-page")

    def test_page_preview_caps_validate_all_returned_runs(self):
        parts = [literal("X" * 1500, i * 1500) for i in range(15)]
        with self.fixture(page_reads(page(shape(SHAPE, *parts)))) as (_, connector):
            result = self.execute(connector)
            cov = result.data["page"]["coverage"]
            self.assertEqual(cov["literal_runs_returned"], 15)
            self.assertEqual(cov["projected_runs"], 12)
            self.assertEqual(cov["omitted_runs"], 3)
            self.assertEqual(cov["truncated_runs"], 12)
            self.assertEqual(cov["projected_characters"], 12000)
            self.assertEqual(cov["omitted_characters"], 10500)
            self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, result.data))
            self.assertIn("omitted or shortened", p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, result))
        parts = [literal("x", i) for i in range(101)]
        with self.fixture(page_reads(page(shape(SHAPE, *parts)))) as (_, connector):
            result = self.execute(connector)
            self.assertEqual(result.data["page"]["coverage"]["omitted_runs"], 1)
        parts[-1] = literal("😀", 100, endIndex=101)
        self.refused(
            [identity(), metadata_response(), page_response(page(shape(SHAPE, *parts)))], "text-range-invalid"
        )

    def test_metadata_page_element_and_text_descriptor_wire_limits(self):
        slides = [slide(f"page:TooMany_{index:04d}") for index in range(p.MAX_PROVIDER_SLIDES + 1)]
        self.refused(
            [identity(), metadata_response(metadata(slides=slides))],
            "metadata-limit",
            operation=p.PRESENTATION_GET,
            args=META_ARGS,
        )
        elements = [
            {"objectId": f"shape:TooMany_{index:04d}"} for index in range(p.MAX_PROVIDER_ELEMENTS + 1)
        ]
        self.refused([identity(), metadata_response(), page_response(page(*elements))], "page-limit")
        parts = [{} for _ in range(p.MAX_PROVIDER_DESCRIPTORS + 1)]
        self.refused(
            [identity(), metadata_response(), page_response(page(shape(SHAPE, *parts)))], "page-limit"
        )
        oversized = [literal("X" * p.MAX_RAW_RUN, index * p.MAX_RAW_RUN) for index in range(16)]
        self.refused(
            [identity(), metadata_response(), page_response(page(shape(SHAPE, *oversized)))], "page-limit"
        )

    def test_presentation_order_membership_title_or_revision_drift_discard_page(self):
        before = metadata(slides=[slide(PAGE), slide(SECOND)])
        for after in (
            metadata(slides=[slide(SECOND), slide(PAGE)]),
            metadata(slides=[slide(SECOND)]),
            metadata(slides=[slide(PAGE), slide(SECOND)], title="Changed title"),
            metadata(slides=[slide(PAGE), slide(SECOND)], revision="newer"),
        ):
            self.refused(
                [
                    identity(),
                    metadata_response(before),
                    page_response(page(shape(SHAPE, literal("private")))),
                    metadata_response(after),
                ],
                "presentation-changed",
            )

    def test_subject_scope_expiry_and_revocation_fence_before_after(self):
        for value in (identity(sub=OTHER_SUBJECT), identity(email_verified=False)):
            self.refused([value], "identity-mismatch")
        self.refused(
            [
                identity(),
                metadata_response(),
                page_response(page()),
                metadata_response(),
                identity(sub=OTHER_SUBJECT),
            ],
            "identity-mismatch",
        )
        self.authorized = False
        self.refused([], "permission-revoked")
        self.authorized = True
        original = self.grant
        self.grant = replace(original, scopes=p.SCOPES | {"https://www.googleapis.com/auth/drive.readonly"})
        self.refused([], "scope-missing-or-unapproved")
        self.grant = replace(original, expires_at=NOW)
        self.refused([], "reconnect-required")
        self.grant = original

        def revoke():
            self.authorized = False

        self.refused(
            [identity(), metadata_response(), page_response(page(), hook=revoke)], "permission-revoked"
        )
        self.authorized = True

        def changed():
            self.grant = replace(original, revision=8)

        self.refused(
            [identity(), metadata_response(), page_response(page(), hook=changed)], "connection-changed"
        )

    def test_refuses_redirect_rate_limit_duplicate_json_no_retry(self):
        self.refused(
            [
                response(
                    IDENTITY_PATH, {}, status=302, headers={"Location": "https://example.invalid/no-fetch"}
                )
            ],
            "http-error",
        )
        self.refused([response(IDENTITY_PATH, {}, status=429, headers={"Retry-After": "60"})], "rate-limited")
        self.refused([response(IDENTITY_PATH, b'{"sub":"first","sub":"second"}')], "response-invalid")
        self.refused([response(IDENTITY_PATH, {}, headers={"Content-Encoding": "gzip"})], "response-invalid")

    def test_serialized_receipt_host_epoch_and_projected_counts_current_binding(self):
        with self.fixture(page_reads(page(shape(SHAPE, literal("A😀"), literal(PRIVATE_TEXT, 3))))) as (
            _,
            connector,
        ):
            result = self.execute(connector)
            reply = p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, result)
            serialized = deepcopy(result.as_dict())
            serialized["data"]["task_epoch"] = 9
            self.assertEqual(p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, serialized), reply)
            self.assertTrue(plan.receipt_matches(self.grant, PAGE_ARGS, serialized["data"]))
            for mutation in (
                "wrong-parent",
                "wrong-page",
                "bad-range",
                "false-complete",
                "wrong-count",
                "raw-notes",
                "wrong-epoch",
                "missing-verified",
                "revision-forged",
                "membership-drift",
            ):
                bad = deepcopy(serialized)
                if mutation == "wrong-parent":
                    bad["data"]["presentation_id"] = OTHER
                if mutation == "wrong-page":
                    bad["data"]["page"]["page_id"] = SECOND
                if mutation == "bad-range":
                    bad["data"]["page"]["runs"][0]["end_index"] = 2
                if mutation == "false-complete":
                    bad["data"]["complete"] = True
                if mutation == "wrong-count":
                    bad["data"]["page"]["coverage"]["projected_runs"] = 9
                if mutation == "raw-notes":
                    bad["data"]["page"]["notes"] = "PRIVATE"
                if mutation == "wrong-epoch":
                    bad["data"]["task_epoch"] = True
                if mutation == "missing-verified":
                    del bad["verified"]
                if mutation == "revision-forged":
                    bad["data"]["page"]["revision_id"] = "other"
                if mutation == "membership-drift":
                    bad["data"]["membership"]["ordinal"] = 999
                self.assertIsNone(p.render_slides_receipt(p.PAGE_READ, PAGE_ARGS, bad))
                if mutation != "missing-verified":
                    self.assertFalse(plan.receipt_matches(self.grant, PAGE_ARGS, bad["data"]))
            self.assertFalse(
                plan.receipt_matches(
                    replace(self.grant, presentations=(p.SlidesPresentationBinding(PRESENTATION, ()),)),
                    PAGE_ARGS,
                    result.data,
                )
            )

    def test_closed_literal_plan_exact_page_pair_not_number_url_or_implicit_target(self):
        self.assertEqual(
            plan.exact_arguments(
                f"Read Google Slides metadata for presentation ID {PRESENTATION}", p.PRESENTATION_GET
            ),
            META_ARGS,
        )
        self.assertEqual(
            plan.exact_arguments(
                f'Show Google Slides text from presentation ID "{PRESENTATION}" page ID "{PAGE}".',
                p.PAGE_READ,
            ),
            PAGE_ARGS,
        )
        masked = plan.mask_literals(
            f"Read Google Slides text from presentation ID {PRESENTATION} page ID {PAGE}"
        )
        self.assertNotIn(PRESENTATION, masked)
        self.assertNotIn(PAGE, masked)
        for text in (
            "Read slide 3 from my deck",
            f"Read Google Slides text from presentation ID {PRESENTATION} page ID 3",
            f"Read Google Slides text from presentation ID {PRESENTATION} page ID {PAGE} and edit it",
            f"Read Google Slides text from presentation ID {PRESENTATION} page ID {PAGE} or {SECOND}",
            f"Read Google Slides text from presentation ID https://docs.google.com/presentation/d/{PRESENTATION} page ID {PAGE}",
            f"Read Google Slides text from presentation ID {PRESENTATION}",
        ):
            self.assertIsNone(plan.exact_arguments(text, p.PAGE_READ))
