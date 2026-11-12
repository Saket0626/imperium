import base64
from email import policy
from email.parser import BytesParser
import json
import unittest
from unittest.mock import Mock

from imperium.simulated_email import EmailSend, GmailProvider
from tests import test_contact_draft_chat as drafts


class GmailSendTests(unittest.TestCase):
    setUp = drafts.DraftHTTPTests.setUp
    tearDown = drafts.DraftHTTPTests.tearDown
    post = drafts.DraftHTTPTests.post
    bind = drafts.DraftHTTPTests.bind

    def configure(self):
        row, _, binding = self.bind()
        fields = dict(id=row["id"], kind="text", binding_id=binding["binding_id"],
                      body="Please explain exercise 11.\nTo: not-a-header@example.com")
        connection = Mock()
        connect = Mock(return_value=connection)
        provider = GmailProvider("sender@example.com", "fixture-token", connect=connect)
        self.server.gmail_sender = provider.sender
        self.server.gmail_email = EmailSend(self.server.broker.root / "gmail-send.sqlite3", provider)
        return fields, connection, connect

    def test_gmail_api_acceptance_and_replay(self):
        fields, connection, connect = self.configure()
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"id":"gmail-message-id"}'
        self.assertEqual(self.post(dict(fields, cmd="local-draft"))[1]["gmail_sender"], "sender@example.com")
        command = dict(fields, cmd="gmail-send", authorized=True)
        self.assertEqual(self.post(command, token="wrong")[0], 403)
        self.assertEqual(self.post(dict(command, authorized=False))[1]["status"], "rejected")
        expected = {"status": "gmail-accepted", "receipt": "gmail-message-id"}
        self.assertEqual(self.post(command)[1], expected)
        self.assertEqual(self.post(command)[1], expected)
        self.assertEqual(self.post(dict(fields, cmd="gmail-check"))[1], expected)
        connect.assert_called_once_with("gmail.googleapis.com", timeout=10)
        connection.request.assert_called_once()
        method, path, body, headers = connection.request.call_args.args
        self.assertEqual((method, path), ("POST", "/gmail/v1/users/me/messages/send"))
        self.assertEqual(headers["Authorization"], "Bearer fixture-token")
        mail = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(json.loads(body)["raw"]))
        self.assertEqual(str(mail["From"]), "sender@example.com")
        self.assertEqual(mail.get_all("To"), ["prof@example.com"])
        self.assertEqual(mail.get_content().splitlines(), fields["body"].splitlines())
        self.predictor.complete.assert_not_called()

    def test_lost_response_never_reposts(self):
        fields, connection, _ = self.configure()
        connection.getresponse.side_effect = TimeoutError("private transport detail")
        send = dict(fields, cmd="gmail-send", authorized=True)
        unknown = {"status": "outcome-unknown", "receipt": None}
        self.assertEqual(self.post(send)[1], unknown)
        self.assertEqual(self.post(dict(fields, cmd="gmail-check"))[1], unknown)
        self.assertEqual(self.post(send)[1], unknown)
        connection.request.assert_called_once()

    def test_definitive_provider_refusal_stays_closed(self):
        fields, connection, _ = self.configure()
        response = connection.getresponse.return_value
        response.status = 403
        response.getheader.return_value = "application/json; charset=utf-8"
        response.read.return_value = b'{"error":{"code":403,"errors":[{"reason":"domainPolicy"}]}}'
        command = dict(fields, cmd="gmail-send", authorized=True)
        expected = {"status": "gmail-refused", "receipt": None}
        self.assertEqual(self.post(command)[1], expected)
        self.assertEqual(self.post(dict(fields, cmd="gmail-check"))[1], expected)
        self.assertEqual(self.post(command)[1], expected)
        connection.request.assert_called_once()

    def test_gmail_is_disabled_by_default(self):
        row, _, binding = self.bind()
        fields = dict(id=row["id"], kind="text", binding_id=binding["binding_id"], body="Test")
        self.assertNotIn("gmail_sender", self.post(dict(fields, cmd="local-draft"))[1])
        self.assertEqual(self.post(dict(fields, cmd="gmail-send", authorized=True))[1]["reason"],
                         "gmail-not-configured")
