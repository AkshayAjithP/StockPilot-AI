"""Compare the real Rust RAG service with the Python RAG. Free unless `--paid` is given.

Starts a disposable PostgreSQL container with a copy of the local knowledge tables, a fake
OpenRouter, the given Rust binary and this backend. Asks both engines the same questions
through FastAPI and compares their answers and everything they send to the model provider.

The development database is only read (pg_dump). No real key or .env file is used.

    CARGO_TARGET_DIR=/tmp/rust-rag cargo build --locked \
        --manifest-path ai-service/Cargo.toml --bin stockpilot-ai-service
    backend/.venv/bin/python backend/scripts/compare_rag.py \
        --rust-binary /tmp/rust-rag/debug/stockpilot-ai-service --output docs/rag-comparison.md

Exits with 1 if the engines differ or a check fails.

`--paid` asks both engines the evaluation questions with real OpenRouter calls instead. It needs
OPENROUTER_API_KEY and PYTHON_OPENROUTER_API_KEY; see `compare_rag_paid.py` for its limits.
"""

import argparse
import http.cookiejar
import json
import math
import os
import random
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psycopg

import compare_rag_paid as paid

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
DATASET = REPO / "ai-service" / "eval" / "rag_eval_dataset.json"
SOURCE_CONTAINER = "stockpilot-postgres-dev"
IMAGE = "pgvector/pgvector:pg18"
READER = "stockpilot_py_rag_reader"
ENGINES = ("rust", "python")
DENSE_THRESHOLD = 0.35
# How close the weak vector is to its chunk: just above the threshold, so most others fall below.
WEAK_SIMILARITY = 0.45

VARIANTS = {
    "exact": "a stored chunk embedding",
    "blend": "a mix of two stored chunk embeddings",
    "weak": "a stored chunk embedding diluted with noise, close to the thresholds",
}
# Inputs where Python and Rust could easily behave differently. (label, question, top_k)
EXTRA_CASES = [
    ("top_k 1", "What roles exist in StockPilot?", 1),
    ("top_k 3", "How are goods receipts reversed?", 3),
    ("top_k 4", "How are goods receipts reversed?", 4),
    ("top_k 20", "How are stock transfers approved and received?", 20),
    ("accented letters", "Où sont les entrepôts café et naïve inventory?", None),
    ("non-Latin script", "倉庫 inventory の在庫 stock", None),
    ("only stop words", "what is the and for you?", None),
    ("operators and quotes", "\"goods receipt\" -draft OR 'stock' & | ! <-> (503):*", None),
    ("identifiers", "track_batches read-only __init__ --flag 503 429 42", None),
    ("spaces and line breaks", " \t How are\r\n\r\nroles\x0bassigned?\u3000\n", None),
    ("control character at the end", "How are roles assigned?\x1f", None),
    (
        "more than 24 search words",
        " ".join([f"filler{n}" for n in range(23)] + ["reversal", "idempotency", "invitation"]),
        None,
    ),
    ("longest question", ("warehouse stock transfer approval " * 80)[:2000], None),
]
# These share no words with the documents, and their vector points the other way.
NO_RESULT_QUESTIONS = ["zzqx vvkw jjhp", "qqqq"]


def run(*command: str, stdin: str | None = None, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(command, input=stdin, env=env, text=True, capture_output=True)
    if result.returncode:
        raise SystemExit(f"{command[0]} {command[1]} failed: {result.stderr[-800:]}")
    return result.stdout


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return server.getsockname()[1]


def wait_for(check, what: str) -> None:
    for _ in range(150):
        try:
            check()
            return
        except (OSError, psycopg.Error):
            time.sleep(0.2)
    raise SystemExit(f"{what} did not start.")


# --- The temporary stack ---


class FakeOpenRouter:
    """Returns the vector and answer chosen by the comparison, and records every request."""

    def __init__(self, keys: dict[str, str]) -> None:
        self.vector: list[float] = []
        self.answer = ""
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                key = self.headers.get("Authorization", "").removeprefix("Bearer ")
                outer.requests.append(
                    {
                        "engine": next((e for e, k in keys.items() if k == key), "unknown key"),
                        "path": self.path,
                        "title": self.headers.get("X-Title"),
                        "body": body,
                    }
                )
                if self.path.endswith("/embeddings"):
                    reply = {"data": [{"index": 0, "embedding": outer.vector}]}
                else:
                    reply = {"choices": [{"message": {"content": outer.answer}}]}
                raw = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}/api/v1"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()


class Api:
    def __init__(self, base_url: str) -> None:
        self._base_url = base_url
        self._headers = {"Content-Type": "application/json"}
        cookies = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookies))

    def post(self, path: str, body: dict) -> tuple[int, dict]:
        request = urllib.request.Request(
            self._base_url + path, json.dumps(body).encode(), self._headers
        )
        try:
            with self._opener.open(request, timeout=40) as reply:
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def sign_in(self, email: str, password: str) -> None:
        status, body = self.post("/api/v1/auth/login", {"email": email, "password": password})
        if status != 200:
            raise SystemExit(f"Sign-in to the temporary backend failed with {status}.")
        self._headers["X-CSRF-Token"] = body["csrf_token"]


@contextmanager
def temporary_stack(rust_binary: Path, make_provider=FakeOpenRouter):
    """Yield (api, model provider, stored chunks, add_duplicates). All of it is removed afterwards."""
    owner, reader, token, admin = (secrets.token_hex(20) for _ in range(4))
    keys = {engine: f"fake-{engine}-{secrets.token_hex(8)}" for engine in ENGINES}
    # Only these variables are passed on, and the services run outside the project, so no
    # real key, database address or .env file can reach them.
    base_env = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    base_env["PYTHONDONTWRITEBYTECODE"] = "1"
    container = f"rag-compare-{secrets.token_hex(4)}"
    processes: list[subprocess.Popen] = []

    with tempfile.TemporaryDirectory(prefix="rag-compare-") as folder:

        def start(command: list[str], env: dict[str, str]) -> None:
            with open(Path(folder, f"{len(processes)}.log"), "w") as log:
                processes.append(
                    subprocess.Popen(
                        command, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT
                    )
                )

        try:
            run(
                "docker", "run", "-d", "--rm", "--name", container, "-p", "127.0.0.1::5432",
                "-e", f"POSTGRES_PASSWORD={owner}", IMAGE,
            )
            port = run("docker", "port", container, "5432").split(":")[-1].strip()
            address = f"127.0.0.1:{port}/postgres"
            owner_url = f"postgresql://postgres:{owner}@{address}"
            wait_for(lambda: psycopg.connect(owner_url).close(), "PostgreSQL")

            provider = make_provider(keys)
            rust_port, api_port = free_port(), free_port()
            backend_env = {
                **base_env,
                "PYTHONPATH": str(BACKEND),
                "ENVIRONMENT": "development",
                "DATABASE_URL": owner_url,
                "AI_SERVICE_URL": f"http://127.0.0.1:{rust_port}",
                "AI_INTERNAL_TOKEN": token,
                "SEED_ADMIN_EMAIL": "compare@example.com",
                "SEED_ADMIN_PASSWORD": admin,
                "PY_RAG_ENABLED": "true",
                "PY_RAG_DATABASE_URL": f"postgresql://{READER}:{reader}@{address}",
                "PYTHON_OPENROUTER_API_KEY": keys["python"],
                "OPENROUTER_BASE_URL": provider.url,
            }
            migrate = (
                "import sys; from alembic import command; from alembic.config import Config;"
                "config = Config(); config.set_main_option('script_location', sys.argv[1]);"
                "command.upgrade(config, 'head')"
            )
            os.chdir(folder)
            run(sys.executable, "-c", migrate, str(BACKEND / "alembic"), env=backend_env)
            run(sys.executable, "-m", "app.scripts.seed", env=backend_env)
            dump = run(
                "docker", "exec", SOURCE_CONTAINER, "sh", "-c",
                'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --data-only'
                " -t ai_knowledge_documents -t ai_knowledge_chunks",
            )
            run(
                "docker", "exec", "-i", container, "psql", "-q", "-U", "postgres",
                "-v", "ON_ERROR_STOP=1", stdin=dump,
            )
            with psycopg.connect(owner_url) as connection:
                connection.execute(
                    f"CREATE ROLE {READER} LOGIN PASSWORD '{reader}';"
                    f"GRANT SELECT ON ai_knowledge_documents, ai_knowledge_chunks TO {READER}"
                )
                chunks = [
                    (content, json.loads(embedding))
                    for content, embedding in connection.execute(
                        "SELECT c.content, c.embedding::text FROM ai_knowledge_chunks c"
                        " JOIN ai_knowledge_documents d ON d.id = c.document_id"
                        " ORDER BY d.document_code, c.chunk_index"
                    )
                ]

            start(
                [str(rust_binary)],
                {
                    **base_env,
                    "DATABASE_URL": owner_url,
                    "AI_INTERNAL_TOKEN": token,
                    "AI_SERVICE_HOST": "127.0.0.1",
                    "AI_SERVICE_PORT": str(rust_port),
                    "OPENROUTER_BASE_URL": provider.url,
                    "OPENROUTER_API_KEY": keys["rust"],
                },
            )
            start(
                [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(api_port)],
                backend_env,
            )
            for name, url in {
                "The Rust service": f"http://127.0.0.1:{rust_port}/health",
                "The backend": f"http://127.0.0.1:{api_port}/api/v1/health",
            }.items():
                wait_for(lambda url=url: urllib.request.urlopen(url, timeout=2).close(), name)

            api = Api(f"http://127.0.0.1:{api_port}")
            api.sign_in("compare@example.com", admin)
            yield api, provider, chunks, lambda: add_near_duplicates(owner_url)
        finally:
            for process in processes:
                process.terminate()
            for process in processes:
                process.wait(30)
            subprocess.run(["docker", "stop", container], capture_output=True)
            os.chdir(REPO)


def add_near_duplicates(owner_url: str) -> list[tuple[str, list[float]]]:
    """Add near-copies of six chunks to the disposable copy. The real data has none.

    Returns a question and vector for each. The last pair is a near-duplicate only when line
    length is counted in bytes, as Rust does: its lines have 16 characters but 18 bytes.
    """
    insert = (
        "INSERT INTO ai_knowledge_chunks (id, document_id, chunk_index, section_heading,"
        " page_start, page_end, content, content_sha256, token_estimate, embedding)"
        " SELECT gen_random_uuid(), document_id, %s, section_heading, page_start, page_end,"
        " %s, md5(%s), token_estimate, %s::vector FROM ai_knowledge_chunks WHERE id = %s"
    )
    cases = []
    with psycopg.connect(owner_url) as connection:
        rows = connection.execute(
            "SELECT id, content, section_heading, embedding::text FROM ai_knowledge_chunks"
            " ORDER BY token_estimate DESC, id LIMIT 12"
        ).fetchall()
        for number in range(6):
            identifier, content, heading, embedding = rows[number]
            vector = json.loads(embedding)
            near = unit([0.95 * a + 0.05 * b for a, b in zip(vector, json.loads(rows[-1][3]))])
            copies = [content + "\nOne extra line that is not in the original."]
            if number == 5:
                lines = [f"items {n} – {n + 1} kept"[:16].ljust(16, ".") for n in range(4)]
                copies = ["\n".join(lines), "\n".join([*lines, "short"])]
            for offset, copy in enumerate(copies):
                nearer = near if not offset else unit([a + 0.02 * b for a, b in zip(near, vector)])
                index = 100000 + number * 10 + offset
                connection.execute(insert, (index, copy, copy, json.dumps(nearer), identifier))
            cases.append((heading, vector))
    return cases


# --- Vectors ---


def unit(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(value * value for value in vector))
    return [value / length for value in vector]


def make_vector(variant: str, first: list[float], second: list[float], seed: int) -> list[float]:
    if variant == "exact":
        return first
    if variant == "blend":
        return unit([0.6 * a + 0.4 * b for a, b in zip(first, second)])
    first = unit(first)
    generator = random.Random(seed)
    noise = [generator.gauss(0, 1) for _ in first]
    overlap = sum(a * b for a, b in zip(noise, first))
    noise = unit([a - overlap * b for a, b in zip(noise, first)])
    rest = math.sqrt(1 - WEAK_SIMILARITY**2)
    return [WEAK_SIMILARITY * a + rest * b for a, b in zip(first, noise)]


# --- Comparing ---


def differences(rust, python, path: str = "") -> list[str]:
    """Every place where two JSON values differ. Types count too: 1 is not 1.0."""
    if isinstance(rust, dict) and isinstance(python, dict):
        found = []
        for key in [*rust, *(key for key in python if key not in rust)]:
            here = f"{path}.{key}" if path else key
            if key not in python:
                found.append(f"`{here}` only from Rust: {rust[key]!r}")
            elif key not in rust:
                found.append(f"`{here}` only from Python: {python[key]!r}")
            else:
                found += differences(rust[key], python[key], here)
        return found
    if isinstance(rust, list) and isinstance(python, list):
        found = []
        if len(rust) != len(python):
            found.append(f"`{path}` count: Rust {len(rust)}, Python {len(python)}")
        for index, pair in enumerate(zip(rust, python)):
            found += differences(*pair, f"{path}[{index}]")
        return found
    if type(rust) is type(python) and rust == python:
        return []
    if isinstance(rust, str) and isinstance(python, str):
        start = next(
            (i for i, (a, b) in enumerate(zip(rust, python)) if a != b),
            min(len(rust), len(python)),
        )
        begin = max(0, start - 20)
        return [
            f"`{path}` from character {start}: Rust {rust[begin:start + 60]!r}, "
            f"Python {python[begin:start + 60]!r}"
        ]
    return [f"`{path}`: Rust {rust!r}, Python {python!r}"]


class Comparison:
    def __init__(self, api: Api, fake: FakeOpenRouter) -> None:
        self._api = api
        self._fake = fake
        self._count = 0
        self.requests_sent = 0

    def _ask(self, engine: str, question: str, top_k: int | None) -> dict:
        self._fake.requests = []
        body = {"question": question, "rag_engine": engine}
        if top_k is not None:
            body["top_k"] = top_k
        status, reply = self._api.post("/api/v1/ai/ask", body)
        self.requests_sent += 1
        requests = self._fake.requests
        problems = []
        if status == 200 and reply.pop("rag_engine", None) != engine:
            problems.append(f"{engine}: the answer came from another engine")
        if any(request.pop("engine") != engine for request in requests):
            problems.append(f"{engine}: used the wrong key")
        return {"status": status, "response": reply, "sent": requests, "problems": problems}

    def case(
        self, question: str, vector: list[float], top_k: int | None = None, expect_chat: bool = True
    ) -> dict:
        """Ask each engine twice, in turn, and collect every difference."""
        self._count += 1
        self._fake.vector = vector
        # Every third answer is a refusal, and all have spaces to trim.
        self._fake.answer = f"  Answer {self._count} – see [SP-KB-01, v1.0, p. 4].\n" + (
            "The excerpts do NOT contain enough information about the rest. \n"
            if self._count % 3 == 0
            else ""
        )
        first = {engine: self._ask(engine, question, top_k) for engine in ENGINES}
        second = {engine: self._ask(engine, question, top_k) for engine in ENGINES}

        problems = []
        for engine in ENGINES:
            problems += first[engine].pop("problems") + second[engine].pop("problems")
            if first[engine] != second[engine]:
                problems.append(f"{engine}: two identical requests gave different results")
            if first[engine]["status"] != 200:
                problems.append(f"{engine}: status {first[engine]['status']}")
            chats = [r for r in first[engine]["sent"] if r["path"].endswith("/chat/completions")]
            if expect_chat and len(chats) != 1:
                problems.append(f"{engine}: sent {len(chats)} prompts instead of 1")
            if not expect_chat:
                answer = first[engine]["response"]
                if chats or answer.get("citations") or not answer.get("insufficient_evidence"):
                    problems.append(f"{engine}: did not give the plain no-result answer")
        citations = first["rust"]["response"].get("citations", [])
        return {
            "differences": differences(first["rust"], first["python"]),
            "problems": problems,
            "chunks": len(citations),
            "below": sum(c["similarity"] < DENSE_THRESHOLD for c in citations),
            "refused": first["rust"]["response"].get("insufficient_evidence"),
            "found": {(c["document_code"], c["page_start"], c["section_heading"]) for c in citations},
        }


def sweep(comparison: Comparison, chunks: list[tuple[str, list[float]]]) -> list[tuple[str, dict]]:
    """One case per stored chunk: a few of its words, a weak or exact vector, few or many results."""
    picker = random.Random(173)
    cases = []
    for number, (content, embedding) in enumerate(chunks):
        words = sorted(set(re.findall(r"[A-Za-z_]{4,}", content))) or ["stock"]
        question = " ".join(picker.sample(words, min(1 + number % 3, len(words))))
        variant = "weak" if number % 2 else "exact"
        top_k = 20 if number % 4 < 2 else None
        vector = make_vector(variant, embedding, embedding, seed=number)
        label = f"Sweep {number + 1}, {variant}, top_k {top_k or 'default'}, {question!r}"
        cases.append((label, comparison.case(question, vector, top_k)))
    return cases


def compare(
    api: Api, fake: FakeOpenRouter, chunks: list[tuple[str, list[float]]], add_duplicates
) -> dict:
    embeddings = [embedding for _, embedding in chunks]
    questions = json.loads(DATASET.read_text(encoding="utf-8"))
    picker = random.Random(26)
    needed = len(questions) * len(VARIANTS)
    firsts = picker.sample(range(len(embeddings)), needed)
    comparison = Comparison(api, fake)
    started = time.monotonic()

    main = []
    for number, item in enumerate(questions):
        cases = {}
        for offset, variant in enumerate(VARIANTS):
            index = firsts[number * len(VARIANTS) + offset]
            other = embeddings[picker.randrange(len(embeddings))]
            vector = make_vector(variant, embeddings[index], other, seed=index)
            cases[variant] = comparison.case(item["question"], vector)
        main.append((item["id"], item["question"], cases))

    extra = [
        (label, comparison.case(question, embeddings[picker.randrange(len(embeddings))], top_k))
        for label, question, top_k in EXTRA_CASES
    ]
    opposite = [-value for value in embeddings[0]]
    nothing = [
        (question, comparison.case(question, opposite, expect_chat=False))
        for question in NO_RESULT_QUESTIONS
    ]
    swept = sweep(comparison, chunks)
    # Last, because it changes the disposable copy.
    duplicates = [
        (f"Near-duplicate {number}", comparison.case(question, vector))
        for number, (question, vector) in enumerate(add_duplicates(), start=1)
    ]
    return {
        "main": main,
        "extra": extra,
        "nothing": nothing,
        "sweep": swept,
        "duplicates": duplicates,
        "stored": len(embeddings),
        "requests": comparison.requests_sent,
        "seconds": time.monotonic() - started,
    }


# --- Report ---


def cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|")


def verdict(cases: list[dict]) -> str:
    count = sum(len(case["differences"]) for case in cases)
    problems = sum(len(case["problems"]) for case in cases)
    if not count and not problems:
        return "None"
    return ", ".join(
        text
        for text in (f"**{count} found**" if count else "", f"**{problems} failed checks**" if problems else "")
        if text
    )


def write_report(result: dict) -> tuple[str, bool]:
    named = [
        (f"{identifier}, {variant}", case)
        for identifier, _, cases in result["main"]
        for variant, case in cases.items()
    ]
    main_cases = [case for _, case in named]
    named += result["extra"] + [(f"No result: {q}", case) for q, case in result["nothing"]]
    named += result["sweep"] + result["duplicates"]
    everything = [case for _, case in named]
    differing = sum(bool(case["differences"]) for case in everything)
    failing = sum(bool(case["problems"]) for case in everything)
    passed = not differing and not failing
    found = set().union(*(case["found"] for case in everything))

    lines = [
        "# Rust and Python RAG comparison",
        "",
        f"Step A, {date.today().isoformat()}. Written by `backend/scripts/compare_rag.py`.",
        "",
        f"**Result: {'no differences' if passed else 'DIFFERENCES OR FAILED CHECKS'}** in "
        f"{len(everything)} cases ({len(result['main'])} evaluation questions, "
        f"{len(VARIANTS)} vectors each, plus {len(result['extra'])} difficult inputs, "
        f"{len(result['nothing'])} no-result questions, a sweep of {len(result['sweep'])} stored chunks and "
        f"{len(result['duplicates'])} near-duplicate cases).",
        "",
        "## What was compared",
        "",
        "The real, unmodified Rust service and the Python RAG, both through FastAPI, on one"
        " disposable copy of the local knowledge tables. A fake OpenRouter on the same machine"
        " replaced the paid one, so the answers are made up. For every case it compared:",
        "",
        "- the full response: status, answer, flags, and each source with its page and score",
        "- everything sent to the model provider: embedding request, model names, settings, and"
        " the full prompt with its chunks in order",
        "",
        "Each engine was asked twice per case to check that it is repeatable.",
        "",
        "Vectors used for each evaluation question:",
        "",
        *(f"- **{name}**: {meaning}" for name, meaning in VARIANTS.items()),
        "",
        "## Did the test exercise real retrieval?",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Evaluation cases where both engines sent a prompt | {sum(not any('prompts' in p for p in c['problems']) for c in main_cases)} of {len(main_cases)} |",
        f"| Chunks sent per evaluation case | {min(c['chunks'] for c in main_cases)} to {max(c['chunks'] for c in main_cases)} |",
        f"| Cases with chunks below {DENSE_THRESHOLD} similarity, kept by keyword search | {sum(bool(c['below']) for c in everything)} |",
        f"| Different sources returned | {len(found)}, from {result['stored']} stored chunks |",
        f"| Cases answered with a refusal phrase | {sum(bool(c['refused']) for c in main_cases)} of {len(main_cases)} |",
        f"| Requests | {result['requests']} in {result['seconds']:.0f} seconds |",
        "",
        "## Evaluation questions",
        "",
        "Chunks are the number sent to the model for each vector. The vectors are chosen so that"
        " chunks are always found, so the numbers do not show whether a question can be answered.",
        "",
        f"| ID | Question | Chunks ({' / '.join(VARIANTS)}) | Differences |",
        "|---|---|---|---|",
    ]
    for identifier, question, cases in result["main"]:
        chunks = " / ".join(str(case["chunks"]) for case in cases.values())
        lines.append(
            f"| {identifier} | {cell(question)} | {chunks} | {verdict(list(cases.values()))} |"
        )
    lines += ["", "## Difficult inputs", "", "| Input | Chunks | Differences |", "|---|---|---|"]
    lines += [f"| {label} | {case['chunks']} | {verdict([case])} |" for label, case in result["extra"]]
    lines += [
        "",
        "## No-result questions",
        "",
        "Expected from both: the fixed \"not enough information\" answer, no sources, and no call"
        " to the chat model.",
        "",
        "| Question | Differences |",
        "|---|---|",
    ]
    lines += [f"| {question} | {verdict([case])} |" for question, case in result["nothing"]]
    lines += [
        "",
        "## Sweep over every stored chunk",
        "",
        "One case per chunk: one to three of its words as the question, an exact or weak vector,"
        " and the default or largest number of results.",
        "",
        f"Cases: {len(result['sweep'])}. Differences: {verdict([c for _, c in result['sweep']])}.",
        "",
        "## Near-duplicate chunks",
        "",
        "The real knowledge data has no near-duplicate chunks, so a few were added to the"
        " disposable copy for these last cases.",
        "",
        f"Cases: {len(result['duplicates'])}. Differences: "
        f"{verdict([c for _, c in result['duplicates']])}.",
    ]
    if not passed:
        lines += ["", "## Every difference and failed check", ""]
        for name, case in named:
            lines += [f"- **{name}**: {text}" for text in case["differences"] + case["problems"]]
    lines += [
        "",
        "## What this does not show",
        "",
        "- How good the real answers are, or how much their wording varies. That needs the paid"
        " step B.",
        "- Behaviour with OpenRouter's real speed, limits and errors.",
        "- The minimum keyword score of 0.08 at work. When this was written, every keyword match in"
        " the data scored at least 0.29, so that limit never rejects anything in either engine.",
        "- That production uses the same settings and knowledge data as this test, which used"
        " the default settings and the local copy.",
        "",
    ]
    return "\n".join(lines), passed


def run_free(rust_binary: Path, output: Path) -> int:
    with temporary_stack(rust_binary) as stack:
        report, passed = write_report(compare(*stack))
    output.write_text(report, encoding="utf-8")
    print(next(line for line in report.splitlines() if line.startswith("**Result")))
    return 0 if passed else 1


def run_paid(rust_binary: Path, output: Path, questions: list[dict], max_calls: int) -> int:
    if output.exists():
        raise SystemExit(f"{output} already exists. Move it first, so no review is lost.")
    real_keys = paid.take_keys()
    print(
        f"PAID run: {len(questions)} questions, about {len(questions) * paid.CALLS_PER_QUESTION}"
        f" calls to OpenRouter, never more than {max_calls}. Press Ctrl+C to stop.",
        flush=True,
    )

    def make_gateway(engine_keys: dict[str, str]) -> paid.PaidGateway:
        return paid.PaidGateway(engine_keys, real_keys, max_calls)

    with temporary_stack(rust_binary, make_gateway) as (api, gateway, *_):

        def save(results: list[dict]) -> None:
            report = paid.write_report(results, gateway)
            for key in real_keys.values():
                report = report.replace(key, "[key removed]")
            output.write_text(report, encoding="utf-8")

        paid.ask_all(api, gateway, questions, save)
        stopped = gateway.stop_reason
    print(f"Stopped early: {stopped}." if stopped else "Finished.", f"Report: {output}")
    return 1 if stopped else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rust-binary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--paid", action="store_true", help="make real, paid OpenRouter calls")
    parser.add_argument("--only", metavar="ID", nargs="+", help="with --paid: only these questions")
    parser.add_argument("--max-calls", type=int, help="with --paid: limit, including retries")
    options = parser.parse_args()
    rust_binary = options.rust_binary.resolve(strict=True)
    output = options.output.resolve()
    if not options.paid:
        if options.only or options.max_calls is not None:
            parser.error("--only and --max-calls need --paid")
        return run_free(rust_binary, output)

    questions = json.loads(DATASET.read_text(encoding="utf-8"))
    if options.only:
        unknown = set(options.only) - {item["id"] for item in questions}
        if unknown:
            parser.error(f"unknown question: {', '.join(sorted(unknown))}")
        questions = [item for item in questions if item["id"] in options.only]
    max_calls = options.max_calls
    if max_calls is None:
        max_calls = len(questions) * paid.CALLS_PER_QUESTION + paid.SPARE_CALLS
    if not 1 <= max_calls <= paid.MOST_CALLS:
        parser.error(f"--max-calls must be from 1 to {paid.MOST_CALLS}")
    return run_paid(rust_binary, output, questions, max_calls)


if __name__ == "__main__":
    raise SystemExit(main())
