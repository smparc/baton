"""The one place Baton talks to a model.

BATON_LLM=mock    (default) answers written in advance, see mock.py. No account, no AI.
BATON_LLM=claude  calls the Claude API. Needs an account with credits: sign in with
                  `ant auth login` or set ANTHROPIC_API_KEY.

The live mode is written but has not yet been run against the real model.
"""

from __future__ import annotations

import os
from typing import TypeVar

from pydantic import BaseModel, ValidationError

MODEL = os.environ.get("BATON_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("BATON_EFFORT", "medium")

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model could not answer. The app shows this; nothing reaches the card."""


class ClaudeLLM:
    name = f"live: {MODEL}"
    live = True

    def __init__(self):
        import anthropic
        self._anthropic = anthropic
        self._client = anthropic.Anthropic(timeout=60.0)

    def ask(self, system: str, user: str, schema: type[T]) -> T:
        a = self._anthropic
        try:
            response = self._client.beta.messages.parse(
                model=MODEL,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,                       # answers must fit the schema
                output_config={"effort": EFFORT},
                betas=["server-side-fallback-2026-07-01"],  # if the model declines, the API
                fallbacks="default",                        # retries on a fallback model
            )
        except a.AuthenticationError as e:
            raise LLMError("Not signed in. Run `ant auth login` or set ANTHROPIC_API_KEY.") from e
        except a.RateLimitError as e:
            raise LLMError("Rate limited by the API. Wait a moment and try again.") from e
        except a.APIStatusError as e:
            raise LLMError(f"The API returned an error ({e.status_code}): {e.message}") from e
        except a.APIConnectionError as e:
            raise LLMError("Could not reach the API. Check the network.") from e
        except ValidationError as e:    # cut off, or not quite the schema
            raise LLMError("The model returned an answer that didn't fit the schema.") from e
        except TypeError as e:          # the SDK raises this when it finds no credentials
            raise LLMError("No credentials found. Run `ant auth login` or set "
                           "ANTHROPIC_API_KEY.") from e
        if response.stop_reason == "refusal":
            raise LLMError("The model declined to answer.")
        if response.parsed_output is None:
            raise LLMError("The model returned no usable answer.")
        return response.parsed_output


def make_llm(mode: str | None = None):
    from .mock import MockLLM
    mode = mode or os.environ.get("BATON_LLM", "mock")
    modes = {"mock": MockLLM, "claude": ClaudeLLM}
    if mode not in modes:
        raise SystemExit(f"BATON_LLM must be one of {', '.join(modes)}; got {mode!r}")
    return modes[mode]()
