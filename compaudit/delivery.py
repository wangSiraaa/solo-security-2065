"""领书台：词表版本 + 当班可读机 + 离线要求，决定能否交割并真正打出练习包。"""
from __future__ import annotations

import os
import sqlite3

from .codec import pack, package_path, unpack
from .wordlist import load_wordlist_file, wordlist_path


class DeliveryRejected(Exception):
    """不可售 / 不可交割：拒绝并记录原因，绝不暗换读机或词表。"""


def build_package(db: sqlite3.Connection, artifacts_dir: str, package_id: str,
                  wordlist_id: str, contract_id: str, manuscript_id: str,
                  day: str) -> dict:
    wl_row = db.execute("SELECT * FROM wordlist WHERE id=?", (wordlist_id,)).fetchone()
    if wl_row is None:
        raise DeliveryRejected(f"unknown wordlist {wordlist_id}")
    if wl_row["kind"] == "contract" and wl_row["contract_id"] != contract_id:
        raise DeliveryRejected(
            "batch-bound wordlist belongs to another contract; rebuilding requires the"
            " training station")
    ms = db.execute("SELECT content FROM manuscript WHERE id=?",
                    (manuscript_id,)).fetchone()
    if ms is None:
        raise DeliveryRejected(f"unknown manuscript {manuscript_id}")

    wordlist = load_wordlist_file(wordlist_path(artifacts_dir, wordlist_id))
    blob, meta = pack(ms["content"], wordlist, package_id, contract_id, manuscript_id)
    path = package_path(artifacts_dir, package_id)
    with open(path, "wb") as fh:
        fh.write(blob)

    import hashlib
    payload_sha256 = hashlib.sha256(blob).hexdigest()
    total_offline = os.path.getsize(path) + os.path.getsize(
        wordlist_path(artifacts_dir, wordlist_id))
    db.execute(
        "INSERT INTO package(id, wordlist_id, contract_id, manuscript_id, payload_sha256,"
        " payload_size, total_offline_size, built_day) VALUES (?,?,?,?,?,?,?,?)",
        (package_id, wordlist_id, contract_id, manuscript_id, payload_sha256,
         os.path.getsize(path), total_offline, day),
    )
    # 立刻回读验证：可恢复到实际原句
    with open(path, "rb") as fh:
        restored, _ = unpack(fh.read(), load_wordlist_file(
            wordlist_path(artifacts_dir, wordlist_id)))
    assert restored == ms["content"], "round-trip decode failed"
    return {"package_id": package_id, "path": path, "meta": meta,
            "payload_size": os.path.getsize(path),
            "total_offline_size": total_offline}


def deliver(db: sqlite3.Connection, artifacts_dir: str, delivery_id: str, contract_id: str,
            reader_id: str, package_id: str, kind: str, day: str) -> dict:
    """kind=pass：可售承诺（每合同绑定词表）；kind=exercise_book：练习本交付。

    只选一种可售承诺（pass）。常驻模板词表路线不具承诺资格，只作为对照记录。
    """
    if kind not in ("pass", "exercise_book"):
        raise DeliveryRejected("unknown delivery kind")
    contract = db.execute("SELECT * FROM contract WHERE id=?",
                          (contract_id,)).fetchone()
    reader = db.execute("SELECT * FROM reader WHERE id=?", (reader_id,)).fetchone()
    package = db.execute("SELECT * FROM package WHERE id=?",
                         (package_id,)).fetchone()
    if contract is None or reader is None or package is None:
        raise DeliveryRejected("unknown contract/reader/package")
    if not reader["available"]:
        raise DeliveryRejected("reader not available on this shift")

    wordlist = load_wordlist_file(
        wordlist_path(artifacts_dir, package["wordlist_id"]))
    problems = []
    if wordlist["schema_version"] > reader["max_schema_version"]:
        problems.append(
            f"reader {reader_id} only supports schema v{reader['max_schema_version']},"
            f" wordlist is v{wordlist['schema_version']}")
    if contract["offline_required"] and \
            package["total_offline_size"] > contract["offline_capacity_bytes"]:
        problems.append(
            f"offline bundle {package['total_offline_size']}B exceeds capacity"
            f" {contract['offline_capacity_bytes']}B; contract must be rebooked")
    if wordlist["kind"] != "contract":
        problems.append("only batch-bound contract wordlists are sellable as a pass")

    status = "denied" if problems else "delivered"
    detail = "; ".join(problems) if problems else (
        f"{kind} ok: bound wordlist {wordlist['wordlist_id']}, round-trip verified"
    )
    db.execute(
        "INSERT INTO delivery(id, contract_id, reader_id, package_id, kind, status,"
        " detail, day) VALUES (?,?,?,?,?,?,?,?)",
        (delivery_id, contract_id, reader_id, package_id, kind, status, detail, day),
    )
    return {"delivery_id": delivery_id, "status": status, "detail": detail,
            "total_offline_size": package["total_offline_size"]}


def verify_roundtrip(db: sqlite3.Connection, artifacts_dir: str, package_id: str) -> dict:
    """从文件实际读取包与绑定词表，解码并与登记原句逐字比对。"""
    package = db.execute("SELECT * FROM package WHERE id=?",
                         (package_id,)).fetchone()
    if package is None:
        raise DeliveryRejected(f"unknown package {package_id}")
    wordlist = load_wordlist_file(
        wordlist_path(artifacts_dir, package["wordlist_id"]))
    with open(package_path(artifacts_dir, package_id), "rb") as fh:
        restored, meta = unpack(fh.read(), wordlist)
    original = db.execute("SELECT content FROM manuscript WHERE id=?",
                          (package["manuscript_id"],)).fetchone()["content"]
    return {
        "package_id": package_id,
        "wordlist_read_from_file": wordlist["wordlist_id"],
        "matches_registered_manuscript": restored == original,
        "restored_chars": len(restored),
        "meta": meta,
    }
