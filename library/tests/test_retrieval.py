"""Tests for finding the passages that bear on a question (ADR-0004).

    python manage.py test library.tests.test_retrieval

The case this file exists for is `CrossTermTests`: a room is per term, but the documents the tutor
answers from are not. Nothing in retrieval.py filters on a term, and these tests are what keeps
anyone from adding one.
"""

from django.test import TestCase

from library import retrieval
from library.models import ExtractionStatus
from tests import factories


class TermsTests(TestCase):
    """The word-splitting the scoring is built on."""

    def test_short_and_common_words_are_dropped(self):
        self.assertEqual(retrieval.terms("What is the big O of a loop"), {"big", "loop"})

    def test_case_is_ignored(self):
        self.assertEqual(retrieval.terms("Recursion RECURSION"), {"recursion"})

    def test_punctuation_does_not_become_part_of_a_word(self):
        self.assertEqual(retrieval.terms("recursion, loops!"), {"recursion", "loops"})


class RelevantChunksTests(TestCase):
    def setUp(self):
        self.course = factories.a_course()

    def chunk(self, text, *, course=None, **fields):
        material = factories.a_material(
            course or self.course, extraction_status=ExtractionStatus.INDEXED, **fields
        )
        return factories.a_chunk(material, text=text)

    def titles(self, question):
        found = retrieval.relevant_chunks(self.course, question)
        return [chunk.material.title for chunk in found]

    def test_a_shared_word_finds_the_passage(self):
        self.chunk("Recursion is a function defined in terms of itself.", title="Recursion notes")

        self.assertEqual(self.titles("how does recursion work"), ["Recursion notes"])

    def test_a_passage_with_nothing_in_common_is_left_out(self):
        self.chunk("Pointers hold addresses.", title="Pointers")

        self.assertEqual(self.titles("what is a binary heap"), [])

    def test_a_question_of_only_common_words_finds_nothing(self):
        self.chunk("Recursion is a function defined in terms of itself.", title="Recursion notes")

        self.assertEqual(self.titles("how are you"), [])

    def test_the_denser_match_ranks_first(self):
        """Same matching words in less text is the better passage, and cheaper to send."""
        self.chunk("recursion " + ("filler words here " * 60), title="Long")
        self.chunk("recursion", title="Short")

        self.assertEqual(self.titles("recursion")[0], "Short")

    def test_a_substring_match_alone_does_not_count(self):
        """The database filter is loose on purpose; the Python ranking is what must be exact."""
        self.chunk("Concatenate the two strings.", title="Strings")

        self.assertEqual(self.titles("cat"), [])

    def test_another_courses_materials_are_never_returned(self):
        other = factories.a_course()
        self.chunk("Recursion is everywhere.", course=other, title="Other course notes")

        self.assertEqual(self.titles("recursion"), [])

    def test_a_removed_material_is_never_returned(self):
        """E3: removed materials stay for the audit trail and are shown to nobody again."""
        from django.utils import timezone

        chunk = self.chunk("Recursion is a function defined in terms of itself.", title="Gone")
        chunk.material.removed_at = timezone.now()
        chunk.material.save(update_fields=["removed_at"])

        self.assertEqual(self.titles("recursion"), [])

    def test_a_pending_material_is_never_returned(self):
        """Pending means extraction has not run, so there is nothing trustworthy to quote."""
        material = factories.a_material(self.course, extraction_status=ExtractionStatus.PENDING)
        factories.a_chunk(material, text="Recursion is a function defined in terms of itself.")

        self.assertEqual(self.titles("recursion"), [])

    def test_a_failed_material_is_never_returned(self):
        material = factories.a_material(self.course, extraction_status=ExtractionStatus.FAILED)
        factories.a_chunk(material, text="Recursion is a function defined in terms of itself.")

        self.assertEqual(self.titles("recursion"), [])

    def test_the_number_of_passages_is_capped(self):
        for n in range(retrieval.MAX_PASSAGES + 4):
            self.chunk(f"Recursion case {n}.", title=f"Notes {n}")

        self.assertEqual(len(retrieval.relevant_chunks(self.course, "recursion")), retrieval.MAX_PASSAGES)

    def test_the_cap_can_be_lowered_by_the_caller(self):
        for n in range(4):
            self.chunk(f"Recursion case {n}.", title=f"Notes {n}")

        self.assertEqual(len(retrieval.relevant_chunks(self.course, "recursion", limit=2)), 2)


class CrossTermTests(TestCase):
    """G2: a course outlives the semester, so every term's documents answer every term's question.

    Rooms are separated by term (ADR-0014); materials are not, and must not be. `Material` has no
    term field at all, so the only way this could break is if retrieval started joining through
    Enrollment to find one - which is exactly what these tests forbid.
    """

    def test_a_document_shared_by_a_past_student_is_still_found(self):
        course = factories.a_course()
        last_spring = factories.a_user()
        factories.an_enrollment(last_spring, course, term="2026-SP")
        material = factories.a_material(
            course, uploader=last_spring, title="Spring notes", extraction_status=ExtractionStatus.INDEXED
        )
        factories.a_chunk(material, text="A hash collision is two keys landing in one bucket.")

        # Someone enrolled this autumn, who was not here in the spring.
        this_fall = factories.a_user(course.university)
        factories.an_enrollment(this_fall, course, term="2026-FA")

        found = retrieval.relevant_chunks(course, "what is a hash collision")

        self.assertEqual([c.material.title for c in found], ["Spring notes"])

    def test_documents_from_several_terms_come_back_together(self):
        course = factories.a_course()
        for term, title in (("2025-FA", "Autumn 2025"), ("2026-SP", "Spring 2026"), ("2026-FA", "Now")):
            uploader = factories.a_user(course.university)
            factories.an_enrollment(uploader, course, term=term)
            material = factories.a_material(
                course, uploader=uploader, title=title, extraction_status=ExtractionStatus.INDEXED
            )
            factories.a_chunk(material, text="Recursion needs a base case.")

        found = retrieval.relevant_chunks(course, "recursion base case")

        self.assertEqual(sorted(c.material.title for c in found), ["Autumn 2025", "Now", "Spring 2026"])


class PassageTextTests(TestCase):
    def test_a_short_passage_is_returned_whole(self):
        material = factories.a_material(extraction_status=ExtractionStatus.INDEXED)
        chunk = factories.a_chunk(material, text="  Recursion needs a base case.  ")

        self.assertEqual(retrieval.passage_text(chunk), "Recursion needs a base case.")

    def test_a_long_passage_is_trimmed(self):
        material = factories.a_material(extraction_status=ExtractionStatus.INDEXED)
        chunk = factories.a_chunk(material, text="word " * 1000)

        trimmed = retrieval.passage_text(chunk)

        self.assertLess(len(trimmed), retrieval.MAX_PASSAGE_CHARS + 10)
        self.assertTrue(trimmed.endswith("..."))

    def test_trimming_does_not_cut_a_word_in_half(self):
        material = factories.a_material(extraction_status=ExtractionStatus.INDEXED)
        chunk = factories.a_chunk(material, text="antidisestablishmentarianism " * 100)

        trimmed = retrieval.passage_text(chunk).removesuffix("...")

        for word in trimmed.split():
            self.assertEqual(word, "antidisestablishmentarianism")
