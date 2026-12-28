"""Minimal offline-first notes + speech-to-text server (stdlib HTTP + SQLite)."""
import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DB_PATH = os.environ.get("NOTES_DB", "/state/notes.db")
STT_URL = os.environ.get("STT_URL", "http://stt:8400/v1/audio/transcriptions")
STT_API_KEY = os.environ.get("STT_API_KEY", "")
APP_DIR = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8500"))
ID_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}


def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        exists = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notes'"
        ).fetchone()
        id_type = ""
        if exists:
            for col in con.execute("PRAGMA table_info(notes)"):
                if col[1] == "id":
                    id_type = (col[2] or "").upper()
        legacy = bool(exists) and id_type != "TEXT"
        if legacy:
            con.execute("ALTER TABLE notes RENAME TO notes_legacy")
        con.execute(
            """CREATE TABLE IF NOT EXISTS notes (
                id TEXT PRIMARY KEY,
                body TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            )"""
        )
        if legacy:
            con.execute(
                """INSERT INTO notes(id, body, created_at, updated_at)
                   SELECT CAST(id AS TEXT), body, created_at, updated_at FROM notes_legacy"""
            )
            con.execute("DROP TABLE notes_legacy")


def transcribe(audio: bytes, content_type: str) -> dict:
    boundary = "----notes" + uuid.uuid4().hex
    parts = []
    for name, value in (("model", "parakeet-ultra"), ("response_format", "json")):
        parts.append(
            (
                f"--{boundary}\r\nContent-Disposition: form-data; "
                f'name="{name}"\r\n\r\n{value}\r\n'
            ).encode()
        )
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="file"; filename="audio.webm"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode()
        + audio
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode())
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if STT_API_KEY:
        headers["Authorization"] = f"Bearer {STT_API_KEY}"
    req = urllib.request.Request(STT_URL, data=b"".join(parts), headers=headers)
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.load(resp)


class Handler(BaseHTTPRequestHandler):
    server_version = "Notes/1.1"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _json(self, code: int, obj) -> None:
        data = json.dumps(obj).encode()
        self._send(code, data, "application/json", "no-store")

    def _send(self, code: int, data: bytes, ctype: str, cache: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _read(self, limit: int = 1024 * 1024) -> bytes:
        n = int(self.headers.get("Content-Length", "0"))
        if n > limit:
            raise ValueError("request too large")
        return self.rfile.read(n)

    def _note_id(self):
        m = re.fullmatch(r"/api/notes/([A-Za-z0-9_-]{8,64})", urlparse(self.path).path)
        return m.group(1) if m else None

    def _get_note(self, con, nid):
        row = con.execute("SELECT * FROM notes WHERE id = ?", (nid,)).fetchone()
        return dict(row) if row else None

    def _upsert(self, con, nid, body):
        con.execute(
            """INSERT INTO notes(id, body) VALUES (?, ?)
               ON CONFLICT(id) DO UPDATE SET body = excluded.body,
               updated_at = datetime('now')""",
            (nid, str(body)),
        )
        return self._get_note(con, nid)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            return self._json(200, {"status": "ok"})
        if path == "/api/notes":
            with db() as con:
                rows = [
                    dict(r)
                    for r in con.execute(
                        "SELECT * FROM notes ORDER BY updated_at DESC, id DESC"
                    )
                ]
            return self._json(200, rows)
        nid = self._note_id()
        if nid is not None:
            with db() as con:
                row = self._get_note(con, nid)
            return self._json(200, row) if row else self._json(404, {"error": "not found"})
        if path in STATIC:
            name, ctype = STATIC[path]
            data = (APP_DIR / name).read_bytes()
            cache = "no-store" if name in ("index.html", "sw.js", "manifest.webmanifest") else "public, max-age=86400"
            return self._send(200, data, ctype, cache)
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/notes":
                payload = json.loads(self._read() or b"{}")
                nid = payload.get("id") or uuid.uuid4().hex
                if not ID_RE.fullmatch(nid):
                    return self._json(400, {"error": "invalid id"})
                with db() as con:
                    row = self._upsert(con, nid, payload.get("body", ""))
                return self._json(201, row)
            if path == "/api/transcribe":
                audio = self._read(100 * 1024 * 1024)
                if not audio:
                    return self._json(400, {"error": "empty audio"})
                ctype = self.headers.get("Content-Type", "audio/webm")
                try:
                    result = transcribe(audio, ctype)
                except urllib.error.HTTPError as exc:
                    detail = exc.read().decode(errors="replace")[:300]
                    return self._json(502, {"error": f"STT error {exc.code}: {detail}"})
                except Exception as exc:
                    return self._json(502, {"error": f"STT unavailable: {exc}"})
                return self._json(200, {"text": result.get("text", "")})
        except ValueError as exc:
            return self._json(413, {"error": str(exc)})
        except (json.JSONDecodeError, AttributeError):
            return self._json(400, {"error": "invalid JSON"})
        return self._json(404, {"error": "not found"})

    def do_PUT(self):
        nid = self._note_id()
        if nid is None:
            return self._json(404, {"error": "not found"})
        try:
            payload = json.loads(self._read() or b"{}")
            body = str(payload.get("body", ""))
        except (ValueError, json.JSONDecodeError, AttributeError):
            return self._json(400, {"error": "invalid JSON"})
        with db() as con:
            row = self._upsert(con, nid, body)
        return self._json(200, row)

    def do_DELETE(self):
        nid = self._note_id()
        if nid is None:
            return self._json(404, {"error": "not found"})
        with db() as con:
            con.execute("DELETE FROM notes WHERE id = ?", (nid,))
        return self._json(200, {"deleted": nid})


class Server(ThreadingHTTPServer):
    allow_reuse_address = True


if __name__ == "__main__":
    init_db()
    Server(("0.0.0.0", PORT), Handler).serve_forever()
