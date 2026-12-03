"""领域登记与合法性判定。所有事实写 append-only 事件，判定从事件重放得到。"""
from __future__ import annotations

import sqlite3
from collections import Counter


class BusyTrainingStation(Exception):
    """重建词表需要培训工位，而工位正被占用。"""


def register_hall(db: sqlite3.Connection, hall_id: str) -> None:
    db.execute("INSERT OR IGNORE INTO hall(id, retired) VALUES (?, 0)", (hall_id,))


def retire_hall(db: sqlite3.Connection, hall_id: str, reason: str, day: str) -> None:
    """清退一个厅：登记撤出指令并置退役标志。"""
    register_hall(db, hall_id)
    db.execute("INSERT INTO withdrawal_order(hall_id, reason, issued_day) VALUES (?,?,?)",
               (hall_id, reason, day))
    db.execute("UPDATE hall SET retired=1 WHERE id=?", (hall_id,))


def register_manuscript(db: sqlite3.Connection, manuscript_id: str, hall_id: str,
                        content: str, day: str, is_public_template: bool = False) -> None:
    register_hall(db, hall_id)
    db.execute(
        "INSERT INTO manuscript(id, hall_id, content, is_public_template, registered_day)"
        " VALUES (?,?,?,?,?)",
        (manuscript_id, hall_id, content, 1 if is_public_template else 0, day),
    )


def record_permission(db: sqlite3.Connection, manuscript_id: str, contract_id: str,
                      permit: bool, day: str) -> None:
    db.execute(
        "INSERT INTO permission_event(manuscript_id, contract_id, permit, day) VALUES (?,?,?,?)",
        (manuscript_id, contract_id, 1 if permit else 0, day),
    )


def register_contract(db: sqlite3.Connection, contract_id: str, offline_required: bool,
                      offline_capacity_bytes: int) -> None:
    db.execute(
        "INSERT INTO contract(id, offline_required, offline_capacity_bytes) VALUES (?,?,?)",
        (contract_id, 1 if offline_required else 0, offline_capacity_bytes),
    )


def register_reader(db: sqlite3.Connection, reader_id: str, max_schema_version: int,
                    available: bool = True) -> None:
    db.execute(
        "INSERT INTO reader(id, max_schema_version, available) VALUES (?,?,?)",
        (reader_id, max_schema_version, 1 if available else 0),
    )


# ---------------------------------------------------------------- 来源台账

def record_fragment_provenance(db: sqlite3.Connection, manuscript_id: str, hall_id: str,
                               counts: Counter) -> None:
    """把一次构建器提取的短词统计写入来源台账（append-only，重复构建幂等）。"""
    for text, occurrences in sorted(counts.items()):
        db.execute("INSERT OR IGNORE INTO fragment(text) VALUES (?)", (text,))
        fragment_id = db.execute("SELECT id FROM fragment WHERE text=?", (text,)).fetchone()[0]
        # 同一稿可能参与多期/多合同的词表构建；首次登记即固定来源事实
        db.execute(
            "INSERT OR IGNORE INTO fragment_source(fragment_id, manuscript_id, hall_id,"
            " occurrences) VALUES (?,?,?,?)",
            (fragment_id, manuscript_id, hall_id, occurrences),
        )


# ---------------------------------------------------------------- 合法性判定

def hall_is_retired(db: sqlite3.Connection, hall_id: str) -> bool:
    row = db.execute("SELECT retired FROM hall WHERE id=?", (hall_id,)).fetchone()
    return row is not None and bool(row[0])


def latest_permission(db: sqlite3.Connection, manuscript_id: str, contract_id: str):
    """返回该稿对该合同的最新授权决定（True/False），从未授权返回 None。"""
    row = db.execute(
        "SELECT permit FROM permission_event WHERE manuscript_id=? AND contract_id=?"
        " ORDER BY seq DESC LIMIT 1",
        (manuscript_id, contract_id),
    ).fetchone()
    return None if row is None else bool(row[0])


def eligible_manuscripts(db: sqlite3.Connection, contract_id: str):
    """当期合法样本：厅未退役，且该合同最新授权为允许。"""
    rows = db.execute(
        "SELECT m.* FROM manuscript m JOIN hall h ON h.id=m.hall_id WHERE h.retired=0",
    ).fetchall()
    out = []
    for row in rows:
        if latest_permission(db, row["id"], contract_id) is True:
            out.append(row)
    return out


def fragment_eligibility(db: sqlite3.Connection, fragment_id: int, contract_id: str) -> dict:
    """核一条片段对某合同是否还可用，并给出每个来源的判定理由（可重放审查的核心）。"""
    text = db.execute("SELECT text FROM fragment WHERE id=?", (fragment_id,)).fetchone()[0]
    sources = db.execute(
        "SELECT manuscript_id, hall_id, occurrences FROM fragment_source"
        " WHERE fragment_id=? ORDER BY manuscript_id",
        (fragment_id,),
    ).fetchall()
    source_reports = []
    valid = 0
    for src in sources:
        retired = hall_is_retired(db, src["hall_id"])
        permit = latest_permission(db, src["manuscript_id"], contract_id)
        if retired:
            reason = "hall_retired"
        elif permit is None:
            reason = "never_licensed_for_contract"
        elif permit is False:
            reason = "license_revoked_for_contract"
        else:
            reason = "licensed"
            valid += 1
        source_reports.append({
            "manuscript_id": src["manuscript_id"],
            "hall_id": src["hall_id"],
            "occurrences": src["occurrences"],
            "retired": retired,
            "permission": permit,
            "reason": reason,
        })
    return {
        "fragment_id": fragment_id,
        "text": text,
        "allowed": valid > 0,
        "independent_valid_sources": valid,
        "sources": source_reports,
    }


# ---------------------------------------------------------------- 培训工位

def start_training(db: sqlite3.Connection, wordlist_id: str, day: str) -> None:
    active = db.execute(
        "SELECT 1 FROM training_job WHERE released_day IS NULL LIMIT 1"
    ).fetchone()
    if active is not None:
        raise BusyTrainingStation("training station occupied; rebuild must be serialized")
    db.execute(
        "INSERT INTO training_job(wordlist_id, started_day) VALUES (?,?)",
        (wordlist_id, day),
    )


def release_training(db: sqlite3.Connection, wordlist_id: str, day: str) -> None:
    db.execute(
        "UPDATE training_job SET released_day=? WHERE wordlist_id=? AND released_day IS NULL",
        (day, wordlist_id),
    )
