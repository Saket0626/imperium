"""Provider boundaries: explicit evidence and safe recovery semantics."""

from dataclasses import dataclass, field
from typing import Any


class ProviderError(Exception):
    """Safe public category; never include tokens, response bodies or request URLs."""

    def __init__(self, code: str, *, retryable: bool = False, uncertain: bool = False):
        super().__init__(code)
        self.code = code
        self.retryable = retryable
        self.uncertain = uncertain


@dataclass
class Evidence:
    provider: str
    operation: str
    external_id: str | None
    retrieved_at: str
    data: dict[str, Any] = field(default_factory=dict)
    verified: bool = True

    def as_dict(self):
        return dict(
            provider=self.provider,
            operation=self.operation,
            external_id=self.external_id,
            retrieved_at=self.retrieved_at,
            data=self.data,
            verified=self.verified,
        )
