"""词表构建：合法样本 -> 片段台账 -> 合法性过滤 -> 冻结词表文件（随批绑定）。"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3

from . import CONTRACT_SCHEMA_VERSION, RESIDENT_SCHEMA_VERSION, FIRST_TOKEN_ID
from .extractor import corpus_counts
from .registry import (eligible_manuscripts, fragment_eligibility,
                       record_fragment_provenance, start_training, release_training)


def wordlist_path(artifacts_dir: str, wordlist_id: str) -> str:
    return os.path.join(artifacts_dir, wordlist_id + ".wordlist.json")


def write_wordlist_file(path: str, wordlist_id: str, schema_version: int,
                        kind: str, contract_id, day: str, entries: list[dict]) -> None:
    payload = {
        "wordlist_id": wordlist_id,
        "schema_version": schema_version,
        "kind": kind,
        "contract_id": contract_id,
        "frozen_day": day,
        "entries": entries,  # [{"token_id": 256, "text": "..."}, ...]
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=True)


def load_wordlist_file(path: str) -> dict:
    """交割与测试时从文件实际读取词表，而不是信任内存对象。"""
    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    if "entries" not in payload or not isinstance(payload["entries"], list):
        raise ValueError("corrupt wordlist file")
    return payload


def _persist(db: sqlite3.Connection, wordlist_id: str, schema_version: int, kind: str,
             contract_id, day: str, entries: list[dict], dict_sha256: str,
             dict_size: int, training_used: bool) -> None:
    db.execute(
        "INSERT INTO wordlist(id, schema_version, kind, contract_id, frozen_day,"
        " dict_sha256, dict_size, training_slot_used) VALUES (?,?,?,?,?,?,?,?)",
        (wordlist_id, schema_version, kind, contract_id, day,
         dict_sha256, dict_size, 1 if training_used else 0),
    )
    db.executemany(
        "INSERT INTO wordlist_entry(wordlist_id, token_id, text) VALUES (?,?,?)",
        [(wordlist_id, e["token_id"], e["text"]) for e in entries],
    )


def build_contract_wordlist(db: sqlite3.Connection, artifacts_dir: str, wordlist_id: str,
                            contract_id: str, day: str, max_entries: int = 4096) -> dict:
    """每合同词表：只取当期合法样本，冻结后随本批绑定。重建需占用培训工位。"""
    start_training(db, wordlist_id, day)
    try:
        manuscripts = eligible_manuscripts(db, contract_id)
        counts, per_ms = corpus_counts(manuscripts)
        for ms in manuscripts:
            record_fragment_provenance(db, ms["id"], ms["hall_id"], per_ms[ms["id"]])

        # 候选按总频次降序、文字排序保证可重放确定性
        candidates = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max_entries]
        entries, rejected = [], []
        token_id = FIRST_TOKEN_ID
        for text, _count in candidates:
            fragment_id = db.execute(
                "SELECT id FROM fragment WHERE text=?", (text,)
            ).fetchone()[0]
            verdict = fragment_eligibility(db, fragment_id, contract_id)
            if verdict["allowed"]:
                entries.append({"token_id": token_id, "text": text})
                token_id += 1
            else:
                rejected.append(verdict)

        path = wordlist_path(artifacts_dir, wordlist_id)
        write_wordlist_file(path, wordlist_id, CONTRACT_SCHEMA_VERSION, "contract",
                            contract_id, day, entries)
        # 回读文件并对磁盘原始字节取摘要，保证审查时可逐字节对账
        load_wordlist_file(path)
        with open(path, "rb") as fh:
            disk_bytes = fh.read()
        dict_sha256, dict_size = (hashlib.sha256(disk_bytes).hexdigest(),
                                  os.path.getsize(path))
        _persist(db, wordlist_id, CONTRACT_SCHEMA_VERSION, "contract", contract_id, day,
                 entries, dict_sha256, dict_size, training_used=True)
        return {
            "wordlist_id": wordlist_id,
            "schema_version": CONTRACT_SCHEMA_VERSION,
            "kind": "contract",
            "path": path,
            "entries": entries,
            "rejected": rejected,
            "sample_count": len(manuscripts),
            "dict_sha256": dict_sha256,
            "dict_size": dict_size,
        }
    finally:
        release_training(db, wordlist_id, day)


def build_resident_wordlist(db: sqlite3.Connection, artifacts_dir: str, wordlist_id: str,
                            day: str, max_entries: int = 4096) -> dict:
    """开馆前常驻词表：只取公开模板（is_public_template=1），保守且全期沿用。"""
    rows = db.execute(
        "SELECT * FROM manuscript WHERE is_public_template=1"
    ).fetchall()
    counts, per_ms = corpus_counts(rows)
    for ms in rows:
        record_fragment_provenance(db, ms["id"], ms["hall_id"], per_ms[ms["id"]])
    candidates = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:max_entries]
    entries = [{"token_id": FIRST_TOKEN_ID + i, "text": text}
               for i, (text, _) in enumerate(candidates)]
    path = wordlist_path(artifacts_dir, wordlist_id)
    write_wordlist_file(path, wordlist_id, RESIDENT_SCHEMA_VERSION, "resident", None,
                        day, entries)
    load_wordlist_file(path)
    with open(path, "rb") as fh:
        disk_bytes = fh.read()
    dict_sha256, dict_size = (hashlib.sha256(disk_bytes).hexdigest(),
                              os.path.getsize(path))
    _persist(db, wordlist_id, RESIDENT_SCHEMA_VERSION, "resident", None, day, entries,
             dict_sha256, dict_size, training_used=False)
    return {
        "wordlist_id": wordlist_id,
        "schema_version": RESIDENT_SCHEMA_VERSION,
        "kind": "resident",
        "path": path,
        "entries": entries,
        "rejected": [],
        "sample_count": len(rows),
        "dict_sha256": dict_sha256,
        "dict_size": dict_size,
    }
