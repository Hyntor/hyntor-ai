"""Tests for one material's page and its download (LIB-4, #37).

    python manage.py test courses.tests.test_material

The download is the one place a stored file leaves the server, so most of these are refusals: no
one outside the course gets the page or the bytes, a removed material is served to nobody, and the
file is always an attachment of the type the upload detected, never something the browser runs.
"""

import tempfile
from pathlib import Path

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from library.models import ExtractionStatus, FileKind
from tests import clients, factories

PAST_TERM = "2020-SP"
PDF_BYTES = b"%PDF-1.4\nthe real bytes of the file"


def detail_url(material, course=None):
    return reverse("material-detail", args=[(course or material.course).pk, material.pk])


def download_url(material, course=None):
    return reverse("material-download", args=[(course or material.course).pk, material.pk])


class StoredFileTestCase(TestCase):
    """A course and a material whose bytes are really on disk, in a folder of the test's own."""

    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.storage_dir = Path(storage.name)
        override = override_settings(STORAGE_DIR=self.storage_dir)
        override.enable()
        self.addCleanup(override.disable)

        self.course = factories.a_course()
        self.material = self.a_stored_material()

    def a_stored_material(self, data=PDF_BYTES, **fields):
        material = factories.a_material(self.course, **fields)
        target = self.storage_dir / material.storage_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return material

    def download(self, client, material=None):
        """GET the file and read it to the end, as a browser would.

        Reading it through is what closes the file, and Windows will not delete an open one. Calling
        response.close() directly would also close it, but it fires request_finished, which closes
        the database connection in the middle of the test (PostgreSQL in CI; in-memory SQLite
        ignores it). The test client's own close, at the end of the content, avoids that.
        """
        response = client.get(download_url(material or self.material))
        response.body = response.getvalue()
        return response


class WhoMayUseItTests(StoredFileTestCase):
    def test_signed_out_is_sent_to_sign_in(self):
        stranger = clients.signed_out()

        for url in (detail_url(self.material), download_url(self.material)):
            with self.subTest(url=url):
                self.assertRedirects(stranger.get(url), reverse("login"), fetch_redirect_response=False)

    def test_anyone_not_in_the_course_gets_403(self):
        """Same university but never enrolled, another university, and an admin of neither."""
        same_university = clients.learner(self.course.university)
        for who in (same_university, clients.outsider(self.course), clients.admin()):
            for url in (detail_url(self.material), download_url(self.material)):
                with self.subTest(who=who.user.email, url=url):
                    self.assertEqual(who.get(url).status_code, 403)

    def test_an_outsider_cannot_tell_which_material_ids_exist(self):
        """403 whether the material is real or not, so guessing ids learns nothing."""
        outsider = clients.learner(self.course.university)
        missing = reverse("material-detail", args=[self.course.pk, 999_999])

        self.assertEqual(outsider.get(missing).status_code, 403)

    def test_a_member_from_a_past_term_can_still_read_and_download_it(self):
        """G2: what was shared outlives the term it was shared in."""
        user = factories.a_learner(self.course.university)
        factories.an_enrollment(user, self.course, term=PAST_TERM)
        client = clients._as(user)

        self.assertEqual(client.get(detail_url(self.material)).status_code, 200)
        self.assertEqual(self.download(client).status_code, 200)

    def test_an_unverified_member_can_read_and_download_it(self):
        """Only the tutor needs a confirmed address; the library spends no AI quota."""
        user = factories.an_unverified_learner(self.course.university)
        factories.an_enrollment(user, self.course)
        client = clients._as(user)

        self.assertEqual(client.get(detail_url(self.material)).status_code, 200)
        self.assertEqual(self.download(client).status_code, 200)

    def test_only_get_is_accepted(self):
        member = clients.member(self.course)

        for url in (detail_url(self.material), download_url(self.material)):
            with self.subTest(url=url):
                self.assertEqual(member.post(url).status_code, 405)


class NotServedTests(StoredFileTestCase):
    def test_a_removed_material_is_not_served(self):
        """E3: kept for the audit trail, shown to nobody, its bytes included."""
        self.material.removed_at = timezone.now()
        self.material.save(update_fields=["removed_at"])
        member = clients.member(self.course)

        self.assertEqual(member.get(detail_url(self.material)).status_code, 404)
        self.assertEqual(member.get(download_url(self.material)).status_code, 404)

    def test_another_courses_material_is_not_served_through_this_course(self):
        """Being in one course does not open another's files by swapping the material id."""
        elsewhere = factories.a_material(factories.a_course(self.course.university))
        member = clients.member(self.course)

        self.assertEqual(member.get(detail_url(elsewhere, course=self.course)).status_code, 404)
        self.assertEqual(member.get(download_url(elsewhere, course=self.course)).status_code, 404)

    def test_a_course_that_does_not_exist_is_404(self):
        member = clients.member(self.course)

        self.assertEqual(member.get(reverse("material-detail", args=[999_999, 1])).status_code, 404)

    def test_a_missing_stored_file_is_404_and_logged(self):
        (self.storage_dir / self.material.storage_key).unlink()

        with self.assertLogs("courses.views", level="WARNING") as logs:
            response = clients.member(self.course).get(download_url(self.material))

        self.assertEqual(response.status_code, 404)
        self.assertIn(str(self.material.pk), logs.output[0])


class DownloadTests(StoredFileTestCase):
    def setUp(self):
        super().setUp()
        self.member = clients.member(self.course)

    def test_a_member_gets_the_exact_bytes(self):
        response = self.download(self.member)

        self.assertEqual(response.body, PDF_BYTES)

    def test_it_is_an_attachment_named_after_the_title(self):
        material = self.a_stored_material(data=b"%PDF-1.4\nother", title="Loop notes")

        response = self.download(self.member, material)

        self.assertEqual(response["Content-Disposition"], 'attachment; filename="Loop notes.pdf"')

    def test_the_type_comes_from_the_detected_kind_not_the_title(self):
        """A title ending in .html must not make the browser treat the file as a page of this site."""
        material = self.a_stored_material(
            data=b"PK\x03\x04 a pptx", file_kind=FileKind.PPTX, title="evil.html"
        )

        response = self.download(self.member, material)

        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        )
        self.assertTrue(response["Content-Disposition"].startswith("attachment;"))
        self.assertTrue(response["Content-Disposition"].endswith('.pptx"'))

    def test_the_browser_is_told_not_to_guess_the_type(self):
        response = self.download(self.member)

        self.assertEqual(response["X-Content-Type-Options"], "nosniff")


class PageTests(TestCase):
    """What the page shows. No bytes on disk are needed for any of it."""

    def setUp(self):
        self.course = factories.a_course(code="CSCI 1010")
        self.member = clients.member(self.course)

    def test_it_shows_title_type_uploader_date_size_and_status(self):
        uploader = factories.a_member(
            self.course, factories.a_learner(self.course.university, display_name="Lee Learner")
        )
        material = factories.a_material(
            self.course, uploader, title="Recursion Slides", file_kind=FileKind.PPTX, byte_size=2048, chunks=1
        )

        response = self.member.get(detail_url(material))

        uploaded = dateformat.format(timezone.localtime(material.uploaded_at), "j M Y")
        for text in (
            "Recursion Slides",
            "PowerPoint slides",
            "Lee Learner",
            "2.0\xa0KB",
            "Indexed",
            uploaded,
        ):
            self.assertContains(response, text)

    def test_it_links_to_the_download(self):
        material = factories.a_material(self.course)

        self.assertContains(self.member.get(detail_url(material)), download_url(material))

    def test_every_passage_has_an_anchor_in_order(self):
        """Tutor citations deep-link to #chunk-<ordinal>, so every one of them must exist."""
        material = factories.a_material(self.course, chunks=5)

        body = self.member.get(detail_url(material)).content.decode()

        positions = [body.index(f'id="chunk-{ordinal}"') for ordinal in range(5)]
        self.assertEqual(positions, sorted(positions))

    def test_passage_text_is_escaped(self):
        """The text came out of a stranger's file; it is shown, never run."""
        material = factories.a_material(self.course, extraction_status=ExtractionStatus.INDEXED)
        factories.a_chunk(material, text="<script>alert(1)</script>")

        response = self.member.get(detail_url(material))

        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")

    def test_a_pdfs_lines_read_as_paragraphs(self):
        """A PDF ends a line wherever the page or a slide's text box did. Shown as it is, a slide
        reads one or two words per row; joined up, it reads like the file."""
        material = factories.a_material(self.course, file_kind=FileKind.PDF)
        factories.a_chunk(material, text="A linked list\nstores each value\nin a node.\n\nNext page")

        response = self.member.get(detail_url(material))

        self.assertContains(response, "<p>A linked list stores each value in a node.</p>", html=True)
        self.assertContains(response, "<p>Next page</p>", html=True)

    def test_a_pdfs_list_items_keep_their_own_lines(self):
        material = factories.a_material(self.course, file_kind=FileKind.PDF)
        factories.a_chunk(material, text="Stacks\n• push and\npop\n• peek\n1. first\n2) second")

        response = self.member.get(detail_url(material))

        self.assertContains(
            response, "<p>Stacks<br>• push and pop<br>• peek<br>1. first<br>2) second</p>", html=True
        )

    def test_word_and_powerpoint_line_breaks_are_kept(self):
        """There a new line is one the author made: a bullet, a heading, a table row."""
        for kind in (FileKind.DOCX, FileKind.PPTX):
            with self.subTest(kind=kind):
                material = factories.a_material(self.course, file_kind=kind)
                factories.a_chunk(material, text="Stack\nLast in, first out")

                response = self.member.get(detail_url(material))

                self.assertContains(response, "<p>Stack<br>Last in, first out</p>", html=True)

    def test_a_failed_material_shows_the_reason_and_asks_for_a_readable_version(self):
        material = factories.a_material(
            self.course,
            extraction_status=ExtractionStatus.FAILED,
            extraction_error="No text could be read from that PDF.",
        )

        response = self.member.get(detail_url(material))

        self.assertContains(response, "No text could be read from that PDF.")
        self.assertContains(response, "a version with selectable text")
        self.assertContains(response, f"{reverse('course-library', args=[self.course.pk])}#upload")

    def test_a_failure_with_no_recorded_reason_still_says_why(self):
        """Materials that failed before the reason was stored have an empty one."""
        material = factories.a_material(self.course, extraction_status=ExtractionStatus.FAILED)

        self.assertContains(self.member.get(detail_url(material)), "Its text could not be read.")

    def test_a_pending_material_says_its_text_is_not_read_yet(self):
        material = factories.a_material(self.course)

        self.assertContains(self.member.get(detail_url(material)), "has not been read yet")

    def test_the_library_links_each_title_to_its_page(self):
        material = factories.a_material(self.course, title="Week 1")

        response = self.member.get(reverse("course-library", args=[self.course.pk]))

        self.assertContains(response, f'href="{detail_url(material)}"')
