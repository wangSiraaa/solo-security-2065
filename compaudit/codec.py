"""整数编码 + zlib 压缩，输出真正可解码回原句的练习包。

包格式（小端）：
  magic 4 字节 "EXD1" | flags 1 字节（0=zlib）| meta_len 4 字节
  meta JSON（meta_len 字节）| payload（zlib 压缩的 32 位无符号整数流）
  | sha256 32 字节（对 meta+payload 的摘要）
整数流中 0..255 是 UTF-8 字面字节，256 及以上是词表 token id。
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import zlib

from . import PKG_MAGIC, FIRST_TOKEN_ID


def encode_tokens(text: str, entries: list[dict]) -> list[int]:
    """贪心最长匹配切词：能命中词表就发整数 token，否则发 UTF-8 字面字节。"""
    table = {e["text"]: e["token_id"] for e in entries}
    max_len = max((len(t) for t in table), default=0)
    tokens: list[int] = []
    i = 0
    while i < len(text):
        for n in range(min(max_len, len(text) - i), 0, -1):
            piece = text[i:i + n]
            if piece in table:
                tokens.append(table[piece])
                i += n
                break
        else:
            tokens.extend(text[i].encode("utf-8"))
            i += 1
    return tokens


def decode_tokens(tokens: list[int], entries: list[dict]) -> str:
    table = {e["token_id"]: e["text"] for e in entries}
    raw = bytearray()
    for token in tokens:
        if token >= FIRST_TOKEN_ID:
            raw.extend(table[token].encode("utf-8"))
        else:
            raw.append(token)
    return raw.decode("utf-8")


def pack(text: str, wordlist: dict, package_id: str, contract_id: str,
         manuscript_id: str) -> tuple[bytes, dict]:
    entries = wordlist["entries"]
    tokens = encode_tokens(text, entries)
    blob = array.array("I", tokens).tobytes()
    payload = zlib.compress(blob, level=9)
    meta = {
        "package_id": package_id,
        "wordlist_id": wordlist["wordlist_id"],
        "schema_version": wordlist["schema_version"],
        "contract_id": contract_id,
        "manuscript_id": manuscript_id,
        "token_count": len(tokens),
        "uncompressed_bytes": len(blob),
        "codec": "zlib+uint32-tokens",
    }
    meta_raw = json.dumps(meta, ensure_ascii=False, sort_keys=True).encode("utf-8")
    head = PKG_MAGIC + bytes([0]) + len(meta_raw).to_bytes(4, "little")
    body = head + meta_raw + payload
    digest = hashlib.sha256(meta_raw + payload).digest()
    return body + digest, meta


def unpack(blob: bytes, wordlist: dict) -> tuple[str, dict]:
    if blob[:4] != PKG_MAGIC:
        raise ValueError("bad package magic")
    flags = blob[4]
    if flags != 0:
        raise ValueError(f"unsupported codec flags {flags}")
    meta_len = int.from_bytes(blob[5:9], "little")
    meta = json.loads(blob[9:9 + meta_len].decode("utf-8"))
    payload = blob[9 + meta_len:-32]
    digest = blob[-32:]
    if hashlib.sha256(blob[9:9 + meta_len] + payload).digest() != digest:
        raise ValueError("package checksum mismatch")
    if meta["wordlist_id"] != wordlist["wordlist_id"]:
        raise ValueError("wordlist id does not match the bound package")
    raw = zlib.decompress(payload)
    tokens = list(array.array("I", raw))
    text = decode_tokens(tokens, wordlist["entries"])
    return text, meta


def package_path(artifacts_dir: str, package_id: str) -> str:
    return os.path.join(artifacts_dir, package_id + ".exd")
