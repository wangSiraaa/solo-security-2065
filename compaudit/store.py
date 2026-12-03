"""SQLite 台账。沿用 retention.py 的风格：事件表 append-only，用触发器禁止改删。"""
from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS hall (
    id TEXT PRIMARY KEY,
    retired INTEGER NOT NULL DEFAULT 0
);
-- 撤出指令（“清退”）：append-only，同一厅多条指令按序号生效
CREATE TABLE IF NOT EXISTS withdrawal_order (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    hall_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    issued_day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS manuscript (
    id TEXT PRIMARY KEY,
    hall_id TEXT NOT NULL,
    content TEXT NOT NULL,
    is_public_template INTEGER NOT NULL DEFAULT 0,
    registered_day TEXT NOT NULL
);
-- 授权事件：append-only。permit=1 授权，permit=0 撤回该合同的留用许可
CREATE TABLE IF NOT EXISTS permission_event (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    manuscript_id TEXT NOT NULL,
    contract_id TEXT NOT NULL,
    permit INTEGER NOT NULL,
    day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contract (
    id TEXT PRIMARY KEY,
    offline_required INTEGER NOT NULL DEFAULT 0,
    offline_capacity_bytes INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reader (
    id TEXT PRIMARY KEY,
    max_schema_version INTEGER NOT NULL,
    available INTEGER NOT NULL DEFAULT 1
);
-- 片段台账：片段文字全局唯一
CREATE TABLE IF NOT EXISTS fragment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL UNIQUE
);
-- 片段来源：某片段由某厅的某稿提供过多少次（独立提交 = 一行 manuscript 来源）
CREATE TABLE IF NOT EXISTS fragment_source (
    fragment_id INTEGER NOT NULL REFERENCES fragment(id),
    manuscript_id TEXT NOT NULL,
    hall_id TEXT NOT NULL,
    occurrences INTEGER NOT NULL,
    PRIMARY KEY (fragment_id, manuscript_id)
);
-- 词表（冻结后不可变）
CREATE TABLE IF NOT EXISTS wordlist (
    id TEXT PRIMARY KEY,
    schema_version INTEGER NOT NULL,
    kind TEXT NOT NULL,              -- resident | contract
    contract_id TEXT,
    frozen_day TEXT NOT NULL,
    dict_sha256 TEXT NOT NULL,
    dict_size INTEGER NOT NULL,
    training_slot_used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS wordlist_entry (
    wordlist_id TEXT NOT NULL REFERENCES wordlist(id),
    token_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (wordlist_id, token_id)
);
CREATE TABLE IF NOT EXISTS package (
    id TEXT PRIMARY KEY,
    wordlist_id TEXT NOT NULL REFERENCES wordlist(id),
    contract_id TEXT NOT NULL,
    manuscript_id TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    payload_size INTEGER NOT NULL,
    total_offline_size INTEGER NOT NULL,  -- payload + 随包绑定词表
    built_day TEXT NOT NULL
);
-- 交割记录（通过单）。kind=pass 销售承诺；kind=exercise_book 练习本交付
CREATE TABLE IF NOT EXISTS delivery (
    id TEXT PRIMARY KEY,
    contract_id TEXT NOT NULL,
    reader_id TEXT NOT NULL,
    package_id TEXT NOT NULL REFERENCES package(id),
    kind TEXT NOT NULL,
    status TEXT NOT NULL,             -- delivered | denied
    detail TEXT NOT NULL,
    day TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_run (
    run_id TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    report_json TEXT NOT NULL
);
-- 重建培训工位占用（每词表构建一次进出，保留历史；活动占用以 released_day IS NULL 判断）
CREATE TABLE IF NOT EXISTS training_job (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    wordlist_id TEXT NOT NULL,
    started_day TEXT NOT NULL,
    released_day TEXT
);
CREATE TRIGGER IF NOT EXISTS withdrawal_no_update BEFORE UPDATE ON withdrawal_order
    BEGIN SELECT RAISE(ABORT, 'withdrawal orders are append-only'); END;
CREATE TRIGGER IF NOT EXISTS withdrawal_no_delete BEFORE DELETE ON withdrawal_order
    BEGIN SELECT RAISE(ABORT, 'withdrawal orders are append-only'); END;
CREATE TRIGGER IF NOT EXISTS permission_no_update BEFORE UPDATE ON permission_event
    BEGIN SELECT RAISE(ABORT, 'permission events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS permission_no_delete BEFORE DELETE ON permission_event
    BEGIN SELECT RAISE(ABORT, 'permission events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS fragment_source_no_update BEFORE UPDATE ON fragment_source
    BEGIN SELECT RAISE(ABORT, 'fragment provenance is append-only'); END;
CREATE TRIGGER IF NOT EXISTS fragment_source_no_delete BEFORE DELETE ON fragment_source
    BEGIN SELECT RAISE(ABORT, 'fragment provenance is append-only'); END;
"""


def open_store(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db
