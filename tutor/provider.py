"""The seam the tutor calls for a reply (TUT-1, #25).

A reply is produced from the session, the conversation so far, and the tier the server decided on.
The grounded prompt that wraps retrieved course passages is still TUT-5 (#29); until then the
model answers from the conversation alone.

The tier arrives as an argument rather than being worked out here, because it is decided in
tutor/tiers.py from the stored messages. A provider that computed its own tier would be a second
opinion on the one rule that must not have one. `tiers.instruction_for` is what tells the model how
much it may give away - and the hard cap on the output is still TUT-5's to apply in our own code
(#29), because a prompt can be talked around and this one is not the last word.

A failure is raised, never returned as text. `services.send_message` runs the whole exchange in one
transaction, so an exception rolls the student's message back and the tier does not move (F2).
Returning an apology as the reply would instead store a non-answer and quietly cost them a tier.
"""

import logging

from tutor import tiers
from tutor.models import MessageAuthorRole, TutorSession
from tutor_chat import claude

log = logging.getLogger(__name__)

NOT_CONFIGURED = "The AI is not connected on this site yet, so I cannot answer properly."

# Kept apart from the Streamlit page's prompt in tutor_chat/tutor.py on purpose: that page asks for
# a hint and then relents if pressed, while here the server has already decided how much this reply
# may give away, and says so below.
SYSTEM_PROMPT = (
    "You are Hyntor, a university study tutor. You are helping one student with their coursework. "
    "Be brief and concrete, and if you are unsure of something, say so rather than guessing."
)


class NoReply(RuntimeError):
    """The model was reached but produced nothing usable, so there is no reply to store."""


def _system_prompt(session: TutorSession, tier: int | None) -> str:
    """What the model is told before it sees the conversation."""
    parts = [SYSTEM_PROMPT, f"The course is {session.course.code} {session.course.title}."]

    # Empty in concept mode, where explaining an idea is not doing someone's homework.
    instruction = tiers.instruction_for(tier)
    if instruction:
        parts.append("This is graded work, so you may only give this much away, and no more: " + instruction)

    return "\n\n".join(parts)


def reply_for(session: TutorSession, history: list[dict], tier: int | None) -> str:
    """The assistant's reply to the last student message in history.

    `tier` is None in concept mode, or 1 to MAX_TIER_SERVED in assignment mode.
    """
    if not claude.is_configured():
        # A missing key is a setup state, not a failure: the site says so rather than erroring.
        return NOT_CONFIGURED

    messages = [
        {
            "role": "user" if m["role"] == MessageAuthorRole.STUDENT else "assistant",
            "content": m["content"],
        }
        for m in history
    ]

    reply = claude.generate(_system_prompt(session, tier), messages)
    if not reply:
        # Thinking shares the token budget with the answer, so an exhausted budget can come back
        # with no text at all. Raised rather than stored, so the student can simply ask again.
        log.error("Claude returned no text for tutor session %s", session.pk)
        raise NoReply("the model returned no text")

    return reply
