"""Closed read-only chat intent contract for selector output.

This module only describes and validates. It does not execute tools, call a
model, read sources, keep history or confer any grant. The selected kind is an
eligibility fact supplied by the host; it is not a source id, receipt or grant.
A selection that passes validation is a legal intent name for that kind, not a
correct reading of the user's request.
"""
from dataclasses import dataclass
from types import MappingProxyType

KINDS = ('text', 'message', 'calendar', 'canvas')
AUTHORITIES = ('read', 'proposal')


class IntentRefused(ValueError):
    """Selection or kind outside the closed contract. Carries no input text."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Intent:
    name: str
    kinds: frozenset        # eligible selected kinds; None (nothing selected) is eligible only when any_kind
    any_kind: bool          # eligible with no selection and with every kind
    authority: str          # 'read' or 'proposal'; never write or external
    model_kinds: frozenset  # kinds for which the current host handler invokes the local model

    def eligible(self, selected_kind):
        return self.any_kind or selected_kind in self.kinds

    def needs_model(self, selected_kind):
        return selected_kind in self.model_kinds


def _intent(name, kinds=None, authority='read', model_kinds=()):
    every = kinds is None
    return Intent(name, frozenset(KINDS if every else kinds), every, authority, frozenset(model_kinds))


REGISTRY = MappingProxyType({intent.name: intent for intent in (
    _intent('capabilities'),
    _intent('context.reviewed'),
    _intent('day.reviewed', authority='proposal'),
    _intent('profile.read'),
    _intent('source.preview', ('text', 'message', 'calendar', 'canvas')),
    _intent('source.candidates', ('text', 'message', 'calendar'), model_kinds=('text', 'message')),
    _intent('source.links', ('text', 'message')),
    _intent('message.sitting', ('message',), model_kinds=('message',)),
    _intent('message.registration', ('message',), model_kinds=('message',)),
    _intent('message.answer', ('message',), model_kinds=('message',)),
    _intent('calendar.project', ('calendar',)),
    _intent('canvas.review', ('canvas',)),
)})


def _kind(selected_kind):
    if selected_kind is None:
        return None
    if type(selected_kind) is not str or selected_kind not in KINDS:
        raise IntentRefused('selected-kind')
    return selected_kind


def eligible_intents(selected_kind):
    """Registry-ordered names eligible for this selected kind (None = nothing selected)."""
    kind = _kind(selected_kind)
    return tuple(name for name, intent in REGISTRY.items() if intent.eligible(kind))


def validate_selection(value, selected_kind):
    """Return the registry Intent for an exact {"intent": name, "args": {}} selection."""
    kind = _kind(selected_kind)
    if type(value) is not dict or len(value) != 2 or any(type(key) is not str for key in value):
        raise IntentRefused('selection-shape')
    if set(value) != {'intent', 'args'}:
        raise IntentRefused('selection-shape')
    name, args = value['intent'], value['args']
    if type(name) is not str:
        raise IntentRefused('intent-name')
    if type(args) is not dict or args:
        raise IntentRefused('intent-args')
    intent = REGISTRY.get(name)
    if intent is None:
        raise IntentRefused('intent-unknown')
    if not intent.eligible(kind):
        raise IntentRefused('intent-ineligible')
    return intent
