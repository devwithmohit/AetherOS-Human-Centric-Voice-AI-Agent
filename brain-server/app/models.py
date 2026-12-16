"""SQLite schema definitions and atomic async CRUD operations."""

from datetime import datetime, timezone
from enum import Enum
import json
from typing import Any
import uuid

import aiosqlite
from pydantic import BaseModel, Field


class ApprovalStatus(str, Enum):
    """Lifecycle states for sensitive action approvals."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


SESSIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    client_type TEXT NOT NULL DEFAULT 'desktop',
    created_at TEXT NOT NULL
);
"""

CHAT_MESSAGES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
"""

PENDING_APPROVALS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS pending_approvals (
    action_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL DEFAULT '{}',
    risk_level TEXT NOT NULL,
    prompt_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
"""

PENDING_CLARIFICATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS pending_clarifications (
    session_id TEXT PRIMARY KEY,
    action_type TEXT NOT NULL,
    missing_fields TEXT NOT NULL DEFAULT '[]',
    partial_data TEXT NOT NULL DEFAULT '{}',
    prompt_text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SessionRecord(BaseModel):
    id: str
    client_type: str
    created_at: str


class ChatMessageRecord(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class PendingApprovalRecord(BaseModel):
    action_id: str
    session_id: str
    action_type: str
    target: str
    payload: dict[str, Any] = Field(default_factory=dict)
    risk_level: str
    prompt_text: str
    status: ApprovalStatus
    created_at: str
    updated_at: str


class PendingClarificationRecord(BaseModel):
    session_id: str
    action_type: str
    missing_fields: list[str] = Field(default_factory=list)
    partial_data: dict[str, Any] = Field(default_factory=dict)
    prompt_text: str
    created_at: str
    updated_at: str


async def _connect(db_path: str) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON;")
    return conn


async def create_session(
    db_path: str,
    session_id: str | None = None,
    client_type: str = "desktop",
) -> SessionRecord:
    """Create and persist a new chat session."""
    sid = session_id or uuid.uuid4().hex
    now = _utc_now_iso()
    conn = await _connect(db_path)
    try:
        await conn.execute(
            "INSERT OR IGNORE INTO sessions (id, client_type, created_at) VALUES (?, ?, ?)",
            (sid, client_type, now),
        )
        await conn.commit()
    finally:
        await conn.close()
    return SessionRecord(id=sid, client_type=client_type, created_at=now)


async def get_session(db_path: str, session_id: str) -> SessionRecord | None:
    """Fetch a session by ID."""
    conn = await _connect(db_path)
    try:
        async with conn.execute(
            "SELECT id, client_type, created_at FROM sessions WHERE id = ?",
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            return SessionRecord(
                id=row["id"],
                client_type=row["client_type"],
                created_at=row["created_at"],
            )
    finally:
        await conn.close()


async def add_chat_message(
    db_path: str,
    session_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> ChatMessageRecord:
    """Persist a chat message for a session (ensuring session exists)."""
    now = _utc_now_iso()
    meta_dict = metadata or {}
    meta_json = json.dumps(meta_dict)

    await create_session(db_path, session_id=session_id)

    conn = await _connect(db_path)
    try:
        cursor = await conn.execute(
            """
            INSERT INTO chat_messages (session_id, role, content, metadata, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, role, content, meta_json, now),
        )
        msg_id = cursor.lastrowid
        await conn.commit()
    finally:
        await conn.close()

    return ChatMessageRecord(
        id=int(msg_id or 0),
        session_id=session_id,
        role=role,
        content=content,
        metadata=meta_dict,
        created_at=now,
    )


async def get_chat_history(
    db_path: str,
    session_id: str,
    limit: int = 50,
) -> list[ChatMessageRecord]:
    """Return ordered chat messages for a session."""
    conn = await _connect(db_path)
    try:
        async with conn.execute(
            """
            SELECT id, session_id, role, content, metadata, created_at
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (session_id, limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [
                ChatMessageRecord(
                    id=row["id"],
                    session_id=row["session_id"],
                    role=row["role"],
                    content=row["content"],
                    metadata=json.loads(row["metadata"] or "{}"),
                    created_at=row["created_at"],
                )
                for row in rows
            ]
    finally:
        await conn.close()


async def create_pending_approval(
    db_path: str,
    session_id: str,
    action_type: str,
    target: str,
    payload: dict[str, Any],
    risk_level: str,
    prompt_text: str,
) -> PendingApprovalRecord:
    """Create a new PENDING approval record in SQLite."""
    action_id = uuid.uuid4().hex
    now = _utc_now_iso()
    payload_json = json.dumps(payload)

    await create_session(db_path, session_id=session_id)

    conn = await _connect(db_path)
    try:
        await conn.execute(
            """
            INSERT INTO pending_approvals (
                action_id, session_id, action_type, target, payload,
                risk_level, prompt_text, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                action_id,
                session_id,
                action_type,
                target,
                payload_json,
                risk_level,
                prompt_text,
                ApprovalStatus.PENDING.value,
                now,
                now,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()

    return PendingApprovalRecord(
        action_id=action_id,
        session_id=session_id,
        action_type=action_type,
        target=target,
        payload=payload,
        risk_level=risk_level,
        prompt_text=prompt_text,
        status=ApprovalStatus.PENDING,
        created_at=now,
        updated_at=now,
    )


def _row_to_approval(row: aiosqlite.Row) -> PendingApprovalRecord:
    return PendingApprovalRecord(
        action_id=row["action_id"],
        session_id=row["session_id"],
        action_type=row["action_type"],
        target=row["target"],
        payload=json.loads(row["payload"] or "{}"),
        risk_level=row["risk_level"],
        prompt_text=row["prompt_text"],
        status=ApprovalStatus(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


async def get_pending_approval(
    db_path: str,
    action_id: str,
) -> PendingApprovalRecord | None:
    """Fetch a pending approval record by action_id."""
    conn = await _connect(db_path)
    try:
        async with conn.execute(
            """
            SELECT action_id, session_id, action_type, target, payload,
                   risk_level, prompt_text, status, created_at, updated_at
            FROM pending_approvals
            WHERE action_id = ?
            """,
            (action_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return _row_to_approval(row) if row is not None else None
    finally:
        await conn.close()


async def get_latest_pending_approval(
    db_path: str,
    session_id: str,
) -> PendingApprovalRecord | None:
    """Fetch the most recent PENDING approval for a given session."""
    conn = await _connect(db_path)
    try:
        async with conn.execute(
            """
            SELECT action_id, session_id, action_type, target, payload,
                   risk_level, prompt_text, status, created_at, updated_at
            FROM pending_approvals
            WHERE session_id = ? AND status = ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (session_id, ApprovalStatus.PENDING.value),
        ) as cursor:
            row = await cursor.fetchone()
            return _row_to_approval(row) if row is not None else None
    finally:
        await conn.close()


async def update_approval_status(
    db_path: str,
    action_id: str,
    new_status: ApprovalStatus,
    session_id: str | None = None,
) -> PendingApprovalRecord:
    """Atomically transition PENDING -> APPROVED or REJECTED using compare-and-set."""
    if new_status not in (ApprovalStatus.APPROVED, ApprovalStatus.REJECTED):
        raise ValueError(f"Unsupported target approval status: '{new_status.value}'.")

    record = await get_pending_approval(db_path, action_id)
    if record is None:
        raise ValueError(f"Approval record '{action_id}' not found.")

    if session_id is not None and record.session_id != session_id:
        raise ValueError(
            f"Session mismatch: approval '{action_id}' belongs to a different session."
        )

    if record.status != ApprovalStatus.PENDING:
        raise ValueError(
            f"Invalid state transition: '{action_id}' is already '{record.status.value}'."
        )

    now = _utc_now_iso()
    conn = await _connect(db_path)
    try:
        cursor = await conn.execute(
            """
            UPDATE pending_approvals
            SET status = ?, updated_at = ?
            WHERE action_id = ? AND status = ?
            """,
            (new_status.value, now, action_id, ApprovalStatus.PENDING.value),
        )
        await conn.commit()
        if cursor.rowcount != 1:
            raise ValueError(
                f"Concurrent state transition conflict for approval '{action_id}'."
            )
    finally:
        await conn.close()

    return record.model_copy(update={"status": new_status, "updated_at": now})


async def mark_approval_execution_result(
    db_path: str,
    action_id: str,
    succeeded: bool,
) -> PendingApprovalRecord:
    """Atomically transition APPROVED -> EXECUTED or FAILED after bridge dispatch."""
    target_status = ApprovalStatus.EXECUTED if succeeded else ApprovalStatus.FAILED
    now = _utc_now_iso()
    conn = await _connect(db_path)
    try:
        cursor = await conn.execute(
            """
            UPDATE pending_approvals
            SET status = ?, updated_at = ?
            WHERE action_id = ? AND status = ?
            """,
            (target_status.value, now, action_id, ApprovalStatus.APPROVED.value),
        )
        await conn.commit()
        if cursor.rowcount != 1:
            raise ValueError(
                f"Cannot record execution result: '{action_id}' is not in APPROVED state."
            )
    finally:
        await conn.close()

    record = await get_pending_approval(db_path, action_id)
    assert record is not None
    return record


async def set_pending_clarification(
    db_path: str,
    session_id: str,
    action_type: str,
    missing_fields: list[str],
    partial_data: dict[str, Any],
    prompt_text: str,
) -> PendingClarificationRecord:
    """Persist or update mid-task clarification context for a session."""
    now = _utc_now_iso()
    await create_session(db_path, session_id=session_id)

    conn = await _connect(db_path)
    try:
        await conn.execute(
            """
            INSERT INTO pending_clarifications (
                session_id, action_type, missing_fields, partial_data,
                prompt_text, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                action_type = excluded.action_type,
                missing_fields = excluded.missing_fields,
                partial_data = excluded.partial_data,
                prompt_text = excluded.prompt_text,
                updated_at = excluded.updated_at
            """,
            (
                session_id,
                action_type,
                json.dumps(missing_fields),
                json.dumps(partial_data),
                prompt_text,
                now,
                now,
            ),
        )
        await conn.commit()
    finally:
        await conn.close()

    return PendingClarificationRecord(
        session_id=session_id,
        action_type=action_type,
        missing_fields=missing_fields,
        partial_data=partial_data,
        prompt_text=prompt_text,
        created_at=now,
        updated_at=now,
    )


async def get_pending_clarification(
    db_path: str,
    session_id: str,
) -> PendingClarificationRecord | None:
    """Fetch any active mid-task clarification for a session."""
    conn = await _connect(db_path)
    try:
        async with conn.execute(
            """
            SELECT session_id, action_type, missing_fields, partial_data,
                   prompt_text, created_at, updated_at
            FROM pending_clarifications
            WHERE session_id = ?
            """,
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            return PendingClarificationRecord(
                session_id=row["session_id"],
                action_type=row["action_type"],
                missing_fields=json.loads(row["missing_fields"] or "[]"),
                partial_data=json.loads(row["partial_data"] or "{}"),
                prompt_text=row["prompt_text"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
    finally:
        await conn.close()


async def clear_pending_clarification(db_path: str, session_id: str) -> None:
    """Delete any active mid-task clarification for a session."""
    conn = await _connect(db_path)
    try:
        await conn.execute(
            "DELETE FROM pending_clarifications WHERE session_id = ?",
            (session_id,),
        )
        await conn.commit()
    finally:
        await conn.close()
