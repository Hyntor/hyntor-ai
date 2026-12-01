"""Tests for the page where administrators confirm email addresses by hand (ACC-5, #35).

    python manage.py test accounts.tests.test_verify_emails

Confirming an address is what opens the AI tutor, and the tutor spends the team's quota, so the
most important tests here are the refusals: nobody but an administrator can confirm anyone,
including themselves, and a refused request changes nothing.
"""

from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from tests import clients, factories

URL = reverse("verify-emails")


def confirm(client, user_id):
    return client.post(URL, {"user_id": user_id})


def reload(user):
    return User.objects.get(pk=user.pk)


class WhoMayUseItTests(TestCase):
    def setUp(self):
        self.waiting = factories.an_unverified_learner(display_name="Wanda Waiting")

    def test_a_signed_out_visitor_is_sent_to_sign_in(self):
        stranger = clients.signed_out()

        self.assertRedirects(stranger.get(URL), reverse("login"))
        self.assertRedirects(confirm(stranger, self.waiting.pk), reverse("login"))
        self.assertFalse(reload(self.waiting).is_verified)

    def test_a_learner_is_refused_and_confirms_nobody(self):
        learner = clients.learner()

        self.assertEqual(learner.get(URL).status_code, 403)
        self.assertEqual(confirm(learner, self.waiting.pk).status_code, 403)
        self.assertFalse(reload(self.waiting).is_verified)

    def test_an_unverified_learner_cannot_confirm_themselves(self):
        """The obvious attack: post your own id and let yourself into the tutor."""
        me = clients.unverified_learner()

        self.assertEqual(confirm(me, me.user.pk).status_code, 403)
        self.assertFalse(reload(me.user).is_verified)

    def test_the_refusal_does_not_list_who_is_waiting(self):
        response = clients.learner().get(URL)

        self.assertNotContains(response, "Wanda Waiting", status_code=403)

    def test_an_administrator_may_use_it(self):
        self.assertEqual(clients.admin().get(URL).status_code, 200)

    def test_only_get_and_post_are_accepted(self):
        admin = clients.admin()

        for method in ("put", "patch", "delete"):
            with self.subTest(method=method):
                self.assertEqual(getattr(admin, method)(URL).status_code, 405)


class ListTests(TestCase):
    def setUp(self):
        self.admin = clients.admin()

    def test_it_lists_unconfirmed_accounts_with_their_details(self):
        university = factories.a_university(name="Ole Miss")
        factories.an_unverified_learner(university, display_name="Wanda Waiting")

        response = self.admin.get(URL)

        self.assertContains(response, "Wanda Waiting")
        self.assertContains(response, "Ole Miss")
        self.assertContains(response, "Waiting &middot; 1")

    def test_it_does_not_list_confirmed_accounts(self):
        """Google sign-in confirms an address, so those people never need this page."""
        factories.a_learner(display_name="Gary Google")

        self.assertNotContains(self.admin.get(URL), "Gary Google")

    def test_it_lists_accounts_from_every_university(self):
        """A platform administrator works across the whole site, not one school."""
        factories.an_unverified_learner(factories.a_university(name="First U"))
        factories.an_unverified_learner(factories.a_university(name="Second U"))

        response = self.admin.get(URL)

        self.assertContains(response, "First U")
        self.assertContains(response, "Second U")

    def test_the_longest_waiting_comes_first(self):
        newer = factories.an_unverified_learner(display_name="Newer Signup")
        older = factories.an_unverified_learner(display_name="Older Signup")
        # created_at is set by the database on insert, so it is moved afterwards.
        User.objects.filter(pk=older.pk).update(created_at=timezone.now() - timedelta(days=3))

        body = self.admin.get(URL).content.decode()

        self.assertLess(body.index(older.display_name), body.index(newer.display_name))

    def test_an_empty_queue_says_so(self):
        self.assertContains(self.admin.get(URL), "Nobody is waiting")

    def test_each_confirm_button_carries_a_csrf_token(self):
        factories.an_unverified_learner()

        self.assertContains(self.admin.get(URL), "csrfmiddlewaretoken")


class ConfirmTests(TestCase):
    def setUp(self):
        self.admin = clients.admin()
        self.waiting = factories.an_unverified_learner(display_name="Wanda Waiting")

    def test_confirming_stamps_the_address_as_verified(self):
        confirm(self.admin, self.waiting.pk)

        self.assertTrue(reload(self.waiting).is_verified)

    def test_it_comes_back_to_the_list_saying_who_was_confirmed(self):
        response = confirm(self.admin, self.waiting.pk)

        self.assertRedirects(response, f"{URL}?verified={self.waiting.pk}")
        self.assertContains(self.admin.get(response.url), "Confirmed Wanda Waiting")

    def test_a_confirmed_account_leaves_the_list(self):
        confirm(self.admin, self.waiting.pk)

        self.assertContains(self.admin.get(URL), "Nobody is waiting")

    def test_it_confirms_only_the_account_it_was_given(self):
        bystander = factories.an_unverified_learner()

        confirm(self.admin, self.waiting.pk)

        self.assertFalse(reload(bystander).is_verified)

    def test_confirming_twice_keeps_the_first_timestamp(self):
        """A double click, or two administrators at once, must not rewrite when it happened."""
        first = timezone.now() - timedelta(hours=1)
        with mock.patch("django.utils.timezone.now", return_value=first):
            confirm(self.admin, self.waiting.pk)

        confirm(self.admin, self.waiting.pk)

        self.assertEqual(reload(self.waiting).email_verified_at, first)

    def test_an_already_confirmed_account_is_left_alone(self):
        stamped = timezone.now() - timedelta(days=30)
        googler = factories.a_learner(email_verified_at=stamped)

        confirm(self.admin, googler.pk)

        self.assertEqual(reload(googler).email_verified_at, stamped)

    def test_the_confirmation_is_logged_with_ids_not_the_address(self):
        """An audit trail of who confirmed whom, without copying email addresses into the logs."""
        with self.assertLogs("accounts.views", level="INFO") as logs:
            confirm(self.admin, self.waiting.pk)

        line = logs.output[0]
        self.assertIn(str(self.admin.user.pk), line)
        self.assertIn(str(self.waiting.pk), line)
        self.assertNotIn(self.waiting.email, line)

    def test_after_confirming_the_tutor_is_no_longer_refused(self):
        """The point of the page: the same person who was turned away gets in."""
        course = factories.a_course()
        client = clients.unverified_learner(course.university)
        factories.a_member(course, client.user)
        tutor = reverse("course-tutor", args=[course.pk])
        self.assertEqual(client.get(tutor).status_code, 403)

        confirm(self.admin, client.user.pk)

        self.assertNotEqual(client.get(tutor).status_code, 403)


class BadInputTests(TestCase):
    """Whatever is posted, the answer is a redirect back to the list, never a 500."""

    def setUp(self):
        self.admin = clients.admin()
        self.waiting = factories.an_unverified_learner()

    def test_a_non_numeric_id_changes_nothing(self):
        for value in ("abc", "", "-1", "1.5", "1 OR 1=1", " 1"):
            with self.subTest(user_id=value):
                response = confirm(self.admin, value)

                self.assertRedirects(response, URL)
        self.assertFalse(reload(self.waiting).is_verified)

    def test_a_missing_id_changes_nothing(self):
        self.assertRedirects(self.admin.post(URL, {}), URL)
        self.assertFalse(reload(self.waiting).is_verified)

    def test_an_id_that_does_not_exist_confirms_nobody(self):
        response = confirm(self.admin, 999999)

        self.assertRedirects(response, f"{URL}?verified=999999")
        self.assertFalse(reload(self.waiting).is_verified)
        self.assertNotContains(self.admin.get(response.url), "Confirmed")

    def test_a_forged_message_cannot_name_an_unconfirmed_account(self):
        """?verified= is looked up, so it cannot announce a confirmation that did not happen."""
        response = self.admin.get(f"{URL}?verified={self.waiting.pk}")

        self.assertNotContains(response, "Confirmed")

    def test_a_garbage_verified_parameter_is_ignored(self):
        self.assertEqual(self.admin.get(f"{URL}?verified=abc").status_code, 200)


class HeaderLinkTests(TestCase):
    def test_administrators_see_the_link(self):
        self.assertContains(clients.admin().get(reverse("home")), URL)

    def test_learners_do_not(self):
        self.assertNotContains(clients.learner().get(reverse("home")), URL)
