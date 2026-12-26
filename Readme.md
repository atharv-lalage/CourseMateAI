<div align="center">

# CourseMate AI

**Study a PDF, check the sources, and practice what you missed.**

[Open the live app](https://coursemate-ai-lm9h.onrender.com/) · [Sample PDF](docs/showcase/Optics.pdf) · [Run locally](#run-locally) · [API reference](#api-reference)

React 18 · Python · FastAPI · LangChain · Gemini · PostgreSQL · pgvector

</div>

CourseMate AI turns a student's own lecture notes into a study session. Ask a question, follow the answer back to the PDF, then use flashcards and quizzes to find gaps in your understanding. Each conversation stays linked to the version you studied, even after you upload revised notes.

<p align="center">
  <img src="docs/showcase/tutor.png" width="32%" alt="Tutor Mode explaining reflection and refraction with a source link" />
  <img src="docs/showcase/flashcard.png" width="32%" alt="Flashcard asking what happens when light enters glass at an angle" />
  <img src="docs/showcase/quiz-review.png" width="32%" alt="Quiz feedback explaining why a mirror is an example of reflection" />
</p>

## Try a study session

1. Open the [live demo](https://coursemate-ai-lm9h.onrender.com/) and register with an email and an 8–128 character password. No invitation is required. The free Render instance may take a moment to wake up.
2. Download [the two-page optics handout](docs/showcase/Optics.pdf) and upload it with **Upload PDF**.
3. In **Tutor Mode**, ask *How do reflection and refraction differ?* Open **Sources** to compare the explanation with the original pages.
4. Follow up with *Why does a straw look bent in water?* Check the worked example on page 2.
5. Generate a quiz, submit your answers, and review the explanations. Try the missed questions again.

> Use non-sensitive notes. CourseMate stores PDFs and study history in PostgreSQL and sends extracted text and questions to Gemini. Check generated answers against the cited pages.

## Study tools

| Tool | How students use it |
| --- | --- |
| Chat and PDF reader | Read the PDF alongside streamed answers. Conversations appear under their PDF, get titles from the first question, and can be renamed. |
| Summary | Start with an overview, review key concepts and examples, then answer self-check questions before revealing the answers. |
| Flashcards | Generate 3–15 cards, reveal answers, rate recall, and repeat just the cards marked for review. |
| Quizzes | Mix multiple-choice and short-answer questions. See explanations, revisit mistakes, and retry a saved quiz. FastAPI scores the answers without another model call. |

### Four ways to ask a question

| Chat mode | Example prompt |
| --- | --- |
| **Tutor Mode** · default | Explain the law of reflection step by step using the mirror example. |
| **Quick Answer** | What is the normal in a ray diagram? |
| **Exam Mode** | Compare reflection and refraction for a four-mark answer. |
| **Revision Mode** | Give me the key rules and test me on common mistakes. |

## Architecture

The production Docker image serves the Vite-built React app and FastAPI on one origin. FastAPI handles authentication, PDF processing, retrieval and generation. SQLAlchemy connects to PostgreSQL on Neon, where pgvector stores embeddings and Alembic manages schema changes.

```mermaid
flowchart TD
    UI["React workspace"] -->|"PDF, question or study request"| API["FastAPI · session and ownership checks"]
    API -->|"Upload"| PDF["LangChain · PDF loading and chunking"]
    PDF -->|"Passages"| EMB["Gemini embeddings"]
    EMB -->|"Document vectors"| DB[("PostgreSQL + pgvector")]
    PDF -->|"PDF, versions and text"| DB
    API -->|"Chat"| R["Version-scoped retrieval"]
    R <-->|"Question and query vector"| EMB
    R <-->|"Vector search and neighboring text"| DB
    R -->|"Evidence and history"| GEN["LangChain · Gemini generation"]
    API -->|"Study tools · sampled passages"| GEN
    GEN -->|"Answer or structured output"| API
    API <-->|"Sessions, chats, sources and study sets"| DB
    API -->|"Streamed text or JSON"| UI
```

### Where LangChain fits

CourseMate uses **LangChain** to process PDFs, connect to Gemini and turn model responses into study materials. CourseMate's own retrieval code selects the PDF version, ranks passages and assembles citations.

| Stage | LangChain components | Role in CourseMate |
| --- | --- | --- |
| [PDF ingestion](app/ingestion/) | `PyMuPDFLoader`, `RecursiveCharacterTextSplitter` | Extract text and split each page into overlapping passages so answers can cite the original page. |
| [Embeddings](app/retrieval/embeddings.py) | `GoogleGenerativeAIEmbeddings` | Embed passages and questions with distinct document and query task types for similarity search in pgvector. |
| [Chat](app/generation/) | `PromptTemplate`, `ChatGoogleGenerativeAI` | Format prompts for the selected learning mode and stream Gemini's answer. |
| [Study tools](app/services/) | `ChatPromptTemplate`, `PydanticOutputParser` | Chain the prompt, model and parser to validate summaries, flashcards and quizzes before saving them. |

### How retrieval-augmented generation (RAG) works

1. **Index once.** The server hashes the PDF with SHA-256 and checks for an identical upload in the account. For a new version, it stores each chunk with its embedding and page number.
2. **Find evidence.** For follow-up questions, the service can use chat history to clarify the query. It searches within the conversation's PDF version using cosine similarity, lexical matches and neighboring chunks.
3. **Answer and cite.** The API streams text and supplies page references in response headers. When retrieval finds too little evidence, the app can say so. It saves the completed answer and its source references with the conversation.
4. **Build revision material.** Summaries, flashcards and quizzes sample up to 20 passages across the selected version. The backend validates structured output before saving it. Sampling keeps prompts bounded and can miss details in long documents.

### Engineering decisions

| Problem | Implementation and trade-off |
| --- | --- |
| A revised PDF could invalidate earlier citations. | A logical document has immutable versions. Existing conversations stay pinned to the original version. Keeping older PDFs uses additional storage. |
| A model failure midway through a reply could duplicate text. | Generation retries are bounded to three attempts and stop once visible text has streamed. For certain temporary failures or invalid output, flashcards can fall back to excerpts from the PDF. |
| One user could consume the shared AI allowance. | PostgreSQL persists daily request counters across restarts. Short-term throttling runs in memory, so scaling to multiple workers would require shared rate limits. |
| Students need feedback without waiting for another AI response. | The server scores submitted answers against the supplied quiz key. This supports self-study. A graded exam would require a server-held answer key and attempt records. |

## Run locally

### Docker Compose

Install Docker with Compose and obtain a Gemini API key with access to the configured generation and embedding models.

```bash
git clone https://github.com/atharv-lalage/CourseMateAI.git
cd CourseMateAI
cp -n .env.example .env
```

In PowerShell, use `if (!(Test-Path .env)) { Copy-Item .env.example .env }` for the last step. Set `GEMINI_API_KEY` in `.env`. Leave `DATABASE_URL` unset to use the bundled PostgreSQL 16 database.

```bash
docker compose up --build
```

Open [the workspace](http://localhost:5173) and check [API health](http://localhost:8000/api/health). The API container runs Alembic migrations on startup. Vite proxies `/api` to the backend.

<details>
<summary><strong>Run Python and Vite directly, with local PostgreSQL or Neon</strong></summary>

Use Python 3.13 and Node.js 22 to match the Docker build. Start in the repository root with `.env` configured.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
docker compose up -d db
alembic upgrade head
uvicorn app.api:app --reload
```

On Windows, activate the environment with `.\.venv\Scripts\Activate.ps1`. Wait for the database to be healthy before running Alembic.

For Neon, skip `docker compose up -d db` and set `DATABASE_URL` to a direct TLS connection string for a **separate development database** before running migrations. The database role must be able to enable `vector`. Back up existing data before upgrading.

In a second terminal, start the frontend.

```bash
cd frontend
npm ci
npm run dev
```

</details>

<details>
<summary><strong>Configuration and operating limits</strong></summary>

Use [the environment template](.env.example) as a starting point. Keep credentials on the server and out of Git.

| Setting | Default or purpose |
| --- | --- |
| `GEMINI_API_KEY` | Required for indexing and generation |
| `CHAT_MODEL` / `EMBED_MODEL` | `gemini-3.5-flash-lite` / `gemini-embedding-001` |
| `DATABASE_URL` | Local database and user `coursemate_ai` on port 5432. Compose uses host `db` and direct Python runs use `localhost`. |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 800 / 200 characters |
| `RETRIEVAL_CANDIDATE_K` / `RETRIEVAL_TOP_K` | 16 candidates / 6 top results |
| `RETRIEVAL_SIMILARITY_THRESHOLD` / `RETRIEVAL_NEIGHBOR_WINDOW` | 0.35 / 1 |
| `MAX_FILE_SIZE_MB` / `MAX_CHUNKS` | 5 MiB / 150 chunks per upload |
| `REQUIRE_INVITE` / `INVITE_CODE` | Open by default. For restricted signup, enable invitations and provide a private code of at least 24 characters. |
| `RESEND_API_KEY` / `EMAIL_FROM` | Configure both to enable email verification and password recovery. |

- **PDFs** must contain extractable text. The loader also enforces 100 pages and 120,000 extracted characters. A dense PDF can hit the chunk limit first. Split large files into sections. Scanned PDFs need OCR before upload.
- **AI requests** are capped at 50 per account and 200 across the app per UTC day. Uploads count, failed attempts can count, and one request can make several Gemini calls. Provider quotas apply separately.
- **Existing Docker volumes** retain their original credentials. Changing Compose defaults does not migrate a database. Preserve the volume and configure the correct connection string before upgrading.

</details>

## API reference

All paths below start with `/api`. Send `X-CourseMate: 1` on every write, including signup and login. Keep the session cookie for protected routes. Passwords are hashed with Argon2id. The HttpOnly, SameSite=Strict session expires after 12 hours, on logout or on the next login.

<details>
<summary><strong>Routes, identifiers and request examples</strong></summary>

| Action | Method and path |
| --- | --- |
| Check process health | `GET /health` |
| Register, sign in or sign out | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout` |
| Read session or recover access | `GET /auth/me`, `POST /auth/forgot`, `POST /auth/reset` |
| Upload or list PDFs | `POST /documents` with multipart field `file`, `GET /documents` |
| List versions or study sets | `GET /documents/{document_id}/versions`, `GET /documents/{document_id}/assets` |
| Read the PDF | `GET /document-versions/{version_id}/file` |
| Create or list chats | `POST /conversations`, `GET /conversations` |
| Read, rename or delete a chat | `GET`, `PATCH` or `DELETE /conversations/{chat_id}` |
| Stream an answer | `POST /conversations/{chat_id}/messages` |
| Generate a study set | `POST /documents/{version_id}/summary`, `POST /documents/{version_id}/flashcards`, `POST /documents/{version_id}/quiz` |
| Score an attempt | `POST /documents/{version_id}/quiz/score` |
| Delete a document and all its versions and chats | `DELETE /documents/{document_id}` |

An upload returns two IDs. `document_id` identifies the document across revisions. `id` identifies the uploaded version. To start a chat, send the version ID to `POST /api/conversations`.

```json
{ "document_version_id": "<upload.id>" }
```

Use the returned conversation ID in both the URL and the body of `POST /api/conversations/{chat_id}/messages`.

```json
{
  "conversation_id": "<chat_id>",
  "question": "Why does a straw look bent in water?",
  "mode": "tutor"
}
```

Modes are `tutor`, `quick`, `exam` and `revision`. Read the response as streamed plain text. Parse `X-Citations` as JSON and use `X-Conversation-Id` to associate the response with the chat. Rename a conversation with `PATCH` and a JSON body such as `{"title":"Light in water"}`.

</details>

## Testing and deployment

Run the backend tests from the repository root in the activated Python environment. Build the frontend before running browser checks.

```bash
python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
```

<details>
<summary><strong>Browser tests and live Gemini checks</strong></summary>

The browser tests use Playwright and default to installed Microsoft Edge. Set `E2E_BROWSER=chrome` to use installed Chrome. The following tests use fixtures or a local test outbox.

```bash
python -m pip install playwright
python -m tests.browser_sidebar
python -m tests.browser_chat
python -m tests.browser_flashcards
python -m tests.browser_quiz
python -m tests.browser_mail
```

The optional [end-to-end test](tests/browser_smoke.py) uses real Gemini calls and creates test data. Run it only against a disposable database with open registration, a built frontend and the app served at `http://127.0.0.1:18086`. Check provider quotas first.

</details>

**Hosting.** The [Render blueprint](render.yaml) selects the Free web service and disables automatic deploys. After pushing to GitHub, deploy the intended commit manually. The [Dockerfile](Dockerfile) builds React, applies migrations and starts Uvicorn. Check [production health](https://coursemate-ai-lm9h.onrender.com/api/health) and test an upload separately. Health checks alone do not exercise PostgreSQL or Gemini.

See the [Render and Neon setup guide](docs/free-deployment.md) for environment variables and release checks. Free tiers have usage limits. Monitor database storage, transfer and model quotas before sharing a demo widely.

## Explore the code

| Area | Start here |
| --- | --- |
| Workspace and API client | [React workspace](frontend/src/App.jsx) · [Request and streaming client](frontend/src/api.js) |
| Backend and accounts | [FastAPI routes](app/api.py) · [Authentication and limits](app/auth.py) |
| Document pipeline | [Ingestion](app/ingestion/) · [Retrieval](app/retrieval/) · [Persistence](app/repositories.py) |
| Learning features | [Generation](app/generation/) · [Study services](app/services/) · [Evaluation](evaluation/) |
| Design notes | [Architecture](TECHNICAL_DOCS.md) · [Requirements](docs/requirements-and-design.md) · [Interview Q&A](CourseMate_AI_Interview_QA.md) |

**Future work** includes OCR for scanned notes, spaced repetition across study sessions, and retrieval evaluation on a wider range of courses.
