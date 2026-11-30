"""Tests for finding stored memories by keyword (ADR-0004).

    python manage.py test tutor.tests.test_memory_recall

Recall used to be a cosine comparison of embeddings, which needed a provider call to score a
question. It is now keyword overlap, so these tests run entirely offline - which is also the point
of the change: there is no embedding key to configure and nothing to re-embed.

Each test gets its own throwaway database file, because the store is a real SQLite file and a
shared one would let the order tests run in decide what they see.
"""

import os
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from tutor_chat import memory

ALICE = "user-1"
BOB = "user-2"


class MemoryRecallTests(SimpleTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self._saved = os.environ.get("MEMORY_DB_PATH")
        os.environ["MEMORY_DB_PATH"] = str(Path(directory.name) / "memories.db")
        self.addCleanup(self._restore)

    def _restore(self):
        if self._saved is None:
            os.environ.pop("MEMORY_DB_PATH", None)
        else:
            os.environ["MEMORY_DB_PATH"] = self._saved

    def remember(self, content, user_key=ALICE, memory_type="semantic"):
        memory.add_memory(user_key, memory_type, content)

    def recall(self, query, user_key=ALICE, **kwargs):
        return [m["content"] for m in memory.retrieve_relevant_memories(user_key, query, **kwargs)]

    def test_a_shared_word_finds_the_memory(self):
        self.remember("The student is studying recursion")

        self.assertEqual(self.recall("I am stuck on recursion"), ["The student is studying recursion"])

    def test_a_memory_with_nothing_in_common_is_left_out(self):
        """The floor keyword matching has and cosine similarity did not: no match means nothing."""
        self.remember("The student prefers worked examples")

        self.assertEqual(self.recall("what is the capital of France"), [])

    def test_the_best_match_comes_first(self):
        self.remember("The student struggles with pointers")
        self.remember("The student struggles with pointers in linked lists")

        self.assertEqual(
            self.recall("pointers in linked lists")[0],
            "The student struggles with pointers in linked lists",
        )

    def test_matching_ignores_case(self):
        self.remember("The student uses Python")

        self.assertEqual(len(self.recall("PYTHON questions")), 1)

    def test_common_words_alone_do_not_match(self):
        """Otherwise every memory would match every question through "the" and "with"."""
        self.remember("The student is studying recursion")

        self.assertEqual(self.recall("what about the thing with that"), [])

    def test_a_question_of_only_common_words_returns_nothing(self):
        self.remember("The student is studying recursion")

        self.assertEqual(self.recall("how are you"), [])

    def test_top_k_caps_what_comes_back(self):
        for n in range(5):
            self.remember(f"The student asked about recursion case {n}")

        self.assertEqual(len(self.recall("recursion", top_k=2)), 2)

    def test_one_users_memories_are_invisible_to_another(self):
        """The reason every function takes a user_key: the store was global before."""
        self.remember("Alice is studying recursion", user_key=ALICE)

        self.assertEqual(self.recall("recursion", user_key=BOB), [])

    def test_an_updated_memory_is_found_by_its_new_wording(self):
        self.remember("The student is studying recursion")
        stored = memory.get_all_memories(ALICE)[0]

        memory.update_memory(ALICE, stored["id"], "semantic", "The student is studying induction")

        self.assertEqual(self.recall("induction"), ["The student is studying induction"])
        self.assertEqual(self.recall("recursion"), [])


class EmbeddingColumnTests(SimpleTestCase):
    """A store written before this change still has the NOT NULL embedding column on it."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.path = str(Path(directory.name) / "old.db")
        self._saved = os.environ.get("MEMORY_DB_PATH")
        os.environ["MEMORY_DB_PATH"] = self.path
        self.addCleanup(self._restore)

    def _restore(self):
        if self._saved is None:
            os.environ.pop("MEMORY_DB_PATH", None)
        else:
            os.environ["MEMORY_DB_PATH"] = self._saved

    def test_an_old_store_still_accepts_new_memories(self):
        """Without dropping the old column, every insert would fail its NOT NULL constraint."""
        import sqlite3

        conn = sqlite3.connect(self.path)
        conn.execute(
            "CREATE TABLE memories ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, user_key TEXT NOT NULL, "
            "memory_type TEXT NOT NULL, content TEXT NOT NULL, embedding TEXT NOT NULL, "
            "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO memories (user_key, memory_type, content, embedding, created_at, updated_at) "
            "VALUES ('user-1', 'semantic', 'The student is studying recursion', '[0.1]', 'then', 'then')"
        )
        conn.commit()
        conn.close()

        memory.add_memory(ALICE, "semantic", "The student also uses Python")

        self.assertEqual(len(memory.get_all_memories(ALICE)), 2)
        self.assertEqual(len(memory.retrieve_relevant_memories(ALICE, "recursion")), 1)
