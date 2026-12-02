"""Tests for the provider that produces a tutor reply (TUT-1, #25).

    python manage.py test tutor.tests.test_provider

Claude itself is never called: `claude.generate` is patched, so these tests assert on what we would
have sent and on what we do with what comes back. The no-network guard (tests/network.py) fails the
suite if a patch is ever missed, so a test that silently started spending the team's quota cannot
pass quietly.
"""

import os
from unittest import mock

from django.test import SimpleTestCase, TestCase

from tests import factories
from tutor import provider
from tutor.models import MessageAuthorRole, TutorMode
from tutor.tiers import MAX_TIER_SERVED, TIER_INSTRUCTIONS
from tutor_chat import claude

HISTORY = [
    {"role": MessageAuthorRole.STUDENT, "content": "How do I start question 3?"},
]


class ConfiguredTestCase(TestCase):
    """A key is present, so the provider does the real thing - with the call itself patched."""

    def setUp(self):
        self._saved = os.environ.get("ANTHROPIC_API_KEY")
        os.environ["ANTHROPIC_API_KEY"] = "test-key-never-sent"
        self.addCleanup(self._restore)

    def _restore(self):
        if self._saved is None:
            os.environ.pop("ANTHROPIC_API_KEY", None)
        else:
            os.environ["ANTHROPIC_API_KEY"] = self._saved

    def reply(self, session, history=None, tier=None, *, generate=None):
        """The provider's reply text, with `claude.generate` standing in for the model.

        reply_for hands back `(text, chunks)` so services.send_message can record what the reply
        was given (TUT-5). The passages are exercised in tutor/tests/test_tutor_pages.py, where
        there is a library to retrieve from; here only the text matters.
        """
        self.generate = generate or mock.Mock(return_value="Have a look at the loop bounds.")
        with mock.patch.object(claude, "generate", self.generate):
            text, _chunks = provider.reply_for(session, history or HISTORY, tier)
        return text

    @property
    def system_prompt(self) -> str:
        """The system prompt the patched call was given."""
        return self.generate.call_args.args[0]

    @property
    def messages(self) -> list[dict]:
        return self.generate.call_args.args[1]


class NoKeyTests(SimpleTestCase):
    """G6: a missing key is a setup state, so the site says so instead of erroring."""

    def setUp(self):
        self._saved = os.environ.get("ANTHROPIC_API_KEY")
        os.environ.pop("ANTHROPIC_API_KEY", None)
        self.addCleanup(lambda: self._saved and os.environ.update(ANTHROPIC_API_KEY=self._saved))

    def test_the_setup_notice_is_returned(self):
        text, chunks = provider.reply_for(None, HISTORY, None)

        self.assertEqual(text, provider.NOT_CONFIGURED)
        self.assertEqual(chunks, [])

    def test_the_model_is_never_called(self):
        with mock.patch.object(claude, "generate") as generate:
            provider.reply_for(None, HISTORY, None)

        self.assertFalse(generate.called, "the provider called the model with no key configured")


class ReplyTests(ConfiguredTestCase):
    def test_the_reply_is_passed_through(self):
        session = factories.a_tutor_session()

        self.assertEqual(self.reply(session), "Have a look at the loop bounds.")

    def test_the_course_is_named_in_the_prompt(self):
        course = factories.a_course(code="CSCI 3087", title="Data Structures")
        session = factories.a_tutor_session(course=course)

        self.reply(session)

        self.assertIn("CSCI 3087", self.system_prompt)
        self.assertIn("Data Structures", self.system_prompt)

    def test_the_student_speaks_as_the_user(self):
        session = factories.a_tutor_session()
        history = [
            {"role": MessageAuthorRole.STUDENT, "content": "first"},
            {"role": MessageAuthorRole.ASSISTANT, "content": "a hint"},
            {"role": MessageAuthorRole.STUDENT, "content": "second"},
        ]

        self.reply(session, history)

        self.assertEqual(
            self.messages,
            [
                {"role": "user", "content": "first"},
                {"role": "assistant", "content": "a hint"},
                {"role": "user", "content": "second"},
            ],
        )


class TierTests(ConfiguredTestCase):
    """D3: the tier the server decided is what the model is told it may give away."""

    def test_the_tier_instruction_reaches_the_prompt(self):
        session = factories.a_tutor_session(mode=TutorMode.ASSIGNMENT)

        self.reply(session, tier=2)

        self.assertIn(TIER_INSTRUCTIONS[2], self.system_prompt)

    def test_each_served_tier_has_its_own_instruction(self):
        session = factories.a_tutor_session(mode=TutorMode.ASSIGNMENT)

        for tier in range(1, MAX_TIER_SERVED + 1):
            with self.subTest(tier=tier):
                self.reply(session, tier=tier)

                self.assertIn(TIER_INSTRUCTIONS[tier], self.system_prompt)

    def test_concept_mode_is_told_nothing_about_tiers(self):
        session = factories.a_tutor_session(mode=TutorMode.CONCEPT)

        self.reply(session, tier=None)

        for instruction in TIER_INSTRUCTIONS.values():
            self.assertNotIn(instruction, self.system_prompt)

    def test_the_full_solution_is_never_described_to_the_model(self):
        """Tier 4 exists only so the cap has something to be a cap on; it is never served."""
        session = factories.a_tutor_session(mode=TutorMode.ASSIGNMENT)

        self.reply(session, tier=MAX_TIER_SERVED)

        self.assertNotIn("full worked solution", self.system_prompt)


class FailureTests(ConfiguredTestCase):
    """F2: nothing usable means nothing stored, so a failure must leave the tier where it was."""

    def test_an_empty_reply_is_raised_not_stored(self):
        session = factories.a_tutor_session()

        with self.assertRaises(provider.NoReply):
            self.reply(session, generate=mock.Mock(return_value=""))

    def test_a_refusal_is_not_swallowed(self):
        session = factories.a_tutor_session()

        with self.assertRaises(claude.Declined):
            self.reply(session, generate=mock.Mock(side_effect=claude.Declined("no")))

    def test_a_provider_outage_is_not_swallowed(self):
        session = factories.a_tutor_session()

        with self.assertRaises(RuntimeError):
            self.reply(session, generate=mock.Mock(side_effect=RuntimeError("model down")))
