# Architecture decision records

One file per decision: context, decision, alternatives, consequences. A record starts as **Proposed** and
becomes **Accepted** once all four members have read it in the PR that adds it (ADR-1, #5). A record is never
edited to reverse a decision; a new record supersedes it.

| ADR                                        | Decision                                                             | Status                   |
| ------------------------------------------ | -------------------------------------------------------------------- | ------------------------ |
| [0001](0001-stack.md)                      | Next.js 15 + TypeScript + Tailwind, tRPC v11, Prisma, npm workspaces | Superseded by 0010       |
| [0002](0002-database.md)                   | SQLite in dev, PostgreSQL in CI and prod, from one schema file       | Proposed, amended by 0010 |
| [0003](0003-ai-provider.md)                | Gemini, server-side only, behind one provider module                 | Superseded by 0013       |
| [0004](0004-retrieval.md)                  | Keyword retrieval over chunks; no embeddings in this release         | Reaffirmed by 0013; built in 0014 and 0015 |
| [0005](0005-file-storage.md)               | Local disk in dev, blob storage in prod, behind one interface        | Proposed, amended by 0010 |
| [0006](0006-text-extraction.md)            | In-process extraction for PDF, DOCX, PPTX                            | Built; amended by 0010   |
| [0007](0007-authentication.md)             | Own `Session` table + Argon2id                                       | Amended by 0010 and 0012 |
| [0008](0008-testing-and-hosting.md)        | Test runner and hosting target                                       | Hosting superseded by 0011 |
| [0009](0009-scope.md)                      | Iteration 2/3 features and the mobile client are out of this release | Amended by 0014          |
| [0010](0010-stack-python-django.md)        | **Python 3.12+ + Django 6.1, server-rendered HTML and CSS**          | Proposed                 |
| [0011](0011-deployment-render.md)          | **Render; Streamlit tutor as a second service behind a signed token** | Second service removed by 0015 |
| [0012](0012-google-sign-in.md)             | **Sign in with Google; verification via its email_verified claim**   | Proposed                 |
| [0013](0013-ai-provider-claude.md)         | **Claude via the Anthropic SDK; memory back to keyword matching**    | Accepted                 |
| [0014](0014-class-rooms.md)                | **A shared class room per course per term, with the tutor in it**    | Accepted                 |
| [0015](0015-one-service.md)                | **The tutor moves into Django; the Streamlit service is removed**    | Accepted                 |

Read **0010 first**: it replaces 0001 and restates the parts of 0002, 0003, 0005, 0006, 0007 and 0008 that
the move from TypeScript to Python changes. For the AI provider, read **0013**: it supersedes 0003 and
withdraws the embeddings exception 0011 made to 0004. The earlier records are kept so the reasoning stays on the
record, which the M4 defense asks about directly.
