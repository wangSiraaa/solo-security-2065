"""可重放的词表来源审查。

把四路事实重新拉取对账：
1. 模拟白名单短语（已登记稿 + 授权/撤出事件）
2. 实际统计选入的片段（fragment 台账与每个词表条目）
3. 存储编码（磁盘上的词表文件 sha256、练习包大小）
4. 撤出指令（退役厅清单）
输出每个合同下哪些词条仍可用、哪些被剔除及原因，结果落库可重放。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3

from .registry import fragment_eligibility, hall_is_retired, latest_permission
from .wordlist import wordlist_path


def audit_contract(db: sqlite3.Connection, artifacts_dir: str, contract_id: str) -> dict:
    withdrawals = [dict(r) for r in db.execute(
        "SELECT hall_id, reason, issued_day FROM withdrawal_order ORDER BY seq"
    ).fetchall()]
    retired_halls = [r["id"] for r in db.execute(
        "SELECT id FROM hall WHERE retired=1").fetchall()]

    # 第 1 路：模拟白名单短语（登记稿 + 该合同的最新授权态）
    whitelist = []
    for ms in db.execute("SELECT * FROM manuscript ORDER BY id").fetchall():
        whitelist.append({
            "manuscript_id": ms["id"],
            "hall_id": ms["hall_id"],
            "hall_retired": hall_is_retired(db, ms["hall_id"]),
            "is_public_template": bool(ms["is_public_template"]),
            "permission": latest_permission(db, ms["id"], contract_id),
        })

    # 第 2/4 路：片段台账对该合同重放合法性
    fragment_reports = []
    for frag in db.execute("SELECT id, text FROM fragment ORDER BY id").fetchall():
        fragment_reports.append(fragment_eligibility(db, frag["id"], contract_id))

    # 第 3 路：每个已冻结词表磁盘对账 + 条目合法性（含历史词表，旧词表在新
    # 合同视角下会被重放出非法条目，而不是被悄悄忽略）
    wordlist_reports = []
    for wl in db.execute(
        "SELECT * FROM wordlist ORDER BY id",
    ).fetchall():
        path = wordlist_path(artifacts_dir, wl["id"])
        with open(path, "rb") as fh:
            disk_bytes = fh.read()
        disk_sha = hashlib.sha256(disk_bytes).hexdigest()
        entries = db.execute(
            "SELECT token_id, text FROM wordlist_entry WHERE wordlist_id=? ORDER BY token_id",
            (wl["id"],)).fetchall()
        entry_checks = []
        for entry in entries:
            frag = db.execute("SELECT id FROM fragment WHERE text=?",
                              (entry["text"],)).fetchone()
            verdict = fragment_eligibility(db, frag["id"], contract_id)
            entry_checks.append({
                "token_id": entry["token_id"],
                "text": entry["text"],
                "allowed_now": verdict["allowed"],
                "reasons": sorted({s["reason"] for s in verdict["sources"]}),
            })
        illegal_entries = [e for e in entry_checks if not e["allowed_now"]]
        wordlist_reports.append({
            "wordlist_id": wl["id"],
            "kind": wl["kind"],
            "schema_version": wl["schema_version"],
            "disk_sha256_matches": disk_sha == wl["dict_sha256"],
            "dict_size_on_disk": os.path.getsize(path),
            "entry_count": len(entries),
            "illegal_entries": illegal_entries,
            "clean": not illegal_entries and disk_sha == wl["dict_sha256"],
        })

    # 练习包实际编码后大小对账
    package_reports = [dict(r) for r in db.execute(
        "SELECT id, wordlist_id, payload_size, total_offline_size, payload_sha256"
        " FROM package WHERE contract_id=? ORDER BY id", (contract_id,)).fetchall()]

    allowed = [f["text"] for f in fragment_reports if f["allowed"]]
    blocked = [{"text": f["text"], "reasons": sorted({s["reason"] for s in f["sources"]})}
               for f in fragment_reports if not f["allowed"]]
    clean = all(w["clean"] for w in wordlist_reports)
    return {
        "contract_id": contract_id,
        "retired_halls": retired_halls,
        "withdrawal_orders": withdrawals,
        "whitelist_manuscripts": whitelist,
        "fragments_allowed": allowed,
        "fragments_blocked": blocked,
        "wordlists": wordlist_reports,
        "packages": package_reports,
        "all_wordlists_clean": clean,
    }


def save_run(db: sqlite3.Connection, run_id: str, day: str, report: dict) -> None:
    db.execute("INSERT INTO audit_run(run_id, day, report_json) VALUES (?,?,?)",
               (run_id, day, json.dumps(report, ensure_ascii=False, sort_keys=True)))
