"""Finding the passages of a course's materials that bear on a question (ADR-0004).

Keyword overlap over `MaterialChunk` rows: no embeddings and no pgvector, so it runs identically on
SQLite in development and PostgreSQL in CI and production (ADR-0002), and it can be explained in
the oral defense without hand-waving about vector space.

**Materials are course-wide, never term-scoped.** `Material` has a course and no term, by the same
decision that gave `Course` no term field (G2): notes shared last spring are still there for someone
who joins in the autumn. Class rooms are per term (ADR-0014) but retrieval is not, so a student in
this term's room is answered from every term the course has ever run. That is the point, and the
only thing keeping it true is that nothing here filters on a term - there is a test for it.

Two layers do the work. The database narrows loosely: a chunk is a candidate if it contains any
query word as a substring, which `icontains` does on both backends. Python then ranks exactly, on
whole words, so a candidate matched only because "cat" appears inside "concatenate" scores zero and
falls out. Loose filter, exact ranking.
"""

import re

from django.db.models import Q

from library.models import ExtractionStatus, MaterialChunk

# How many passages a reply is given. Enough to answer from more than one document, few enough that
# the prompt stays mostly conversation.
MAX_PASSAGES = 6

# A long chunk is trimmed before it reaches the prompt. A slide deck's chunk can run to thousands of
# characters, and six of those would crowd out the conversation they are meant to support.
MAX_PASSAGE_CHARS = 1200

# Words too common to tell one passage from another. Words shorter than three letters are dropped by
# length in `terms`, so this list only needs the common longer ones.
#
# There is a second copy of this idea in tutor_chat/memory.py, deliberately not shared: that module
# belongs to the Streamlit service, which must not import Django (ADR-0011) and does not have this
# package on its path. One import would couple the two services together to save ten lines.
STOPWORDS = frozenset(
    {
        "about",
        "all",
        "also",
        "and",
        "any",
        "are",
        "because",
        "been",
        "being",
        "but",
        "can",
        "could",
        "did",
        "does",
        "doing",
        "for",
        "from",
        "get",
        "got",
        "has",
        "have",
        "here",
        "how",
        "into",
        "its",
        "just",
        "like",
        "more",
        "most",
        "much",
        "not",
        "should",
        "some",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "they",
        "this",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


def terms(text: str) -> set[str]:
    """The words worth matching on: lowercased, three letters or more, minus the common ones."""
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) >= 3 and w not in STOPWORDS}


def relevant_chunks(course, question: str, limit: int = MAX_PASSAGES) -> list[MaterialChunk]:
    """The passages of this course's materials that share wording with the question, best first.

    Only indexed, non-removed materials are considered: a pending material has no chunks yet, a
    failed one never will, and a removed one is never shown to anyone again (E3).

    Every term the course has run is in scope - see this module's docstring. A passage with no word
    in common scores zero and is left out entirely, so an unrelated question is answered from the
    conversation alone rather than from six irrelevant passages.
    """
    wanted = terms(question)
    if not wanted:
        return []

    # Loose database filter: any query word as a substring. Narrows a course's whole library down to
    # a handful of rows without asking the database to understand word boundaries.
    candidates = Q()
    for word in wanted:
        candidates |= Q(text__icontains=word)

    rows = (
        MaterialChunk.objects.filter(
            material__course=course,
            material__removed_at__isnull=True,
            material__extraction_status=ExtractionStatus.INDEXED,
        )
        .filter(candidates)
        .select_related("material")
    )

    scored = []
    for chunk in rows:
        shared = len(wanted & terms(chunk.text))
        if shared:
            # Ties break towards the shorter passage: the same number of matching words in less
            # text is a denser match, and it costs fewer tokens to include.
            scored.append((shared, -chunk.char_count, chunk))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [chunk for _, _, chunk in scored[:limit]]


def passage_text(chunk: MaterialChunk) -> str:
    """One passage's text, trimmed to the prompt budget on a word boundary where possible."""
    text = chunk.text.strip()
    if len(text) <= MAX_PASSAGE_CHARS:
        return text

    cut = text[:MAX_PASSAGE_CHARS]
    # Prefer to end at the last space, so the passage does not stop mid-word.
    spaced = cut.rsplit(" ", 1)[0]
    return f"{spaced or cut}..."
