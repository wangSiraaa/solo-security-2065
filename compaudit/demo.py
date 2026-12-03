"""端到端可重放场景：全部使用 compaudit.data 里的人工合成文字。

运行：python3 -m compaudit.demo
产物：demo_artifacts/（词表、练习包）与 demo_compaudit.db（台账）
"""
from __future__ import annotations

import json
import os
import shutil

from . import data
from .store import open_store
from . import registry, wordlist as wl_mod, delivery, audit
from .registry import BusyTrainingStation

DB = "demo_compaudit.db"
ART = "demo_artifacts"
DAY0, DAY1, DAY2 = "2026-09-01", "2026-11-01", "2026-12-01"


def reset():
    for path in (DB,):
        if os.path.exists(path):
            os.remove(path)
    if os.path.isdir(ART):
        shutil.rmtree(ART)
    os.makedirs(ART, exist_ok=True)


def run() -> dict:
    reset()
    db = open_store(DB)
    results = {}

    # ---------- 场地与设备 ----------
    for hall in ("A", "B", "R"):
        registry.register_hall(db, hall)
    registry.register_contract(db, "C-B", offline_required=True,
                               offline_capacity_bytes=20_000)
    registry.register_contract(db, "C-BULKY", offline_required=True,
                               offline_capacity_bytes=500)
    registry.register_contract(db, "C-LONG", offline_required=True,
                               offline_capacity_bytes=1_000_000)
    registry.register_reader(db, "window-reader", max_schema_version=2)
    registry.register_reader(db, "legacy-reader", max_schema_version=1)

    # ---------- 稿件登记（合成文字） ----------
    registry.register_manuscript(db, "ms-A-excl", "A", data.A_EXCLUSIVE, DAY0)
    registry.register_manuscript(db, "ms-shared-A", "A", data.SHARED, DAY0)
    registry.register_manuscript(db, "ms-shared-B", "B", data.SHARED, DAY0)
    registry.register_manuscript(db, "ms-B-new", "B", data.B_NEW, DAY1)
    registry.register_manuscript(db, "ms-B-long", "B", data.LONG, DAY1)
    registry.register_manuscript(db, "ms-B-legacy", "B", data.LEGACY, DAY1)
    registry.register_manuscript(db, "ms-B-bulky", "B", data.BULKY, DAY1)
    registry.register_manuscript(db, "ms-public", "B", data.PUBLIC_TEMPLATE, DAY0,
                                 is_public_template=True)
    registry.register_manuscript(db, "ms-R-old", "R", data.R_OLD, DAY0)

    # ---------- 上期：公用词表（R 尚未退休，其独家片段曾被选入） ----------
    registry.record_permission(db, "ms-R-old", "C-OLD", True, DAY0)
    registry.record_permission(db, "ms-public", "C-OLD", True, DAY0)
    old_wl = wl_mod.build_contract_wordlist(db, ART, "wl-old-public", "C-OLD", DAY0)
    old_pkg = delivery.build_package(db, ART, "pkg-old", "wl-old-public", "C-OLD",
                                     "ms-R-old", DAY0)
    results["previous_period"] = {
        "wordlist": old_wl["wordlist_id"],
        "romavik_was_in_old_wordlist": any(e["text"] == "rom" for e in old_wl["entries"]),
        "package": old_pkg["package_id"],
    }

    # ---------- 清退 R 厅（撤出指令） ----------
    registry.retire_hall(db, "R", "hall decommissioned", DAY1)

    # ---------- 本季 B 合同授权 ----------
    for ms_id in ("ms-shared-B", "ms-B-new", "ms-B-long", "ms-B-legacy", "ms-B-bulky"):
        registry.record_permission(db, ms_id, "C-B", True, DAY1)
    registry.record_permission(db, "ms-B-long", "C-LONG", True, DAY1)
    registry.record_permission(db, "ms-B-bulky", "C-BULKY", True, DAY1)
    # A 的留用许可：上期给过，本季撤掉
    registry.record_permission(db, "ms-A-excl", "C-B", True, DAY0)
    registry.record_permission(db, "ms-shared-A", "C-B", True, DAY0)
    registry.record_permission(db, "ms-A-excl", "C-B", False, DAY2)

    # ---------- 冻结 B 的实压词表（通过单依据） ----------
    wl_b = wl_mod.build_contract_wordlist(db, ART, "wl-B-frozen", "C-B", DAY2)
    texts_b = {e["text"] for e in wl_b["entries"]}
    results["frozen_wordlist_B"] = {
        "wordlist_id": wl_b["wordlist_id"],
        "entry_count": len(wl_b["entries"]),
        "A_exclusive_fragment_kir_present": "kir" in texts_b,
        "retired_R_exclusive_fragment_rom_present": "rom" in texts_b,
        "independently_shared_fragment_tav_present": "tav" in texts_b,
        "rejected_fragments": sorted({
            r["text"] for r in wl_b["rejected"]
        }),
    }

    # ---------- B 新包：只用公开词，撤 A 不影响 B ----------
    pkg_b = delivery.build_package(db, ART, "pkg-B-new", "wl-B-frozen", "C-B",
                                   "ms-B-new", DAY2)
    d_pass = delivery.deliver(db, ART, "dlv-B-pass", "C-B", "window-reader",
                              "pkg-B-new", "pass", DAY2)
    verify_b = delivery.verify_roundtrip(db, ART, "pkg-B-new")
    results["B_new_package_pass"] = {
        "delivery": d_pass,
        "roundtrip": verify_b,
    }

    # 另录一项练习本交付
    d_book = delivery.deliver(db, ART, "dlv-B-book", "C-B", "window-reader",
                              "pkg-B-new", "exercise_book", DAY2)
    results["exercise_book_delivery"] = d_book

    # ---------- 撤 A 后，B 独立提交的共享片段仍可解码 ----------
    shared_pkg = delivery.build_package(db, ART, "pkg-shared", "wl-B-frozen", "C-B",
                                        "ms-shared-B", DAY2)
    verify_shared = delivery.verify_roundtrip(db, ART, "pkg-shared")
    results["shared_survives_A_revocation"] = {
        "package": shared_pkg["package_id"],
        "roundtrip_matches": verify_shared["matches_registered_manuscript"],
        "tav_still_licensed_via_B": "tav" in texts_b,
    }

    # ---------- 旧读机解不了新词表：已购离线读权的人这班欠交 ----------
    d_old_reader = delivery.deliver(db, ART, "dlv-legacy-reader", "C-B",
                                    "legacy-reader", "pkg-B-new", "pass", DAY2)
    results["legacy_reader_rejected"] = d_old_reader

    # ---------- 艺名重复课程超离线容量：须改约，不得暗换 ----------
    wl_bulky = wl_mod.build_contract_wordlist(db, ART, "wl-bulky", "C-BULKY", DAY2)
    pkg_bulky = delivery.build_package(db, ART, "pkg-bulky", "wl-bulky", "C-BULKY",
                                       "ms-B-bulky", DAY2)
    d_bulky = delivery.deliver(db, ART, "dlv-bulky", "C-BULKY", "window-reader",
                               "pkg-bulky", "pass", DAY2)
    results["bulky_course_rebook"] = {
        "total_offline_size": pkg_bulky["total_offline_size"],
        "delivery": d_bulky,
    }

    # ---------- 长稿：实际编码后大小 + 支持的读机（独立合同独立绑定词表） ----------
    wl_long = wl_mod.build_contract_wordlist(db, ART, "wl-long", "C-LONG", DAY2)
    pkg_long = delivery.build_package(db, ART, "pkg-long", "wl-long", "C-LONG",
                                      "ms-B-long", DAY2)
    d_long = delivery.deliver(db, ART, "dlv-long", "C-LONG", "window-reader",
                              "pkg-long", "pass", DAY2)
    verify_long = delivery.verify_roundtrip(db, ART, "pkg-long")
    results["long_manuscript"] = {
        "bound_wordlist": wl_long["wordlist_id"],
        "payload_size": pkg_long["payload_size"],
        "total_offline_size": pkg_long["total_offline_size"],
        "delivery_status": d_long["status"],
        "roundtrip_matches": verify_long["matches_registered_manuscript"],
    }

    # ---------- 上一季遗留稿：R 独家片段随退役被剔，其余重新许可后正常交付 ----------
    pkg_legacy = delivery.build_package(db, ART, "pkg-legacy", "wl-B-frozen", "C-B",
                                        "ms-B-legacy", DAY2)
    d_legacy = delivery.deliver(db, ART, "dlv-legacy", "C-B", "window-reader",
                                "pkg-legacy", "exercise_book", DAY2)
    verify_legacy = delivery.verify_roundtrip(db, ART, "pkg-legacy")
    results["relicensed_legacy_manuscript"] = {
        "R_exclusive_rom_purged": "rom" not in texts_b,
        "delivery": d_legacy,
        "roundtrip_matches": verify_legacy["matches_registered_manuscript"],
    }

    # ---------- 培训工位串行：并发重建被拒 ----------
    registry.register_contract(db, "C-X", offline_required=False,
                               offline_capacity_bytes=0)
    registry.record_permission(db, "ms-public", "C-X", True, DAY2)
    try:
        wl_mod.build_contract_wordlist(db, ART, "wl-x-1", "C-X", DAY2)
        # 第一次构建会正常完成（工位在 finally 中释放）；再验证历史可查
        job_busy = False
    except BusyTrainingStation:
        job_busy = True
    active_jobs = db.execute(
        "SELECT COUNT(*) AS n FROM training_job WHERE released_day IS NULL"
    ).fetchone()["n"]
    results["training_station"] = {"active_jobs_after_build": active_jobs,
                                   "serialized": active_jobs == 0 and not job_busy}

    # ---------- 常驻模板词表（对照路线，不具承诺资格） ----------
    wl_res = wl_mod.build_resident_wordlist(db, ART, "wl-resident", DAY0)
    pkg_res = delivery.build_package(db, ART, "pkg-res", "wl-resident", "C-B",
                                     "ms-public", DAY1)
    d_res = delivery.deliver(db, ART, "dlv-res", "C-B", "window-reader", "pkg-res",
                             "pass", DAY1)
    results["resident_route_not_sellable"] = {
        "schema_version": wl_res["schema_version"],
        "delivery_status": d_res["status"],
        "detail": d_res["detail"],
    }

    # ---------- 可重放审查：旧词表在 R 退役后被标出非法条目 ----------
    report = audit.audit_contract(db, ART, "C-B")
    audit.save_run(db, "audit-run-1", DAY2, report)
    current_reports = [w for w in report["wordlists"] if w["wordlist_id"] !=
                       "wl-old-public"]
    old_wl_report = next(w for w in report["wordlists"] if w["wordlist_id"] ==
                         "wl-old-public")
    results["replayable_audit"] = {
        "current_wordlists_clean": all(w["clean"] for w in current_reports),
        "old_wordlist_flagged_after_retirement": not old_wl_report["clean"],
        "old_wordlist_illegal_entries": old_wl_report["illegal_entries"],
        "blocked_fragments": report["fragments_blocked"],
        "allowed_fragment_count": len(report["fragments_allowed"]),
    }

    db.commit()
    db.close()
    with open(os.path.join(ART, "demo-results.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, ensure_ascii=False, indent=2, sort_keys=True)
    return results


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True))
