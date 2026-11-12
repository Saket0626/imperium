"""Independent publication-boundary check over the peer selector."""
import json
import threading
import unittest
from unittest.mock import patch
from imperium.chat_intent_selector import ChatIntentSelector, SelectorRefused
from imperium.local_model import FixtureCompletion


class Runtime:
    def complete(self,*args,**kwargs):return FixtureCompletion('{"intent":"none","args":{}}',.1)


class SelectorPublicationTests(unittest.TestCase):
    def test_cancel_during_validation_discards_legal_intent_and_explicit_none(self):
        for name in ('none','capabilities'):
            event=threading.Event()
            def parsed(*args):
                event.set();return {'intent':name,'args':{}}
            with patch('imperium.chat_intent_selector._parse_json',side_effect=parsed):
                with self.assertRaisesRegex(SelectorRefused,'canceled'):
                    ChatIntentSelector(Runtime()).select('synthetic request',None,event)


if __name__=='__main__':unittest.main()
