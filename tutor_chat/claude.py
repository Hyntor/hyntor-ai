"""Calling Claude: one client and one set of settings for everything that asks it a question.

The 1:1 tutor (tutor/provider.py) and the class room (tutor/rooms.py) both answer a student, and
both want the same model, the same budget and the same client. Keeping that here means the two
cannot drift apart - a model change is one edit, not several.

It began as the seam between the Django site and the Streamlit tutor service, which is why it sits
under tutor_chat/ rather than in the tutor app. ADR-0015 removed that service; the module stayed
where it was so the move did not churn every import in the same change.

There is deliberately no retry helper here. The SDK retries a 429 or a 5xx itself, with backoff,
and raises a 4xx straight away - a bad key or an unknown model fails the same way however many
times it is sent. Writing that again by hand would be a second, worse copy of it.
"""

import logging
import os

# The model answering students. The current Opus: the strongest general model, which is what a
# tutor that has to be correct about course material wants.
DEFAULT_MODEL = "claude-haiku-5-5"

# How hard the model works, traded against cost and how long the student waits. "medium" is the
# balance point for short tutoring replies; "low" is faster and cheaper, "high" more thorough.
EFFORT = "medium"

# Thinking tokens come out of this same budget, so a tight cap can spend the whole allowance on
# reasoning and leave no visible text. Deliberately generous: only tokens actually produced are
# billed, and a hint is short.
MAX_TOKENS = 8000

# Re-runs a declined request on another model inside the same call (see generate).
FALLBACK_BETA = "server-side-fallback-2026-07-01"

log = logging.getLogger(__name__)

_client = None


def model() -> str:
    """Which model to call.

    Read on every call rather than once at import, so the value is whatever the environment says
    now. A module-level constant would freeze whatever was set before `load_dotenv()` ran, which
    in an imported module is nothing at all.
    """
    return os.environ.get("ANTHROPIC_MODEL") or DEFAULT_MODEL


def is_configured() -> bool:
    """Whether an Anthropic key is available.

    Checked rather than assumed, so both services can still render a working page with a clear
    placeholder reply when no key is set (G6). A missing key is a setup state, not a crash.
    """
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def client():
    """The one client for this process, built on first use.

    Kept in a module global rather than rebuilt per call, and that is load-bearing rather than a
    speed-up: a throwaway client can be collected mid-request, which closes its connection pool
    and fails the call with "Cannot send a request, as the client has been closed."
    """
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(max_retries=3)
    return _client


class Declined(Exception):
    """Every model in the chain refused to answer. Rare on coursework, but not a crash."""


def generate(system: str, messages: list[dict]) -> str:
    """Claude's reply as plain text.

    `messages` is the conversation in the API's own shape: dicts of role ("user" or "assistant")
    and content, oldest first, starting with the student.

    Raises `Declined` if the request was refused, and whatever the SDK raises if the service could
    not be reached. Both are the caller's to turn into something a student should read, because
    what to say depends on which page they are on.
    """
    response = client().beta.messages.create(
        model=model(),
        max_tokens=MAX_TOKENS,
        system=system,
        output_config={"effort": EFFORT},
        # If a safety classifier declines the question, the same request is re-run on another
        # model inside this one call, so a false positive on coursework reads as an answer rather
        # than as silence.
        betas=[FALLBACK_BETA],
        fallbacks="default",
        messages=messages,
    )

    if response.stop_reason == "refusal":
        raise Declined(getattr(response.stop_details, "explanation", "") or "refused")

    # A reply arrives as a list of blocks; the text ones are what the student reads. Thinking
    # blocks come back empty by default and are skipped here.
    return "".join(block.text for block in response.content if block.type == "text").strip()
