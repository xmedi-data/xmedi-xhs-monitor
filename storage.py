#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQLite 归档存储：去重 + 笔记存档。零配置，单文件数据库。"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_key TEXT NOT NULL,          -- 监控配置里的用户标识（user_id 或 share_url）
    note_id TEXT NOT NULL,           -- 笔记唯一键：note_id（24 位十六进制字符串）
    title TEXT,
    note_json TEXT,                  -- users/notes 中该笔记的原始返回
    detail_json TEXT,                -- xhs.notes.detail 原始返回；NULL 且 want_detail=1 表示待补查
    want_detail INTEGER NOT NULL DEFAULT 0,  -- 入库时是否开启了 fetch_detail（区分「不需要」与「补查失败」）
    first_seen_at INTEGER NOT NULL,  -- 首次发现时间戳
    notified INTEGER NOT NULL DEFAULT 0,  -- 通知流程已执行（不代表送达，notify 失败不重发）
    UNIQUE(user_key, note_id)
);
CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_key, first_seen_at);
"""


class Storage:
    def __init__(self, db_path: str | Path = "monitor.db") -> None:
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        # 旧库（无 want_detail 列）原地升级
        cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(notes)").fetchall()}
        if "want_detail" not in cols:
            self._conn.execute("ALTER TABLE notes ADD COLUMN want_detail INTEGER NOT NULL DEFAULT 0")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def note_key(item: dict) -> str:
        """笔记唯一键：note_id，24 位十六进制字符串，全程按字符串处理。
        接口里的 id 是旧名字段，官方已标记 2027-01-31 起不再交付，
        这里优先读 note_id，id 仅作旧数据的兜底。"""
        return str(item.get("note_id") or item.get("id") or "")

    def seen_keys(self, user_key: str) -> set[str]:
        rows = self._conn.execute(
            "SELECT note_id FROM notes WHERE user_key = ?", (user_key,)
        ).fetchall()
        return {r["note_id"] for r in rows}

    def insert_note(
        self,
        user_key: str,
        item: dict,
        detail: dict | None = None,
        want_detail: bool = False,
    ) -> bool:
        """归档新笔记。已存在返回 False。
        want_detail 记录入库时是否开启了 fetch_detail，为后续补查失败数据提供依据。"""
        import json

        key = self.note_key(item)
        if not key:
            return False
        try:
            self._conn.execute(
                """INSERT INTO notes
                   (user_key, note_id, title, note_json, detail_json, want_detail, first_seen_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    user_key,
                    key,
                    item.get("title") or "",
                    json.dumps(item, ensure_ascii=False),
                    json.dumps(detail, ensure_ascii=False) if detail else None,
                    1 if want_detail else 0,
                    int(time.time()),
                ),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def pending_details(self, user_key: str, limit: int = 30) -> list[str]:
        """该用户下「开了详情但没拿到」的笔记 note_id 列表，用于下一轮补查。"""
        rows = self._conn.execute(
            """SELECT note_id FROM notes
               WHERE user_key = ? AND want_detail = 1 AND detail_json IS NULL
               ORDER BY first_seen_at LIMIT ?""",
            (user_key, limit),
        ).fetchall()
        return [r["note_id"] for r in rows]

    def update_detail(self, user_key: str, note_id: str, detail: dict) -> bool:
        """补写笔记详情（含互动数）。返回是否命中已归档的笔记。"""
        import json

        cur = self._conn.execute(
            "UPDATE notes SET detail_json = ? WHERE user_key = ? AND note_id = ?",
            (json.dumps(detail, ensure_ascii=False), user_key, note_id),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def mark_notified(self, user_key: str, note_id: str) -> None:
        self._conn.execute(
            "UPDATE notes SET notified = 1 WHERE user_key = ? AND note_id = ?",
            (user_key, note_id),
        )
        self._conn.commit()

    def stats(self) -> dict:
        row = self._conn.execute(
            "SELECT COUNT(*) AS total, COUNT(DISTINCT user_key) AS users FROM notes"
        ).fetchone()
        return {"total_notes": row["total"], "users": row["users"]}
