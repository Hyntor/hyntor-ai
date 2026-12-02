"""The class room: a shared chat for one course in one term, with the tutor in it (ADR-0014).

Three rules shape this module, and all three are decisions rather than implementation details.

**The tutor speaks only when addressed.** A message mentioning `@tutor` gets a reply; everything
else is students talking to each other and costs nothing. Answering every message would spend quota
on "anyone else stuck?" and talk over the discussion the room exists for.

**A room is concept-only.** There are no hint tiers here. `tutor/tiers.py` decides how much a reply
may give away by counting replies in one student's session, and a ladder shared by thirty people is
not a ladder: the first student to ask three times would unlock the fullest answer for the class.
So the room explains ideas and declines to produce graded work, and `SYSTEM_PROMPT` says so. Being
honest about what that is worth: it is a prompt, and tiers.py is explicit that a prompt can be
talked around. The room is not a safe place for assignment help, and the private session - where the
tier is enforced in our own code - is still where that belongs.

**The student's message survives a provider failure.** The 1:1 session rolls the whole exchange back
when the model cannot be reached, because storing an apology would cost the student a tier (F2).
A room has no tier to protect and several people watching, so the message is kept and the failure is
reported. Same provider, opposite handling, for a reason that only exists in one of the two places.
"""

import logging

from django.db import transaction
from django.db.models import Max

from courses.models import Course
from library import retrieval
from tutor.models import CourseRoom, MessageAuthorRole, RoomMessage, RoomMessageSource
from tutor_chat import claude

log = logging.getLogger(__name__)

# How the tutor is called into the conversation. Matched anywhere in the message and case
# insensitively, so "@Tutor" and "hey @tutor, why..." both work - a chat is not a command line.
TUTOR_MENTION = "@tutor"

# How many of the room's most recent messages the tutor is shown. A class room runs for a whole
# term; sending all of it would cost more every week and bury the question being asked.
CONTEXT_MESSAGES = 50

SYSTEM_PROMPT = (
    "You are Hyntor, a university study tutor taking part in a group chat with the students of one "
    "course. Several students talk to each other here and you are one participant, not the host: "
    "answer the message that addressed you and do not try to reply to everything else.\n\n"
    "Each student message is prefixed with the name of the person who wrote it. Address people by "
    "name when it helps, and keep replies short - this is a chat, not an essay.\n\n"
    "This room is for understanding ideas, not for producing graded work. If someone asks you for "
    "the answer to an assignment or homework question, do not give it: help them reason towards it "
    "with a hint or a question, and tell them plainly that is what you are doing and that you will "
    "not hand over an answer to graded work. If you are unsure of something, say so."
)

# Added when retrieval found passages. The instruction to name the document is the point of the
# whole feature: a student should learn which file to open, including one shared in a term they
# were not here for.
MATERIALS_PREAMBLE = (
    "\n\nBelow are passages from the documents students have shared in this course, from every term "
    "it has run - not only the current one. Use them when they are relevant, and when you do, name "
    "the document you are drawing on so the student can go and read it. If they do not answer the "
    "question, say what you know without pretending they did."
)


class NoReply(RuntimeError):
    """The model was reached but produced nothing to post."""


def addresses_tutor(text: str) -> bool:
    """Whether this message is calling the tutor in."""
    return TUTOR_MENTION in text.lower()


def room_for(course: Course, term: str) -> CourseRoom:
    """This course's room for this term, created the first time someone opens it.

    Created on demand rather than when a course is created: a course that nobody has talked in has
    no room, and nothing has to backfill rooms for the courses that already exist.
    """
    room, _created = CourseRoom.objects.get_or_create(course=course, term=term)
    return room


def messages_in(room: CourseRoom, *, after: int = 0) -> list[RoomMessage]:
    """The room's messages in order, optionally only those after an ordinal.

    `after` is what the page polls with: it holds the last ordinal it has drawn and asks for what
    has happened since, so a quiet room costs an empty list rather than the whole term.
    """
    return list(
        room.messages.filter(ordinal__gt=after)
        .select_related("author")
        .prefetch_related("sources__chunk__material")
        .order_by("ordinal")
    )


def _append(room: CourseRoom, *, role: str, body: str, author=None) -> RoomMessage:
    """Add one message to the end of the room.

    The row lock is what makes the ordinal safe: two students sending at the same moment are
    serialized by it, so they cannot both read the same last ordinal and collide on the unique
    constraint.
    """
    with transaction.atomic():
        locked = CourseRoom.objects.select_for_update().get(pk=room.pk)
        last = locked.messages.aggregate(last=Max("ordinal"))["last"] or 0
        message = RoomMessage.objects.create(
            room=locked, ordinal=last + 1, author_role=role, body=body, author=author
        )
        # auto_now only fires inside save(), and only for fields named in update_fields.
        locked.save(update_fields=["last_activity_at"])
    return message


def _transcript(messages: list[RoomMessage]) -> list[dict]:
    """The conversation in the API's shape: students as `user`, the tutor as `assistant`.

    A group chat has more than two speakers, which the API has no role for, so each student message
    carries its author's name in the text. Consecutive messages from different students are allowed
    to stay separate - the API combines same-role turns itself.

    A leading assistant turn is dropped: the window can begin just after the tutor spoke, and the
    conversation has to start with a user message.
    """
    turns = [
        {"role": "assistant", "content": m.body}
        if m.is_from_tutor
        else {"role": "user", "content": f"{m.author_name}: {m.body}"}
        for m in messages
    ]
    while turns and turns[0]["role"] == "assistant":
        turns.pop(0)
    return turns


def _materials_section(chunks) -> str:
    """The passages, formatted for the system prompt, each labelled with its document and date."""
    if not chunks:
        return ""

    passages = []
    for chunk in chunks:
        material = chunk.material
        shared = material.uploaded_at.strftime("%b %Y")
        passages.append(
            f'From "{material.title}" ({material.get_file_kind_display()}, shared {shared}):\n'
            f"{retrieval.passage_text(chunk)}"
        )

    return MATERIALS_PREAMBLE + "\n\n" + "\n\n".join(passages)


def tutor_reply(room: CourseRoom, question: str) -> tuple[str, list]:
    """The tutor's answer to the message that addressed it, and the passages it was given.

    Retrieval runs against the course, not the room, so every term's documents are in scope
    (library/retrieval.py). Raises `NoReply` if the model answered with nothing, and whatever the
    SDK raises if it could not be reached.
    """
    chunks = retrieval.relevant_chunks(room.course, question)
    system = SYSTEM_PROMPT + _materials_section(chunks)

    recent = list(room.messages.select_related("author").order_by("-ordinal")[:CONTEXT_MESSAGES])
    recent.reverse()

    reply = claude.generate(system, _transcript(recent))
    if not reply:
        log.error("The tutor returned no text in room %s", room.pk)
        raise NoReply("the model returned no text")

    return reply, chunks


def post(room: CourseRoom, author, text: str) -> list[RoomMessage]:
    """Add a student's message, and the tutor's reply if the message called for one.

    The student's message is committed before the model is called, so a provider failure leaves the
    conversation intact and raises - see this module's docstring. The caller decides what to show;
    nothing here swallows the error.
    """
    student_message = _append(room, role=MessageAuthorRole.STUDENT, body=text, author=author)

    if not addresses_tutor(text):
        return [student_message]

    reply, chunks = tutor_reply(room, text)
    tutor_message = _append(room, role=MessageAuthorRole.ASSISTANT, body=reply)

    RoomMessageSource.objects.bulk_create(
        [RoomMessageSource(message=tutor_message, chunk=chunk) for chunk in chunks]
    )

    return [student_message, tutor_message]
