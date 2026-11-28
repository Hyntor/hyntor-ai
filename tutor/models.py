"""TutorSession, TutorMessage and MessageCitation: the tutor conversation and what it cited."""

from django.db import models

from accounts.models import User
from courses.models import Course
from library.models import MaterialChunk


class TutorMode(models.TextChoices):
    """Which rules the tutor answers under.

    Concept mode explains an idea freely. Assignment mode is for graded work, where the tutor
    hints before it answers (D3).
    """

    CONCEPT = "concept", "Concept"
    ASSIGNMENT = "assignment", "Assignment"


class MessageAuthorRole(models.TextChoices):
    """Who wrote a message: the student, or the tutor."""

    STUDENT = "student", "Student"
    ASSISTANT = "assistant", "Assistant"


class TutorSession(models.Model):
    """One conversation between a student and the tutor about one course.

    last_activity_at is updated on every message, so a session list can show the most recent
    conversation first without counting messages.
    """

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="tutor_sessions")
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tutor_sessions")
    mode = models.CharField(max_length=20, choices=TutorMode)
    started_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=["course", "student"])]

    def __str__(self) -> str:
        return f"{self.mode} session in {self.course_id}"


class TutorMessage(models.Model):
    """One turn in a session. hint_tier is set on assistant replies only."""

    tutor_session = models.ForeignKey(TutorSession, on_delete=models.CASCADE, related_name="messages")
    ordinal = models.PositiveIntegerField()
    author_role = models.CharField(max_length=20, choices=MessageAuthorRole)
    body = models.TextField()
    hint_tier = models.PositiveSmallIntegerField(null=True, blank=True)
    beyond_materials = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["tutor_session", "ordinal"], name="unique_message_ordinal")
        ]
        ordering = ["tutor_session", "ordinal"]

    def __str__(self) -> str:
        return f"{self.author_role} message {self.ordinal}"


class MessageCitation(models.Model):
    """Which chunks an assistant message cited. Keyed on (message, chunk) in the ERD."""

    message = models.ForeignKey(TutorMessage, on_delete=models.CASCADE, related_name="citations")
    chunk = models.ForeignKey(MaterialChunk, on_delete=models.CASCADE, related_name="citations")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "chunk"], name="unique_message_citation")]

    def __str__(self) -> str:
        return f"{self.message_id} cites {self.chunk_id}"


class CourseRoom(models.Model):
    """The shared chat for one course in one term (ADR-0014).

    One room per course per term, because enrollment is per term (G2): this autumn's students talk
    to each other, and are not dropped into three years of other people's conversations. The
    materials the tutor answers from are *not* scoped this way - every term's documents are in
    scope for every room (library/retrieval.py).

    Unlike TutorSession this has no student and no mode. It belongs to the class rather than to one
    person, and it is concept-only: there is no hint tier in a room, because a tier ladder shared by
    thirty people is not a ladder (ADR-0014).
    """

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="rooms")
    term = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)
    last_activity_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "term"], name="unique_room_per_term")]
        indexes = [models.Index(fields=["course", "term"])]

    def __str__(self) -> str:
        return f"{self.course_id} room for {self.term}"


class RoomMessage(models.Model):
    """One message in a class room, from a student or from the tutor.

    `author_role` is stored rather than inferred from whether `author` is set. Deleting an account
    sets `author` to NULL to keep the conversation readable, and without an explicit role that
    deletion would silently turn a student's message into one the tutor appears to have written.
    """

    room = models.ForeignKey(CourseRoom, on_delete=models.CASCADE, related_name="messages")
    ordinal = models.PositiveIntegerField()
    author_role = models.CharField(max_length=20, choices=MessageAuthorRole)
    # NULL for the tutor, and for a student whose account has since been deleted.
    author = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="room_messages"
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["room", "ordinal"], name="unique_room_message_ordinal"),
            # The tutor is not a user, so its messages never carry an author. The reverse is not
            # constrained: a student message legitimately loses its author when the account goes.
            models.CheckConstraint(
                condition=~models.Q(author_role=MessageAuthorRole.ASSISTANT) | models.Q(author__isnull=True),
                name="tutor_room_message_has_no_author",
            ),
        ]
        ordering = ["room", "ordinal"]
        indexes = [models.Index(fields=["room", "ordinal"])]

    def __str__(self) -> str:
        return f"{self.author_role} message {self.ordinal} in room {self.room_id}"

    @property
    def is_from_tutor(self) -> bool:
        return self.author_role == MessageAuthorRole.ASSISTANT

    @property
    def author_name(self) -> str:
        """Who to show as the speaker. A deleted account is named as one, not left blank."""
        if self.is_from_tutor:
            return "Hyntor tutor"
        return self.author.display_name if self.author else "A former student"


class RoomMessageSource(models.Model):
    """A passage the tutor's reply was given before it answered.

    Deliberately not called a citation. `MessageCitation` records chunks a reply *cited*; this
    records what retrieval *supplied*, which is what we can actually know - the model is not asked
    to report which passages it leaned on. The room shows them as "drawing on", so a student can
    open the document for themselves, including one shared in a term they were not here for.
    """

    message = models.ForeignKey(RoomMessage, on_delete=models.CASCADE, related_name="sources")
    chunk = models.ForeignKey(MaterialChunk, on_delete=models.CASCADE, related_name="room_sources")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "chunk"], name="unique_room_message_source")
        ]

    def __str__(self) -> str:
        return f"{self.message_id} drew on {self.chunk_id}"
