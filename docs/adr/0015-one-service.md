# 0015 The tutor moves into Django, and the Streamlit service is removed

**Status:** Accepted · **Issue:** none yet - raise one before the PR · **Supersedes in part:**
[0011](0011-deployment-render.md) · **Traces to:** D3, G6, T2, T6, N9, M4

## Context

[0011](0011-deployment-render.md) put the tutor in its own Streamlit service, reached by a
short-lived signed token minted by Django. That was a reasonable call at the time: the chat UI was
already written in Streamlit, and a second service kept it out of the site's way.

What it produced instead was **two tutors, and students only ever met the weaker one.**

The Django side grew the real thing. `tutor/tiers.py` decides how much a reply may give away by
counting the assistant messages already stored in a session, so the ladder cannot be forged from a
request body; `tutor/services.py` runs the whole exchange in one transaction, so a failed reply
costs nobody a tier (F2); `tutor/models.py` persists the conversation and has somewhere to record
what each reply cited. All of it tested.

**Nothing called it.** No template posted to the session API and no JavaScript fetched it. What a
student actually opened was the Streamlit page, which kept the conversation in `st.session_state`
and asked for hints with a line in a prompt:

> start with a hint or a question that points the way, and give a full worked answer only if they
> ask again or are clearly stuck

That is the exact thing `tiers.py` says cannot be relied on: *"A prompt can be talked around - a
model can be persuaded to ignore its instructions."* So the product's headline promise (D3, hints
before answers) was enforced in code nobody could reach, and merely requested in the page everybody
used. A conversation also vanished when the browser tab closed, because nothing was stored.

The second service cost more than the duplication. It needed a signed hand-off token, a shared
secret on both services, two public addresses that had to know each other, its own requirements
file and its own deploy - all so a student could be handed between two programs that answer the
same question.

## Decision

- **Django renders the tutor.** `/courses/<id>/tutor/` lists a student's conversations and starts
  one; `/courses/<id>/tutor/<session_id>/` is a conversation; its form posts to `messages/`. The
  pages call `services.send_message`, the same function the JSON API calls, so the tier is decided
  in one place whichever door is used.
- **The hint tier is shown.** Each reply carries its tier and that tier's words - "Tier 2 of 3 ·
  Concept named" - from `tiers.TIER_LABELS`, which existed and had never been displayed (TUT-7).
- **The tutor answers from the course library.** `provider.reply_for` retrieves passages with
  `library/retrieval.py`, puts them in the system prompt, and records them as `MessageCitation`
  rows beside the reply (TUT-5). Retrieval is by course, never by term, so this term's student is
  answered from documents shared years ago (G2). When nothing matches, the reply is marked
  `beyond_materials` and says so, which is what ADR-0004 asked for.
- **The Streamlit tutor is deleted**, along with the hand-off views, `TUTOR_CHAT_URL`,
  `HANDOFF_SECRET`, the `hyntor-tutor` Render service and the tests that covered the redirect.
  One service, one language, one place a conversation lives.
- **Per-chat file attachments are dropped** (TUT-10). The tutor now reads the course library, which
  is indexed on upload (LIB-2), so a document is shared once and answers everyone's questions
  rather than one chat's. `tutor_chat/attachments.py` is left in the repo but is no longer on any
  path a student reaches.

## Alternatives

- **Point Streamlit at the Django session API.** Keeps the existing UI and gets the tiers. But the
  tutor service cannot import Django, so the API would need token authentication built for it, and
  the two-service cost would remain for no remaining benefit.
- **Keep both, link only to the Django one.** No deployment to maintain, but a second tutor in the
  repository that reviewers have to be told is dead.
- **Leave it as it was and present the API as the enforcement layer.** Defensible on paper, and it
  fails the first time someone asks to see the tiers working in the demonstration.

## Consequences

- **The tiers are now what a student actually meets.** The headline promise is demonstrable rather
  than merely implemented.
- **Conversations persist.** They are rows, so a student can leave and come back, and a marker can
  see what the tutor said.
- `MessageCitation`, `TutorMessage.beyond_materials` and `tiers.TIER_LABELS` were all schema and
  constants with no writer or reader. All three are now used.
- **One deployable.** 0011's two-service diagram, its hand-off token and its shared secret are
  history; `render.yaml` describes one web service and one database.
- **The attachment feature is gone** for students, and `tutor_chat/attachments.py` with its tests is
  now unused code. It should be deleted or revived deliberately, not left to rot (CLEAN).
- `tutor_chat/` is no longer a service but is still a package the site imports (`claude.py`) and the
  tests import (`memory.py`). `AI_Chatbot.py` and `memory.py` stay parked on Streamlit and Gemini,
  which is why that requirements file still exists.
- The Streamlit page had been restyled to match the site shortly before this decision. That work is
  deleted with it - a cost worth naming, and still cheaper than keeping two tutors.
