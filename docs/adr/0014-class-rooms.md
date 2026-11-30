# 0014 Class rooms: one shared chat per course per term, with the tutor in it

**Status:** Accepted · **Issue:** none yet - raise one before the PR · **Amends:** [0004](0004-retrieval.md),
[0009](0009-scope.md) · **Traces to:** G2, G5, D3, T6, N9

## Context

Until now every tutor conversation belonged to one student. `TutorSession` has a `student` foreign
key and `services.get_own_session` raises `PermissionDenied` for anyone else, so a class of thirty
has thirty private conversations and no way to talk to each other.

The ask is a shared chat per class, with the tutor in it as a participant, and with the tutor able
to answer from **every** document shared in that course - including the terms the current students
were not here for.

Two things made this more than a new page.

**The hint tiers do not survive being shared.** [0003](0003-ai-provider.md)'s successor work (TUT-3,
#27) enforces D3 - hints before answers - by counting assistant replies in one session and capping
how much the next reply may give away. `tutor/tiers.py` is explicit that `tier_for` is "the only
thing" that decides this, because a prompt can be talked around. Put thirty people on one ladder and
it stops being a ladder: the first student to ask three times unlocks the fullest answer for the
whole class, and everyone else reads it without doing the work. The tier mechanism is not weakened
by a shared room, it is bypassed by one.

**The 1:1 tutor stores nothing.** The Streamlit page keeps its conversation in `st.session_state`,
which is per browser and per process. A shared conversation has to be stored, and it has to be
stored next to the enrollment rows and the course materials - which is the Django service, not the
Streamlit one (0011 established the Streamlit service does not import Django).

## Decision

- **A room is one course in one term.** `CourseRoom(course, term)`, unique together, created the
  first time someone opens it. Enrollment is per term (G2), so this autumn's students talk to each
  other rather than being dropped into three years of other people's conversations.
- **Reading a room requires enrollment in that course *this* term.** Deliberately stricter than the
  library, which accepts enrollment in any term because it is a shared archive that outlives the
  semester (G2). A room is a conversation between the people taking the course now.
- **A room is concept-only. There are no tiers in it.** This is the answer to the conflict above:
  rather than invent a second, weaker tier rule, the room does the thing that already has no tiers.
  Concept mode exists because "explaining an idea is not doing someone's homework"; a room is that,
  for a group. Assignment help stays in the private session, where the cap is applied in our own
  code.
- **The tutor speaks only when addressed.** A message containing `@tutor` gets a reply; everything
  else is students talking and costs nothing. Answering every message would spend quota on "anyone
  else stuck?" and talk over the discussion the room exists for.
- **Calling the tutor in needs a confirmed email address; talking to classmates does not.** The 1:1
  tutor gates the whole page on verification because every reply costs quota (T6, N9). In a room
  only the `@tutor` messages cost anything, so that is where the check sits.
- **Materials are retrieved per course, never per term.** `library/retrieval.py` scores
  `MaterialChunk` rows by keyword overlap over the course's indexed, non-removed materials, with
  nothing filtering on a term. A student in this term's room is answered from notes shared two years
  ago, and the prompt tells the tutor to name the document so they can go and open it. `Material`
  has no term field at all - the only way this could break is if retrieval started joining through
  `Enrollment` to find one, and `CrossTermTests` forbids it.
- **A provider failure keeps the student's message.** The opposite of the 1:1 session, which rolls
  the whole exchange back so a failure cannot cost a tier (F2). A room has no tier to protect and
  several people watching, so the message is committed first and only the reply is missing.
- **Django renders the room, and the page works without JavaScript.** The form posts normally and
  sending reloads the conversation. A small vanilla script adds live updates by polling
  `/api/courses/<id>/room/since/?after=<ordinal>` for messages it has not drawn. 0010 chose
  server-rendered HTML with no framework, and "ask what is new, append it" does not need one.

### Retrieval, and what 0004 said

[0004](0004-retrieval.md) specified keyword overlap over chunks and no embeddings, but described it
living in the TypeScript `packages/core` that 0010 replaced, and it was never built. This ADR is
where it lands, in `library/retrieval.py`, with 0004's decision intact - which 0013 had already
reaffirmed when it withdrew the embeddings exception for long-term memory.

### Sources, not citations

A tutor reply records the passages retrieval **supplied** (`RoomMessageSource`), not ones it claimed
to have cited. The existing `MessageCitation` means the latter, and we cannot honestly populate it:
the model is not asked to report which passages it leaned on. The room shows them as "drawing on",
which is what they are. Real citation is still TUT-7's.

## Alternatives

- **Loosening `TutorSession` to allow several students.** It has one `student` column and an
  ownership check that several tests depend on; widening it would make the private session's
  guarantee conditional on a flag. Separate models keep the private conversation private by
  construction.
- **One room per course across all terms.** Matches how the library accumulates (G2), and was
  rejected because a current student would wade through old terms to find this week's discussion
  while past students kept posting into it. The documents accumulate; the conversation does not.
- **Tiers in the room, counted per student.** Keeps assignment mode, but a classmate can still read
  someone else's tier-3 reply, so the leak is not actually closed - only made harder to see.
- **The tutor replies to every message.** Rejected on cost and on manners: it drowns out the peer
  discussion that is the point of a room.
- **Building it in the Streamlit service.** It already has the hand-off token and auto-rerun, but it
  cannot import Django, so it would need a new HTTP API and its own token auth to reach the rows it
  needs. The data is here; the page should be too.

## Consequences

- **A room is not a safe place for assignment help, and this is a real limitation.** The concept-only
  rule is carried by the system prompt, and `tiers.py` is right that a prompt can be talked around. A
  determined student can likely get more out of the room than out of their tiered session. Closing
  that properly needs a structural cap on room replies, not a better prompt, and this ADR does not
  claim to have one. The room links to the private tutor for graded work, and says why.
- **Messages are visible to everyone enrolled in the course that term.** That is the feature, but it
  is a change in what the product does with student writing, and worth saying out loud before a demo.
- **This is outside [0009](0009-scope.md)'s release scope.** 0009 lists Iteration 1 as accounts,
  courses and enrollment by term, the library, the tiered tutor and admin tools. A class room is not
  in that list. It is built here as a deliberate addition, not an accident, and 0009 should be read
  as amended rather than as having covered it.
- Retrieval loads the candidate chunks of a course and ranks them in Python. Fine for a course with
  a few hundred chunks; a course with tens of thousands would want the ranking in the database.
- This ADR was written while text extraction did not exist, so retrieval had nothing to retrieve and
  the tutor answered every room question from the conversation alone. LIB-2 (#22) closed that:
  `library/extraction.py` indexes an upload as it arrives, so a file a student shares is answerable
  in the room immediately.
- Polling costs one small request per open page every four seconds. Acceptable for a class;
  a lecture hall watching one room would want server-sent events instead.
