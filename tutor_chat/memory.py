"""Long-term memory for the tutor: facts worth keeping between conversations.

Originally written by Bat-Orgil Erdenebat in multi-modal-ai-chatbot-rag. Adapted for Hyntor by
adding a `user_key` to every row and every query, so one person's memories are invisible to
everyone else. Before that change the store was global: any signed-in user could read, edit and
delete every other user's memories from the sidebar.

Every function therefore takes `user_key` first. Updates and deletes match on BOTH the row id and
the user_key, so a guessed or forged id still cannot reach another person's row.

Memories are found by keyword overlap, not by embedding. That is what ADR-0004 decided for this
scope, and dropping the vectors means the store needs no embedding provider of its own: one key to
configure, no column to re-embed when the model changes, and nothing to migrate when it does.
`retrieve_relevant_memories` says what the trade costs.
"""

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime

from google.genai import types

# On Render the container filesystem is rebuilt on every deploy, so this file does not survive one.
# That is acceptable for the demo; moving memories into PostgreSQL is tracked as follow-up work.
DEFAULT_DB_PATH = "memories.db"


def _db_path() -> str:
    """Where the memory store lives.

    Read on every call rather than once at import, so the setting is whatever the environment says
    now. A module-level constant would freeze the first value this process ever saw, which breaks
    tests that point each case at its own file.
    """
    return os.environ.get("MEMORY_DB_PATH") or DEFAULT_DB_PATH


EXTRACTION_MODEL = "gemini-3.1-flash-lite"

# Words too common to tell one memory from another. Words shorter than three letters are dropped by
# length in `_terms`, so this list only needs the common longer ones.
STOPWORDS = frozenset(
    {
        "about",
        "all",
        "and",
        "any",
        "are",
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

MEMORY_TYPES = ("semantic", "procedural", "episodic")

EXTRACTION_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["add", "update", "delete"]},
            "memory_id": {"type": "integer"},
            "memory_type": {"type": "string", "enum": list(MEMORY_TYPES)},
            "content": {"type": "string"},
        },
        "required": ["action", "memory_type", "content"],
    },
}

EXTRACTION_SYSTEM_PROMPT = """You are the memory-management module of a chatbot. Your job is to decide what should be permanently remembered about the user and the conversation, and to keep the memory store accurate and free of contradictions.

There are three types of memory:
- semantic: standalone facts (e.g. "The user's name is Alex", "The user is a Python developer", "The user is allergic to peanuts")
- procedural: how the user wants things done, preferences about process or style (e.g. "Always answer in bullet points", "The user prefers metric units")
- episodic: specific events or experiences mentioned in the conversation, tied to a time or occasion (e.g. "The user said they are traveling to Japan in March 2026")

You will be given the CURRENT MEMORY STORE (existing memories with their ids) and a RECENT CONVERSATION EXCERPT. For each memory-worthy piece of information, output an operation:
- "add": a genuinely new memory not already covered by an existing one.
- "update": an existing memory (reference its memory_id) whose content is outdated or contradicted by newer information. Always prefer the LATEST information when something conflicts with an existing memory - put the corrected, up-to-date content in "content".
- "delete": an existing memory (reference its memory_id) that is no longer true and should be removed entirely, with no replacement.

Rules:
- Do not create duplicate memories for the same fact.
- Only remember information that would plausibly be useful in a future, unrelated conversation. Ignore small talk, one-off questions, and anything not worth persisting.
- If nothing in the excerpt is memory-worthy, return an empty array.
- Return ONLY the JSON array of operations, matching the provided schema.
"""


@contextmanager
def _connect():
    """Open the store, commit on success, and always close.

    `with sqlite3.connect(...)` alone does NOT close the connection - it only wraps a transaction -
    so the original code leaked one connection per call. On a long-running server that leaks file
    handles, and on Windows it holds a lock on the file. This wrapper closes it in a finally block.
    """
    conn = sqlite3.connect(_db_path())
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_key TEXT NOT NULL,
            memory_type TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    # A database written before memories were scoped has no user_key column. Add it, leaving the
    # old rows with an empty key so they belong to nobody and are never shown to anyone.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(memories)")}
    if "user_key" not in columns:
        conn.execute("ALTER TABLE memories ADD COLUMN user_key TEXT NOT NULL DEFAULT ''")

    # A store written while memories were compared by embedding still has that column, and it is
    # NOT NULL - so an insert that no longer supplies a vector would be rejected by it. Dropped
    # rather than left to rot: the memories themselves are the part worth keeping.
    if "embedding" in columns:
        conn.execute("ALTER TABLE memories DROP COLUMN embedding")

    conn.execute("CREATE INDEX IF NOT EXISTS memories_by_user ON memories (user_key)")

    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _terms(text: str) -> set[str]:
    """The words worth matching on: lowercased, three letters or more, minus the common ones."""
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) >= 3 and w not in STOPWORDS}


def add_memory(user_key: str, memory_type: str, content: str) -> None:
    """Store one new memory for this user."""
    now = datetime.now(UTC).isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO memories (user_key, memory_type, content, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_key, memory_type, content, now, now),
        )


def update_memory(user_key: str, memory_id: int, memory_type: str, content: str) -> None:
    """Rewrite one of this user's memories."""
    now = datetime.now(UTC).isoformat()
    with _connect() as conn:
        # Matching on user_key as well as id means a forged id cannot edit someone else's memory.
        conn.execute(
            "UPDATE memories SET memory_type = ?, content = ?, updated_at = ? WHERE id = ? AND user_key = ?",
            (memory_type, content, now, memory_id, user_key),
        )


def delete_memory(user_key: str, memory_id: int) -> None:
    """Delete one of this user's memories. Matching on user_key too is what makes it theirs."""
    with _connect() as conn:
        conn.execute("DELETE FROM memories WHERE id = ? AND user_key = ?", (memory_id, user_key))


def delete_all_memories(user_key: str) -> None:
    """Deletes only this user's memories, never the whole table."""
    with _connect() as conn:
        conn.execute("DELETE FROM memories WHERE user_key = ?", (user_key,))


def get_all_memories(user_key: str) -> list[dict]:
    """Every memory belonging to this user, newest first within each type, for the sidebar."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, memory_type, content, updated_at FROM memories WHERE user_key = ? "
            "ORDER BY memory_type, updated_at DESC",
            (user_key,),
        ).fetchall()
    return [{"id": r[0], "memory_type": r[1], "content": r[2], "updated_at": r[3]} for r in rows]


def retrieve_relevant_memories(user_key: str, query: str, top_k: int = 5) -> list[dict]:
    """The memories that share wording with this question, best match first.

    Keyword overlap, not embeddings (ADR-0004). What that costs is real and worth naming: "car" no
    longer finds a memory about an "automobile", because a memory has to share an actual word with
    the question to be found at all.

    What it buys, besides one fewer provider: a memory with nothing in common scores zero and is
    left out, so an unrelated question adds nothing to the prompt. Cosine similarity had no such
    floor - it always returned its top few, however little they had to do with the question.

    Fine for a personal store of tens of memories. A real index would be needed well before it
    grew to thousands.
    """
    wanted = _terms(query)
    if not wanted:
        return []

    with _connect() as conn:
        rows = conn.execute(
            "SELECT id, memory_type, content, updated_at FROM memories WHERE user_key = ?",
            (user_key,),
        ).fetchall()

    scored = []
    for row_id, memory_type, content, updated_at in rows:
        shared = len(wanted & _terms(content))
        if shared:
            memory = {"id": row_id, "memory_type": memory_type, "content": content}
            # updated_at breaks ties newest-first, so a corrected memory outranks the stale one it
            # was meant to replace when both match the question equally well.
            scored.append((shared, updated_at, memory))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return [memory for _, _, memory in scored[:top_k]]


def format_memories_for_prompt(memories: list[dict]) -> str:
    """Render memories as the block of text added to the system prompt.

    Returns an empty string when there are none, so the prompt gains nothing rather than an empty
    heading the model might try to explain.
    """
    if not memories:
        return ""
    lines = "\n".join(f"- ({m['memory_type']}) {m['content']}" for m in memories)
    return (
        "\n\nRelevant long-term memories about the user (treat as accurate background "
        "context; do not mention that you are using stored memories unless asked):\n" + lines
    )


def extract_memories(client, user_key: str, conversation_messages: list[dict]) -> None:
    """Ask the model what is worth remembering from a conversation, and apply its answer.

    It returns add, update and delete operations rather than plain text, so it can correct an
    earlier memory that has since become wrong. Anything unparseable is ignored: a bad reply must
    not wipe someone's memories.
    """
    existing = get_all_memories(user_key)
    existing_text = (
        "\n".join(f"[id={m['id']}] ({m['memory_type']}) {m['content']}" for m in existing)
        or "(no memories yet)"
    )

    conversation_text = "\n".join(f"{msg['role']}: {msg['content']}" for msg in conversation_messages)

    prompt = f"CURRENT MEMORY STORE:\n{existing_text}\n\nRECENT CONVERSATION EXCERPT:\n{conversation_text}"

    response = client.models.generate_content(
        model=EXTRACTION_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=EXTRACTION_SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_json_schema=EXTRACTION_SCHEMA,
        ),
    )

    try:
        operations = json.loads(response.text)
    except (json.JSONDecodeError, TypeError):
        return

    for op in operations:
        action = op.get("action")
        memory_type = op.get("memory_type")
        content = (op.get("content") or "").strip()
        memory_id = op.get("memory_id")

        if action == "add" and content and memory_type in MEMORY_TYPES:
            add_memory(user_key, memory_type, content)
        elif action == "update" and memory_id and content and memory_type in MEMORY_TYPES:
            update_memory(user_key, memory_id, memory_type, content)
        elif action == "delete" and memory_id:
            delete_memory(user_key, memory_id)
