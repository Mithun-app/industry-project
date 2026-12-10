"""Local SQLite persistence for documents, work orders, safety sign-offs, emails, and calls."""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT, get_data_dir
from .ingestion.parser import SUPPORTED

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
VALID_WORK_ORDER_STATUSES = {"open", "in_progress", "completed"}
VALID_PRIORITIES = {"low", "medium", "high", "critical"}


def _paths() -> tuple[Path, Path, Path]:
    data_dir = get_data_dir()
    return data_dir, data_dir / "uploads", data_dir / "forge.sqlite3"


def _connect() -> sqlite3.Connection:
    data_dir, _, db_path = _paths()
    data_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def _ensure_column(db: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def initialize_store() -> None:
    with _connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS uploads (
                id TEXT PRIMARY KEY,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL,
                status TEXT NOT NULL,
                chunk_count INTEGER NOT NULL DEFAULT 0,
                warning TEXT,
                plant TEXT NOT NULL DEFAULT 'Chennai Utilities',
                machine TEXT,
                document_type TEXT,
                uploaded_by TEXT DEFAULT 'Operator',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS query_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                answer_mode TEXT NOT NULL,
                has_evidence INTEGER NOT NULL,
                plant TEXT DEFAULT 'Chennai Utilities',
                role TEXT DEFAULT 'Operator',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query_id INTEGER NOT NULL REFERENCES query_audit(id),
                vote TEXT NOT NULL CHECK(vote IN ('up', 'down')),
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS work_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset TEXT NOT NULL,
                plant TEXT NOT NULL DEFAULT 'Chennai Utilities',
                priority TEXT NOT NULL DEFAULT 'medium',
                issue TEXT NOT NULL,
                observations TEXT DEFAULT '',
                requested_by TEXT NOT NULL DEFAULT 'Operator',
                status TEXT NOT NULL DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS safety_signoffs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asset TEXT NOT NULL,
                plant TEXT NOT NULL DEFAULT 'Chennai Utilities',
                operator_name TEXT NOT NULL,
                loto_verified INTEGER NOT NULL DEFAULT 1,
                zero_energy_verified INTEGER NOT NULL DEFAULT 1,
                ppe_verified INTEGER NOT NULL DEFAULT 1,
                notes TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS email_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recipient TEXT NOT NULL,
                category TEXT NOT NULL,
                subject TEXT NOT NULL,
                body_preview TEXT NOT NULL,
                attachment_name TEXT,
                status TEXT NOT NULL,
                error_detail TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS call_sessions (
                id TEXT PRIMARY KEY,
                channel TEXT NOT NULL,
                caller TEXT NOT NULL,
                plant TEXT NOT NULL DEFAULT 'Chennai Utilities',
                status TEXT NOT NULL DEFAULT 'active',
                started_at TEXT NOT NULL,
                ended_at TEXT,
                summary_emailed INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS call_turns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES call_sessions(id),
                speaker TEXT NOT NULL,
                text TEXT NOT NULL,
                safety_flagged INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )
        _ensure_column(db, "uploads", "plant", "TEXT NOT NULL DEFAULT 'Chennai Utilities'")
        _ensure_column(db, "uploads", "machine", "TEXT")
        _ensure_column(db, "uploads", "document_type", "TEXT")
        _ensure_column(db, "uploads", "uploaded_by", "TEXT DEFAULT 'Operator'")
        _ensure_column(db, "query_audit", "plant", "TEXT DEFAULT 'Chennai Utilities'")
        _ensure_column(db, "query_audit", "role", "TEXT DEFAULT 'Operator'")


def save_upload(
    original_name: str,
    content: bytes,
    *,
    plant: str = "Chennai Utilities",
    machine: str | None = None,
    document_type: str | None = None,
    uploaded_by: str = "Operator",
) -> dict[str, Any]:
    """Store a supported file under a random name, never a user-controlled path."""
    initialize_store()
    name = Path(original_name or "upload").name
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"Unsupported file type: {suffix or '(no extension)'}")
    if not content:
        raise ValueError("The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("The uploaded file exceeds the 25 MB limit.")
    _, upload_dir, _ = _paths()
    upload_dir.mkdir(parents=True, exist_ok=True)
    identifier = uuid.uuid4().hex
    stored_name = f"{identifier}{suffix}"
    path = upload_dir / stored_name
    path.write_bytes(content)

    from .ingestion.service import ingest_file

    clean_plant = plant.strip() or "Chennai Utilities"
    clean_machine = machine.strip() if machine and machine.strip() else None
    clean_doc_type = document_type.strip() if document_type and document_type.strip() else suffix.lstrip(".")
    result = ingest_file(path, plant=clean_plant, machine=clean_machine, document_type=clean_doc_type)
    status = result.status
    warning = "; ".join(result.warnings) if result.warnings else None
    if status != "indexed":
        path.unlink(missing_ok=True)
        raise ValueError(warning or "No readable text was found in the document.")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        db.execute(
            """
            INSERT INTO uploads(id,original_name,stored_name,status,chunk_count,warning,plant,machine,document_type,uploaded_by,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            """,
            (identifier, name, stored_name, status, len(result.chunks), warning, clean_plant, clean_machine, clean_doc_type, uploaded_by, now),
        )
    return {
        "id": identifier,
        "source": name,
        "status": status,
        "chunk_count": len(result.chunks),
        "plant": clean_plant,
        "machine": clean_machine,
        "document_type": clean_doc_type,
        "uploaded_by": uploaded_by,
        "created_at": now,
    }


def list_upload_metadata() -> dict[str, dict[str, Any]]:
    """Map stored_name -> metadata for enriching chunk retrieval from uploads."""
    _, _, db_path = _paths()
    if not db_path.exists():
        return {}
    initialize_store()
    with _connect() as db:
        rows = db.execute("SELECT stored_name,original_name,plant,machine,document_type FROM uploads").fetchall()
    return {row["stored_name"]: dict(row) for row in rows}


def list_documents(*, plant: str | None = None) -> list[dict[str, Any]]:
    from .ingestion.service import ingest_directory

    documents: list[dict[str, Any]] = []
    for result in ingest_directory(PROJECT_ROOT / "sample_data", plant="Chennai Utilities"):
        doc_plant = "Chennai Utilities"
        if plant and plant.lower() != "all" and doc_plant.lower() != plant.lower():
            continue
        documents.append(
            {
                "id": f"sample:{result.source.name}",
                "source": result.source.name,
                "status": result.status,
                "chunk_count": len(result.chunks),
                "plant": doc_plant,
                "machine": "P-101" if "p101" in result.source.name.lower() else None,
                "document_type": result.source.suffix.lstrip("."),
                "sample": True,
            }
        )
    _, _, db_path = _paths()
    if db_path.exists():
        initialize_store()
        with _connect() as db:
            for row in db.execute(
                "SELECT id,original_name,status,chunk_count,plant,machine,document_type,uploaded_by,created_at FROM uploads ORDER BY created_at DESC"
            ):
                if plant and plant.lower() != "all" and (row["plant"] or "").lower() != plant.lower():
                    continue
                documents.append(
                    {
                        "id": row["id"],
                        "source": row["original_name"],
                        "status": row["status"],
                        "chunk_count": row["chunk_count"],
                        "plant": row["plant"],
                        "machine": row["machine"],
                        "document_type": row["document_type"],
                        "uploaded_by": row["uploaded_by"],
                        "created_at": row["created_at"],
                        "sample": False,
                    }
                )
    return documents


def delete_upload(upload_id: str) -> bool:
    initialize_store()
    _, upload_dir, _ = _paths()
    with _connect() as db:
        row = db.execute("SELECT stored_name FROM uploads WHERE id=?", (upload_id,)).fetchone()
        if not row:
            return False
        db.execute("DELETE FROM uploads WHERE id=?", (upload_id,))
    (upload_dir / row["stored_name"]).unlink(missing_ok=True)
    return True


def record_query(
    question: str,
    answer_mode: str,
    has_evidence: bool,
    *,
    plant: str = "Chennai Utilities",
    role: str = "Operator",
) -> int:
    initialize_store()
    with _connect() as db:
        cursor = db.execute(
            "INSERT INTO query_audit(question,answer_mode,has_evidence,plant,role,created_at) VALUES(?,?,?,?,?,?)",
            (question, answer_mode, int(has_evidence), plant, role, datetime.now(timezone.utc).isoformat()),
        )
        return int(cursor.lastrowid)


def record_feedback(query_id: int, vote: str) -> None:
    initialize_store()
    if vote not in {"up", "down"}:
        raise ValueError("vote must be 'up' or 'down'")
    with _connect() as db:
        exists = db.execute("SELECT 1 FROM query_audit WHERE id=?", (query_id,)).fetchone()
        if not exists:
            raise ValueError("Query audit record not found.")
        db.execute(
            "INSERT INTO feedback(query_id,vote,created_at) VALUES(?,?,?)",
            (query_id, vote, datetime.now(timezone.utc).isoformat()),
        )


def create_work_order(
    *,
    asset: str,
    issue: str,
    observations: str = "",
    requested_by: str = "Operator",
    plant: str = "Chennai Utilities",
    priority: str = "medium",
) -> dict[str, Any]:
    initialize_store()
    clean_priority = priority.strip().lower()
    if clean_priority not in VALID_PRIORITIES:
        raise ValueError(f"priority must be one of {sorted(VALID_PRIORITIES)}")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO work_orders(asset,plant,priority,issue,observations,requested_by,status,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (asset.strip(), plant.strip() or "Chennai Utilities", clean_priority, issue.strip(), observations.strip(), requested_by.strip() or "Operator", "open", now, now),
        )
        order_id = int(cursor.lastrowid)
        row = db.execute("SELECT * FROM work_orders WHERE id=?", (order_id,)).fetchone()
    return dict(row)


def list_work_orders(*, plant: str | None = None) -> list[dict[str, Any]]:
    initialize_store()
    with _connect() as db:
        if plant and plant.lower() != "all":
            rows = db.execute("SELECT * FROM work_orders WHERE lower(plant)=lower(?) ORDER BY id DESC", (plant,)).fetchall()
        else:
            rows = db.execute("SELECT * FROM work_orders ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


def update_work_order_status(order_id: int, status: str) -> dict[str, Any]:
    initialize_store()
    clean_status = status.strip().lower()
    if clean_status not in VALID_WORK_ORDER_STATUSES:
        raise ValueError(f"status must be one of {sorted(VALID_WORK_ORDER_STATUSES)}")
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        row = db.execute("SELECT * FROM work_orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise KeyError("Work order not found.")
        db.execute("UPDATE work_orders SET status=?, updated_at=? WHERE id=?", (clean_status, now, order_id))
        updated = db.execute("SELECT * FROM work_orders WHERE id=?", (order_id,)).fetchone()
    return dict(updated)


def get_work_order(order_id: int) -> dict[str, Any] | None:
    initialize_store()
    with _connect() as db:
        row = db.execute("SELECT * FROM work_orders WHERE id=?", (order_id,)).fetchone()
    return dict(row) if row else None


def record_safety_signoff(
    *,
    asset: str,
    operator_name: str,
    plant: str = "Chennai Utilities",
    loto_verified: bool = True,
    zero_energy_verified: bool = True,
    ppe_verified: bool = True,
    notes: str = "",
) -> dict[str, Any]:
    initialize_store()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO safety_signoffs(asset,plant,operator_name,loto_verified,zero_energy_verified,ppe_verified,notes,created_at)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (asset.strip(), plant.strip() or "Chennai Utilities", operator_name.strip(), int(loto_verified), int(zero_energy_verified), int(ppe_verified), notes.strip(), now),
        )
        row = db.execute("SELECT * FROM safety_signoffs WHERE id=?", (int(cursor.lastrowid),)).fetchone()
    return dict(row)


def list_safety_signoffs(limit: int = 20) -> list[dict[str, Any]]:
    initialize_store()
    with _connect() as db:
        rows = db.execute("SELECT * FROM safety_signoffs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def record_email_outbox(
    *,
    recipient: str,
    category: str,
    subject: str,
    body_preview: str,
    attachment_name: str | None = None,
    status: str = "queued",
    error_detail: str | None = None,
) -> int:
    initialize_store()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        cursor = db.execute(
            """
            INSERT INTO email_outbox(recipient,category,subject,body_preview,attachment_name,status,error_detail,created_at)
            VALUES(?,?,?,?,?,?,?,?)
            """,
            (recipient, category, subject, body_preview, attachment_name, status, error_detail, now),
        )
        return int(cursor.lastrowid)


def update_email_outbox_status(outbox_id: int, status: str, error_detail: str | None) -> None:
    initialize_store()
    with _connect() as db:
        db.execute("UPDATE email_outbox SET status=?, error_detail=? WHERE id=?", (status, error_detail, outbox_id))


def list_email_outbox(limit: int = 30) -> list[dict[str, Any]]:
    initialize_store()
    with _connect() as db:
        rows = db.execute("SELECT * FROM email_outbox ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def create_call_session(*, channel: str, caller: str, plant: str = "Chennai Utilities", session_id: str | None = None) -> dict[str, Any]:
    initialize_store()
    sid = session_id or uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        existing = db.execute("SELECT * FROM call_sessions WHERE id=?", (sid,)).fetchone()
        if existing:
            return dict(existing)
        db.execute(
            "INSERT INTO call_sessions(id,channel,caller,plant,status,started_at) VALUES(?,?,?,?,?,?)",
            (sid, channel, caller.strip() or "Operator", plant.strip() or "Chennai Utilities", "active", now),
        )
        row = db.execute("SELECT * FROM call_sessions WHERE id=?", (sid,)).fetchone()
    return dict(row)


def append_call_turn(session_id: str, speaker: str, text: str, *, safety_flagged: bool = False) -> dict[str, Any]:
    initialize_store()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        cursor = db.execute(
            "INSERT INTO call_turns(session_id,speaker,text,safety_flagged,created_at) VALUES(?,?,?,?,?)",
            (session_id, speaker, text, int(safety_flagged), now),
        )
        row = db.execute("SELECT * FROM call_turns WHERE id=?", (int(cursor.lastrowid),)).fetchone()
    return dict(row)


def get_call_session(session_id: str) -> dict[str, Any] | None:
    initialize_store()
    with _connect() as db:
        session = db.execute("SELECT * FROM call_sessions WHERE id=?", (session_id,)).fetchone()
        if not session:
            return None
        turns = [dict(r) for r in db.execute("SELECT * FROM call_turns WHERE session_id=? ORDER BY id ASC", (session_id,))]
    data = dict(session)
    data["turns"] = turns
    return data


def close_call_session(session_id: str, *, summary_emailed: bool = False) -> dict[str, Any] | None:
    initialize_store()
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as db:
        row = db.execute("SELECT * FROM call_sessions WHERE id=?", (session_id,)).fetchone()
        if not row:
            return None
        db.execute(
            "UPDATE call_sessions SET status='ended', ended_at=?, summary_emailed=MAX(summary_emailed, ?) WHERE id=?",
            (now, int(summary_emailed), session_id),
        )
    return get_call_session(session_id)


def list_call_sessions(limit: int = 20) -> list[dict[str, Any]]:
    initialize_store()
    with _connect() as db:
        rows = db.execute(
            """
            SELECT cs.*, (SELECT COUNT(*) FROM call_turns ct WHERE ct.session_id = cs.id) AS turn_count
            FROM call_sessions cs ORDER BY cs.started_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]


def dashboard_summary() -> dict[str, Any]:
    initialize_store()
    documents = list_documents()
    with _connect() as db:
        total_queries = db.execute("SELECT COUNT(*) FROM query_audit").fetchone()[0]
        unanswered = db.execute("SELECT COUNT(*) FROM query_audit WHERE has_evidence=0").fetchone()[0]
        top_queries = [
            dict(row)
            for row in db.execute("SELECT question, COUNT(*) AS count FROM query_audit GROUP BY question ORDER BY count DESC LIMIT 5")
        ]
        feedback = dict(db.execute("SELECT vote,COUNT(*) AS count FROM feedback GROUP BY vote").fetchall())
        work_orders_open = db.execute("SELECT COUNT(*) FROM work_orders WHERE status != 'completed'").fetchone()[0]
        work_orders_total = db.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
        emails_sent = db.execute("SELECT COUNT(*) FROM email_outbox WHERE status='sent'").fetchone()[0]
        emails_total = db.execute("SELECT COUNT(*) FROM email_outbox").fetchone()[0]
        call_count = db.execute("SELECT COUNT(*) FROM call_sessions").fetchone()[0]
        signoff_count = db.execute("SELECT COUNT(*) FROM safety_signoffs").fetchone()[0]
    return {
        "document_count": len(documents),
        "query_count": total_queries,
        "unanswered_count": unanswered,
        "top_queries": top_queries,
        "feedback": feedback,
        "work_orders_open": work_orders_open,
        "work_orders_total": work_orders_total,
        "emails_sent": emails_sent,
        "emails_total": emails_total,
        "call_count": call_count,
        "signoff_count": signoff_count,
        "documents": documents,
        "recent_emails": list_email_outbox(10),
        "recent_calls": list_call_sessions(10),
    }


def find_similar_incidents(question: str, *, plant: str | None = None) -> dict[str, Any]:
    from .assistant import search_documents

    hits = [
        hit
        for hit in search_documents(question, limit=6, plant=plant)
        if hit.chunk.metadata.source.lower().endswith("maintenance_log.csv") or "log" in hit.chunk.metadata.source.lower()
    ]
    return {
        "matches": [
            {
                "source": hit.chunk.metadata.source,
                "sheet": hit.chunk.metadata.sheet,
                "snippet": hit.snippet,
                "score": round(hit.score, 3),
            }
            for hit in hits
        ],
        "message": "Similar maintenance-log entries" if hits else "No similar incident was found in the indexed maintenance log.",
    }
