"""Tests for the home page.

    python manage.py test accounts.tests.test_home_page

The home page is the first thing a visitor sees, so what it must do is simple: describe the product
to a stranger, offer both ways in, and show something useful to someone already signed in.
"""

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User
from accounts.passwords import hash_password
from courses.models import Course

PASSWORD = "hyntor-demo-password"


class SignedOutHomePageTests(TestCase):
    def test_it_offers_both_ways_in(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("signup"))
        self.assertContains(response, reverse("login"))

    def test_it_summarises_the_features(self):
        """A visitor who has never heard of Hyntor should learn what it does without signing in."""
        response = self.client.get(reverse("home"))

        for phrase in ["library", "tutor", "university"]:
            with self.subTest(phrase=phrase):
                self.assertContains(response, phrase)

    def test_it_does_not_offer_the_tutor_to_a_stranger(self):
        """Every reply costs quota, so a signed-out visitor is never given a way into the tutor.

        Checked on the path rather than on a named route: since ADR-0015 a tutor address always
        carries a course id, so there is no single URL to reverse.
        """
        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "/tutor/")


class SignedInHomePageTests(TestCase):
    def setUp(self):
        university = University.objects.create(name="Demo University", email_domain="example.edu")
        self.user = User.objects.create(
            university=university,
            email="learner1@example.edu",
            display_name="Lee Learner",
            password_hash=hash_password(PASSWORD),
            email_verified_at=timezone.now(),
        )
        self.client.post(reverse("login"), {"email": self.user.email, "password": PASSWORD})

    def test_it_greets_the_signed_in_user(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "Lee Learner")

    def test_it_offers_a_way_to_join_a_course(self):
        """With no courses joined, the dashboard points the student at joining one."""
        response = self.client.get(reverse("home"))

        self.assertContains(response, "Join a course")

    def test_it_drops_the_sign_up_pitch(self):
        """Someone with an account should not be asked to create one."""
        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "Create an account")


class CoursePickerTests(TestCase):
    """The picker has to let a student join several courses in one submission.

    courses/views.py join_course has always read a list of ids, but the page rendered a single
    <select>, so only one ever reached it. These tests are about the form being able to express
    what the view already accepts - they assert on the markup because that is where the bug was.
    """

    def setUp(self):
        self.university = University.objects.create(name="Demo University", email_domain="example.edu")
        self.user = User.objects.create(
            university=self.university,
            email="learner1@example.edu",
            display_name="Lee Learner",
            password_hash=hash_password(PASSWORD),
            email_verified_at=timezone.now(),
        )
        self.courses = [
            Course.objects.create(university=self.university, code=code, title=title)
            for code, title in [
                ("CSCI 1011", "Computer Science I"),
                ("CSCI 2011", "Computer Science III"),
                ("CSCI 3087", "Software Design and Dev."),
            ]
        ]
        self.client.post(reverse("login"), {"email": self.user.email, "password": PASSWORD})

    def test_every_course_is_a_checkbox(self):
        response = self.client.get(reverse("home"))

        for course in self.courses:
            with self.subTest(course=course.code):
                self.assertContains(response, f'type="checkbox" name="course_id" value="{course.pk}"')

    def test_it_is_not_a_single_choice_dropdown(self):
        """The regression this guards: one <select> can only ever send one course."""
        response = self.client.get(reverse("home"))

        self.assertNotContains(response, "<select")

    def test_the_checkboxes_share_one_name_so_they_post_as_a_list(self):
        """One name for all of them is what makes the browser send getlist()-able values.

        Counted on the checkbox markup, not on name="course_id" alone: each joined course's Leave
        form carries a hidden input of the same name, so the bare count is not a count of the
        picker.
        """
        response = self.client.get(reverse("home"))

        picked = response.content.decode().count('type="checkbox" name="course_id"')
        self.assertEqual(picked, len(self.courses))

    def test_courses_are_still_grouped_by_level(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "1000 level")
        self.assertContains(response, "2000 level")
        self.assertContains(response, "3000 level")

    def test_the_page_says_several_can_be_picked(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "several at once")

    def test_a_joined_course_leaves_the_picker(self):
        self.client.post(reverse("course-join"), {"course_id": self.courses[0].pk})

        response = self.client.get(reverse("home"))

        self.assertNotContains(response, f'type="checkbox" name="course_id" value="{self.courses[0].pk}"')

    def test_the_whole_timetable_joins_in_one_submission(self):
        """End to end: what the rendered form can now send, the view accepts."""
        self.client.post(reverse("course-join"), {"course_id": [c.pk for c in self.courses]})

        response = self.client.get(reverse("home"))

        for course in self.courses:
            with self.subTest(course=course.code):
                self.assertContains(response, course.code)


class UnverifiedHomePageTests(TestCase):
    """A self-registered account that has not confirmed its email address."""

    def setUp(self):
        university = University.objects.create(name="Demo University", email_domain="example.edu")
        self.user = User.objects.create(
            university=university,
            email="new@example.edu",
            display_name="New Person",
            password_hash=hash_password(PASSWORD),
        )
        self.client.post(reverse("login"), {"email": self.user.email, "password": PASSWORD})

    def test_it_says_the_tutor_needs_a_confirmed_email(self):
        """Better to explain what is missing than to let them click into a refusal."""
        response = self.client.get(reverse("home"))

        self.assertContains(response, "email address is confirmed")
