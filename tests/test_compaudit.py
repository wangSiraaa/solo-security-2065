"""compaudit 单元/集成测试，仅用标准库 unittest：python3 -m unittest -v"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from compaudit import data
from compaudit.store import open_store
from compaudit import registry, wordlist as wl_mod, delivery, audit
from compaudit.codec import encode_tokens, decode_tokens
from compaudit.registry import BusyTrainingStation


class TestCodec(unittest.TestCase):
    def test_integer_stream_roundtrip_with_literal_bytes(self):
        entries = [{"token_id": 256, "text": "tav"}, {"token_id": 257, "text": "len"}]
        text = "tavalen tavalen! 未登记字符"
        tokens = encode_tokens(text, entries)
        # 命中的片段是 >=256 的整数，其余退化为 0..255 字面字节
        self.assertIn(256, tokens)
        self.assertTrue(all(isinstance(t, int) for t in tokens))
        self.assertTrue(any(t < 256 for t in tokens))
        self.assertEqual(decode_tokens(tokens, entries), text)

    def test_unknown_text_uses_only_literal_bytes(self):
        tokens = encode_tokens("xyz", [{"token_id": 256, "text": "abc"}])
        self.assertTrue(all(t < 256 for t in tokens))


class ProvenanceRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.art = os.path.join(self.tmp, "art")
        os.makedirs(self.art, exist_ok=True)
        self.db = open_store(os.path.join(self.tmp, "t.db"))
        for hall in ("A", "B", "R"):
            registry.register_hall(self.db, hall)
        registry.register_manuscript(self.db, "a-excl", "A", data.A_EXCLUSIVE, "d0")
        registry.register_manuscript(self.db, "sh-a", "A", data.SHARED, "d0")
        registry.register_manuscript(self.db, "sh-b", "B", data.SHARED, "d0")
        registry.register_manuscript(self.db, "b-new", "B", data.B_NEW, "d0")
        registry.register_manuscript(self.db, "r-old", "R", data.R_OLD, "d0")
        for ms in ("a-excl", "sh-a", "sh-b", "b-new"):
            registry.record_permission(self.db, ms, "C", True, "d0")
        registry.record_permission(self.db, "r-old", "C", True, "d0")

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _build(self, wid="wl"):
        return wl_mod.build_contract_wordlist(self.db, self.art, wid, "C", "d1")

    def test_retired_hall_exclusive_fragment_never_shipped(self):
        # 即使本期没有登记 R 的任何稿件，R 旧稿独有的 rom 片段也不得随字典给别人
        registry.retire_hall(self.db, "R", "offboard", "d1")
        wl = self._build()
        texts = {e["text"] for e in wl["entries"]}
        self.assertNotIn("rom", texts)
        self.assertNotIn("vik", texts)

    def test_independent_shared_fragment_survives_retirement(self):
        registry.retire_hall(self.db, "R", "offboard", "d1")
        wl = self._build()
        texts = {e["text"] for e in wl["entries"]}
        # A、B 独立提交的共享片段仍在（这里由 A、B 两稿共同提供）
        self.assertIn("tav", texts)

    def test_license_revocation_removes_fragment_when_no_other_source(self):
        # 撤掉 A 的留用许可：A 独家 kir 消失；共享 tav 因 B 仍授权而保留
        registry.record_permission(self.db, "a-excl", "C", False, "d2")
        registry.record_permission(self.db, "sh-a", "C", False, "d2")
        wl = self._build()
        texts = {e["text"] for e in wl["entries"]}
        self.assertNotIn("kir", texts)
        self.assertIn("tav", texts)

    def test_retirement_does_not_block_when_second_hall_licensed(self):
        # R 与 B 都提供过同一片段的假设场景：R 退役不能仅凭这一点禁止 B 的正常交付
        registry.register_manuscript(self.db, "b-rshare", "B", data.R_OLD, "d1")
        registry.record_permission(self.db, "b-rshare", "C", True, "d1")
        registry.retire_hall(self.db, "R", "offboard", "d1")
        wl = self._build()
        texts = {e["text"] for e in wl["entries"]}
        self.assertIn("rom", texts)  # B 仍独立合法提供

    def test_append_only_events_cannot_be_rewritten(self):
        import sqlite3
        # SQLite 行级触发器只在命中行时触发；先落定真实事实并提交，避免后续
        # RAISE(ABORT) 后的 rollback 把这些事实一并回滚。
        self.assertTrue(self.db.execute(
            "SELECT COUNT(*) FROM permission_event WHERE manuscript_id='a-excl'").fetchone()[0])
        registry.retire_hall(self.db, "R", "offboard", "d1")
        self.db.commit()
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.execute(
                "UPDATE permission_event SET permit=0 WHERE manuscript_id='a-excl'")
        self.db.rollback()
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.execute("DELETE FROM withdrawal_order")
        self.db.rollback()

    def test_training_station_serializes_rebuilds(self):
        # 直接占用工位，再建表必须被拒
        registry.start_training(self.db, "wl-holding", "d1")
        with self.assertRaises(BusyTrainingStation):
            self._build("wl-blocked")
        registry.release_training(self.db, "wl-holding", "d1")
        self._build("wl-ok")  # 释放后恢复


class DeliveryRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.art = os.path.join(self.tmp, "art")
        os.makedirs(self.art, exist_ok=True)
        self.db = open_store(os.path.join(self.tmp, "t.db"))
        registry.register_hall(self.db, "B")
        registry.register_manuscript(self.db, "long", "B", data.LONG, "d0")
        registry.register_manuscript(self.db, "bulky", "B", data.BULKY, "d0")
        registry.register_manuscript(self.db, "pub", "B", data.PUBLIC_TEMPLATE, "d0",
                                     is_public_template=True)
        registry.register_contract(self.db, "C1", True, 1_000_000)
        registry.register_contract(self.db, "C2", True, 200)
        registry.register_contract(self.db, "C3", False, 0)
        registry.record_permission(self.db, "long", "C1", True, "d0")
        registry.record_permission(self.db, "bulky", "C2", True, "d0")
        registry.register_reader(self.db, "r2", 2)
        registry.register_reader(self.db, "r1", 1)

    def tearDown(self):
        self.db.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_long_manuscript_actual_sizes_and_roundtrip(self):
        wl = wl_mod.build_contract_wordlist(self.db, self.art, "wl1", "C1", "d1")
        pkg = delivery.build_package(self.db, self.art, "p1", "wl1", "C1", "long", "d1")
        d = delivery.deliver(self.db, self.art, "dv1", "C1", "r2", "p1", "pass", "d1")
        self.assertEqual(d["status"], "delivered")
        self.assertGreater(pkg["payload_size"], 0)
        self.assertLess(pkg["payload_size"], len(data.LONG.encode()))
        verdict = delivery.verify_roundtrip(self.db, self.art, "p1")
        self.assertTrue(verdict["matches_registered_manuscript"])
        self.assertEqual(verdict["wordlist_read_from_file"], "wl1")

    def test_offline_capacity_exceeded_must_rebook(self):
        wl = wl_mod.build_contract_wordlist(self.db, self.art, "wl2", "C2", "d1")
        pkg = delivery.build_package(self.db, self.art, "p2", "wl2", "C2", "bulky", "d1")
        d = delivery.deliver(self.db, self.art, "dv2", "C2", "r2", "p2", "pass", "d1")
        self.assertEqual(d["status"], "denied")
        self.assertIn("rebooked", d["detail"])

    def test_legacy_reader_cannot_decode_new_wordlist(self):
        wl = wl_mod.build_contract_wordlist(self.db, self.art, "wl3", "C1", "d1")
        pkg = delivery.build_package(self.db, self.art, "p3", "wl3", "C1", "long", "d1")
        d = delivery.deliver(self.db, self.art, "dv3", "C1", "r1", "p3", "pass", "d1")
        self.assertEqual(d["status"], "denied")
        self.assertIn("schema", d["detail"])

    def test_resident_wordlist_is_not_a_sellable_pass(self):
        wl = wl_mod.build_resident_wordlist(self.db, self.art, "wlres", "d0")
        pkg = delivery.build_package(self.db, self.art, "pres", "wlres", "C3", "pub", "d1")
        d = delivery.deliver(self.db, self.art, "dvres", "C3", "r2", "pres", "pass", "d1")
        self.assertEqual(d["status"], "denied")
        self.assertEqual(wl["schema_version"], 1)

    def test_wordlist_bound_to_other_contract_rejected(self):
        wl_mod.build_contract_wordlist(self.db, self.art, "wlx", "C1", "d1")
        with self.assertRaises(delivery.DeliveryRejected):
            delivery.build_package(self.db, self.art, "px", "wlx", "C3", "pub", "d1")

    def test_exercise_book_is_separate_delivery_kind(self):
        wl = wl_mod.build_contract_wordlist(self.db, self.art, "wl4", "C1", "d1")
        pkg = delivery.build_package(self.db, self.art, "p4", "wl4", "C1", "long", "d1")
        book = delivery.deliver(self.db, self.art, "dv4", "C1", "r2", "p4",
                                "exercise_book", "d1")
        passed = delivery.deliver(self.db, self.art, "dv5", "C1", "r2", "p4",
                                  "pass", "d1")
        self.assertEqual(book["status"], "delivered")
        self.assertEqual(passed["status"], "delivered")
        rows = self.db.execute(
            "SELECT DISTINCT kind FROM delivery ORDER BY kind").fetchall()
        self.assertEqual([r[0] for r in rows], ["exercise_book", "pass"])


class AuditReplay(unittest.TestCase):
    def test_replay_flags_old_wordlist_after_retirement(self):
        tmp = tempfile.mkdtemp()
        art = os.path.join(tmp, "art")
        os.makedirs(art, exist_ok=True)
        db = open_store(os.path.join(tmp, "t.db"))
        try:
            registry.register_hall(db, "R")
            registry.register_manuscript(db, "rold", "R", data.R_OLD, "d0")
            registry.register_contract(db, "COLD", False, 0)
            registry.register_contract(db, "CNEW", False, 0)
            registry.record_permission(db, "rold", "COLD", True, "d0")
            old = wl_mod.build_contract_wordlist(db, art, "wl-old", "COLD", "d0")
            self.assertIn("rom", {e["text"] for e in old["entries"]})

            registry.retire_hall(db, "R", "offboard", "d1")
            report = audit.audit_contract(db, art, "CNEW")
            audit.save_run(db, "run1", "d1", report)
            old_report = next(w for w in report["wordlists"]
                              if w["wordlist_id"] == "wl-old")
            self.assertFalse(old_report["clean"])
            self.assertTrue(any(e["text"] == "rom" for e in old_report["illegal_entries"]))
            blocked = {f["text"]: f["reasons"] for f in report["fragments_blocked"]}
            self.assertEqual(blocked["rom"], ["hall_retired"])
            # 审查运行落库，可按 run_id 重放
            saved = db.execute("SELECT report_json FROM audit_run WHERE run_id='run1'").fetchone()
            self.assertIn("wl-old", saved[0])
        finally:
            db.close()
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
