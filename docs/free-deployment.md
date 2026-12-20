# CourseMate AI on a free hosting plan

Use this configuration for a small demo with non-sensitive sample notes. The frontend and API share one origin. PostgreSQL stores PDFs, extracted text, vectors, accounts and chat history. The server sends notes and questions to Gemini. Review [Google's data use and model pricing](https://ai.google.dev/gemini-api/docs/pricing) before accepting uploads.

## Local release checks

- The 53 automated tests passed on Windows and in the Linux production image. The existing LangChain community PDF loader emits a deprecation warning.
- PostgreSQL 16 with pgvector applied all nine migrations in the disposable Docker stack, including an upgrade from 0008 to 0009.
- The browser workflow passed with real Gemini 3.5 Flash-Lite generation and Gemini Embedding 001 using synthetic two-page optics notes. It covered registration, preview and file contents, chat citations after reload, study tools, quiz scoring, session revocation, version pinning and document deletion. A separate mobile run covered verification and password recovery with simulated delivery.
- With 0.5 CPU and 512 MiB of RAM, the production container used about 170 MiB at idle and peaked at 205 MiB during the small browser test. The app was healthy 10.6 seconds after the test restart and its daily count was unchanged. These are local observations for a single user. Render cold starts, concurrent usage, large files and Neon transfer still need staging checks.

## Local setup

1. For a new install, copy .env.example to .env. Keep an existing .env intact. Set GEMINI_API_KEY. Registration is open by default, including when an old INVITE_CODE is set. To restrict signups later, set REQUIRE_INVITE=true and configure a private INVITE_CODE. Generate a code with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Registration closes if the value is blank or shorter than 24 characters. The shared invitation works until rotated.
2. Back up any existing database first. Compose uses its own database unless DATABASE_URL overrides it. Inside Compose the hostname for the bundled database is db. For a fresh local stack leave DATABASE_URL unset.
3. Run `docker compose up --build`. Open http://localhost:5173 and select **Create an account**. Enter your email and a password of 8 to 128 characters. The development server proxies /api. The production image serves built React assets directly.
4. The migration leaves records without an owner hidden. Never assign them to the first person who registers. Keep the backup for manual restoration after verifying ownership. Do not roll back to an unauthenticated server against this database.

## Hosted setup

1. Create a new [Neon](https://neon.com/pricing) database. Copy the direct PostgreSQL connection string with TLS enabled. The migration role needs permission to enable [vector](https://neon.com/docs/extensions/pgvector). Use a disposable database for the first run. The app accepts postgresql:// and postgresql+psycopg:// URLs.
2. Review the Git changes including dotfiles, migrations 0008 and 0009, requirements-linux.lock and render.yaml. Keep .env and credentials out of Git. Connect the reviewed repository as a [Render Blueprint](https://render.com/docs/blueprint-spec).
3. Provide DATABASE_URL and GEMINI_API_KEY as secrets. The Blueprint generates an unused INVITE_CODE for future use. Keep REQUIRE_INVITE off for open registration. No browser build variable should contain these secrets. The root Dockerfile builds the client, installs locked Python 3.13 Linux dependencies, runs Alembic and starts one Uvicorn worker. Automatic deployments are off.
4. Open the Render HTTPS URL. Register a test account. To restrict new accounts later, enable REQUIRE_INVITE with a strong INVITE_CODE and redeploy. Existing accounts can still sign in. Email is a login identifier by default. To enable verification and recovery, configure the optional email settings below.
5. Use two independent browser profiles. Verify each can upload the same small PDF. Check that a PDF preview URL copied from one profile is inaccessible in the other. Ask a question with a known page, confirm citations after reload, generate study materials and sign out. Check the preview again. Test a cold start and monitor memory and database usage before inviting others.

## Optional email verification and password recovery

Configure both RESEND_API_KEY and EMAIL_FROM as private server settings to enable [Resend](https://resend.com/docs/api-reference/emails/send-email). Use a sender authorized by your provider. Leave both unset to run a demo without an email service. The frontend hides recovery when email is disabled. A partial configuration blocks registration.

When enabled, signups require an emailed verification code. Existing unverified users must verify on their next password login. Recovery is available only to verified addresses. Codes expire after 15 minutes and can be used once. Resetting the password revokes the existing session. The server caps email attempts at 80 per UTC day. Review the provider's limits before enabling delivery. Validate delivery with a test address you control before relying on recovery.

## Operating limits

- Passwords use Argon2id hashes. Sessions use a random HttpOnly SameSite=Strict cookie. Only the session digest is stored. Sessions expire after 12 hours, on sign-out or at the next login. HTTPS is required except for local development.
- The API requires X-CourseMate: 1 on writes and does not enable cross-origin browser requests. Public routes cover health, signup, sign-in and optional recovery. Health checks process availability only.
- Short-term limits in memory allow 10 authentication attempts per client per minute, 60 total, and 20 workspace writes per user per minute. PostgreSQL stores daily limits of 50 AI requests per account and 200 total. They reset at midnight UTC and survive restarts. Attempts count even when an operation fails. A single operation can make multiple provider calls. Set provider-side quotas and monitor them separately. Do not enable paid billing for a zero-cost demo.
- Defaults allow 5 MiB, 100 pages, 120,000 extracted characters and 150 chunks per upload. One upload is indexed at a time. Summary, quiz and flashcard prompts sample up to 20 passages across the document. Deleting a document removes all its versions and chats.
- [Render Free](https://render.com/docs/free) sleeps when idle. Use a single instance. Monitor storage and transfer because PDF versions accumulate. Use shared per-minute limits and persistent storage quotas before scaling.

## Verification

Use Python 3.13 and install requirements-test.txt in an isolated environment. Run `python -m pytest -q`, `docker compose config --quiet`, then `npm ci` and `npm run build` inside frontend. Regenerate the deployment lock after dependency changes with `uv pip compile requirements.txt --python-version 3.13 --python-platform x86_64-unknown-linux-gnu --output-file requirements-linux.lock`. Test the actual container on a staging database before a public release.


### Live browser regression

Run this only with a disposable test database. The test creates an account, uploads synthetic notes, calls Gemini, deletes the test document and leaves the test account behind. It consumes API quota. Never point it at a shared or production server.

1. Start the production Docker image on 127.0.0.1:18086 with an isolated PostgreSQL database, open registration, a configured Gemini key and optional email delivery disabled.
2. Install playwright==1.66.1 in the test environment. Use Microsoft Edge or set E2E_BROWSER to chrome for installed Chrome.
3. Run `python -m tests.browser_smoke`. The test uses synthetic data and desktop and mobile viewport sizes. Run with a fresh test database after reaching any daily or authentication limits.

### Email workflow regression

After building frontend/dist, run `python -m tests.browser_mail` with the test dependencies, Playwright and Edge installed. This uses an in-memory SQLite database and local test inbox. No messages are delivered externally.
