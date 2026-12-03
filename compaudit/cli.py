"""compaudit 命令行。所有输出为 JSON，默认台账 compaudit.db、工件目录 artifacts/。"""
from __future__ import annotations

import argparse
import json
import os

from . import registry, wordlist as wl_mod, delivery, audit
from .store import open_store


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="compaudit")
    parser.add_argument("--db", default="compaudit.db")
    parser.add_argument("--artifacts", default="artifacts")
    sub = parser.add_subparsers(dest="action", required=True)

    p = sub.add_parser("hall-add"); p.add_argument("hall_id")
    p = sub.add_parser("hall-retire"); p.add_argument("hall_id"); p.add_argument("reason")
    p.add_argument("--day", required=True)
    p = sub.add_parser("ms-add")
    p.add_argument("manuscript_id"); p.add_argument("hall_id"); p.add_argument("content")
    p.add_argument("--day", required=True); p.add_argument("--public-template", action="store_true")
    p = sub.add_parser("permit")
    p.add_argument("manuscript_id"); p.add_argument("contract_id")
    p.add_argument("permit", choices=["allow", "revoke"]); p.add_argument("--day", required=True)
    p = sub.add_parser("contract-add")
    p.add_argument("contract_id"); p.add_argument("--offline", action="store_true")
    p.add_argument("--capacity", type=int, required=True)
    p = sub.add_parser("reader-add")
    p.add_argument("reader_id"); p.add_argument("max_schema_version", type=int)
    p.add_argument("--unavailable", action="store_true")
    p = sub.add_parser("wordlist-build")
    p.add_argument("wordlist_id"); p.add_argument("contract_id"); p.add_argument("--day", required=True)
    p = sub.add_parser("wordlist-resident")
    p.add_argument("wordlist_id"); p.add_argument("--day", required=True)
    p = sub.add_parser("package-build")
    p.add_argument("package_id"); p.add_argument("wordlist_id"); p.add_argument("contract_id")
    p.add_argument("manuscript_id"); p.add_argument("--day", required=True)
    p = sub.add_parser("deliver")
    p.add_argument("delivery_id"); p.add_argument("contract_id"); p.add_argument("reader_id")
    p.add_argument("package_id"); p.add_argument("kind", choices=["pass", "exercise_book"])
    p.add_argument("--day", required=True)
    p = sub.add_parser("verify"); p.add_argument("package_id")
    p = sub.add_parser("audit"); p.add_argument("contract_id"); p.add_argument("run_id")
    p.add_argument("--day", required=True)

    args = parser.parse_args(argv)
    os.makedirs(args.artifacts, exist_ok=True)
    db = open_store(args.db)
    try:
        result = _dispatch(db, args)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        db.commit()
    finally:
        db.close()


def _dispatch(db, args):
    a = args.action
    if a == "hall-add":
        registry.register_hall(db, args.hall_id)
        return {"ok": True, "hall_id": args.hall_id}
    if a == "hall-retire":
        registry.retire_hall(db, args.hall_id, args.reason, args.day)
        return {"ok": True, "retired": args.hall_id}
    if a == "ms-add":
        registry.register_manuscript(db, args.manuscript_id, args.hall_id, args.content,
                                     args.day, args.public_template)
        return {"ok": True, "manuscript_id": args.manuscript_id}
    if a == "permit":
        registry.record_permission(db, args.manuscript_id, args.contract_id,
                                   args.permit == "allow", args.day)
        return {"ok": True, "permit": args.permit}
    if a == "contract-add":
        registry.register_contract(db, args.contract_id, args.offline, args.capacity)
        return {"ok": True, "contract_id": args.contract_id}
    if a == "reader-add":
        registry.register_reader(db, args.reader_id, args.max_schema_version,
                                 not args.unavailable)
        return {"ok": True, "reader_id": args.reader_id}
    if a == "wordlist-build":
        return wl_mod.build_contract_wordlist(
            db, args.artifacts, args.wordlist_id, args.contract_id, args.day)
    if a == "wordlist-resident":
        return wl_mod.build_resident_wordlist(
            db, args.artifacts, args.wordlist_id, args.day)
    if a == "package-build":
        return delivery.build_package(db, args.artifacts, args.package_id,
                                      args.wordlist_id, args.contract_id,
                                      args.manuscript_id, args.day)
    if a == "deliver":
        return delivery.deliver(db, args.artifacts, args.delivery_id, args.contract_id,
                                args.reader_id, args.package_id, args.kind, args.day)
    if a == "verify":
        return delivery.verify_roundtrip(db, args.artifacts, args.package_id)
    if a == "audit":
        report = audit.audit_contract(db, args.artifacts, args.contract_id)
        audit.save_run(db, args.run_id, args.day, report)
        return report
    raise SystemExit(f"unknown action {a}")


if __name__ == "__main__":
    main()
