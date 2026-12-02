"""Tests for reading the text out of an uploaded file (LIB-2, #22).

    python manage.py test library.tests.test_extraction

The three seed files are used as the real cases, which is what ADR-0006 asked for: a parser choice
is only justified if it reads the files we actually have. Synthetic documents cover the awkward
shapes those three do not have - an empty one, a table-only one, notes on a slide.

`DocxTableTests` is the one to keep: the Big-O cheat sheet keeps its whole complexity table in a
Word table, and a paragraphs-only reader returns the surrounding prose and silently drops the
content students came for.
"""

import io
import tempfile
import zipfile
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from library import extraction
from library.models import ExtractionStatus, FileKind, MaterialChunk
from tests import factories

SEED_FILES = Path(settings.BASE_DIR) / "seed" / "files"


def a_docx(paragraphs=(), table_rows=()) -> bytes:
    """A real .docx built in memory, so a test can ask for exactly one shape."""
    import docx

    document = docx.Document()
    for text in paragraphs:
        document.add_paragraph(text)
    if table_rows:
        table = document.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for row_index, row in enumerate(table_rows):
            for cell_index, value in enumerate(row):
                table.cell(row_index, cell_index).text = value

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def a_pptx(slides=()) -> bytes:
    """A real .pptx. Each slide is (title, notes); either may be an empty string."""
    import pptx

    presentation = pptx.Presentation()
    for title, notes in slides:
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])
        if title:
            slide.shapes.title.text = title
        if notes:
            slide.notes_slide.notes_text_frame.text = notes

    buffer = io.BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


class SeedFileTests(SimpleTestCase):
    """ADR-0006: all three readers must read the files in seed/files/."""

    def text_of(self, name, kind):
        return extraction.extract_text(kind, (SEED_FILES / name).read_bytes())

    def test_the_seed_pdf_is_read(self):
        text = self.text_of("loops-and-iteration-notes.pdf", FileKind.PDF)

        self.assertIn("loop", text.lower())
        self.assertGreater(len(text), 200)

    def test_the_seed_docx_is_read(self):
        text = self.text_of("big-o-cheat-sheet.docx", FileKind.DOCX)

        self.assertIn("Big-O", text)
        self.assertGreater(len(text), 200)

    def test_the_seed_pptx_is_read(self):
        text = self.text_of("recursion-slides.pptx", FileKind.PPTX)

        self.assertIn("ecursion", text)
        self.assertGreater(len(text), 200)


class DocxTableTests(SimpleTestCase):
    """A cheat sheet's content lives in a table. Dropping tables drops the document."""

    def test_the_seed_cheat_sheets_complexity_table_is_read(self):
        text = extraction.extract_text(FileKind.DOCX, (SEED_FILES / "big-o-cheat-sheet.docx").read_bytes())

        for expected in ("O(1)", "O(log n)", "O(n log n)", "Binary search", "Merge sort"):
            with self.subTest(expected=expected):
                self.assertIn(expected, text)

    def test_a_table_only_document_is_not_empty(self):
        data = a_docx(table_rows=[("Notation", "Name"), ("O(1)", "Constant")])

        text = extraction.extract_text(FileKind.DOCX, data)

        self.assertIn("O(1)", text)
        self.assertIn("Constant", text)

    def test_cells_in_a_row_stay_on_one_line(self):
        data = a_docx(table_rows=[("O(1)", "Constant", "Index lookup")])

        text = extraction.extract_text(FileKind.DOCX, data)

        self.assertIn("O(1) | Constant | Index lookup", text)


class PptxNotesTests(SimpleTestCase):
    """The slide says the answer; the notes say why. Both are worth having."""

    def test_speaker_notes_are_included(self):
        data = a_pptx([("Merge sort", "It is O(n log n) because the recursion is log n deep.")])

        text = extraction.extract_text(FileKind.PPTX, data)

        self.assertIn("Merge sort", text)
        self.assertIn("log n deep", text)

    def test_a_slide_with_no_notes_still_works(self):
        data = a_pptx([("Just a title", "")])

        self.assertIn("Just a title", extraction.extract_text(FileKind.PPTX, data))


class FailureTests(SimpleTestCase):
    """Every failure is a sentence a student could read, never an exception out of a parser."""

    def test_empty_bytes_are_refused(self):
        with self.assertRaises(extraction.ExtractionFailed):
            extraction.extract_text(FileKind.PDF, b"")

    def test_a_file_that_is_not_really_a_pdf_is_refused(self):
        """What the upload tests' `pdf()` helper produces: right signature, unreadable content."""
        with self.assertRaisesMessage(extraction.ExtractionFailed, "could not be read"):
            extraction.extract_text(FileKind.PDF, b"%PDF-1.4\n" + b"x" * 200)

    def test_a_damaged_word_file_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", "not xml at all")

        with self.assertRaises(extraction.ExtractionFailed):
            extraction.extract_text(FileKind.DOCX, buffer.getvalue())

    def test_a_word_file_with_no_text_says_so(self):
        with self.assertRaisesMessage(extraction.ExtractionFailed, "no text"):
            extraction.extract_text(FileKind.DOCX, a_docx(paragraphs=["", "   "]))

    def test_a_pdf_with_no_text_blames_scanning_rather_than_the_student(self):
        """ADR-0006: no OCR in this release, so say that rather than "failed"."""
        import pypdf

        writer = pypdf.PdfWriter()
        writer.add_blank_page(width=200, height=200)
        buffer = io.BytesIO()
        writer.write(buffer)

        with self.assertRaisesMessage(extraction.ExtractionFailed, "Scanned pages are images"):
            extraction.extract_text(FileKind.PDF, buffer.getvalue())

    def test_a_format_with_no_reader_is_refused(self):
        with self.assertRaisesMessage(extraction.ExtractionFailed, "no reader"):
            extraction.extract_text("xlsx", b"anything")


class ChunkTextTests(SimpleTestCase):
    def test_no_text_makes_no_chunks(self):
        self.assertEqual(extraction.chunk_text(""), [])
        self.assertEqual(extraction.chunk_text("   \n\n  "), [])

    def test_short_text_is_one_chunk(self):
        self.assertEqual(extraction.chunk_text("A short note."), ["A short note."])

    def test_paragraphs_are_kept_whole_while_they_fit(self):
        chunks = extraction.chunk_text("First para.\n\nSecond para.", size=100)

        self.assertEqual(chunks, ["First para.\n\nSecond para."])

    def test_paragraphs_are_split_across_chunks_once_they_do_not_fit(self):
        chunks = extraction.chunk_text("a" * 60 + "\n\n" + "b" * 60, size=100)

        self.assertEqual(len(chunks), 2)
        self.assertTrue(chunks[0].startswith("a"))
        self.assertTrue(chunks[1].startswith("b"))

    def test_no_chunk_is_longer_than_the_budget(self):
        """A PDF often yields one enormous paragraph with no blank lines in it."""
        text = " ".join(["word"] * 2000)

        for chunk in extraction.chunk_text(text, size=200):
            self.assertLessEqual(len(chunk), 200)

    def test_a_long_paragraph_is_split_without_cutting_a_word(self):
        text = " ".join(["recursion"] * 500)

        for chunk in extraction.chunk_text(text, size=100):
            for word in chunk.split():
                self.assertEqual(word, "recursion")

    def test_text_with_no_spaces_at_all_is_still_bounded(self):
        chunks = extraction.chunk_text("x" * 500, size=100)

        self.assertTrue(chunks)
        for chunk in chunks:
            self.assertLessEqual(len(chunk), 100)

    def test_nothing_is_lost_or_duplicated(self):
        """No overlap between chunks: the words out equal the words in, once each."""
        text = "\n\n".join(f"Paragraph {n} about recursion and loops." for n in range(40))

        rejoined = " ".join(extraction.chunk_text(text, size=120)).split()

        self.assertEqual(rejoined, text.split())


class StoredMaterialTestCase(TestCase):
    """A course and a storage folder, with a helper that puts real bytes on disk.

    A base class with no tests of its own: subclassing a TestCase that has tests would run them
    again under the subclass's name, which is noise in the output and time on the clock.
    """

    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.storage_dir = Path(storage.name)
        override = override_settings(STORAGE_DIR=self.storage_dir)
        override.enable()
        self.addCleanup(override.disable)

        self.course = factories.a_course()

    def a_stored_material(self, name="big-o-cheat-sheet.docx", kind=FileKind.DOCX, data=None):
        """A Material whose bytes are really on disk, as an upload would have left them."""
        data = data if data is not None else (SEED_FILES / name).read_bytes()
        material = factories.a_material(
            self.course, file_kind=kind, extraction_status=ExtractionStatus.PENDING
        )
        target = self.storage_dir / material.storage_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return material


class IndexMaterialTests(StoredMaterialTestCase):
    """Reading a stored file and writing its chunks."""

    def test_a_material_is_indexed_into_chunks(self):
        material = self.a_stored_material()

        count = extraction.index_material(material)

        material.refresh_from_db()
        self.assertGreater(count, 0)
        self.assertEqual(material.extraction_status, ExtractionStatus.INDEXED)
        self.assertEqual(material.chunks.count(), count)

    def test_the_chunks_are_numbered_from_zero_in_order(self):
        material = self.a_stored_material()

        extraction.index_material(material)

        ordinals = list(material.chunks.order_by("ordinal").values_list("ordinal", flat=True))
        self.assertEqual(ordinals, list(range(len(ordinals))))

    def test_the_char_count_matches_the_text(self):
        material = self.a_stored_material()

        extraction.index_material(material)

        for chunk in material.chunks.all():
            self.assertEqual(chunk.char_count, len(chunk.text))

    def test_re_indexing_replaces_the_chunks_rather_than_adding_more(self):
        """A parser improvement must not leave two copies to retrieve from."""
        material = self.a_stored_material()
        extraction.index_material(material)
        first = material.chunks.count()

        extraction.index_material(material)

        self.assertEqual(material.chunks.count(), first)

    def test_a_missing_file_is_a_readable_failure(self):
        material = factories.a_material(self.course, extraction_status=ExtractionStatus.PENDING)

        with self.assertRaisesMessage(extraction.ExtractionFailed, "missing"):
            extraction.index_material(material)

    def test_a_failure_leaves_the_material_as_it_was(self):
        material = self.a_stored_material(data=b"%PDF-1.4\nnonsense", kind=FileKind.PDF)

        with self.assertRaises(extraction.ExtractionFailed):
            extraction.index_material(material)

        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.PENDING)


class TryIndexTests(StoredMaterialTestCase):
    """The upload path: a file that cannot be parsed must not fail anything."""

    def test_a_readable_file_is_indexed(self):
        material = self.a_stored_material()

        self.assertTrue(extraction.try_index(material))

        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.INDEXED)

    def test_an_unreadable_file_is_marked_failed_rather_than_raising(self):
        material = self.a_stored_material(data=b"%PDF-1.4\nnonsense", kind=FileKind.PDF)

        self.assertFalse(extraction.try_index(material))

        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.FAILED)
        self.assertEqual(material.chunks.count(), 0)

    def test_the_reason_is_kept_for_the_material_page(self):
        """LIB-4 shows the student why their file could not be read."""
        material = self.a_stored_material(data=b"%PDF-1.4\nnonsense", kind=FileKind.PDF)

        extraction.try_index(material)

        material.refresh_from_db()
        self.assertIn("could not be read", material.extraction_error)

    def test_a_later_success_clears_the_old_reason(self):
        material = self.a_stored_material()
        material.extraction_status = ExtractionStatus.FAILED
        material.extraction_error = "An old reason."
        material.save()

        extraction.try_index(material)

        material.refresh_from_db()
        self.assertEqual(material.extraction_error, "")

    def test_the_file_is_kept_even_when_its_text_cannot_be_read(self):
        """A material the tutor cannot read is still a file the student shared."""
        material = self.a_stored_material(data=b"%PDF-1.4\nnonsense", kind=FileKind.PDF)

        extraction.try_index(material)

        self.assertTrue((self.storage_dir / material.storage_key).exists())


class UploadIndexesImmediatelyTests(TestCase):
    """An upload is searchable as soon as it finishes, which is the whole point of LIB-2."""

    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        override = override_settings(STORAGE_DIR=Path(storage.name))
        override.enable()
        self.addCleanup(override.disable)

        self.course = factories.a_course()
        self.student = factories.a_member(self.course)

    def upload(self, name):
        from library import uploads

        return uploads.add_material(
            course=self.course,
            uploader=self.student,
            data=(SEED_FILES / name).read_bytes(),
            filename=name,
        )

    def test_a_real_file_is_indexed_by_the_upload(self):
        material = self.upload("big-o-cheat-sheet.docx")

        self.assertEqual(material.extraction_status, ExtractionStatus.INDEXED)
        self.assertGreater(material.chunks.count(), 0)

    def test_the_tutor_can_retrieve_it_straight_away(self):
        """The end of the chain: uploaded, indexed, and findable by a question."""
        from library import retrieval

        self.upload("big-o-cheat-sheet.docx")

        found = retrieval.relevant_chunks(self.course, "what is the big O of binary search")

        self.assertTrue(found, "an uploaded, indexed material was not retrievable")
        self.assertIn("Binary search", " ".join(chunk.text for chunk in found))


class ExtractMaterialsCommandTests(TestCase):
    """The backfill command, for materials that did not arrive through an upload."""

    def setUp(self):
        storage = tempfile.TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.storage_dir = Path(storage.name)
        override = override_settings(STORAGE_DIR=self.storage_dir)
        override.enable()
        self.addCleanup(override.disable)

        self.course = factories.a_course()

    def a_pending_material(self, status=ExtractionStatus.PENDING, course=None):
        material = factories.a_material(
            course or self.course, file_kind=FileKind.DOCX, extraction_status=status
        )
        target = self.storage_dir / material.storage_key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((SEED_FILES / "big-o-cheat-sheet.docx").read_bytes())
        return material

    def run_command(self, *args):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("extract_materials", *args, stdout=out)
        return out.getvalue()

    def test_pending_materials_are_indexed(self):
        material = self.a_pending_material()

        self.run_command()

        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.INDEXED)

    def test_an_indexed_material_is_left_alone_by_default(self):
        material = self.a_pending_material(status=ExtractionStatus.INDEXED)

        self.assertIn("Nothing to index", self.run_command())

        material.refresh_from_db()
        self.assertEqual(material.chunks.count(), 0)

    def test_all_re_indexes_everything(self):
        material = self.a_pending_material(status=ExtractionStatus.INDEXED)

        self.run_command("--all")

        self.assertGreater(material.chunks.count(), 0)

    def test_failed_materials_are_skipped_unless_asked_for(self):
        material = self.a_pending_material(status=ExtractionStatus.FAILED)

        self.run_command()
        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.FAILED)

        self.run_command("--failed")
        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.INDEXED)

    def test_a_removed_material_is_never_read_again(self):
        """E3: removed materials stay for the audit trail and are shown to nobody."""
        from django.utils import timezone

        material = self.a_pending_material()
        material.removed_at = timezone.now()
        material.save(update_fields=["removed_at"])

        self.run_command()

        material.refresh_from_db()
        self.assertEqual(material.extraction_status, ExtractionStatus.PENDING)
        self.assertEqual(MaterialChunk.objects.count(), 0)

    def test_one_course_can_be_indexed_on_its_own(self):
        mine = self.a_pending_material()
        other_course = factories.a_course()
        theirs = self.a_pending_material(course=other_course)

        self.run_command("--course", str(self.course.pk))

        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertEqual(mine.extraction_status, ExtractionStatus.INDEXED)
        self.assertEqual(theirs.extraction_status, ExtractionStatus.PENDING)
