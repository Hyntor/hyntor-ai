"""Tests for the student's own tutor pages (TUT-2, ADR-0015).

    python manage.py test tutor.tests.test_tutor_pages

These replace the hand-off tests that covered the old Streamlit redirect. The rules they enforce are
the same ones, now applied to a page this app renders rather than to a token it minted: who may open
a tutor, whose conversation it is, and what it costs to ask.

The model is never called: `claude.generate` is patched, and the no-network guard fails the suite if
a patch is ever missed.
"""

import os
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from courses.terms import current_term
from library.models import ExtractionStatus
from tests import clients, factories
from tutor.models import MessageCitation, TutorMessage, TutorMode, TutorSession
from tutor.tiers import MAX_TIER_SERVED
from tutor_chat import claude

REPLY = "What is the question actually asking you to produce?"


class TutorPageTestCase(TestCase):
    """A course, a student enrolled in it this term, and a key set."""

    def setUp(self):
        self._saved = os.environ.get("ANTHROPIC_API_KEY")
        os.environ["ANTHROPIC_API_KEY"] = "test-key-never-sent"
        self.addCleanup(self._restore)

        self.course = factories.a_course()
        self.student = clients.member(self.course)

        self.generate = mock.Mock(return_value=REPLY)
        patcher = mock.patch.object(claude, "generate", self.generate)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _restore(self):
        if self._saved is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = self._saved

    def tutor_url(self, course=None):
        return reverse("course-tutor", args=[(course or self.course).pk])

    def start(self, mode=TutorMode.ASSIGNMENT, client=None):
        """Open a conversation through the real form and return its id."""
        response = (client or self.student).post(
            reverse("tutor-start", args=[self.course.pk]), {"mode": mode}
        )
        return int(response.headers["Location"].rstrip("/").rsplit("/", 1)[-1])

    def ask(self, session_id, text="how do I start?", client=None):
        return (client or self.student).post(
            reverse("tutor-message-send", args=[self.course.pk, session_id]), {"text": text}
        )


class AccessTests(TutorPageTestCase):
    """Who may open a tutor. The same rules the hand-off used to enforce before issuing a token."""

    def test_a_signed_out_visitor_is_sent_to_sign_in(self):
        response = clients.signed_out().get(self.tutor_url())

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.headers["Location"])

    def test_an_enrolled_student_gets_the_page(self):
        self.assertEqual(self.student.get(self.tutor_url()).status_code, 200)

    def test_a_student_who_has_not_joined_gets_a_404(self):
        outsider = clients.learner(self.course.university)

        self.assertEqual(outsider.get(self.tutor_url()).status_code, 404)

    def test_an_enrollment_in_an_earlier_term_is_not_enough(self):
        past = factories.a_user(self.course.university)
        factories.an_enrollment(past, self.course, term="2025-FA")

        self.assertEqual(clients._as(past).get(self.tutor_url()).status_code, 404)

    def test_a_course_at_another_university_is_refused(self):
        self.assertEqual(clients.outsider(self.course).get(self.tutor_url()).status_code, 404)

    def test_a_guessed_course_id_is_a_404(self):
        self.assertEqual(self.student.get(reverse("course-tutor", args=[999999])).status_code, 404)


class VerificationTests(TutorPageTestCase):
    """T6, N9: every reply spends the team's quota, so the address has to be confirmed first."""

    def setUp(self):
        super().setUp()
        self.unverified = clients._as(factories.an_unverified_learner(self.course.university))
        factories.an_enrollment(self.unverified.user, self.course, term=current_term())

    def test_an_unverified_student_is_refused(self):
        response = self.unverified.get(self.tutor_url())

        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "confirm", status_code=403)

    def test_an_unverified_student_cannot_start_a_conversation(self):
        self.unverified.post(reverse("tutor-start", args=[self.course.pk]), {"mode": "concept"})

        self.assertEqual(TutorSession.objects.count(), 0)

    def test_confirming_the_address_opens_the_tutor(self):
        from django.utils import timezone

        self.unverified.user.email_verified_at = timezone.now()
        self.unverified.user.save(update_fields=["email_verified_at"])

        self.assertEqual(self.unverified.get(self.tutor_url()).status_code, 200)


class StartingTests(TutorPageTestCase):
    def test_a_conversation_is_created_in_the_chosen_mode(self):
        session_id = self.start(TutorMode.CONCEPT)

        self.assertEqual(TutorSession.objects.get(pk=session_id).mode, TutorMode.CONCEPT)

    def test_it_redirects_to_the_new_conversation(self):
        response = self.student.post(reverse("tutor-start", args=[self.course.pk]), {"mode": "assignment"})

        self.assertEqual(response.status_code, 302)
        self.assertIn("/tutor/", response.headers["Location"])

    def test_a_mode_outside_the_two_is_refused(self):
        self.student.post(reverse("tutor-start", args=[self.course.pk]), {"mode": "full-solution"})

        self.assertEqual(TutorSession.objects.count(), 0)

    def test_the_conversation_is_listed_on_the_course_page(self):
        self.start(TutorMode.ASSIGNMENT)

        self.assertContains(self.student.get(self.tutor_url()), "Assignment")


class AskingTests(TutorPageTestCase):
    """The point of moving off Streamlit: the page drives the tier, not a prompt."""

    def setUp(self):
        super().setUp()
        self.session_id = self.start(TutorMode.ASSIGNMENT)

    def test_the_tier_climbs_with_each_exchange(self):
        for expected in (1, 2, 3):
            with self.subTest(tier=expected):
                self.ask(self.session_id)
                reply = TutorMessage.objects.filter(
                    tutor_session_id=self.session_id, author_role="assistant"
                ).last()
                self.assertEqual(reply.hint_tier, expected)

    def test_the_tier_stops_at_the_cap(self):
        for _ in range(MAX_TIER_SERVED + 2):
            self.ask(self.session_id)

        tiers = list(
            TutorMessage.objects.filter(
                tutor_session_id=self.session_id, author_role="assistant"
            ).values_list("hint_tier", flat=True)
        )
        self.assertEqual(max(tiers), MAX_TIER_SERVED)

    def test_the_tier_badge_is_shown_on_the_page(self):
        self.ask(self.session_id)

        page = self.student.get(reverse("tutor-conversation", args=[self.course.pk, self.session_id]))
        self.assertContains(page, f"Tier 1 of {MAX_TIER_SERVED}")
        self.assertContains(page, "Goal restated")

    def test_concept_mode_has_no_tier(self):
        concept = self.start(TutorMode.CONCEPT)

        self.ask(concept)

        reply = TutorMessage.objects.filter(tutor_session_id=concept, author_role="assistant").last()
        self.assertIsNone(reply.hint_tier)

    def test_an_empty_question_is_refused_and_stores_nothing(self):
        response = self.ask(self.session_id, text="   ")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(TutorMessage.objects.count(), 0)

    def test_a_plain_visit_to_the_send_url_goes_back_to_the_conversation(self):
        response = self.student.get(reverse("tutor-message-send", args=[self.course.pk, self.session_id]))

        self.assertEqual(response.status_code, 302)

    def test_a_provider_failure_stores_nothing_and_does_not_crash(self):
        """F2: the exchange is one transaction, so a failure cannot cost the student a tier."""
        self.generate.side_effect = RuntimeError("model down")

        response = self.ask(self.session_id)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(TutorMessage.objects.count(), 0)
        self.assertContains(response, "could not be reached")


class GroundingTests(TutorPageTestCase):
    """TUT-5: the reply is answered from the course library, and says so."""

    def setUp(self):
        super().setUp()
        self.session_id = self.start(TutorMode.CONCEPT)

    def a_document(self, title, text, term="2025-SP"):
        uploader = factories.a_user(self.course.university)
        factories.an_enrollment(uploader, self.course, term=term)
        material = factories.a_material(
            self.course, uploader=uploader, title=title, extraction_status=ExtractionStatus.INDEXED
        )
        factories.a_chunk(material, text=text)
        return material

    def test_a_matching_passage_reaches_the_prompt(self):
        self.a_document("Hashing notes", "A hash collision is two keys in one bucket.")

        self.ask(self.session_id, text="what is a hash collision?")

        self.assertIn("two keys in one bucket", self.generate.call_args.args[0])

    def test_the_passage_is_recorded_as_a_citation(self):
        self.a_document("Hashing notes", "A hash collision is two keys in one bucket.")

        self.ask(self.session_id, text="what is a hash collision?")

        self.assertEqual([c.chunk.material.title for c in MessageCitation.objects.all()], ["Hashing notes"])

    def test_a_document_from_an_earlier_term_is_used(self):
        """The library outlives the term, so this term's student is answered from last year's notes."""
        self.a_document("Spring notes", "Recursion needs a base case.", term="2025-SP")

        self.ask(self.session_id, text="why does recursion need a base case?")

        self.assertIn("Spring notes", self.generate.call_args.args[0])

    def test_a_question_the_library_cannot_answer_is_marked_beyond_it(self):
        self.a_document("Hashing notes", "A hash collision is two keys in one bucket.")

        self.ask(self.session_id, text="what is the capital of France?")

        reply = TutorMessage.objects.filter(author_role="assistant").last()
        self.assertTrue(reply.beyond_materials)
        self.assertEqual(reply.citations.count(), 0)

    def test_the_page_says_when_an_answer_went_beyond_the_materials(self):
        self.ask(self.session_id, text="what is the capital of France?")

        page = self.student.get(reverse("tutor-conversation", args=[self.course.pk, self.session_id]))
        self.assertContains(page, "Beyond the documents")


class PrivacyTests(TutorPageTestCase):
    """A conversation belongs to one student. The class room is the shared one."""

    def setUp(self):
        super().setUp()
        self.session_id = self.start(TutorMode.CONCEPT)
        self.classmate = clients.member(self.course)

    def test_a_classmate_cannot_read_it(self):
        response = self.classmate.get(reverse("tutor-conversation", args=[self.course.pk, self.session_id]))

        self.assertEqual(response.status_code, 403)

    def test_a_classmate_cannot_post_to_it(self):
        self.ask(self.session_id, client=self.classmate)

        self.assertEqual(TutorMessage.objects.count(), 0)

    def test_a_session_from_another_course_is_refused(self):
        other = factories.a_course(self.course.university)
        factories.an_enrollment(self.student.user, other, term=current_term())

        response = self.student.get(reverse("tutor-conversation", args=[other.pk, self.session_id]))

        self.assertEqual(response.status_code, 403)
