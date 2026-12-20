This is the pre-fix assessment. See [the deployment guide](free-deployment.md) for current behavior and remaining checks.

# CourseMate AI deployment review

**Decision — hold public access.** The current app is a shared workspace. A private demo with synthetic notes is the smallest useful release. Separate student accounts require server-side data isolation.

## Findings in release order

| Priority | Evidence and impact | Acceptance check |
| --- | --- | --- |
| Blocker | app/api.py exposes files, conversations, generated assets, deletes and paid or quota-limited operations without authentication. app/repositories.py looks up names and hashes globally. Deleting a version ID deletes its entire logical document. | Protect the whole demo, including direct API and PDF URLs. For multiple users, scope all reads, writes, uniqueness rules and version grouping by owner. Two accounts uploading the same name or content must remain independent. |
| Blocker | frontend/src/api.js defaults to localhost. app/api.py allows only local browser origins. frontend/Dockerfile starts Vite in development mode. | Serve frontend/dist as static files and use a same-origin /api or configure the built client and exact HTTPS origin together. Verify streaming, citations and PDF previews from a second device. |
| High | app/api.py reads the entire upload before the size check in app/ingestion/pdf_loader.py. Synchronous parsing, database calls and embeddings run inside an async handler. No AI request budget is enforced. | Apply a request size cap before multipart processing, bounded reads, page and chunk caps, limited concurrent processing and per-user AI quotas. Verify oversized uploads return 413 and health stays responsive during indexing. |
| High | app/db_models.py loads pdf_data by default. app/retrieval/pgvector_store.py joins the version for every candidate. At 16 matches a 20 MiB file could produce about 320 MiB of PDF data in one query result before overhead. Document lists also fetch file bytes. | Defer pdf_data and fetch explicitly for file access. Confirm list and retrieval SQL exclude the blob. Measure peak memory and database transfer on the target host. |
| High | app/ingestion/pipeline.py sets ready before embedding. app/repositories.py commits this state and later pairs vectors by position with an unordered relationship. app/api.py returns an existing hash even after indexing failed. | Persist processing until embeddings commit. Match vectors by chunk ID or explicit page and chunk order. Simulate an embedding failure and retry the same PDF, then verify a known answer cites the correct page. |
| High | app/api.py returns and stores internal exception text. app/generation/llm_client.py includes provider details. | Use safe public errors and redacted server logs. Confirm a simulated provider or database failure exposes no internal parameters. |
| Medium | app/api.py limits summaries, quizzes and flashcards to the first 20 chunks. frontend/src/App.jsx displays fixed connected and ready labels. | Show actual status and disclose partial coverage or sample across sections. Test a topic found only at the end of a long PDF. |

## Suggested free demo setup

1. Build React with npm ci and npm run build in frontend. Package dist with the FastAPI service and serve static files after API routes. Set VITE_API_URL=/api at build time. The root .dockerignore currently excludes frontend, so adjust the build context for this design.
2. Use a [Render free web service](https://render.com/docs/free) for the combined container. Expect sleep after 15 idle minutes. Keep files and state off its temporary filesystem. Protect the demo before enabling public traffic.
3. Use [Neon Free](https://neon.com/pricing) with [pgvector](https://neon.com/docs/extensions/pgvector). Budget for all versions, extracted text, vectors and indexes. Use a TLS connection with the postgresql+psycopg driver. Test Alembic against an empty disposable database. Escape percent signs when passing encoded credentials through Alembic ConfigParser.
4. Store GEMINI_API_KEY and DATABASE_URL only in server secrets. Verify the chosen chat and embedding models with the target account and check [Gemini pricing and data use](https://ai.google.dev/gemini-api/docs/pricing). Keep the embedding dimension consistent with the database schema. Use non-sensitive sample material.
5. Commit the reviewed working tree including both Docker ignore files and the embedding tests before deploying from Git. Keep .env excluded. Pin tested Python dependencies and repeat checks with the container's Python 3.11.

## Verification record

Local Python 3.13 ran 44 passing tests with dummy credentials. pip check, the Vite production build, docker compose config --quiet, git diff --check and offline SQL generation through migration 0007 passed. The test run warned about fitz and langchain-community deprecation. The Docker Linux engine was unavailable. A clean container build, live migrations, real Gemini calls, browser flows, load testing and hosted deployment remain unverified.
