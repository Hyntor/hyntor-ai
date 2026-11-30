"""Tests for the class room (ADR-0014).

    python manage.py test tutor.tests.test_rooms

Claude is never called: `claude.generate` is patched throughout, and the no-network guard
(tests/network.py) fails the suite if a patch is ever missed.

The cases worth reading first are `TutorMentionTests` (the tutor only speaks when called, because
answering everything would spend quota on small talk) and `FailureTests` (a provider failure keeps
the student's message, which is the opposite of what the 1:1 session does, and deliberately so).
"""

import os
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from courses.terms import current_term
from library.models import ExtractionStatus
from tests import clients, factories
from tutor import rooms
from tutor.models import CourseRoom, MessageAuthorRole, RoomMessage
from tutor_chat import claude

REPLY = "Let's work out what the question is asking first."


class RoomTestCase(TestCase):
    """A course, a room, and two enrolled students - with a key set and the model patched."""

    def setUp(self):
        self._saved = os.environ.get("ANTHROPIC_API_KEY")
        os.environ["ANTHROPIC_API_KEY"] = "test-key-never-sent"
        self.addCleanup(self._restore)

        self.course = factories.a_course()
        self.alice = clients.member(self.course)
        self.bob = clients.member(self.course)
        self.room = rooms.room_for(self.course, current_term())

        self.generate = mock.Mock(return_value=REPLY)
        patcher = mock.patch.object(claude, "generate", self.generate)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _restore(self):
        if self._saved is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = self._saved

    def url(self, name="course-room"):
        return reverse(name, args=[self.course.pk])

    def send(self, who, text):
        return who.post(self.url("room-send"), {"text": text})

    def bodies(self):
        return [m.body for m in self.room.messages.order_by("ordinal")]

    @property
    def system_prompt(self):
        return self.generate.call_args.args[0]

    @property
    def sent_messages(self):
        return self.generate.call_args.args[1]


class RoomCreationTests(RoomTestCase):
    def test_one_room_per_course_per_term(self):
        again = rooms.room_for(self.course, current_term())

        self.assertEqual(again.pk, self.room.pk)
        self.assertEqual(CourseRoom.objects.filter(course=self.course).count(), 1)

    def test_each_term_gets_its_own_room(self):
        """Enrollment is per term (G2), so this autumn's class is not dropped into last spring's."""
        spring = rooms.room_for(self.course, "2026-SP")

        self.assertNotEqual(spring.pk, self.room.pk)

    def test_each_course_gets_its_own_room(self):
        other = rooms.room_for(factories.a_course(), current_term())

        self.assertNotEqual(other.pk, self.room.pk)


class AccessTests(RoomTestCase):
    """Who may read a room: the people taking the course this term, and nobody else."""

    def test_a_signed_out_visitor_is_sent_to_sign_in(self):
        response = clients.signed_out().get(self.url())

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.headers["Location"])

    def test_an_enrolled_student_gets_in(self):
        self.assertEqual(self.alice.get(self.url()).status_code, 200)

    def test_someone_not_in_the_course_gets_a_404(self):
        self.assertEqual(clients.learner(self.course.university).get(self.url()).status_code, 404)

    def test_someone_from_another_university_gets_a_404(self):
        self.assertEqual(clients.outsider(self.course).get(self.url()).status_code, 404)

    def test_a_student_enrolled_only_in_a_past_term_gets_a_404(self):
        """A room is a conversation between the people taking the course now (ADR-0014)."""
        past = factories.a_user(self.course.university)
        factories.an_enrollment(past, self.course, term="2025-FA")

        self.assertEqual(clients._as(past).get(self.url()).status_code, 404)

    def test_the_poll_endpoint_is_gated_the_same_way(self):
        """An endpoint is as public as its weakest caller."""
        outsider = clients.outsider(self.course)

        self.assertEqual(outsider.get(self.url("room-since")).status_code, 404)

    def test_a_guessed_course_id_is_a_404(self):
        self.assertEqual(self.alice.get(reverse("course-room", args=[999999])).status_code, 404)


class PeerChatTests(RoomTestCase):
    """Students talking to each other, which is most of what a room is."""

    def test_a_message_is_stored_and_shown_to_the_class(self):
        self.send(self.alice, "anyone else stuck on question 3?")

        self.assertEqual(self.bodies(), ["anyone else stuck on question 3?"])
        self.assertContains(self.bob.get(self.url()), "anyone else stuck on question 3?")

    def test_everyone_in_the_room_sees_the_same_conversation(self):
        self.send(self.alice, "i got O(n squared)")
        self.send(self.bob, "same here")

        for who in (self.alice, self.bob):
            page = who.get(self.url())
            self.assertContains(page, "i got O(n squared)")
            self.assertContains(page, "same here")

    def test_messages_keep_their_order(self):
        self.send(self.alice, "first")
        self.send(self.bob, "second")
        self.send(self.alice, "third")

        self.assertEqual(self.bodies(), ["first", "second", "third"])

    def test_the_author_is_recorded(self):
        self.send(self.alice, "hello")

        self.assertEqual(RoomMessage.objects.get().author, self.alice.user)

    def test_an_empty_message_is_refused(self):
        self.assertEqual(self.send(self.alice, "   ").status_code, 400)
        self.assertEqual(RoomMessage.objects.count(), 0)

    def test_a_send_redirects_so_a_refresh_does_not_repeat_it(self):
        response = self.send(self.alice, "hello")

        self.assertEqual(response.status_code, 302)
        self.assertIn(self.url(), response.headers["Location"])

    def test_a_plain_visit_to_the_send_url_goes_back_to_the_room(self):
        response = self.alice.get(self.url("room-send"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(self.url(), response.headers["Location"])


class TutorMentionTests(RoomTestCase):
    """The tutor answers when it is called, and not otherwise."""

    def test_peer_talk_never_reaches_the_model(self):
        self.send(self.alice, "anyone else stuck on question 3?")

        self.assertFalse(self.generate.called, "the tutor answered a message that did not call it")

    def test_a_mention_gets_a_reply(self):
        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertEqual(self.bodies(), ["@tutor what is a hash collision?", REPLY])

    def test_the_reply_is_attributed_to_the_tutor_and_has_no_author(self):
        self.send(self.alice, "@tutor what is a hash collision?")
        reply = self.room.messages.order_by("ordinal").last()

        self.assertEqual(reply.author_role, MessageAuthorRole.ASSISTANT)
        self.assertIsNone(reply.author)
        self.assertEqual(reply.author_name, "Hyntor tutor")

    def test_the_mention_is_case_insensitive(self):
        self.send(self.alice, "@TUTOR help")

        self.assertTrue(self.generate.called)

    def test_the_mention_can_appear_anywhere_in_the_message(self):
        self.send(self.alice, "hey @tutor, why does this recurse forever?")

        self.assertTrue(self.generate.called)

    def test_the_class_conversation_is_given_to_the_tutor(self):
        self.send(self.alice, "i got O(n squared)")
        self.send(self.bob, "@tutor is that right?")

        self.assertEqual(
            self.sent_messages,
            [
                {"role": "user", "content": f"{self.alice.user.display_name}: i got O(n squared)"},
                {
                    "role": "user",
                    "content": f"{self.bob.user.display_name}: @tutor is that right?",
                },
            ],
        )

    def test_students_are_named_so_the_tutor_can_tell_them_apart(self):
        """A group chat has more than two speakers; the API has no role for that."""
        self.send(self.alice, "@tutor hello")

        self.assertTrue(self.sent_messages[0]["content"].startswith(self.alice.user.display_name))

    def test_the_tutors_own_replies_come_back_as_assistant_turns(self):
        self.send(self.alice, "@tutor first question")
        self.send(self.bob, "@tutor second question")

        self.assertIn({"role": "assistant", "content": REPLY}, self.sent_messages)


class ConceptOnlyTests(RoomTestCase):
    """ADR-0014: a room has no tier ladder, so the prompt must refuse graded work."""

    def test_the_prompt_refuses_to_answer_graded_work(self):
        self.send(self.alice, "@tutor what is the answer to homework 4?")

        self.assertIn("graded work", self.system_prompt)

    def test_no_tier_is_recorded_on_a_room_reply(self):
        """RoomMessage has no hint_tier field at all: there is no ladder to record."""
        self.send(self.alice, "@tutor hello")

        self.assertFalse(hasattr(RoomMessage.objects.first(), "hint_tier"))

    def test_the_prompt_says_the_tutor_is_one_participant_not_the_host(self):
        self.send(self.alice, "@tutor hello")

        self.assertIn("not the host", self.system_prompt)


class MaterialsTests(RoomTestCase):
    """The documents the tutor is given: this course, every term (the user's requirement)."""

    def a_document(self, title, text, *, term="2026-SP"):
        uploader = factories.a_user(self.course.university)
        factories.an_enrollment(uploader, self.course, term=term)
        material = factories.a_material(
            self.course,
            uploader=uploader,
            title=title,
            extraction_status=ExtractionStatus.INDEXED,
        )
        factories.a_chunk(material, text=text)
        return material

    def test_a_relevant_passage_reaches_the_prompt(self):
        self.a_document("Hashing notes", "A hash collision is two keys landing in one bucket.")

        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertIn("two keys landing in one bucket", self.system_prompt)
        self.assertIn("Hashing notes", self.system_prompt)

    def test_a_document_from_another_term_is_included(self):
        """The whole point: separate rooms per term, shared documents across terms."""
        self.a_document("Last spring's notes", "A hash collision is two keys in one bucket.", term="2025-SP")

        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertIn("Last spring's notes", self.system_prompt)

    def test_documents_from_several_terms_are_included_together(self):
        self.a_document("Autumn notes", "Recursion needs a base case.", term="2025-FA")
        self.a_document("Spring notes", "Recursion needs a base case.", term="2026-SP")

        self.send(self.alice, "@tutor tell me about recursion and the base case")

        self.assertIn("Autumn notes", self.system_prompt)
        self.assertIn("Spring notes", self.system_prompt)

    def test_another_courses_documents_are_never_included(self):
        other = factories.a_course()
        material = factories.a_material(
            other, title="Someone else's notes", extraction_status=ExtractionStatus.INDEXED
        )
        factories.a_chunk(material, text="A hash collision is two keys in one bucket.")

        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertNotIn("Someone else's notes", self.system_prompt)

    def test_the_tutor_is_told_to_name_the_document(self):
        self.a_document("Hashing notes", "A hash collision is two keys landing in one bucket.")

        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertIn("name the document", self.system_prompt)

    def test_the_passages_are_recorded_against_the_reply(self):
        self.a_document("Hashing notes", "A hash collision is two keys landing in one bucket.")

        self.send(self.alice, "@tutor what is a hash collision?")
        reply = self.room.messages.order_by("ordinal").last()

        self.assertEqual([s.chunk.material.title for s in reply.sources.all()], ["Hashing notes"])

    def test_the_page_names_what_the_reply_drew_on(self):
        self.a_document("Hashing notes", "A hash collision is two keys landing in one bucket.")
        self.send(self.alice, "@tutor what is a hash collision?")

        self.assertContains(self.alice.get(self.url()), "Hashing notes")

    def test_no_materials_section_when_nothing_matches(self):
        self.a_document("Pointers", "Pointers hold addresses.")

        self.send(self.alice, "@tutor what is a binary heap?")

        self.assertNotIn("Pointers", self.system_prompt)


class VerificationTests(RoomTestCase):
    """T6, N9: calling the tutor in spends quota, so it needs a confirmed address. Chat does not."""

    def setUp(self):
        super().setUp()
        self.unverified = clients._as(factories.an_unverified_learner(self.course.university))
        factories.an_enrollment(self.unverified.user, self.course, term=current_term())

    def test_an_unverified_student_can_talk_to_the_class(self):
        response = self.send(self.unverified, "hello everyone")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.bodies(), ["hello everyone"])

    def test_an_unverified_student_cannot_call_the_tutor(self):
        response = self.send(self.unverified, "@tutor what is recursion?")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(self.generate.called)

    def test_the_refused_message_is_not_posted(self):
        self.send(self.unverified, "@tutor what is recursion?")

        self.assertEqual(RoomMessage.objects.count(), 0)


class FailureTests(RoomTestCase):
    """A provider failure keeps the student's message. The 1:1 session rolls back; a room does not.

    The session rolls back because storing an apology would cost the student a hint tier (F2).
    A room has no tier to protect and several people watching, so losing the message would be the
    worse outcome.
    """

    def test_the_students_message_survives_an_outage(self):
        self.generate.side_effect = RuntimeError("model down")

        response = self.send(self.alice, "@tutor what is recursion?")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.bodies(), ["@tutor what is recursion?"])

    def test_the_outage_is_explained_rather_than_crashing(self):
        self.generate.side_effect = RuntimeError("model down")

        self.assertContains(self.send(self.alice, "@tutor what is recursion?"), "could not be reached")

    def test_a_refusal_is_explained(self):
        self.generate.side_effect = claude.Declined("no")

        self.assertContains(self.send(self.alice, "@tutor something"), "would not answer")

    def test_an_empty_reply_is_not_posted_as_a_message(self):
        self.generate.return_value = ""

        self.send(self.alice, "@tutor what is recursion?")

        self.assertEqual(self.bodies(), ["@tutor what is recursion?"])


class PollingTests(RoomTestCase):
    """The JSON the page polls for messages it has not drawn yet."""

    def test_everything_is_returned_from_the_start(self):
        self.send(self.alice, "first")

        body = self.bob.get(self.url("room-since")).json()

        self.assertEqual([m["body"] for m in body["messages"]], ["first"])

    def test_only_messages_after_the_given_ordinal_come_back(self):
        self.send(self.alice, "first")
        self.send(self.alice, "second")

        body = self.bob.get(self.url("room-since"), {"after": 1}).json()

        self.assertEqual([m["body"] for m in body["messages"]], ["second"])

    def test_a_quiet_room_returns_nothing(self):
        self.send(self.alice, "first")

        body = self.bob.get(self.url("room-since"), {"after": 1}).json()

        self.assertEqual(body["messages"], [])

    def test_rubbish_in_the_after_parameter_is_treated_as_the_start(self):
        self.send(self.alice, "first")

        body = self.bob.get(self.url("room-since"), {"after": "../../etc/passwd"}).json()

        self.assertEqual(len(body["messages"]), 1)

    def test_the_author_and_role_are_reported(self):
        self.send(self.alice, "@tutor hello")

        messages = self.bob.get(self.url("room-since")).json()["messages"]

        self.assertEqual(messages[0]["author"], self.alice.user.display_name)
        self.assertFalse(messages[0]["from_tutor"])
        self.assertTrue(messages[1]["from_tutor"])


class DeletedAuthorTests(RoomTestCase):
    """A deleted account must not turn its messages into ones the tutor appears to have written."""

    def test_the_message_survives_and_is_still_a_student_message(self):
        self.send(self.alice, "hello")
        self.alice.user.delete()

        message = RoomMessage.objects.get()

        self.assertEqual(message.author_role, MessageAuthorRole.STUDENT)
        self.assertIsNone(message.author)
        self.assertFalse(message.is_from_tutor)
        self.assertEqual(message.author_name, "A former student")
