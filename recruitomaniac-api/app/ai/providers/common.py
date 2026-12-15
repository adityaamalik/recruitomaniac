"""What every provider's `ask()` returns, or raises when it goes wrong."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Reply:
    """A model's answer, before it's checked against the feature's format."""

    text: str  # should be JSON in the format we asked for
    input_tokens: int  # what we sent
    output_tokens: int  # what the model wrote, including its "thinking"
    finish_reason: str  # why it stopped, such as "STOP" or "length"


class ProviderError(Exception):
    """The provider couldn't give an answer.

    - description: short, for the `ai_calls.error` column, such as "429 Too Many
      Requests". Never the provider's full message: it can repeat what we sent.
    - temporary: True when trying again may work (busy, timeout...), False for a
      mistake in our request (wrong key, unknown model...).
    """

    def __init__(self, description: str, *, temporary: bool):
        super().__init__(description)
        self.description = description
        self.temporary = temporary
