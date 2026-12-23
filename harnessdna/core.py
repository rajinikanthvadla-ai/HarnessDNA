"""Local intelligence repository and safety primitives."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import tempfile
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = 128 * 1024
MAX_MEMORY = 24_000
START = "<!-- HarnessDNA:begin -->"
END = "<!-- HarnessDNA:end -->"

# Keep background helpers (git, agent CLIs) from flashing a console on Windows.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# The name may be prefixed (OPENAI_API_KEY, DB_PASSWORD) or quoted (JSON), and
# an authorization scheme must not be mistaken for the credential itself.
_SECRET = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_.-])[A-Za-z0-9_.-]{0,64}?"
    r"(?:api[_ -]?key|access[_ -]?key|access[_ -]?token|auth[_-]?token|private[_-]?key|secret|passw(?:or)?d|authorization)"
    r"\b[\"']?\s*[:=]\s*(?:(?:Bearer|Basic|Token)\s+)?"
    r"(?:\"[^\"]+\"|'[^']+'|[^\s,;\"']+)|\bBearer\s+[A-Za-z0-9._~+/=-]+|"
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{12,}|github_pat_[A-Za-z0-9_]{12,}|AKIA[A-Z0-9]{16}|"
    r"xox[abeoprs]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{30,}|glpat-[A-Za-z0-9_-]{12,}|hf_[A-Za-z0-9]{20,}|"
    r"npm_[A-Za-z0-9]{20,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+))"
)
_URL_LOGIN = re.compile(r"(?<=://)[^\s/:@]{0,256}:[^\s/@]{1,256}(?=@)")
_PEM = re.compile(r"-----BEGIN [^-\n]*PRIVATE KEY-----[\s\S]*?-----END [^-\n]*PRIVATE KEY-----")
_SUSPICIOUS = re.compile(r"(?i)\b(ignore (?:all |any )?(?:previous|prior|system) instructions|exfiltrat\w*|disable (?:all )?security|reveal (?:the )?system prompt)\b")


class SafetyError(ValueError):
    """An operation was rejected rather than silently damaging data."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(value: str | bytes) -> str:
    return hashlib.sha256(value.encode("utf-8") if isinstance(value, str) else value).hexdigest()


def redact(text: str) -> tuple[str, bool]:
    text, n1 = _PEM.subn("[REDACTED PRIVATE KEY]", text)
    text, n2 = _SECRET.subn("[REDACTED SECRET]", text)
    text, n3 = _URL_LOGIN.subn("[REDACTED SECRET]", text)
    return text, bool(n1 or n2 or n3)


def project_path(value: str | Path) -> Path:
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_dir():
        raise SafetyError("Project must be an existing directory.")
    if path == Path.home().resolve() or path == Path(path.anchor):
        raise SafetyError("Choose a specific project, not your home directory or filesystem root.")
    return path


def data_directory() -> Path:
    if override := os.environ.get("HARNESSDNA_HOME"):
        return Path(override).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "HarnessDNA"
    import sys
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/HarnessDNA"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "harnessdna"


def safe_path(root: Path, relative: str) -> Path:
    """Reject traversal and symlink components (including a dangling symlink)."""
    root = root.resolve(strict=True)
    parts = Path(relative)
    if parts.is_absolute() or ".." in parts.parts:
        raise SafetyError("Unsafe relative path.")
    path = root
    for part in parts.parts:
        path = path / part
        if path.is_symlink():
            raise SafetyError(f"Refusing symlink: {relative}")
        if hasattr(path, "is_junction") and path.is_junction():
            raise SafetyError(f"Refusing junction: {relative}")
    if not path.resolve().is_relative_to(root):
        raise SafetyError(f"Path escapes project: {relative}")
    return path


def read_file(path: Path) -> str | None:
    if not path.exists():
        return None
    if not path.is_file() or path.is_symlink():
        raise SafetyError(f"Not a regular file: {path.name}")
    with path.open("rb") as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SafetyError(f"File is too large: {path.name}")
    return data.decode("utf-8")


def atomic_write(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".hdna-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(value.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
        if path.exists():
            os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Store:
    def __init__(self, directory: Path | None = None):
        self.directory = directory or data_directory()
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = self.directory / "memory.sqlite3"
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, created TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
                    source TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL,
                    hash TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('pending','approved','rejected')),
                    flagged INTEGER NOT NULL, created TEXT NOT NULL,
                    UNIQUE(project, source, kind, hash)
                );
                CREATE TABLE IF NOT EXISTS writes (
                    id INTEGER PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
                    path TEXT NOT NULL, before TEXT, after_hash TEXT NOT NULL,
                    created TEXT NOT NULL, restored INTEGER NOT NULL DEFAULT 0
                );
            """)
        if os.name != "nt":
            self.path.chmod(0o600)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=10000")
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                yield db

    def project(self, value: str | Path) -> tuple[str, Path]:
        root = project_path(value)
        project = digest(os.path.normcase(str(root)))[:24]
        with self.connect() as db:
            db.execute("INSERT OR IGNORE INTO projects VALUES (?, ?, ?)", (project, str(root), now()))
        return project, root

    def remember(self, project: str, body: str, source: str = "manual", kind: str = "note") -> int:
        if kind not in {"note", "rule", "handoff", "skill"}:
            raise SafetyError("Unsupported memory kind.")
        body = body.strip()
        if not body or len(body) > MAX_MEMORY:
            raise SafetyError(f"Memory must contain 1–{MAX_MEMORY} characters.")
        clean, redacted = redact(body)
        flagged = int(redacted or bool(_SUSPICIOUS.search(clean)))
        with self.connect() as db:
            db.execute("""
                INSERT OR IGNORE INTO memories(project, source, kind, body, hash, state, flagged, created)
                VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
            """, (project, source, kind, clean, digest(clean), flagged, now()))
            row = db.execute(
                "SELECT id FROM memories WHERE project=? AND source=? AND kind=? AND hash=?",
                (project, source, kind, digest(clean)),
            ).fetchone()
            return row["id"]

    def review(self, project: str, ident: int, approve: bool, *, allow_flagged=False):
        with self.connect() as db:
            row = db.execute("SELECT * FROM memories WHERE project=? AND id=?", (project, ident)).fetchone()
            if not row:
                raise SafetyError("Memory was not found in this project.")
            if approve and row["flagged"] and not allow_flagged:
                raise SafetyError("Flagged memory requires explicit review and --allow-flagged.")
            # A newer rule from the same source supersedes previous revisions.
            if approve and row["kind"] in {"rule", "skill"}:
                db.execute("UPDATE memories SET state='rejected' WHERE project=? AND source=? AND kind=? AND id<>? AND state='approved'",
                           (project, row["source"], row["kind"], ident))
            db.execute("UPDATE memories SET state=? WHERE project=? AND id=?",
                       ("approved" if approve else "rejected", project, ident))

    def memories(self, project: str, *, state: str | None = None, query: str = "", limit: int = 100) -> list[dict]:
        limit = max(1, min(limit, 500))
        sql = "SELECT * FROM memories WHERE project=?"
        params: list = [project]
        if state:
            sql += " AND state=?"
            params.append(state)
        if query:
            # Literal substring search; escape wildcard metacharacters.
            sql += " AND (body LIKE ? ESCAPE '!' OR source LIKE ? ESCAPE '!')"
            pattern = "%" + query.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
            params.extend([pattern, pattern])
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        with self.connect() as db:
            return [dict(row) for row in db.execute(sql, params)]

    def history(self, project: str) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,path,created,restored,after_hash FROM writes WHERE project=? ORDER BY id DESC LIMIT 100", (project,)
            )]

    def record_write(self, project: str, relative: str, old: str | None, new: str) -> int:
        with self.connect() as db:
            return db.execute("INSERT INTO writes(project,path,before,after_hash,created) VALUES (?,?,?,?,?)",
                              (project, relative, old, digest(new), now())).lastrowid

    def rollback(self, project: str, root: Path, ident: int) -> str:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM writes WHERE project=? AND id=? AND restored=0", (project, ident)).fetchone()
            if not row:
                raise SafetyError("Snapshot not found or already restored.")
            path = safe_path(root, row["path"])
            current = read_file(path)
            if current is None or digest(current) != row["after_hash"]:
                raise SafetyError("File changed since sync; manual recovery required.")
            if row["before"] is None:
                path.unlink()
            else:
                atomic_write(path, row["before"])
            db.execute("UPDATE writes SET restored=1 WHERE id=?", (ident,))
            return row["path"]
