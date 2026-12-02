"""The seam the tutor calls for a reply (TUT-1, #25), grounded in the course library (TUT-5, #29).

A reply is produced from the session, the conversation so far, and the tier the server decided on.

**Where the answer comes from.** Before the model is asked anything, the student's question is run
against the course's shared materials (library/retrieval.py) and the passages that come back are put
in the system prompt. The passages are recorded against the reply as `MessageCitation` rows, so what
a reply was given is on the record and can be shown next to it.

Retrieval is by course, never by term: a student this autumn is answered from notes shared two years
ago, which is the whole point of a library that outlives the semester (G2).

When nothing in the library matches, the reply is marked `beyond_materials`. ADR-0004 asked for
exactly that - a question the materials cannot answer is answered from general knowledge and said to
be, rather than dressed up as if it came from the course.

The tier arrives as an argument rather than being worked out here, because it is decided in
tutor/tiers.py from the stored messages. A provider that computed its own tier would be a second
opinion on the one rule that must not have one. `tiers.instruction_for` is what tells the model how
much it may give away.

A failure is raised, never returned as text. `services.send_message` runs the whole exchange in one
transaction, so an exception rolls the student's message back and the tier does not move (F2).
Returning an apology as the reply would instead store a non-answer and quietly cost them a tier.
"""

import logging

from library import retrieval
from tutor import tiers
from tutor.models import MessageAuthorRole, TutorSession
from tutor_chat import claude

log = logging.getLogger(__name__)

NOT_CONFIGURED = "The AI is not connected on this site yet, so I cannot answer properly."

SYSTEM_PROMPT = (
    "You are Hyntor, a university study tutor. You are helping one student with their coursework. "
    "Be brief and concrete, and if you are unsure of something, say so rather than guessing."
)

# Added when retrieval found passages. Naming the document is what lets a student go and read the
# original instead of taking the tutor's word for it.
MATERIALS_PREAMBLE = (
    "\n\nBelow are passages from the documents students have shared in this course, from every term "
    "it has run - not only the current one. Use them when they are relevant, and when you do, name "
    "the document you are drawing on so the student can go and read it."
)

# Added when it found none, so the model does not imply the course materials back it up.
NO_MATERIALS_NOTE = (
    "\n\nThis course's shared documents have nothing on this question, so answer from general "
    "knowledge and say plainly that this goes beyond the material shared in the course."
)


class NoReply(RuntimeError):
    """The model was reached but produced nothing usable, so there is no reply to store."""


def _materials_section(chunks) -> str:
    """The retrieved passages, each labelled with the document it came from."""
    if not chunks:
        return NO_MATERIALS_NOTE

    passages = []
    for chunk in chunks:
        material = chunk.material
        passages.append(
            f'From "{material.title}" ({material.get_file_kind_display()}):\n{retrieval.passage_text(chunk)}'
        )

    return MATERIALS_PREAMBLE + "\n\n" + "\n\n".join(passages)


def system_prompt_for(session: TutorSession, tier: int | None, chunks) -> str:
    """What the model is told before it sees the conversation."""
    parts = [SYSTEM_PROMPT, f"The course is {session.course.code} {session.course.title}."]

    # Empty in concept mode, where explaining an idea is not doing someone's homework.
    instruction = tiers.instruction_for(tier)
    if instruction:
        parts.append("This is graded work, so you may only give this much away, and no more: " + instruction)

    return "\n\n".join(parts) + _materials_section(chunks)


def reply_for(session: TutorSession, history: list[dict], tier: int | None):
    """The assistant's reply, and the passages it was given.

    Returns `(text, chunks)`. `services.send_message` stores the text and records the chunks as
    citations; a reply with no chunks is marked as going beyond the course materials.

    `tier` is None in concept mode, or 1 to MAX_TIER_SERVED in assignment mode.
    """
    if not claude.is_configured():
        # A missing key is a setup state, not a failure: the site says so rather than erroring.
        return NOT_CONFIGURED, []

    question = next((m["content"] for m in reversed(history) if m["role"] == MessageAuthorRole.STUDENT), "")
    chunks = retrieval.relevant_chunks(session.course, question)

    messages = [
        {
            "role": "user" if m["role"] == MessageAuthorRole.STUDENT else "assistant",
            "content": m["content"],
        }
        for m in history
    ]

    reply = claude.generate(system_prompt_for(session, tier, chunks), messages)
    if not reply:
        # Thinking shares the token budget with the answer, so an exhausted budget can come back
        # with no text at all. Raised rather than stored, so the student can simply ask again.
        log.error("Claude returned no text for tutor session %s", session.pk)
        raise NoReply("the model returned no text")

    return reply, chunks
