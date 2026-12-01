import asyncio
import json
import os
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple

import aiosqlite

from .quiz import QUESTIONS, SCORED_QUESTION_INDEXES


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Одна SQLite connection с lock: удобно для небольшого polling-бота."""

    def __init__(self, path: str):
        self.path = path
        self.conn: Optional[aiosqlite.Connection] = None
        self.lock = asyncio.Lock()

    async def connect(self):
        folder = os.path.dirname(self.path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.execute("PRAGMA foreign_keys=ON")
        await self.conn.execute("PRAGMA busy_timeout=5000")
        await self._create_schema()

    async def close(self):
        if self.conn:
            await self.conn.close()
            self.conn = None

    async def _create_schema(self):
        assert self.conn is not None
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                last_name TEXT,
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS test_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL REFERENCES users(telegram_id),
                status TEXT NOT NULL CHECK(status IN ('active', 'completed', 'cancelled')),
                current_question INTEGER NOT NULL DEFAULT 0,
                score INTEGER NOT NULL DEFAULT 0,
                answers_json TEXT NOT NULL DEFAULT '{}',
                trading_experience TEXT,
                grisha_training INTEGER,
                capital TEXT,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user_status
            ON test_sessions(telegram_id, status);

            CREATE TABLE IF NOT EXISTS answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES test_sessions(id) ON DELETE CASCADE,
                telegram_id INTEGER NOT NULL REFERENCES users(telegram_id),
                question_number INTEGER NOT NULL,
                answer_number INTEGER NOT NULL,
                answer_text TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, question_number)
            );

            CREATE TABLE IF NOT EXISTS test_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL UNIQUE REFERENCES test_sessions(id),
                telegram_id INTEGER NOT NULL REFERENCES users(telegram_id),
                score INTEGER NOT NULL,
                trader_level TEXT NOT NULL,
                product_code TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_results_user
            ON test_results(telegram_id, created_at);
            """
        )
        await self.conn.commit()

    async def register_user(self, user):
        assert self.conn is not None
        now = utc_now()
        async with self.lock:
            await self.conn.execute(
                """
                INSERT INTO users
                    (telegram_id, username, first_name, last_name, first_seen_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(telegram_id) DO UPDATE SET
                    username=excluded.username,
                    first_name=excluded.first_name,
                    last_name=excluded.last_name,
                    last_seen_at=excluded.last_seen_at
                """,
                (
                    user.id, user.username, user.first_name, user.last_name, now, now
                ),
            )
            await self.conn.commit()

    async def get_active_session(self, telegram_id: int):
        assert self.conn is not None
        async with self.lock:
            cursor = await self.conn.execute(
                """
                SELECT * FROM test_sessions
                WHERE telegram_id=? AND status='active'
                ORDER BY id DESC LIMIT 1
                """,
                (telegram_id,),
            )
            row = await cursor.fetchone()
            await cursor.close()
            return dict(row) if row else None

    async def start_session(self, telegram_id: int) -> int:
        assert self.conn is not None
        now = utc_now()
        async with self.lock:
            await self.conn.execute(
                "UPDATE test_sessions SET status='cancelled', updated_at=? "
                "WHERE telegram_id=? AND status='active'",
                (now, telegram_id),
            )
            cursor = await self.conn.execute(
                """
                INSERT INTO test_sessions
                    (telegram_id, status, current_question, score, answers_json,
                     started_at, updated_at)
                VALUES (?, 'active', 0, 0, '{}', ?, ?)
                """,
                (telegram_id, now, now),
            )
            session_id = cursor.lastrowid
            await cursor.close()
            await self.conn.commit()
            return int(session_id)

    async def cancel_active_session(self, telegram_id: int):
        assert self.conn is not None
        async with self.lock:
            await self.conn.execute(
                "UPDATE test_sessions SET status='cancelled', updated_at=? "
                "WHERE telegram_id=? AND status='active'",
                (utc_now(), telegram_id),
            )
            await self.conn.commit()

    async def record_answer(
        self,
        telegram_id: int,
        session_id: int,
        question_index: int,
        answer_index: int,
    ) -> Tuple[bool, Optional[Dict]]:
        """Атомарно сохраняет ответ, начисляет баллы и передвигает сессию."""
        assert self.conn is not None
        async with self.lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.conn.execute(
                    "SELECT * FROM test_sessions WHERE id=? AND telegram_id=?",
                    (session_id, telegram_id),
                )
                row = await cursor.fetchone()
                await cursor.close()

                if not row or row["status"] != "active":
                    await self.conn.rollback()
                    return False, None
                if int(row["current_question"]) != question_index:
                    await self.conn.rollback()
                    return False, dict(row)

                answer_text = QUESTIONS[question_index]["answers"][answer_index]
                points = answer_index + 1 if question_index in SCORED_QUESTION_INDEXES else 0
                new_score = int(row["score"]) + points
                answers = json.loads(row["answers_json"] or "{}")
                answers[str(question_index + 1)] = {
                    "choice": answer_index + 1,
                    "text": answer_text,
                    "points": points,
                }

                experience = row["trading_experience"]
                trained = row["grisha_training"]
                capital = row["capital"]

                if question_index == 1:
                    experience = "NO_REAL_TRADE" if answer_index == 0 else "REAL_TRADE"
                elif question_index == 5:
                    trained = 1 if answer_index in (1, 2) else 0
                elif question_index == 6:
                    capital = {
                        0: "UNDER_1000",
                        1: "1000_5000",
                        2: "OVER_5000",
                    }[answer_index]

                next_question = question_index + 1
                now = utc_now()
                await self.conn.execute(
                    """
                    INSERT INTO answers
                        (session_id, telegram_id, question_number, answer_number,
                         answer_text, points, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, telegram_id, question_index + 1,
                        answer_index + 1, answer_text, points, now
                    ),
                )
                await self.conn.execute(
                    """
                    UPDATE test_sessions
                    SET current_question=?, score=?, answers_json=?,
                        trading_experience=?, grisha_training=?, capital=?, updated_at=?
                    WHERE id=?
                    """,
                    (
                        next_question, new_score, json.dumps(answers, ensure_ascii=False),
                        experience, trained, capital, now, session_id
                    ),
                )
                await self.conn.commit()
                return True, {
                    "id": session_id,
                    "current_question": next_question,
                    "score": new_score,
                    "answers": answers,
                    "trading_experience": experience,
                    "grisha_training": trained,
                    "capital": capital,
                }
            except Exception:
                await self.conn.rollback()
                raise

    async def complete_session(
        self,
        telegram_id: int,
        session_id: int,
        trader_level: str,
        product_code: str,
    ):
        assert self.conn is not None
        now = utc_now()
        async with self.lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                cursor = await self.conn.execute(
                    "SELECT * FROM test_sessions WHERE id=? AND telegram_id=?",
                    (session_id, telegram_id),
                )
                row = await cursor.fetchone()
                await cursor.close()
                if not row or row["status"] != "active":
                    await self.conn.rollback()
                    return None

                await self.conn.execute(
                    """
                    UPDATE test_sessions
                    SET status='completed', completed_at=?, updated_at=?
                    WHERE id=?
                    """,
                    (now, now, session_id),
                )
                await self.conn.execute(
                    """
                    INSERT INTO test_results
                        (session_id, telegram_id, score, trader_level,
                         product_code, answers_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, telegram_id, row["score"], trader_level,
                        product_code, row["answers_json"], now
                    ),
                )
                await self.conn.commit()
                return dict(row)
            except Exception:
                await self.conn.rollback()
                raise

    async def get_result_history(self, telegram_id: int, limit: int = 5):
        assert self.conn is not None
        async with self.lock:
            cursor = await self.conn.execute(
                """
                SELECT score, trader_level, product_code, created_at
                FROM test_results
                WHERE telegram_id=?
                ORDER BY id DESC LIMIT ?
                """,
                (telegram_id, limit),
            )
            rows = await cursor.fetchall()
            await cursor.close()
            return [dict(r) for r in rows]
