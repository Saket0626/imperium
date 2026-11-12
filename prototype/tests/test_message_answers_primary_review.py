"""Primary independent regression for private model-error exception contexts."""
import threading
import traceback
import unittest
from unittest.mock import Mock
from imperium.message_answers import MessageAnswers
from tests.test_message_answers import MessageAnswerTests

class ErrorIsolationTests(MessageAnswerTests):
    def test_model_failure_cannot_reappear_in_cancellation_or_revoke_traceback(self):
        for boundary in ('cancel', 'revoke', 'ordinary'):
            with self.subTest(boundary=boundary):
                self.setUp()
                event=threading.Event()
                def fail(*args, **kwargs):
                    if boundary=='cancel': event.set()
                    if boundary=='revoke': self.broker.revoke(self.grant_id)
                    raise OSError('SYNTHETIC-PRIVATE-MODEL-ERROR-CANARY')
                self.runtime.complete.side_effect=fail
                try:
                    MessageAnswers(self.broker,self.runtime).answer(self.source_id,'When?',event)
                except Exception as error:
                    rendered=''.join(traceback.format_exception(type(error),error,error.__traceback__))
                    self.assertNotIn('SYNTHETIC-PRIVATE-MODEL-ERROR-CANARY',rendered)
                    self.assertIsNone(error.__context__)
                else: self.fail('model failure published a result')
