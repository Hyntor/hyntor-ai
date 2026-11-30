# 0013 AI provider: Claude via the Anthropic SDK

**Status:** Accepted · **Issue:** #25 (TUT-1) · **Amends:** [0003](0003-ai-provider.md),
[0004](0004-retrieval.md), [0011](0011-deployment-render.md) · **Traces to:** M2 section 6, G6, N9, T6

## Context

[0003](0003-ai-provider.md) chose Gemini and said the model ID is configuration rather than code, to be
checked against the provider's model list before TUT work started. That check, recorded in 0003 on
2026-11-18, is what moved this: every full-size flash model answered `503 "high demand"` on our key while
`countTokens` on the same model returned 200, so the tutor had to fall back to `gemini-3.1-flash-lite` -
the one model that would actually serve - to answer at all. A tutor whose capacity depends on which tier
the key sits in is not something to defend in M4.

0003 also promised that swapping providers meant one new implementation behind one seam. This ADR is that
promise being called in.

Two things were true when the switch was made: the tutor page was answering through the lite model, and
[tutor/provider.py](../../tutor/provider.py) - the seam the Django session API calls - was still a stub
that returned "The AI is not connected on this site yet", so the hint tiers from
[0003](0003-ai-provider.md)'s successor work (TUT-3, #27) had nothing behind them. Both are addressed here.

## Decision

- **Claude via the official `anthropic` Python SDK** (2.14.0, MIT, checked on PyPI 2026-11-28). The default
  model is `claude-opus-5-5`, overridable with `ANTHROPIC_MODEL`.
- **One module, [tutor_chat/claude.py](../../tutor_chat/claude.py)**, holds the client, the model, the
  budget and the call. Both callers import it: the Streamlit page and `tutor/provider.py`. It lives apart
  from `tutor_chat/tutor.py` because that module starts Streamlit as it is imported, so nothing kept there
  could be imported by Django or tested without starting an app.
- **`ANTHROPIC_API_KEY` is server-only and set on both Render services**, because the Django service now
  calls the model itself through `tutor/provider.py`. 0011 noted the Django service never called the model;
  that is no longer true.
- **No key → no-key mode is unchanged (G6):** `claude.is_configured()` is checked before any call, both
  services render a working page, and the client is never constructed.
- **Thinking is on, at `medium` effort**, with `max_tokens` at 8000. Thinking tokens are drawn from the same
  budget as the answer, so a tight cap can spend the whole allowance on reasoning and return no visible
  text; the generous cap costs nothing, because only tokens actually produced are billed.
- **A refused request falls back to another model inside the same call** (`fallbacks: "default"`, beta
  `server-side-fallback-2026-07-01`). A safety classifier declining a coursework question is a false
  positive we would rather absorb than show a student as silence.
- **The SDK's own retry replaces the hand-rolled one.** `max_retries=3` retries a 429 or a 5xx with
  backoff and raises a 4xx at once, which is exactly what `tutor_chat/gemini.py` did by hand; that module
  and its test are deleted rather than rewritten against a new provider.
- **Failures are raised by `tutor/provider.py`, never returned as reply text.** `services.send_message`
  runs the exchange in one transaction, so an exception rolls the student's message back and the tier does
  not move (F2). An apology stored as the reply would silently cost them a tier. The Streamlit page does the
  opposite and keeps the error inside the chat, because it has no transaction and nothing to roll back.

### Embeddings

**Anthropic has no embeddings endpoint**, so the long-term memory store cannot be ported as it was.
[0004](0004-retrieval.md) decided keyword matching and no embeddings; 0011 then carved out an exception for
memory, which used `gemini-embedding-001` with cosine similarity. That exception is withdrawn and 0004's
original decision now holds everywhere: `retrieve_relevant_memories` scores memories by keyword overlap,
and the `embedding` column is dropped from the store on open.

What it costs is stated in the function's own docstring: "car" no longer finds a memory about an
"automobile". What it buys, besides one fewer provider, is a floor cosine similarity never had - a memory
with no word in common now scores zero and is left out, where cosine always returned its top few however
little they had to do with the question.

### What still uses Gemini

[tutor_chat/AI_Chatbot.py](../../tutor_chat/AI_Chatbot.py), the richer retrieval chatbot parked for TUT-3
and TUT-7, and the memory extraction it calls. Nothing a student reaches goes through it, `GEMINI_API_KEY`
is optional, and `google-genai` stays in the tutor service's requirements for it alone. Porting it belongs
with the work that un-parks it, not here.

## Alternatives

- **Staying on Gemini and paying for a higher tier.** Fixes the capacity problem and nothing else. The
  switch was wanted on its own terms; this ADR records the reasoning, not a negotiation.
- **Keeping a Google key only for embeddings.** Preserves semantic recall, but leaves the project with two
  provider keys to configure and document for one small feature, against 0004's standing decision.
- **A local embedding model (`sentence-transformers`).** Keeps semantic recall with no key at all, but adds
  torch and a model download to a free-tier Render service that rebuilds its filesystem on every deploy.
- **A provider-agnostic layer (LangChain, LiteLLM).** 0003 rejected this for one provider and the reasoning
  holds: `tutor_chat/claude.py` is the seam, and this ADR is the evidence that one module was enough.

## Consequences

- One model choice lives in one module; changing it is one edit, not two.
- The Django tutor answers for the first time (TUT-1, #25), under the tiers TUT-3 already enforces.
- `ANTHROPIC_API_KEY` must be set on **both** Render services. Missing it on `hyntor-web` is not a crash:
  the session API returns the setup notice as the reply.
- Memory recall is worse on paraphrased questions, by the same trade 0004 already accepted for course
  materials and for the same reason.
- The no-network guard (FND-4) and `FakeAiProvider` are unchanged - they were never provider-specific, which
  is the point of them.
