# AI Usage Log

**CSCI 3087 Final Project · Team Hyntor**

This log records how each team member used AI tools, as required by the course AI usage policy. Each
member has a section for Milestones 2, 3 and 4. A member who did not use AI for a milestone says so
in their section.

---

## How to fill in your section

For each milestone, answer these four questions:

1. **Your LLM(s) of choice** — which model, which version, and which features (extended thinking,
   deep research, an agentic coding tool, and so on). Be specific.
2. **Your initial prompt(s)** — the exact prompt you started with, copied, not paraphrased.
3. **The LLM's output and failures** — where it went wrong. Did it invent a library that does not
   exist? Did it write something insecure? Did it break working code?
4. **Your refinement** — how you changed your prompts afterwards, or what you had to fix by hand.

Be honest about the failures. The rubric rewards evidence that we pruned and corrected the model's
output, and a section with no failures in it is not believable.

---

# Addie Brawley

## Milestone 2 — Project Requirements Document

> **To complete.** Fill in using the four headings above.

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 3 — Testing Plan & CI/CD

> **To complete.** Fill in using the four headings above.

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 4 — Source Code & User Manual

> **Draft prepared from the working session transcript — read it, correct anything that does not
> match your memory, and make sure you can explain every item before submitting.** The course policy
> is that we never submit work we cannot explain verbally.

### 1. LLM(s) of choice

**Claude Opus 5** (model ID `claude-opus-5`), used through **Claude Code** inside the VS Code
extension. Features used:

- **Agentic tool use** — the model read and edited files in the repository directly, ran
  `python manage.py test`, ran `ruff`, and ran live scripts against the real Anthropic API, rather
  than only producing text for me to paste.
- **Extended / adaptive thinking**, left on its default setting.
- **Project instructions** (`AGENTS.md`) supplying our engineering principles — KISS, YAGNI, DRY,
  SRP, TEST, CLEAN, SCOPE — on every turn.

The application we built also calls **Claude Opus 5** as the tutor's model, which is a separate
thing from the model I used to write the code.

### 2. Initial prompt(s)

The milestone covered three pieces of work, each started with its own prompt.

**(a) Switching the AI provider:**

> "we want to swithc over the anthropic api keys. i already generated a key: [key redacted]"

**(b) The class room feature:**

> "okay now that we have successfully switched AI providers, i want to get the tutor feature
> working. for each class, there should be a groupchat like feature for all the students in the
> class and the API tutor for that specific class."

Followed, mid-design, by a requirement I had not stated at the start:

> "also, remember that the tutor should still be able to give the students in one course term
> documents from another term for the same course. although the groupchats are separate, the
> documents should include all documents for that course for all terms."

**(c) Text extraction**, after the model found the gap and asked whether to fix it:

> "yes build the extraction"

**(d) The user manual**, for this milestone's documentation:

> "okay we need to create the user manual now. for the user manual, i will attach screenshots of
> some parts of the site. leave spaces for the other screenshots once i am able to get them."

### 3. The LLM's output and failures

The model produced working code, but it made real mistakes. These are the ones worth recording.

**(a) It corrupted our development database by using the wrong transaction API.**
To verify the class room against the live API, it wrote a script wrapped in `transaction.savepoint()`
with a rollback at the end. Savepoints do not roll back in Django's autocommit mode, so the script
**committed** its test data into `dev.sqlite3`: a fake university (`school1.edu`), three fake users,
a duplicate `CSCI 3087` course that collided with the real seeded one, and a material row.

Cleaning it up exposed a second thing it had not considered: `User.university` uses `on_delete=PROTECT`,
so deleting the university first raised `ProtectedError`. The rows had to be deleted in dependency
order — chunks, materials, enrollments, users, courses, then the university. It rewrote the script
to build its own throwaway test database with `connection.creation.create_test_db()`.

**(b) It invented an issue number that does not exist.**
It tagged the new models, views, template and ADR-0014 with `ROOM-1`, formatted exactly like our
real `TUT-3 (#27)` tags. There is no ROOM-1 in our tracker — it had pattern-matched our convention
and produced a plausible-looking identifier. This is the classic hallucination the rubric warns
about, and it was convincing precisely because it looked like our own house style. Found with a
`grep -rn 'ROOM-1'` and removed.

**(c) It broke a passing test, and only noticed because it was asked to check.**
Wiring extraction into `uploads.add_material` changed what a new upload looks like, which broke
`library/tests/test_uploads.py::test_a_member_uploads_a_pdf` — that test asserted a new material is
`PENDING`, which stopped being true. The test helper creates fake PDF bytes that pass the signature
check but are not readable, so the material now lands on `FAILED`.

**(d) A stray foreign-language token in an English word list.**
Writing the stopword list for keyword matching, it emitted a Japanese word (`から`) in the middle of
the English words. Harmless, but a clear sign the output needed reading rather than trusting.

**(e) It wrote tests that silently ran twice.**
`TryIndexTests` subclassed `IndexMaterialTests` to reuse a helper method, which also inherited that
class's six test methods and re-ran them under a second name. The suite reported 45 tests where
there were 39 distinct ones.

**(f) A CSS syntax slip** — it wrote `max-height: 60vh` with the semicolon on the following line,
joined onto the next property.

**(g) It nearly handed me a demo that could not demo.**
When I asked how to run everything locally, its first instinct was to give me the commands. Only
when it checked the actual seeded data did it find that all three demo materials were `pending`
with no extracted text, so the tutor would have had no documents to answer from and the headline
feature would have looked broken in front of the class.

**(h) A security issue, which was mine rather than the model's.**
I pasted a live Anthropic API key straight into the chat. It ended up written into `.env`, and the
key now has to be rotated because it exists in a transcript. The model flagged this and repeated the
warning in the pull request description. The lesson is that the key should have been added to `.env`
by hand and the model told only that it existed.

### 4. My refinement

**I made it establish the ground truth before it changed anything.** My second message was not a
coding instruction, it was *"wait before we change anything i want to switch branches…does this
branch have anything different from main"*. That found two things that would have wasted a day: our
branch had already been merged into `main`, and my local `main` was 49 commits behind the remote, so
every diff I would have read was against stale code.

**I forced the scope decisions back to me instead of letting it choose.** Before the class room was
written, it stopped and asked how hint tiers should work in a shared room, because our tier system
counts replies in one student's session and a shared room breaks that. I chose concept-only rooms. I
also chose keyword matching over embeddings when it explained that Anthropic has no embeddings
endpoint. Both are architectural decisions that a model should not make silently on our behalf.

**I added a requirement after the design was settled, and made it re-plan.** The cross-term document
rule — that a student in this term's room is answered from documents shared in terms they were never
enrolled in — came from me, partway through. That single requirement is what pulled text extraction
into scope, because it turned out nothing in our codebase had ever read an uploaded file.

**I required live verification, not just green tests.** Passing tests only proved our mocks matched
our code. I had it run real requests against the Anthropic API and against the real database, which
is how we know the tiers actually behave differently (Tier 1 restates the question, Tier 3 gives the
first step and stops) and that the tutor really does cite a document from an earlier term.

**I had it simplify documentation written for other people.** Its first pull request description was
dense with our internal requirement codes (F2, G2, T6, N9) and ADR history. I asked for a version
the team could actually read, and it cut the jargon while keeping the four things reviewers have to
act on.

**What I fixed or decided by hand:** the database cleanup described above, rotating the API key,
reviewing the deletion of a teammate's retry module from PR #75 (the Anthropic SDK already retries,
so keeping it would have meant maintaining a worse copy), and deciding that this feature is worth
going outside ADR-0009's stated release scope — which we recorded as an amendment rather than
leaving the record contradicting the code.

### Be ready to explain (oral defense preparation)

Per the Milestone 4 rubric I should be able to talk through:

- **`library/retrieval.py`** — the two-stage search. The database filter is deliberately loose
  (`icontains`, so "cat" matches inside "concatenate") and the Python ranking is exact, on whole
  words. Scoring is a set intersection, so it is O(number of candidate chunks × words per chunk).
- **`tutor/rooms.py`** — why a provider failure *keeps* the student's message here, while
  `tutor/provider.py` *raises* so the transaction rolls back. The difference is the hint tier: there
  is one to protect in a private session and none in a room.
- **`tutor_chat/claude.py`** — why it exists at all. `tutor_chat/tutor.py` starts Streamlit when it
  is imported, so Django cannot import it; the shared module is what lets both services use one
  model setting.
- **`RoomMessage.author_role`** — why the role is stored rather than inferred from whether `author`
  is `NULL`. Deleting an account sets `author` to `NULL`, which would otherwise turn a student's
  message into one the tutor appears to have written.
- **Why there is no timeout on file parsing**, only page and character caps: a parser stuck inside a
  C extension cannot be interrupted by a signal on Windows, and a thread blocked in C code cannot be
  killed, so a timeout would leak the thread it was meant to abandon.

---

# [Teammate 2 — name]

## Milestone 2 — Project Requirements Document

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 3 — Testing Plan & CI/CD

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 4 — Source Code & User Manual

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

# [Teammate 3 — name]

## Milestone 2 — Project Requirements Document

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 3 — Testing Plan & CI/CD

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 4 — Source Code & User Manual

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

# [Teammate 4 — name]

## Milestone 2 — Project Requirements Document

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 3 — Testing Plan & CI/CD

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**

---

## Milestone 4 — Source Code & User Manual

**1. LLM(s) of choice:**

**2. Initial prompt(s):**

**3. Output and failures:**

**4. Refinement:**
