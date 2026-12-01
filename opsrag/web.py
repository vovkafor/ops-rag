"""Serve the workbench and a small read-only HTTP API."""

import html
import json
import threading
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from .answer import Answer, Engine
from .corpus import LATEST, ROOT, Passage
from .selector import ModelError

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/benchmark.html": ("benchmark.html", "text/html; charset=utf-8"),
}
REPORT = ROOT / "evals" / "results.json"


def citation_json(passage: Passage) -> dict[str, object]:
    return {
        "id": passage.id, "title": passage.title, "section": passage.heading,
        "version": passage.effective.isoformat(), "quote": passage.quote,
        "source_url": f"/source/{passage.source}#L{passage.first_line}",
        "first_line": passage.first_line, "last_line": passage.last_line,
    }


def answer_json(answer: Answer) -> dict[str, object]:
    return {
        "status": answer.status, "reason": answer.reason,
        "evidence": citation_json(answer.evidence) if answer.evidence else None,
        "retrieval_ms": round(answer.ranking.elapsed_ms, 3),
        "reader_ms": round(answer.reader_ms, 3),
        "input_tokens": answer.input_tokens, "output_tokens": answer.output_tokens,
        "total_ms": round(answer.elapsed_ms, 3),
        "results": [
            {**citation_json(hit.passage), "score": round(hit.score, 4)}
            for hit in answer.ranking.hits
        ],
    }


def source_page(name: str, contents: str) -> str:
    lines = "\n".join(
        f'<div class="source-line" id="L{i}"><a href="#L{i}">{i:02}</a>'
        f'<code>{html.escape(line)}</code></div>'
        for i, line in enumerate(contents.splitlines(), 1)
    )
    filename = html.escape(name)
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{filename} · Ops RAG</title><link rel="stylesheet" href="/style.css">
<body class="source"><main><a href="/">← Investigation desk</a>
<h1>Source runbook</h1><p>{filename}</p><div class="source-code">{lines}</div>
</main></body></html>"""


def handler_for(engine: Engine) -> type[BaseHTTPRequestHandler]:
    model_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def send(self, status: HTTPStatus, content_type: str, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def json(self, status: HTTPStatus, value: object) -> None:
            self.send(status, "application/json; charset=utf-8", json.dumps(value).encode())

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path in ASSETS:
                file, content_type = ASSETS[path]
                self.send(HTTPStatus.OK, content_type, (ROOT / "web" / file).read_bytes())
            elif path == "/api/config":
                self.json(HTTPStatus.OK, {
                    "modes": engine.search.modes,
                    "reader": engine.reader,
                    "default_mode": engine.default_mode,
                    "has_selector": engine.selector is not None,
                })
            elif path == "/api/benchmark" and REPORT.is_file():
                self.send(HTTPStatus.OK, "application/json; charset=utf-8", REPORT.read_bytes())
            elif path.startswith("/source/"):
                filename = unquote(path.removeprefix("/source/"))
                contents = engine.search.corpus.sources.get(filename)
                if contents is not None:
                    self.send(HTTPStatus.OK, "text/html; charset=utf-8", source_page(filename, contents).encode())
                else:
                    self.json(HTTPStatus.NOT_FOUND, {"error": "Runbook not found."})
            else:
                self.json(HTTPStatus.NOT_FOUND, {"error": "Not found."})

        def do_POST(self) -> None:
            if self.path != "/api/ask":
                self.json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 4096:
                    raise ValueError("Request size must be between 1 and 4096 bytes.")
                payload = json.loads(self.rfile.read(size))
                if not isinstance(payload, dict) or not isinstance(payload.get("question"), str):
                    raise ValueError("A question string is required.")
                date_value = payload.get("as_of")
                if date_value is not None and not isinstance(date_value, str):
                    raise ValueError("Use an ISO date such as 2026-03-03.")
                as_of = date.fromisoformat(date_value) if date_value else LATEST
                mode = payload.get("mode", engine.default_mode)
                if mode != "compare" and mode not in engine.search.modes:
                    raise ValueError("Unsupported retrieval mode.")
                modes = [item for item in engine.search.modes if item == mode or mode == "compare"]
                with model_lock:
                    results = {item: answer_json(engine.ask(payload["question"], as_of, item)) for item in modes}
            except ModelError as error:
                self.json(HTTPStatus.BAD_GATEWAY, {"error": str(error)})
                return
            except (ValueError, UnicodeError) as error:
                self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            self.json(HTTPStatus.OK, {"as_of": date_value, "runs": results})

    return Handler


def serve(engine: Engine, host: str, port: int) -> None:
    with ThreadingHTTPServer((host, port), handler_for(engine)) as server:
        print(f"Ops RAG · http://{host}:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
