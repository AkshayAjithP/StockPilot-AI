# Releasing the Python RAG

How to release, check and roll back the Python RAG. Nothing here has been run yet.

**Order matters.** Release the backend first with Python off, then turn Python on, then release the frontend. A backend without this feature ignores the engine choice, so the selector must come last.

| Step | What changes for users |
|---|---|
| 1 to 3. Prepare the database, secrets and settings | Nothing |
| 4. Release the backend, Python off | Clearer AI error messages |
| 5. Turn Python on and test it | Nothing visible yet |
| 6. Release the frontend | The engine selector appears |

Run the commands in one terminal, from the project folder. They use these values:

```bash
export PROJECT=stockpilot-ai-518214 REGION=asia-southeast1 SERVICE=stockpilot-api
```

Check them against the repository variables in GitHub (`GCP_PROJECT_ID`, `GCP_REGION`, `CLOUD_RUN_SERVICE`) first.

## 1. Create the read-only database user

Create a password. It is not shown:

```bash
export PY_RAG_READER_PASSWORD="$(openssl rand -hex 24)"
```

Save this as `create-reader.sql`, outside the project:

```sql
\set ON_ERROR_STOP on
\getenv reader_password PY_RAG_READER_PASSWORD

BEGIN;
CREATE ROLE stockpilot_py_rag_reader
  LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
  CONNECTION LIMIT 20
  PASSWORD :'reader_password';

GRANT USAGE ON SCHEMA public TO stockpilot_py_rag_reader;
GRANT SELECT ON TABLE public.ai_knowledge_documents,
                      public.ai_knowledge_chunks
  TO stockpilot_py_rag_reader;

ALTER ROLE stockpilot_py_rag_reader SET default_transaction_read_only = on;
ALTER ROLE stockpilot_py_rag_reader SET statement_timeout = '10s';
COMMIT;
```

Run it as the owner of the tables, with `psql` 15 or later. Set `OWNER_DATABASE_URL` in the terminal first, using Neon's direct address (without `-pooler`) and starting with `postgresql://`:

```bash
psql "$OWNER_DATABASE_URL" -f create-reader.sql
```

Do not create this user in the Neon console: users made there can read and write everything.

Now build its address. Replace `HOST` and `DATABASE`:

```bash
export PY_RAG_DATABASE_URL="postgresql://stockpilot_py_rag_reader:${PY_RAG_READER_PASSWORD}@HOST/DATABASE?sslmode=require"
```

Check what the user can do:

```bash
psql "$PY_RAG_DATABASE_URL" -c "SELECT c.relname, has_table_privilege(c.oid, 'SELECT') AS can_read, has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') AS can_write FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname NOT IN ('pg_catalog', 'information_schema') AND c.relkind IN ('r', 'p', 'v', 'm', 'f') AND has_table_privilege(c.oid, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE')"
```

**Expected:** only `ai_knowledge_documents` and `ai_knowledge_chunks`, readable and not writable. Stop if anything else appears.

## 2. Check that production matches what was tested

### Knowledge data

```bash
psql "$PY_RAG_DATABASE_URL" -c "SELECT d.document_code, d.version, d.is_active, d.scope, d.embedding_model, d.embedding_dim, count(c.id) AS chunks, left(md5(string_agg(c.content_sha256, ',' ORDER BY c.chunk_index)), 12) AS fingerprint FROM ai_knowledge_documents d JOIN ai_knowledge_chunks c ON c.document_id = d.id GROUP BY d.id ORDER BY 1"
```

The local data used in the comparison was:

| Document | Version | Chunks | Fingerprint |
|---|---|---|---|
| SP-KB-01 | 1.0 | 79 | `7016fe73eabb` |
| SP-KB-02 | 1.0 | 45 | `e33cc3e28eaf` |
| SP-KB-03 | 1.0 | 24 | `c244b921091d` |
| SP-KB-04 | 1.0 | 25 | `a8860972cf76` |

All are active, `GLOBAL`, and use `openai/text-embedding-3-small` with 1536 dimensions. A different fingerprint is not a fault, because both engines read the same tables. It means the comparison was done on other data.

### Rust settings

This prints `RAG_` values and the names of all other settings, never their values:

```bash
gcloud run services describe stockpilot-ai-service --project="$PROJECT" --region="$REGION" --format=json | python3 -c "import json,sys; [print(e['name'], '=', e['value'] if e['name'].startswith('RAG_') and 'value' in e else '(hidden)') for e in json.load(sys.stdin)['spec']['template']['spec']['containers'][0].get('env', [])]"
```

If no `RAG_` settings appear, Rust uses its defaults and so will Python. If any appear, add the same names and values to `--set-env-vars` in step 5. Otherwise the two engines will behave differently.

### Connections

Python uses up to 3 database connections and 3 requests at a time **per backend instance**. The database user is limited to 20 connections, enough for 6 busy instances. See how many instances are allowed:

```bash
gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format="value(spec.template.metadata.annotations['autoscaling.knative.dev/maxScale'])"
```

If more than 6 are allowed, extra Python requests may fail with a 503 under heavy load. Rust and the rest of the app are not affected by that limit.

## 3. Create the secrets

In OpenRouter, create a separate key for Python and set a **credit limit** on it. The app has no limit on questions per user.

Store the database address:

```bash
printf %s "$PY_RAG_DATABASE_URL" | gcloud secrets create PY_RAG_DATABASE_URL --project="$PROJECT" --data-file=-
```

Paste the OpenRouter key and press Enter. Nothing is shown:

```bash
read -rs PYTHON_OPENROUTER_API_KEY
```

```bash
printf %s "$PYTHON_OPENROUTER_API_KEY" | gcloud secrets create PYTHON_OPENROUTER_API_KEY --project="$PROJECT" --data-file=-
```

Let only the backend's service account read them:

```bash
export RUNTIME_SA="$(gcloud run services describe "$SERVICE" --project="$PROJECT" --region="$REGION" --format='value(spec.template.spec.serviceAccountName)')"
```

```bash
gcloud secrets add-iam-policy-binding PY_RAG_DATABASE_URL --project="$PROJECT" --member="serviceAccount:$RUNTIME_SA" --role=roles/secretmanager.secretAccessor
```

```bash
gcloud secrets add-iam-policy-binding PYTHON_OPENROUTER_API_KEY --project="$PROJECT" --member="serviceAccount:$RUNTIME_SA" --role=roles/secretmanager.secretAccessor
```

Clear the terminal's copies:

```bash
unset PY_RAG_READER_PASSWORD PY_RAG_DATABASE_URL PYTHON_OPENROUTER_API_KEY OWNER_DATABASE_URL
```

## 4. Release the backend with Python off

Make a branch with every commit except the frontend one. The second command finds them by leaving out commits that only touch `frontend/`:

```bash
git switch -c release/python-rag-backend main
```

```bash
git cherry-pick $(git rev-list --reverse main..feat/python-rag -- . ':!frontend')
```

Confirm that no frontend file is included. This must print nothing:

```bash
git diff --name-only main -- frontend gateway firebase.json .firebaserc
```

Push it, open a pull request and merge it. Only **Deploy Backend** should run. No migration is needed.

### Check it

Sign in to the live site, open the browser console on any page and paste:

```js
const me = await (await fetch("/api/v1/auth/me")).json();
const ask = async (extra = {}) => {
  const reply = await fetch("/api/v1/ai/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": me.csrf_token },
    body: JSON.stringify({ question: "What roles exist in StockPilot?", ...extra }),
  });
  return [reply.status, await reply.json()];
};
```

| Run | Expected with Python off |
|---|---|
| `await ask()` | 200, `rag_engine: "rust"`, an answer with sources |
| `await ask({ rag_engine: "python" })` | 503, "Python RAG is not available. Choose Rust RAG or contact your administrator." |
| `await ask({ rag_engine: "go" })` | 422 |

## 5. Turn Python on

In `.github/workflows/deploy-backend.yml`, replace the `--set-secrets` line with:

```text
            --set-secrets="DATABASE_URL=DATABASE_URL:2,AI_INTERNAL_TOKEN=AI_INTERNAL_TOKEN:1,PY_RAG_DATABASE_URL=PY_RAG_DATABASE_URL:1,PYTHON_OPENROUTER_API_KEY=PYTHON_OPENROUTER_API_KEY:1" \
```

On the next line, change `PY_RAG_ENABLED=false` to `PY_RAG_ENABLED=true`. Check first that the two existing secret versions (`:2` and `:1`) are still the ones in the file.

**Do this only after step 3.** If a named secret is missing or unreadable, the whole backend deployment fails. The old version keeps running, but nothing new can be released until it is fixed.

Merge the change and run the checks again. `await ask({ rag_engine: "python" })` must now return 200 with `rag_engine: "python"`.

If it fails, look for this in the `stockpilot-api` logs:

| `reason=` | Meaning |
|---|---|
| `disabled` | `PY_RAG_ENABLED` is not `true` |
| `invalid_settings: NAME` | That setting is missing or invalid |
| `database_error` | Wrong address or password, or too many connections |
| `openrouter_status_401` or `402` | The key is wrong, or has no credit |
| `budget_exhausted`, `openrouter_timeout` or `database_timeout` | It took longer than 25 seconds |
| `all_slots_in_use` | Three Python requests were already running on that instance |

## 6. Release the frontend

Only when Python works in step 5:

```bash
git switch main
```

```bash
git pull
```

```bash
git switch -c release/python-rag-frontend
```

```bash
git cherry-pick b935f35
```

This must print nothing:

```bash
git diff --name-only main -- backend ai-service .github
```

Push and merge it. **Deploy Frontend** and **Deploy Web Gateway** both run. Then check on both addresses that the selector appears, that each engine answers, and that the choice survives a reload.

## Rolling back

| Problem | Do this |
|---|---|
| Python misbehaves | Turn Python off (below). Rust keeps working. Users who chose Python see a clear message |
| The selector causes trouble | Revert the frontend merge. The backend can stay |
| Rust answers broke after step 4 | Send traffic back to the previous backend version in Cloud Run, then revert the backend merge |

Turn Python off at once:

```bash
gcloud run services update "$SERVICE" --project="$PROJECT" --region="$REGION" --update-env-vars=PY_RAG_ENABLED=false
```

Also set it back to `false` in the workflow, or the next deployment turns Python on again.

**To remove everything**, in this order: revert the frontend, take the two secrets out of the workflow, revert the backend, delete the two secrets, then remove the database user as the owner of the tables:

```sql
\set ON_ERROR_STOP on
BEGIN;
REVOKE ALL ON TABLE public.ai_knowledge_documents, public.ai_knowledge_chunks FROM stockpilot_py_rag_reader;
REVOKE ALL ON SCHEMA public FROM stockpilot_py_rag_reader;
DROP ROLE stockpilot_py_rag_reader;
COMMIT;
```

If the backend is reverted while the selector is still live, Rust questions keep working. Python questions show an error instead of a Rust answer.

## Known limits

- **Not tested:** a real production run, and Neon's pooled (`-pooler`) address. Use the direct address.
- **Shared data:** ingesting documents again changes both engines at once.
- **Answer quality:** see the step B findings in `docs/rag-comparison.md`. Some inline citations are wrong, and the "Grounded" label depends on wording. Both engines are affected.
- **Outdated knowledge:** the documents still say there is no AI assistant.
