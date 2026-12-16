"""Async SQLite database initialization and health checks using aiosqlite."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

import aiosqlite

from app.models import (
    CHAT_MESSAGES_TABLE_SQL,
    PENDING_APPROVALS_TABLE_SQL,
    PENDING_CLARIFICATIONS_TABLE_SQL,
    SESSIONS_TABLE_SQL,
)


@asynccontextmanager
async def get_connection(db_path: str) -> AsyncIterator[aiosqlite.Connection]:
    """Yield an async SQLite connection with row_factory and foreign keys enabled."""
    conn = await aiosqlite.connect(db_path)
    conn.row_factory = aiosqlite.Row
    try:
        await conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
    finally:
        await conn.close()


async def init_db(db_path: str) -> None:
    """Create required SQLite tables if they do not already exist."""
    async with get_connection(db_path) as conn:
        await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.execute(SESSIONS_TABLE_SQL)
        await conn.execute(CHAT_MESSAGES_TABLE_SQL)
        await conn.execute(PENDING_APPROVALS_TABLE_SQL)
        await conn.execute(PENDING_CLARIFICATIONS_TABLE_SQL)
        await conn.commit()


async def check_db_health(db_path: str) -> bool:
    """Verify SQLite connectivity by executing a lightweight query."""
    try:
        async with get_connection(db_path) as conn:
            async with conn.execute("SELECT 1;") as cursor:
                row = await cursor.fetchone()
                return row is not None and row[0] == 1
    except Exception:
        return False
