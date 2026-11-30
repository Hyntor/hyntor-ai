# 0003 AI provider: Gemini, server-side, behind one module

**Status:** Superseded by [0013](0013-ai-provider-claude.md), amended by
[0010](0010-stack-python-django.md) · **Issue:** #5 · **Traces to:** M2 section 6, G6, N9, T6

> The provider is now Claude ([0013](0013-ai-provider-claude.md)). The capacity finding recorded under
> Decision below is what prompted that switch, and still describes the Gemini key that
> `tutor_chat/AI_Chatbot.py` uses. Everything else here - the one-seam rule, no-key mode, the CI guard -
> survived the change unaltered, which was the point of writing it that way.

## Context

The tutor needs a hosted model. The key must never reach the browser, CI must never spend quota (N9, T6), and
the app must still run with no key at all (G6).

## Decision

- **Gemini via the official `@google/genai` SDK** (Apache-2.0, checked on npm 2026-10-19), called only from
  `packages/api`.
- One interface, `AiProvider`, in `packages/core`. One implementation, `GeminiProvider`. Tests use
  `FakeAiProvider` (FND-4). Nothing else imports the SDK.
- `GEMINI_API_KEY` and `GEMINI_MODEL` are server-only environment variables, never `NEXT_PUBLIC_`.
- **No key → no-key mode:** tutor pages show the setup notice (G6) and the provider is never constructed.
- The model ID is configuration, not code. Before TUT work starts, the ID in `.env.example` is checked against
  Google's model list and the date of that check is recorded here.
- Checked 2026-11-18: `gemini-3.1-flash-lite` and `gemini-3-flash-preview` serve `generateContent` on our
  key. Every full-size flash model (`gemini-3.6-flash`, `3.5`, `3.7`, `3.8`, `gemini-flash-latest`) answers
  503 "high demand" or 504, while `countTokens` on the same model returns 200 - so this is capacity for our
  tier, not a bad key or a wrong ID. The default is therefore the lite model.

## Alternatives

- **Calling the REST API directly**: more code to maintain for the same result.
- **Provider-agnostic SDKs (Vercel AI SDK, LangChain)**: an extra layer we do not need for one provider; the
  `AiProvider` interface already gives us the seam.

## Consequences

- Swapping providers means one new class behind `AiProvider`.
- A guard in the test harness fails any test that tries to reach the provider host (FND-4).
